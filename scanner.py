import pytesseract
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

from passporteye import read_mrz
from PIL import Image, ImageFilter, ImageEnhance, ImageOps
from datetime import datetime
import re
import os

# ── Logging ───────────────────────────────────────────────────────────────────

LOG_FILE = "scan_log.txt"

def log_failure(image_path, reason):
    with open(LOG_FILE, "a") as f:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        f.write(f"[{timestamp}] FAILED | file: {image_path} | reason: {reason}\n")

def log_success(image_path, score):
    with open(LOG_FILE, "a") as f:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        f.write(f"[{timestamp}] SUCCESS | file: {image_path} | confidence: {score}/100\n")

# ── Image Validation ──────────────────────────────────────────────────────────

def validate_image(image_path):
    try:
        img = Image.open(image_path)
        width, height = img.size
        if width < 400 or height < 300:
            return False, "Image resolution is too low. Please upload a clearer photo."
        return True, img
    except Exception as e:
        return False, f"Could not open image: {str(e)}"

# ── Preprocessing ─────────────────────────────────────────────────────────────

def preprocess_image(img, image_path, contrast=2.0, upscale=True):
    img = ImageOps.exif_transpose(img)

    if upscale:
        w, h = img.size
        img = img.resize((w * 2, h * 2), Image.LANCZOS)

    img.thumbnail((2400, 2400))
    img = img.convert("L")
    img = ImageEnhance.Contrast(img).enhance(contrast)
    img = img.filter(ImageFilter.SHARPEN)
    img = img.filter(ImageFilter.SHARPEN)

    processed_path = image_path + "_processed.jpg"
    img.save(processed_path, quality=95)
    return processed_path

# ── Custom Confidence Score ───────────────────────────────────────────────────

def calculate_confidence(data):
    score = 0

    # Checksum validations — these are the most reliable signal (50 pts)
    if data.get("valid_date_of_birth"):    score += 15
    if data.get("valid_expiration_date"):  score += 15
    if data.get("valid_number"):           score += 10
    if data.get("valid_composite"):        score += 10

    # Key fields present and non-empty (35 pts)
    if data.get("surname"):                score += 10
    if data.get("names"):                  score += 10
    if data.get("date_of_birth"):          score += 5
    if data.get("expiration_date"):        score += 5
    if data.get("number"):                 score += 5

    # Country is SYR (15 pts)
    country = data.get("country", "").upper()
    if country in ["SYR", "5YR", "SVR", "SYB", "SYP"]:
        score += 15

    return min(score, 100)

# ── Name Parsing ──────────────────────────────────────────────────────────────

def parse_names_from_raw(raw_text):
    if not raw_text:
        return None, None
    try:
        line1 = raw_text.split("\n")[0]
        name_section = line1[5:]
        name_section = re.sub(r'[^A-Z<]', '<', name_section)
        parts = re.split(r'<<+', name_section)

        surname    = parts[0].replace("<", " ").strip() if len(parts) > 0 else None
        given_name = parts[1].replace("<", " ").strip() if len(parts) > 1 else None

        if given_name:
            given_name = given_name.split()[0]

        return surname if surname else None, given_name if given_name else None
    except Exception:
        return None, None

# ── Date Formatting ───────────────────────────────────────────────────────────

def format_date(raw, is_expiry=False):
    if not raw or len(raw) != 6:
        return None
    try:
        year  = int(raw[0:2])
        month = int(raw[2:4])
        day   = int(raw[4:6])

        current_year = datetime.now().year % 100
        if is_expiry:
            full_year = 2000 + year
        else:
            full_year = 1900 + year if year > current_year else 2000 + year

        return datetime(full_year, month, day).strftime("%d/%m/%Y")
    except:
        return raw

# ── Syrian Validation ─────────────────────────────────────────────────────────

def validate_syrian_passport(data):
    warnings = []

    def fix_syr(code):
        if not code:
            return code
        code = code.upper()
        fixes = {"5YR": "SYR", "SVR": "SYR", "SYB": "SYR", "SYP": "SYR"}
        return fixes.get(code, code)

    country     = fix_syr(data.get("country", ""))
    nationality = fix_syr(data.get("nationality", ""))

    if country != "SYR":
        warnings.append(f"Unexpected issuing country: {country}. This tool is for Syrian passports only.")
    if nationality != "SYR":
        warnings.append(f"Unexpected nationality: {nationality}. This tool is for Syrian passports only.")

    number = data.get("number", "")
    if number and not re.match(r'^[A-Z0-9]{8,9}$', number):
        warnings.append(f"Passport number format looks unusual: {number}. Please verify manually.")

    return country, nationality, warnings

# ── Expiry Check ──────────────────────────────────────────────────────────────

def check_expiry(expiry_str):
    if not expiry_str:
        return None
    try:
        if datetime.strptime(expiry_str, "%d/%m/%Y") < datetime.now():
            return "⚠️ This passport is expired."
        return None
    except:
        return None

# ── Main Scanner ──────────────────────────────────────────────────────────────

def scan_passport(image_path):

    # Step 1 — Validate image
    valid, result = validate_image(image_path)
    if not valid:
        log_failure(image_path, result)
        return {"error": result}

    img = result

    # Step 2 — Try multiple preprocessing configs
    attempts = [
        {"contrast": 2.0, "upscale": True},
        {"contrast": 1.5, "upscale": True},
        {"contrast": 3.0, "upscale": True},
        {"contrast": 2.0, "upscale": False},
        {"contrast": 1.0, "upscale": True},
    ]

    mrz       = None
    data      = None
    best_conf = 0

    for attempt_cfg in attempts:
        processed = preprocess_image(
            img, image_path,
            contrast=attempt_cfg["contrast"],
            upscale=attempt_cfg["upscale"]
        )
        attempt = read_mrz(processed)
        os.remove(processed)

        if attempt is not None:
            attempt_data  = attempt.to_dict()
            custom_conf   = calculate_confidence(attempt_data)

            # Keep the attempt with the highest custom confidence
            if custom_conf > best_conf:
                best_conf = custom_conf
                mrz  = attempt
                data = attempt_data

            # Good enough — stop retrying
            if best_conf >= 75:
                break

    # Step 3 — Check MRZ was found
    if mrz is None:
        log_failure(image_path, "No MRZ zone detected")
        return {"error": "No MRZ zone detected. Make sure the full passport is visible and the image is clear."}

    # Step 4 — Syrian validation
    country, nationality, warnings = validate_syrian_passport(data)

    # Step 5 — Low confidence warning
    if best_conf < 60:
        warnings.append(f"⚠️ Low confidence ({best_conf}/100) — results may not be fully accurate. Please review and correct the fields manually.")

    # Step 6 — Parse names
    last_name, first_name = parse_names_from_raw(data.get("raw_text"))

    # Step 7 — Format dates
    dob    = format_date(data.get("date_of_birth"),   is_expiry=False)
    expiry = format_date(data.get("expiration_date"), is_expiry=True)

    # Step 8 — Expiry warning
    expiry_warning = check_expiry(expiry)
    if expiry_warning:
        warnings.append(expiry_warning)

    # Step 9 — Log and return
    log_success(image_path, best_conf)

    return {
        "first_name":      first_name,
        "last_name":       last_name,
        "date_of_birth":   dob,
        "passport_number": data.get("number"),
        "expiry_date":     expiry,
        "nationality":     nationality,
        "country":         country,
        "sex":             data.get("sex"),
        "confidence":      f"{best_conf}/100",
        "warnings":        warnings if warnings else [],
    }
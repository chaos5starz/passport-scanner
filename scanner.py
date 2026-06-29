import pytesseract
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

from passporteye import read_mrz
from PIL import Image
import os

def scan_passport(image_path):
    try:
        mrz = read_mrz(image_path)

        if mrz == None:
            return {"error": "No MRZ zone detected. Make sure the full passport is visible and the image is clear."}

        data = mrz.to_dict()

        print(data)

        def clean_name(raw):
            return raw.replace("<", " ").strip() if raw else None

        

        surname    = clean_name(data.get("surname"))
        given_name = clean_name(data.get("names")).split()[0] if clean_name(data.get("names")) else None

        result = {
            "first_name":      given_name,
            "last_name":       surname,
            "date_of_birth":   data.get("date_of_birth"),
            "passport_number": data.get("number"),
            "expiry_date":     data.get("expiration_date"),
            "nationality":     data.get("nationality"),
            "country":         data.get("country"),
            "sex":             data.get("sex"),
        }

        return result

    except Exception as e:
        return {"error": str(e)}
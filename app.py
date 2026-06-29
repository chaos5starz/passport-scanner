from flask import Flask, request, jsonify, render_template
from werkzeug.utils import secure_filename
from scanner import scan_passport
import os

app = Flask(__name__)

UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png"}
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/scan", methods=["POST"])
def scan():
    if "passport" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files["passport"]

    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    if not allowed_file(file.filename):
        return jsonify({"error": "Only JPG and PNG files are allowed"}), 400

    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file.save(filepath)

    result = scan_passport(filepath)

    os.remove(filepath)  # delete image after scanning (privacy)

    return jsonify(result)

if __name__ == "__main__":
    app.run(debug=True)
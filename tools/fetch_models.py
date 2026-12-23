"""Télécharge les modèles de reconnaissance (OpenCV Zoo) et vérifie leur empreinte."""
import hashlib
import urllib.request
from pathlib import Path

BASE = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
MODELS = {
    "face_detection_yunet/face_detection_yunet_2023mar.onnx":
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "face_recognition_sface/face_recognition_sface_2021dec.onnx":
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}
DATA = Path(__file__).resolve().parent.parent / "photos_trought" / "data"

for remote, expected in MODELS.items():
    target = DATA / Path(remote).name
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
        print("déjà présent :", target.name)
        continue
    with urllib.request.urlopen(BASE + remote, timeout=120) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != expected:
        raise SystemExit(f"Empreinte inattendue pour {target.name}")
    target.write_bytes(content)
    print("téléchargé :", target.name)

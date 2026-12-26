"""Détection (YuNet) et empreinte (SFace) des visages. Une instance par fil d'exécution."""
from pathlib import Path

import cv2
import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"
cv2.setNumThreads(1)  # le parallélisme se fait photo par photo
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except AttributeError:
    pass

ANALYSIS_SIDE = 1280   # côté maximal de l'image analysée
MIN_FACE = 28          # largeur minimale, en pixels de l'image analysée
QUICK_FACE = 60        # largeur suffisante, en demi-taille, pour se passer de la pleine taille
MAIN_RATIO = 0.35      # en dessous de cette part du plus grand visage : passant à l'arrière-plan


def _buffer(name):
    # Lecture par Python : OpenCV n'ouvre pas les chemins accentués sous Windows (C:\Users\Zoé).
    return np.frombuffer((DATA / name).read_bytes(), np.uint8)


class FaceEngine:
    def __init__(self):
        empty = np.empty(0, np.uint8)
        self.detector = cv2.FaceDetectorYN.create(
            "onnx", _buffer("face_detection_yunet_2023mar.onnx"), empty, (320, 320), 0.8, 0.3, 500)
        self.recognizer = cv2.FaceRecognizerSF.create(
            "onnx", _buffer("face_recognition_sface_2021dec.onnx"), empty)

    def _detect(self, bgr):
        self.detector.setInputSize((bgr.shape[1], bgr.shape[0]))
        return self.detector.detect(bgr)[1]

    def find(self, rgb: np.ndarray):
        """Retourne [(empreinte float32[128] normée, vignette RGB, score)] des visages principaux."""
        bgr = np.ascontiguousarray(rgb[:, :, ::-1])
        h, w = bgr.shape[:2]
        if min(h, w) < 32:
            return []
        # D'abord en demi-taille, quatre fois plus rapide. Si le plus grand visage y est assez large, tous ceux
        # que l'on garde (MAIN_RATIO) y sont encore nets ; sinon on recommence en pleine taille.
        found = self._detect(cv2.resize(bgr, (w // 2, h // 2), interpolation=cv2.INTER_AREA)) if max(h, w) > 800 else None
        if found is not None and max(f[2] for f in found) >= QUICK_FACE:
            found[:, 0:14:2] *= w / (w // 2)
            found[:, 1:14:2] *= h / (h // 2)
        else:
            found = self._detect(bgr)
        if found is None:
            return []
        largest = max(f[2] for f in found)
        result = []
        for f in found:
            if f[2] < MIN_FACE or f[2] < largest * MAIN_RATIO:
                continue
            emb = self.recognizer.feature(self.recognizer.alignCrop(bgr, f)).flatten().astype(np.float32)
            norm = float(np.linalg.norm(emb))
            if not norm:
                continue
            x, y, fw, fh = f[:4]
            half = max(fw, fh) * 0.75
            cx, cy = x + fw / 2, y + fh / 2
            crop = rgb[max(0, int(cy - half)):int(cy + half), max(0, int(cx - half)):int(cx + half)]
            result.append((emb / norm, crop, float(f[14])))
        return result

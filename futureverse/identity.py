"""Face lock: compares each face shot with the approved master image (YuNet + SFace, free for commercial use)."""
import cv2, numpy as np
from .config import folder, settings

if hasattr(cv2, "utils") and hasattr(cv2.utils, "logging"):
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)


def _models(w, h):
    m = folder("models")
    d, r = m / "face_detection_yunet_2023mar.onnx", m / "face_recognition_sface_2021dec.onnx"
    if not (d.exists() and r.exists()):
        raise RuntimeError("Face models are missing. Run: python -m futureverse get-models")
    return cv2.FaceDetectorYN.create(str(d), "", (w, h), 0.75), cv2.FaceRecognizerSF.create(str(r), "")


def embed(img):
    s = 640 / max(img.shape[:2])
    if s < 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    d, r = _models(img.shape[1], img.shape[0])
    faces = d.detect(img)[1]
    if faces is None:
        return None
    f = max(faces, key=lambda x: x[2] * x[3])
    return r.feature(r.alignCrop(img, f)).copy()


def cosine(a, b):
    return float((a @ b.T).item() / (np.linalg.norm(a) * np.linalg.norm(b)))


def check(video, master, samples=9):
    """Lowest match over the clip. None means no face could be measured, which counts as not verified."""
    ref = embed(cv2.imread(str(master)))
    if ref is None:
        raise RuntimeError("No face found in the master image")
    cap = cv2.VideoCapture(str(video))
    n, scores = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), []
    for i in np.linspace(0, max(0, n - 2), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        e = embed(f) if ok else None
        if e is not None:
            scores.append(cosine(ref, e))
    cap.release()
    if len(scores) < samples // 2:
        return {"min": None, "mean": None, "faces": len(scores), "ok": False}
    return {"min": min(scores), "mean": float(np.mean(scores)), "faces": len(scores), "ok": min(scores) >= settings()["identity_threshold"]}

"""
Shared face-embedding extraction core (detect -> align -> embed -> store).

Used by the single-person add-embeddings endpoint and the photo bulk-import
background job (`image_import_service.py`) — both need the exact same
accept/reject logic, but the job runs outside any HTTP request (reading
already-staged bytes off disk), so this takes plain (filename, bytes) pairs
rather than FastAPI `UploadFile`s, which only exist for the lifetime of a
request.
"""
from pathlib import Path

import cv2
import numpy as np

from .detection_service import FaceDetector
from .recognition_service import get_recognizer
from .storage_service import store_embedding

_HEIC_EXTS = {'.heic', '.heif'}


def _decode_image(fname: str, content: bytes):
    """Returns a BGR numpy array, or None if the bytes can't be decoded.
    iPhones export photos as HEIC by default — OpenCV can't decode it
    directly, so route those through pillow-heif first."""
    if Path(fname).suffix.lower() in _HEIC_EXTS:
        try:
            import pillow_heif
            heif = pillow_heif.open_heif(content)
            rgb = np.array(heif.to_pillow().convert('RGB'))
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        except Exception:
            return None
    return cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)


def process_embedding_bytes(db, person_id: int, file_items: list[tuple[str, bytes]]) -> dict:
    """file_items: [(filename, raw_bytes), ...].
    Returns {'accepted': int, 'rejected': int, 'reasons': [{'filename', 'reason'}]}."""
    detector = FaceDetector()
    recognizer = get_recognizer()

    accepted = 0
    rejected = 0
    reasons: list[dict] = []

    for fname, content in file_items:
        fname = fname or 'image'
        img = _decode_image(fname, content)
        if img is None:
            rejected += 1
            reasons.append({'filename': fname, 'reason': 'Invalid image file'})
            continue

        boxes, scores, kpss = detector.detect(img)
        if not boxes:
            rejected += 1
            reasons.append({'filename': fname, 'reason': 'No face detected'})
            continue

        x1, y1, x2, y2 = boxes[0]
        face_w, face_h = x2 - x1, y2 - y1
        if max(face_w, face_h) < 64:
            rejected += 1
            reasons.append({'filename': fname, 'reason': f'Face too small ({max(face_w, face_h)}px, minimum 64px)'})
            continue

        kp = kpss[0] if kpss and kpss[0] is not None else None
        try:
            if kp is not None:
                from insightface.utils import face_align
                face_img = face_align.norm_crop(img, landmark=kp)
            else:
                face_img = img[max(0, y1):y2, max(0, x1):x2]
        except Exception:
            face_img = img[max(0, y1):y2, max(0, x1):x2]

        if face_img.size == 0:
            rejected += 1
            reasons.append({'filename': fname, 'reason': 'Face crop failed'})
            continue

        embedding = recognizer.get_embedding(face_img)
        store_embedding(db, person_id, embedding)
        accepted += 1

    return {'accepted': accepted, 'rejected': rejected, 'reasons': reasons}

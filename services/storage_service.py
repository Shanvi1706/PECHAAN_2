import os
import numpy as np
from sqlalchemy.orm import Session
from ..models import FaceEmbedding, Person
from ..config import STORAGE_DIR

def ensure_storage_dirs():
    os.makedirs(STORAGE_DIR, exist_ok=True)
    os.makedirs(STORAGE_DIR / "snapshots", exist_ok=True)
    os.makedirs(STORAGE_DIR / "uploads",   exist_ok=True)
    os.makedirs(STORAGE_DIR / "tmp_imports", exist_ok=True)

def store_embedding(session: Session, person_id: int, embedding: np.ndarray):
    raw = embedding.astype(np.float32).tobytes()
    session.add(FaceEmbedding(person_id=person_id, embedding=raw))
    session.commit()

def load_embeddings(session: Session) -> dict:
    """Returns {person_id: [np.ndarray, ...]}"""
    result = {}
    for emb in session.query(FaceEmbedding).all():
        arr = np.frombuffer(emb.embedding, dtype=np.float32)
        result.setdefault(emb.person_id, []).append(arr)
    return result

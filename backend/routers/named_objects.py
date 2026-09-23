"""
Named Objects API Router (ad-hoc, post-LEVEL 16) — create/list/reinforce/
delete named objects for object re-identification. The object equivalent
of the Person/FaceEmbedding registration flow, retargeted at
NamedObject/NamedObjectEmbedding.

The reference photo for POST /api/named-objects and .../{id}/embeddings is
expected to already be a tight crop of the object (the frontend crops the
detection's bbox out of the annotated image client-side before uploading)
— this router never re-crops; it embeds whatever image it's given, same
as embedding_service.py does for face photos.

Endpoints:
- GET    /api/named-objects              — list named objects (+ embedding counts)
- POST   /api/named-objects              — create (name + a reference crop) + first embedding
- POST   /api/named-objects/{id}/embeddings — add a reinforcement photo
- DELETE /api/named-objects/{id}         — delete (cascades embeddings)
"""
import numpy as np
import cv2
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from ..services import named_object_registry
from ..services.adapters.object_embedding_extractor import ObjectEmbeddingExtractorAdapter, is_available

router = APIRouter(prefix="/api/named-objects", tags=["named-objects"])


def _decode_image(content: bytes) -> np.ndarray:
    frame = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=400, detail="Invalid image: cannot decode file")
    return frame


def _embed(frame: np.ndarray) -> np.ndarray:
    if not is_available():
        raise HTTPException(status_code=503, detail="Object embedding extractor unavailable (torchvision not importable)")
    try:
        return ObjectEmbeddingExtractorAdapter.get().extract(frame)
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Could not load embedding model: {e}")


@router.get("")
async def list_named_objects():
    return {"items": named_object_registry.list_named_objects()}


@router.post("", status_code=201)
async def create_named_object(
    name: str = Form(...),
    notes: str = Form(None),
    file: UploadFile = File(...),
):
    if not name or not name.strip():
        raise HTTPException(status_code=400, detail="A name is required")
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    frame = await run_in_threadpool(_decode_image, content)
    embedding = await run_in_threadpool(_embed, frame)
    result = await run_in_threadpool(
        named_object_registry.create_named_object,
        name=name, embedding=embedding, notes=notes, source_image_path=None,
    )
    return result


@router.post("/{named_object_id}/embeddings")
async def add_named_object_embedding(named_object_id: int, file: UploadFile = File(...)):
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    frame = await run_in_threadpool(_decode_image, content)
    embedding = await run_in_threadpool(_embed, frame)
    ok = await run_in_threadpool(
        named_object_registry.add_embedding, named_object_id, embedding, source_image_path=None
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Named object not found")
    return {"status": "ADDED", "named_object_id": named_object_id}


@router.delete("/{named_object_id}")
async def delete_named_object(named_object_id: int):
    ok = named_object_registry.delete_named_object(named_object_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Named object not found")
    return {"status": "DELETED", "named_object_id": named_object_id}

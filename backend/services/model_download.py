"""
Ensures the active InsightFace model pack is present on disk.

Default pack is ``buffalo_sc`` (SCRFD ``det_500m`` detector + ArcFace
``w600k_mbf`` recogniser) — a fraction of the size of ``buffalo_l`` and roughly
10x faster. Models are cached in the project's ``models/`` directory so the
download happens only on first run (and works offline thereafter).
"""
import os

from ..config import MODEL_DIR, FACE_MODEL_PACK, logger


# Files that prove a pack finished downloading: (detector, recogniser).
_PACK_FILES = {
    'buffalo_sc': ('det_500m.onnx', 'w600k_mbf.onnx'),
    'buffalo_l':  ('det_10g.onnx',  'w600k_r50.onnx'),
}


def ensure_models(pack: str | None = None):
    pack = (pack or FACE_MODEL_PACK).lower()
    os.makedirs(MODEL_DIR, exist_ok=True)
    # InsightFace downloads to ~/.insightface/models/ by default; point it at
    # the project's models/ directory instead so the pack ships with the app.
    os.environ.setdefault('INSIGHTFACE_HOME', str(MODEL_DIR.parent))

    pack_dir = MODEL_DIR / pack
    det_file, rec_file = _PACK_FILES.get(pack, ('', ''))
    if det_file and (pack_dir / det_file).exists() and (pack_dir / rec_file).exists():
        logger.info(f'[models] {pack} already present, skipping download.')
        return

    logger.info(f'[models] Downloading InsightFace {pack} pack (first run only)...')
    try:
        from insightface.app import FaceAnalysis
        # Constructing + preparing triggers the download into MODEL_DIR/<pack>/.
        app = FaceAnalysis(
            name=pack,
            root=str(MODEL_DIR.parent),
            providers=['CPUExecutionProvider'],
            allowed_modules=['detection', 'recognition'],
        )
        app.prepare(ctx_id=-1)
        logger.info(f'[models] {pack} downloaded successfully.')
    except Exception as e:
        logger.warning(f'[models] model download failed: {e}')


if __name__ == '__main__':
    ensure_models()

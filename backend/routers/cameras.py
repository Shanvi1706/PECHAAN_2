"""
Camera streaming + detection log router.

Streaming:
  GET /stream                  — MJPEG from primary webcam
  GET /stream/status           — JSON stats
  GET /stream/{camera_id}      — MJPEG from specific source
  GET /cameras                 — Active camera list
  GET /snapshot                — Raw JPEG of latest frame

Detection log:
  GET /detections/recent       — Latest N log rows (for Live Feed panel)
  GET /detections/stats        — Today's summary stats (4 stat cards)
  GET /detections              — Full paginated log with filters
"""

import asyncio
import time
import datetime
import json
import queue as _queue
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from ..database import get_session
from ..models import DetectionLog, Person
from ..schemas import DetectionLogListResponse, DetectionLogSchema, DetectionStats
from ..services.camera_service import get_camera_manager

router = APIRouter()


# ── DB dependency ─────────────────────────────────────────────────────────────

def get_db():
    db = get_session()
    try:
        yield db
    finally:
        db.close()


# ── MJPEG streaming ───────────────────────────────────────────────────────────

def _mjpeg(camera_id: int):
    manager = get_camera_manager()

    async def _gen():
        # Only send a frame when the camera produced a new one (or once a
        # second as a keep-alive) — re-sending the same JPEG every 33 ms
        # wasted bandwidth and browser decode time for every open viewer.
        last = None
        last_sent = 0.0
        while True:
            frame = manager.get_annotated(camera_id)
            now = time.monotonic()
            if frame and (frame is not last or now - last_sent >= 1.0):
                last, last_sent = frame, now
                yield (
                    b'--frame\r\n'
                    b'Content-Type: image/jpeg\r\n\r\n'
                    + frame
                    + b'\r\n'
                )
            await asyncio.sleep(0.015)

    return StreamingResponse(
        _gen(),
        media_type='multipart/x-mixed-replace; boundary=frame',
        headers={
            'Cache-Control':              'no-cache, no-store, must-revalidate',
            'Pragma':                     'no-cache',
            'Access-Control-Allow-Origin':'*',
        },
    )


@router.websocket('/ws/stream/{camera_id}')
async def stream_camera_ws(websocket: WebSocket, camera_id: int):
    """Live camera feed over a WebSocket — one binary message per new
    annotated JPEG frame. Preferred over the MJPEG /stream/{id} endpoints by
    the Live Feed page: browsers cap plain HTTP/1.1 at 6 open connections
    per host, and every MJPEG <img> holds one open forever. Two cameras plus
    the /cameras/events stream in two tabs/windows (e.g. a second window on
    an external display) used up all six, after which every status/health/
    detection poll queued and timed out — the hand/face panels froze and
    the app showed "Offline" while the video kept playing. WebSockets don't
    count toward that limit."""
    await websocket.accept()
    manager = get_camera_manager()
    last = None
    try:
        while True:
            frame = manager.get_annotated(camera_id)
            if frame is not None and frame is not last:
                last = frame
                await websocket.send_bytes(frame)
            await asyncio.sleep(0.015)
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception:
        try:
            await websocket.close()
        except Exception:
            pass


@router.get('/stream/status')
async def stream_status():
    return get_camera_manager().status()


@router.get('/stream')
async def stream_primary():
    return _mjpeg(0)


@router.get('/stream/{camera_id}')
async def stream_camera(camera_id: int):
    return _mjpeg(camera_id)


@router.get('/cameras')
async def list_cameras():
    return get_camera_manager().list_cameras()


@router.get('/snapshot')
async def snapshot(camera_id: int = 0):
    frame = get_camera_manager().get_raw(camera_id)
    if frame is None:
        raise HTTPException(status_code=503, detail='No frame available — camera may be starting')
    return Response(content=frame, media_type='image/jpeg')


# ── Detection log — recent (for Live Feed panel) ──────────────────────────────

@router.get('/detections/recent', response_model=list[DetectionLogSchema])
async def detections_recent(limit: int = 10, db: Session = Depends(get_db)):
    rows = (
        db.query(DetectionLog)
        .order_by(desc(DetectionLog.detected_at))
        .limit(max(1, min(limit, 100)))
        .all()
    )
    return rows


# ── Detection log — today's stats (for stat cards) ───────────────────────────

@router.get('/detections/stats', response_model=DetectionStats)
async def detections_stats(db: Session = Depends(get_db)):
    today_start = datetime.datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

    total_today = (
        db.query(func.count(DetectionLog.id))
        .filter(DetectionLog.detected_at >= today_start)
        .scalar() or 0
    )
    unique_persons_today = (
        db.query(func.count(func.distinct(DetectionLog.person_id)))
        .filter(
            DetectionLog.detected_at >= today_start,
            DetectionLog.person_id.isnot(None),
        )
        .scalar() or 0
    )
    unknown_today = (
        db.query(func.count(DetectionLog.id))
        .filter(
            DetectionLog.detected_at >= today_start,
            DetectionLog.status == 'unknown',
        )
        .scalar() or 0
    )

    # Most active camera today
    cam_row = (
        db.query(DetectionLog.camera_source, func.count(DetectionLog.id).label('cnt'))
        .filter(DetectionLog.detected_at >= today_start)
        .group_by(DetectionLog.camera_source)
        .order_by(desc('cnt'))
        .first()
    )
    most_active = cam_row[0] if cam_row else None

    return DetectionStats(
        total_today=total_today,
        unique_persons_today=unique_persons_today,
        unknown_today=unknown_today,
        most_active_camera=most_active,
    )


# ── Detection log — full paginated list ───────────────────────────────────────

def _filtered_detections(db, *, person_id=None, status=None, date_from=None, date_to=None,
                         camera=None, person_type=None, category=None, arm_service=None,
                         group_hq=None, rank=None, unit=None, trade=None, section=None,
                         appointment=None, role=None):
    """Build a filtered DetectionLog query. Personnel-category filters
    (person_type/category/arm_service/group_hq/rank/unit/trade/section/
    appointment/role) join the persons table — these only ever match known
    persons, so 'unknown' rows fall away when used. The military-style
    filters (category/arm_service/.../appointment) are no longer exposed in
    Data Log's UI (replaced by the simpler `role` filter, matching Register)
    but are left accepted here — removing them server-side would strand
    already-registered people's old Category/Trade/etc. data with no way to
    query it at all, for no benefit."""
    q = db.query(DetectionLog)

    needs_join = any([category, arm_service, group_hq, rank, unit, trade, section, appointment, role]) \
        or (person_type and person_type != '')
    if needs_join:
        q = q.join(Person, DetectionLog.person_id == Person.id)
        if person_type: q = q.filter(Person.person_type == person_type)
        if category:    q = q.filter(Person.category == category)
        if arm_service: q = q.filter(Person.arm_service == arm_service)
        if group_hq:    q = q.filter(Person.group_hq == group_hq)
        if rank:        q = q.filter(Person.rank == rank)
        if unit:        q = q.filter(Person.unit == unit)
        if trade:       q = q.filter(Person.trade == trade)
        if section:     q = q.filter(Person.section == section)
        if appointment: q = q.filter(Person.appointment == appointment)
        if role:        q = q.filter(Person.role == role)

    if person_id is not None:
        q = q.filter(DetectionLog.person_id == person_id)
    if status:
        q = q.filter(DetectionLog.status == status)
    if camera:
        q = q.filter(DetectionLog.camera_source == camera)
    if date_from:
        try:
            q = q.filter(DetectionLog.detected_at >= datetime.datetime.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            dt = datetime.datetime.fromisoformat(date_to).replace(hour=23, minute=59, second=59)
            q  = q.filter(DetectionLog.detected_at <= dt)
        except ValueError:
            pass
    return q


@router.get('/detections', response_model=DetectionLogListResponse)
async def detections_list(
    person_id:   Optional[int] = Query(None),
    status:      Optional[str] = Query(None),
    date_from:   Optional[str] = Query(None, description='ISO date YYYY-MM-DD'),
    date_to:     Optional[str] = Query(None, description='ISO date YYYY-MM-DD'),
    camera:      Optional[str] = Query(None),
    person_type: Optional[str] = Query(None),
    category:    Optional[str] = Query(None),
    arm_service: Optional[str] = Query(None),
    group_hq:    Optional[str] = Query(None),
    rank:        Optional[str] = Query(None),
    unit:        Optional[str] = Query(None),
    trade:       Optional[str] = Query(None),
    section:     Optional[str] = Query(None),
    appointment: Optional[str] = Query(None),
    role:        Optional[str] = Query(None),
    page:        int           = Query(1,  ge=1),
    page_size:   int           = Query(20, ge=1, le=10000),
    db: Session = Depends(get_db),
):
    q = _filtered_detections(db, person_id=person_id, status=status, date_from=date_from,
                             date_to=date_to, camera=camera, person_type=person_type,
                             category=category, arm_service=arm_service, group_hq=group_hq,
                             rank=rank, unit=unit, trade=trade, section=section, appointment=appointment,
                             role=role)

    total  = q.count()
    offset = (page - 1) * page_size
    items  = q.order_by(desc(DetectionLog.detected_at)).offset(offset).limit(page_size).all()

    return DetectionLogListResponse(total=total, page=page, page_size=page_size, items=items)


@router.get('/detections/export')
async def detections_export(
    format:      str           = Query('csv'),   # csv | xlsx | pdf
    person_id:   Optional[int] = Query(None),
    status:      Optional[str] = Query(None),
    date_from:   Optional[str] = Query(None),
    date_to:     Optional[str] = Query(None),
    camera:      Optional[str] = Query(None),
    person_type: Optional[str] = Query(None),
    category:    Optional[str] = Query(None),
    arm_service: Optional[str] = Query(None),
    group_hq:    Optional[str] = Query(None),
    rank:        Optional[str] = Query(None),
    unit:        Optional[str] = Query(None),
    trade:       Optional[str] = Query(None),
    section:     Optional[str] = Query(None),
    appointment: Optional[str] = Query(None),
    role:        Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Export the filtered detection log to CSV / Excel / PDF."""
    import io
    from fastapi import HTTPException
    from ..services import export_service as ex

    q = _filtered_detections(db, person_id=person_id, status=status, date_from=date_from,
                             date_to=date_to, camera=camera, person_type=person_type,
                             category=category, arm_service=arm_service, group_hq=group_hq,
                             rank=rank, unit=unit, trade=trade, section=section, appointment=appointment,
                             role=role)
    rows_db = q.order_by(desc(DetectionLog.detected_at)).limit(50000).all()

    filters = {
        'Role': role, 'Status': status,
        'Camera': camera, 'From': date_from, 'To': date_to,
    }

    # Resolve PEHCHAAN ID + role path for each logged person in one lookup.
    pids = {r.person_id for r in rows_db if r.person_id}
    pmap = {p.id: p for p in db.query(Person).filter(Person.id.in_(pids)).all()} if pids else {}

    def _role_display(p):
        """Prefers the simple factory Role field; falls back to the legacy
        military/civilian derivation for already-registered people who have
        no Role set (never written by the current Register flow)."""
        if not p:
            return ''
        if p.role:
            return p.role
        if (p.person_type or '') == 'civilian':
            # Industrial Personnel show Trade; Non-Industrial show Designation
            # (stored on `appointment`).
            return ' · '.join([x for x in (p.group_hq, p.personnel_class, p.trade or p.appointment) if x])
        return ' · '.join([x for x in (p.arm_service, p.unit) if x])

    from ..services.pdf_branding import dt_12h as _shared_dt_12h

    def _dt_12h(dt):
        return _shared_dt_12h(dt) if dt else ''

    headers = ['#', 'PEHCHAAN ID', 'Person', 'Role', 'Status',
               'Confidence', 'Camera', 'Date/Time', 'Event']
    rows = []
    for i, r in enumerate(rows_db, 1):
        p = pmap.get(r.person_id)
        conf = '100%' if r.status == 'unknown' else (f'{(r.similarity_score or 0) * 100:.1f}%')
        rows.append([
            i, (p.pehchaan_id if p else '') or '', r.person_name,
            _role_display(p), r.status, conf,
            r.camera_source, _dt_12h(r.detected_at),
            r.event_type,
        ])

    stamp = datetime.datetime.now().strftime('%d%m%y')
    base, fmt = f'PEHCHAAN_detections_{stamp}', (format or 'csv').lower()
    try:
        if fmt == 'xlsx':
            data, media, ext = ex.generic_to_xlsx(headers, rows, 'Detection Log', filters=filters), \
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx'
        elif fmt == 'pdf':
            data, media, ext = ex.detections_to_pdf(headers, rows, filters=filters), 'application/pdf', 'pdf'
        else:
            data, media, ext = ex.generic_to_csv(headers, rows, 'Detection Log', filters=filters), 'text/csv', 'csv'
    except ImportError as exc:
        raise HTTPException(status_code=503, detail=f'{fmt.upper()} export unavailable: {exc}')

    return StreamingResponse(io.BytesIO(data), media_type=media,
        headers={'Content-Disposition': f'attachment; filename="{base}.{ext}"'})


# ── Camera control ────────────────────────────────────────────────────────────

@router.post('/cameras/test')
async def test_camera(body: dict = Body({})):
    """Probe an RTSP URL (Digest auth handshake) without adding it, so the user
    gets a clear reason if it won't connect. USB indices are reported as N/A."""
    source = str(body.get('source', '')).strip()
    if not source.lower().startswith('rtsp://'):
        return {'ok': True, 'message': 'USB / non-RTSP source — nothing to probe.',
                'reachable': True, 'authenticated': True, 'codec': None, 'status': None}
    from ..services.rtsp_probe import probe_rtsp
    import asyncio
    # Run the blocking socket probe off the event loop.
    return await asyncio.get_event_loop().run_in_executor(None, probe_rtsp, source)


@router.post('/cameras/add')
async def add_camera(body: dict = Body({})):
    source = body.get('source', 0)
    label  = body.get('label') or f'Camera {source}'
    camera_type = body.get('camera_type', 'both')
    try:
        url = int(source)
    except (ValueError, TypeError):
        url = str(source)
    manager = get_camera_manager()
    new_id  = manager.add_source(url, label, camera_type)
    return {'id': new_id, 'label': label, 'source': str(url), 'camera_type': camera_type}


@router.post('/cameras/{camera_id}/update')
async def update_camera(camera_id: int, body: dict = Body({})):
    """Update camera metadata (label, camera_type). Does not restart the camera."""
    manager = get_camera_manager()
    label = body.get('label')
    camera_type = body.get('camera_type')
    if camera_type is not None:
        from ..services.camera_store import VALID_CAMERA_TYPES
        if camera_type not in VALID_CAMERA_TYPES:
            raise HTTPException(status_code=400, detail=f'Invalid camera_type. Must be one of: {", ".join(VALID_CAMERA_TYPES)}')
    result = manager.update_source(camera_id, label=label, camera_type=camera_type)
    if result is None:
        raise HTTPException(status_code=404, detail='Camera not found')
    return result


@router.post('/cameras/reorder')
async def reorder_cameras(body: dict = Body({})):
    """Set the camera display order. Body: {"order": [id, id, ...]} — the first
    id becomes the top-left tile in the dashboard grid."""
    order = body.get('order') or []
    if not isinstance(order, list):
        raise HTTPException(status_code=400, detail='`order` must be a list of camera ids')
    return get_camera_manager().reorder(order)


@router.post('/cameras/{camera_id}/stop')
async def stop_camera(camera_id: int):
    get_camera_manager().stop_source(camera_id)
    return {'status': 'stopped', 'camera_id': camera_id}


@router.post('/cameras/{camera_id}/start')
async def start_camera(camera_id: int):
    get_camera_manager().start_source(camera_id)
    return {'status': 'started', 'camera_id': camera_id}


# ── USB camera discovery ──────────────────────────────────────────────────────

@router.get('/cameras/discover')
def discover_cameras():
    # sync def (not async): FastAPI runs this in a thread pool so the blocking
    # PowerShell subprocess inside _windows_enhance_names_pnp doesn't freeze
    # the event loop and health checks keep responding.
    devices = get_camera_manager().scan_usb()
    return devices


@router.delete('/cameras/{camera_id}')
async def remove_camera(camera_id: int):
    get_camera_manager().remove_source(camera_id)
    return {'status': 'removed', 'camera_id': camera_id}


@router.get('/cameras/events')
async def camera_events():
    manager = get_camera_manager()
    event_queue = manager.get_event_queue()

    async def event_generator():
        while True:
            try:
                event = event_queue.get_nowait()
                # Include event: field so EventSource.addEventListener(type) works
                yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
            except _queue.Empty:
                # Non-blocking: yield an SSE comment as keep-alive, then await
                # so the event loop can serve MJPEG frames and other requests.
                yield ": ping\n\n"
                await asyncio.sleep(1)
            except Exception:
                break

    return StreamingResponse(
        event_generator(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'Access-Control-Allow-Origin': '*',
        },
    )

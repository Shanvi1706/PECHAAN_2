"""
CameraManager — multi-source MJPEG streaming with on-device face
detection + recognition + detection logging.

Architecture:
  • One background thread per camera source (inference loop).
  • A separate background thread drains a logging queue and writes
    DetectionLog rows to SQLite — keeps inference loop non-blocking.
  • Module-level embedding cache {person_id: [emb]} refreshed on demand.
  • 30-second per-(person, camera) debounce prevents log spam.
"""

import cv2
import datetime
import numpy as np
import os
import queue as _queue
import sys
import threading
import time
from collections import deque

from ..config import (
    CAMERA_INDEX, CCTV_RTSP_URLS,
    CAMERA_CAPTURE_WIDTH, CAMERA_CAPTURE_HEIGHT,
    SIMILARITY_THRESHOLD, STORAGE_DIR, CPU_COUNT, logger,
    get_pose_enabled,
    POSE_INTERVAL, POSE_INTERVAL_NETWORK, POSE_SKIP_IF_NO_FACES,
    FACE_DETECT_INTERVAL,
    OBJECT_ASSOCIATION_MAX_DISTANCE,
    ACTIVITY_SNAPSHOT_ENABLED, ACTIVITY_SNAPSHOT_INTERVAL,
    ACTIVITY_SNAPSHOT_ON_TRANSITION, ACTIVITY_SNAPSHOT_RETENTION_DAYS,
    ACTIVITY_SNAPSHOT_MAX_WIDTH,
    # LEVEL 16: these are now live-settable (Settings page), so they're
    # imported as functions, not frozen constants — camera_service.py calls
    # get_*() fresh at each use instead of binding a value once at import.
    get_hand_object_enabled, get_hand_object_interval,
    get_contact_min_event_seconds, get_contact_merge_gap_seconds,
    get_object_detector_enabled, get_object_detector_interval, get_object_detector_confidence,
    get_effective_detection_prompts,
    get_reid_enabled, get_reid_interval, get_handoff_min_confidence,
    get_factory_state_min_segment_seconds, get_factory_state_unknown_grace_seconds,
    get_factory_state_min_confidence,
    get_object_naming_enabled, get_object_naming_interval,
    get_mp_hand_enabled, get_mp_holistic_enabled, MP_LANDMARK_INTERVAL, MP_LANDMARK_MAX_AGE,
    MP_MAX_CONSECUTIVE_ERRORS, USB_STALL_SECONDS,
)
from . import named_object_registry
from . import telemetry

# Let OpenCV use every available core for decode, resize, and color conversion
cv2.setNumThreads(CPU_COUNT)
cv2.setUseOptimized(True)

# FFmpeg capture options for RTSP/HTTP streams (see _open_capture below for
# why these specific values are safe). These are OS environment variables
# that OpenCV's FFmpeg backend reads at VideoCapture-open time — previously
# set inside _open_capture() itself, which runs on a per-camera thread and
# is not thread-safe (concurrent cameras opening at once could race on the
# same process-wide os.environ). The values are fixed literals, identical on
# every call, so setting them once here at import time is equivalent and safe.
os.environ['OPENCV_FFMPEG_LOGLEVEL'] = '8'   # fatal-only: silence the decode-error spam
os.environ['OPENCV_FFMPEG_CAPTURE_OPTIONS'] = (
    'rtsp_transport;tcp'          # TCP avoids UDP packet-loss stutters
    '|timeout;5000000'            # 5 s socket timeout (µs): the current FFmpeg name
    '|stimeout;5000000'           # legacy alias for older FFmpeg builds (<5.0)
    '|rw_timeout;5000000'         # 5 s I/O timeout for the same reason
)

from .detection_service import FaceDetector
from .recognition_service import get_recognizer, match_embedding, loaded_model_name
from .byte_face_tracker import ByteTrackFaceTracker
from .adapters.hand_object_detector import HandObjectDetectorAdapter, is_available as hand_object_available
from .hand_object_normalizer import normalize as normalize_hand_object
from .contact_event_tracker import ContactEventTracker
from .adapters.open_vocab_detector import get_active_live_detectors
from .object_detection_normalizer import normalize as normalize_objects, associate as associate_objects, merge_multi_model_detections
from .station_geometry import bbox_bottom_center, point_in_polygon
from .station_registry import get_stations as get_cached_stations
from .station_context import StationDwellTracker, compute_worker_station_context
from .interaction_tracker import InteractionTracker, classify_work_zone_state
from .feature_fusion import HandMotionTracker, compute_feature_vector
from . import feature_cache
from .factory_state_engine import classify as classify_factory_state, FactoryStateTracker
from .factory_state_smoother import FactoryStateSmoother
from .factory_analytics import compute_analytics_snapshot
from .camera_registry import get_overlaps as get_camera_overlaps
from .adapters.reid_extractor import ReIDExtractorAdapter, is_available as reid_available
from . import worker_identity_link
from . import resource_scheduler
from .adapters import mediapipe_landmarkers as mp_landmarks

# PECHAAN 2.0: Pose estimation imports
# Note: We check get_pose_enabled() at runtime in _loop, not at import time,
# so the toggle works without restart. The imports are done lazily.


def _activity_tz_offset_minutes() -> int:
    """Same env var + default (IST, +330) as reports.py's own
    _tz_offset_minutes()/fingerprint_attendance_service.py's copy —
    duplicated here rather than imported, matching this codebase's own
    "self-contained, default literal duplicated" convention. Used only to
    compute the LOCAL calendar day/filename for a snapshot; the DB
    column itself is stored in UTC (see _save_activity_snapshot)."""
    env = os.getenv('ATTENDANCE_TZ_OFFSET_MIN')
    if env is not None:
        try:
            return int(env)
        except ValueError:
            pass
    return 330

# ── BGR colours for bounding boxes ───────────────────────────────────────────
_COL_KNOWN     = ( 34, 197,  94)   # #22c55e green  (BGR)
_COL_UNCERTAIN = ( 36, 191, 251)   # #fbbf24 amber  (BGR)
_COL_UNKNOWN   = ( 68,  68, 239)   # #ef4444 red    (BGR)
_COL_ARCHIVED  = (  0, 140, 255)   # #ff8c00 orange (BGR) — archived personnel
_COL_HAND_OBJECT = (246, 130,  59)   # blue   (BGR) — 100DOH hand/held-object boxes
_COL_OBJECT      = (233, 165,  14)   # cyan   (BGR) — industrial object detections
_COL_NAMED_OBJECT= (239,  70, 217)   # magenta(BGR) — a matched named object

# ── Module-level embedding cache ─────────────────────────────────────────────
_emb_cache:     dict = {}   # {person_id: [np.ndarray]}
_name_cache:    dict = {}   # {person_id: str name}
_type_cache:    dict = {}   # {person_id: str person_type}
_archived_cache: set = set()  # {person_id} — still recognised, drawn orange
_cache_lock = threading.Lock()

# ── Detection log queue + debounce ───────────────────────────────────────────
_log_q:       _queue.Queue = _queue.Queue(maxsize=500)
_last_logged: dict         = {}   # {(person_id, camera_source): last_epoch}
_DEBOUNCE_SECS = 10               # seconds between consecutive logs per person

# ── Presence watchdog for Daily Review's "missing" gaps ──────────────────────
# `_log_activity_transition` only ever closes an ActivityLog row on a *state*
# change — if a person simply leaves every camera's frame, their last known
# state (e.g. "working") would otherwise stay open indefinitely, silently
# swallowing the absence instead of leaving a gap for
# routers/activity.py::_add_missing_gaps() to mark "missing". This is shared
# across all camera instances (module-level, not per-CameraService) because a
# person can be re-detected on a different camera than the one they were last
# seen on.
_last_seen_by_person: dict  = {}   # {person_id: last_epoch, across every camera}
_force_new_row_for_person: set = set()  # persons whose next detection must open a fresh row
# Guards ONLY the two structures above. Written from every per-camera _loop
# thread (as each person is detected) and read+written from
# _scan_for_absent_persons, which any camera's _loop thread can trigger on
# its own tick — with no lock, concurrent access could interleave a read
# with a write mid-update, producing an inconsistent last-seen timestamp
# and an incorrect ActivityLog closure. Deliberately a new, separate lock
# rather than reusing _cache_lock (protects the unrelated embedding cache)
# or CameraSource._lock (per-camera-instance; these two structures are
# shared across ALL cameras, so a per-instance lock wouldn't actually
# provide mutual exclusion between different cameras' threads).
_last_seen_lock = threading.Lock()
_last_absence_scan = 0.0
_ABSENCE_SCAN_INTERVAL_SECS = 20   # how often the watchdog runs
ABSENCE_THRESHOLD_SECONDS = 120    # the user's own "not detected for more than 2 minutes"

# How long a live object-detection box may go un-refreshed before it's
# cleared rather than left drawn on screen — see _run_object_detector_cycle.
_OBJECT_DETECTIONS_STALE_SECONDS = 2.0

# Phase C: short codes for the burned-in box label's model tag — kept
# terse since it's drawn on the video frame itself, not a UI panel with
# room for full names (the Settings page and Detected Objects panel use
# open_vocab_detector.DETECTOR_BACKEND_INFO's full names instead).
_DETECTOR_SHORT_NAME = {'yolo_world': 'YW', 'yoloe': 'YE', 'grounding_dino': 'GD'}



def _scan_for_absent_persons():
    """Close any ActivityLog row left open by a person not re-detected on any
    camera for ABSENCE_THRESHOLD_SECONDS, at the instant they were actually
    last seen (not "now") — so the elapsed absence renders as a genuine gap
    in Daily Review rather than more of their last known state.

    Cold-start fallback: `_last_seen_by_person` is in-memory and starts empty
    on every process restart, so a row that was already open before this
    process started (e.g. left open when pose was disabled, or across a
    server restart) would otherwise never be seen as stale and never get
    closed. When there's no in-memory reading for a person with an open row,
    fall back to that row's own `started_at` as the last-seen estimate.
    This deliberately does NOT cross-reference DetectionLog (face
    recognition) as a substitute presence signal — a pose-based "working"
    verdict must reflect real pose evidence, not merely "this person was
    near a camera"; using DetectionLog here would suppress the watchdog for
    someone who is present but not currently pose-classified, which is
    exactly the fake-data bug this function exists to prevent."""
    now_t = time.time()
    now_utc = datetime.datetime.utcnow()
    try:
        from ..database import SessionLocal
        from ..models import ActivityLog
        db = SessionLocal()
        try:
            open_rows = db.query(ActivityLog).filter(ActivityLog.ended_at.is_(None)).all()
            for row in open_rows:
                with _last_seen_lock:
                    last_seen_t = _last_seen_by_person.get(row.person_id)
                if last_seen_t is None and row.started_at is not None:
                    last_seen_t = row.started_at.replace(tzinfo=datetime.timezone.utc).timestamp()
                if last_seen_t is None or now_t - last_seen_t < ABSENCE_THRESHOLD_SECONDS:
                    continue
                row.ended_at = now_utc - datetime.timedelta(seconds=max(0.0, now_t - last_seen_t))
                with _last_seen_lock:
                    _force_new_row_for_person.add(row.person_id)
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.debug(f'absence scan error: {e!r}')


# ── USB camera discovery helpers ─────────────────────────────────────────────

# Short-TTL cache so repeated discovery polls don't re-init COM/MF each call.
_cam_names_cache: dict = {'ts': 0.0, 'names': []}
_cam_names_lock  = threading.Lock()  # serialise MF/DS calls (not thread-safe)

# Separate longer-TTL cache for raw PowerShell PnP results.
# PowerShell startup on Windows takes 2–5 s; 60 s TTL means it runs at most
# once per minute regardless of how often the discover endpoint is polled.
_pnp_names_cache: dict = {'ts': 0.0, 'names': []}
_PNP_CACHE_TTL = 60.0


def _windows_camera_names_mf() -> list[str]:
    """Enumerate video-capture device FriendlyNames via Windows Media Foundation.

    Uses the exact same API (MFEnumDeviceSources) as OpenCV's MSMF backend, so
    the returned list is in the same order as cv2.VideoCapture(n) on Windows —
    including cameras that are MSMF-only (e.g. phone webcams not visible to
    DirectShow). No extra Python packages; only standard Windows DLLs.

    Key implementation notes for 64-bit Windows / ctypes:
    - argtypes must be set on every raw DLL call — otherwise ctypes defaults to
      c_int (32-bit) for pointer arguments, causing OverflowError.
    - Use c_long (not HRESULT) as restype — ctypes.HRESULT auto-raises OSError
      on any non-S_OK HRESULT, preventing manual inspection of the return value.
    - GetAllocatedString (vtable slot 13) is NOT used because the FriendlyName
      GUID differs between Windows SDK versions. Instead we iterate all attributes
      (GetItemByIndex, slot 31) and return the first VT_LPWSTR string that isn't
      a symbolic link path (symbolic links start with backslash).
    """
    import ctypes
    import ctypes.wintypes as _wt

    class _G(ctypes.Structure):
        _fields_ = [('d1', _wt.DWORD), ('d2', _wt.WORD),
                    ('d3', _wt.WORD),  ('d4', ctypes.c_uint8 * 8)]

    # Minimal PROPVARIANT layout: 8-byte header + 16-byte union (max member size)
    class _PV(ctypes.Structure):
        _fields_ = [('vt', ctypes.c_uint16), ('r1', ctypes.c_uint16),
                    ('r2', ctypes.c_uint16), ('r3', ctypes.c_uint16),
                    ('data', ctypes.c_uint8 * 16)]

    # MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE         {C60AC5FE-252A-478F-A0EF-BC8FA5F7CAD3}
    _ST = _G(0xC60AC5FE, 0x252A, 0x478F,
             (ctypes.c_uint8 * 8)(0xA0, 0xEF, 0xBC, 0x8F, 0xA5, 0xF7, 0xCA, 0xD3))
    # MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP  {8AC3587A-4AE7-42D8-99E0-0A6013EEF90F}
    _VC = _G(0x8AC3587A, 0x4AE7, 0x42D8,
             (ctypes.c_uint8 * 8)(0x99, 0xE0, 0x0A, 0x60, 0x13, 0xEE, 0xF9, 0x0F))

    names: list[str] = []
    _started = False
    _mfplat = _mf = None
    try:
        _ole32  = ctypes.WinDLL('ole32.dll')
        _mfplat = ctypes.WinDLL('mfplat.dll')
        _mf     = ctypes.WinDLL('mf.dll')

        _ole32.CoInitializeEx.argtypes   = [ctypes.c_void_p, ctypes.c_uint32]
        _ole32.CoInitializeEx.restype    = ctypes.c_long
        _ole32.CoTaskMemFree.argtypes    = [ctypes.c_void_p]
        _ole32.CoTaskMemFree.restype     = None
        _ole32.PropVariantClear.argtypes = [ctypes.POINTER(_PV)]
        _ole32.PropVariantClear.restype  = ctypes.c_long
        _mfplat.MFStartup.argtypes       = [ctypes.c_uint32, ctypes.c_uint32]
        _mfplat.MFStartup.restype        = ctypes.c_long
        _mfplat.MFShutdown.restype       = ctypes.c_long
        _mfplat.MFCreateAttributes.argtypes = [
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32]
        _mfplat.MFCreateAttributes.restype  = ctypes.c_long
        _mf.MFEnumDeviceSources.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_uint32)]
        _mf.MFEnumDeviceSources.restype  = ctypes.c_long

        _ole32.CoInitializeEx(None, 2)  # COINIT_MULTITHREADED; S_FALSE if already init'd

        hr = _mfplat.MFStartup(0x00020070, 1)  # MF_VERSION, MFSTARTUP_NOSOCKET
        if hr < 0:
            return names
        _started = True

        p_attr = ctypes.c_void_p(0)
        hr = _mfplat.MFCreateAttributes(ctypes.byref(p_attr), 1)
        if hr < 0 or not p_attr.value:
            return names

        def _vt(ptr):
            return ctypes.cast(
                ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0],
                ctypes.POINTER(ctypes.c_void_p))

        # IMFAttributes::SetGUID — vtable slot 24
        _SetGUID = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p,
            ctypes.POINTER(_G), ctypes.POINTER(_G))(_vt(p_attr.value)[24])
        hr = _SetGUID(p_attr.value, ctypes.byref(_ST), ctypes.byref(_VC))
        if hr < 0:
            return names

        pp_src  = ctypes.c_void_p(0)
        n_count = ctypes.c_uint32(0)
        hr = _mf.MFEnumDeviceSources(p_attr.value,
                                     ctypes.byref(pp_src),
                                     ctypes.byref(n_count))
        if hr < 0 or not pp_src.value or n_count.value == 0:
            return names

        src_arr  = (ctypes.c_void_p * n_count.value).from_address(pp_src.value)
        _GetCnt  = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32))
        _GetByIdx = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_uint32,
            ctypes.POINTER(_G), ctypes.POINTER(_PV))
        _Rel     = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
        VT_LPWSTR = 0x1F
        _BS = chr(92)  # backslash character

        for i in range(n_count.value):
            src = src_arr[i]
            if not src:
                continue
            sv = _vt(src)

            # IMFAttributes::GetCount — vtable slot 30
            ac = ctypes.c_uint32()
            _GetCnt(sv[30])(src, ctypes.byref(ac))

            device_name = ''
            for slot in range(ac.value):
                key = _G()
                pv  = _PV()
                # IMFAttributes::GetItemByIndex — vtable slot 31
                _GetByIdx(sv[31])(src, slot, ctypes.byref(key), ctypes.byref(pv))
                if pv.vt == VT_LPWSTR:
                    # VT_LPWSTR: union starts at offset 8 (= data[0:8]) holding LPWSTR
                    ptr_val = ctypes.c_void_p.from_buffer_copy(
                        bytes(pv.data[:8])).value
                    if ptr_val:
                        s = ctypes.wstring_at(ptr_val)
                        # Symbolic link paths start with backslash — skip them
                        if s and not s.startswith(_BS) and not s.startswith('@'):
                            device_name = s
                _ole32.PropVariantClear(ctypes.byref(pv))
                if device_name:
                    break

            if device_name:
                names.append(device_name)
            else:
                logger.debug(f'[MF] no friendly name for device [{i}]')
            _Rel(sv[2])(src)

        _ole32.CoTaskMemFree(pp_src)
        _Rel2 = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
        _Rel2(_vt(p_attr.value)[2])(p_attr.value)

    except Exception as exc:
        logger.debug(f'[MF] camera enumeration error: {exc}')
        names = []
    finally:
        if _started and _mfplat:
            try:
                _mfplat.MFShutdown()
            except Exception:
                pass
    return names


_GENERIC_WIN_NAMES = frozenset({
    'USB Video Device', 'USB Camera', 'UVC Camera',
    'USB2.0 Camera', 'USB 2.0 Camera', 'USB 3.0 Camera',
    'USB3.0 Camera', 'USB Video Camera', 'Generic USB Camera',
})


def _windows_enhance_names_pnp(names: list[str]) -> list[str]:
    """Replace generic MF driver names with PnP FriendlyNames via PowerShell.

    Results are cached for _PNP_CACHE_TTL (60 s) so PowerShell runs at most
    once per minute. Uses bipartite matching: anchor non-generic names by exact
    match to PnP list, then assign remaining PnP names to generic slots in order.
    """
    if not any(n in _GENERIC_WIN_NAMES for n in names):
        return names

    now = time.time()
    pnp: list[str] = _pnp_names_cache['names']

    if not pnp or now - _pnp_names_cache['ts'] >= _PNP_CACHE_TTL:
        try:
            import subprocess, json
            result = subprocess.run(
                ['powershell', '-NoProfile', '-NonInteractive', '-Command',
                 'Get-PnpDevice -Class Camera -Status OK | '
                 'Select-Object @{N="N";E={$_.FriendlyName}} | ConvertTo-Json -Compress'],
                capture_output=True, text=True, timeout=8,
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            if result.stdout.strip():
                data = json.loads(result.stdout.strip())
                if isinstance(data, dict):
                    data = [data]
                fresh = [d.get('N', '').strip() for d in data
                         if isinstance(d, dict) and d.get('N', '').strip()]
                if fresh:
                    pnp = fresh
                    _pnp_names_cache.update(ts=now, names=pnp)
        except Exception as e:
            logger.debug(f'[PnP] camera name enhancement failed: {e}')

    if not pnp:
        return names

    # Bipartite matching: anchor non-generic names, assign remaining to generic slots
    pnp_used: set[int] = set()
    for ds_name in names:
        if ds_name not in _GENERIC_WIN_NAMES:
            for j, pnp_name in enumerate(pnp):
                if j not in pnp_used and pnp_name == ds_name:
                    pnp_used.add(j)
                    break
    remaining = [pnp[j] for j in range(len(pnp)) if j not in pnp_used]
    enhanced = list(names)
    ri = 0
    for i, ds_name in enumerate(names):
        if ds_name in _GENERIC_WIN_NAMES and ri < len(remaining):
            enhanced[i] = remaining[ri]
            ri += 1
    return enhanced


def _windows_camera_names() -> list[str]:
    """Real camera device names on Windows.

    Primary: Windows Media Foundation (MFEnumDeviceSources) — same API and
    same enumeration order as OpenCV MSMF backend, so indices always match
    cv2.VideoCapture(n). Includes MSMF-only cameras (phone webcams, etc.).
    Fallback: pygrabber DirectShow + PowerShell PnP enhancement.
    """
    now = time.time()
    if _cam_names_cache['names'] and now - _cam_names_cache['ts'] < 4.0:
        return _cam_names_cache['names']

    with _cam_names_lock:
        # Re-check after acquiring lock — another thread may have just filled the cache.
        now = time.time()
        if _cam_names_cache['names'] and now - _cam_names_cache['ts'] < 4.0:
            return _cam_names_cache['names']

        # Primary path: Media Foundation — gives correct MSMF index order.
        # MF may return generic driver names ("USB Video Device") for cameras
        # whose UVC class driver doesn't carry a branded display name. Pipe the
        # list through PnP enhancement to replace generics with real names while
        # keeping the correct MF index ordering via bipartite matching.
        names = _windows_camera_names_mf()
        if names:
            names = _windows_enhance_names_pnp(names)
            logger.debug(f'[MF+PnP] camera names: {names}')
            _cam_names_cache.update(ts=now, names=names)
            return names

        # Fallback: DirectShow via pygrabber + PnP name enhancement
        try:
            from pygrabber.dshow_graph import FilterGraph
            names = list(FilterGraph().get_input_devices())
            names = _windows_enhance_names_pnp(names)
            logger.debug(f'[DS] camera names: {names}')
        except Exception as e:
            logger.debug(f'[DS] camera enumeration failed: {e}')
        if names:
            _cam_names_cache.update(ts=now, names=names)
        return names


def _macos_camera_names() -> list[str]:
    """Real camera device names on macOS via `system_profiler
    SPCameraDataType` — a built-in command-line tool, no new dependency,
    same "no extra Python packages" convention as the Linux/Windows
    branches above. Critically, this is a device-*listing* query, not a
    capture attempt, so it needs none of the camera-access (TCC) privacy
    permission that actually opening the device does — it works even when
    cv2.VideoCapture() is being refused by macOS.

    Enumeration order is assumed to match AVFoundation's own device
    order (both are backed by the same underlying media subsystem), the
    same assumption _windows_camera_names() already makes about MF order
    lining up with OpenCV's MSMF backend."""
    try:
        import subprocess, json
        result = subprocess.run(
            ['system_profiler', 'SPCameraDataType', '-json'],
            capture_output=True, text=True, timeout=5,
        )
        data = json.loads(result.stdout or '{}')
        return [
            _clean_device_name(d.get('_name', '').strip())
            for d in data.get('SPCameraDataType', [])
            if d.get('_name', '').strip()
        ]
    except Exception as e:
        logger.debug(f'[macOS] camera enumeration error: {e!r}')
        return []


def _linux_can_capture(index: int) -> bool:
    """True if /dev/video{index} is a real video-capture node.

    Modern UVC webcams register two (or more) /dev/videoN nodes each: an
    even-indexed capture node and an odd-indexed metadata node that produces
    no frames. Listing every node makes one physical camera show up twice, and
    the metadata node fails to open. We ask V4L2 directly via VIDIOC_QUERYCAP
    and keep only nodes advertising V4L2_CAP_VIDEO_CAPTURE.
    """
    import fcntl

    V4L2_CAP_VIDEO_CAPTURE = 0x00000001
    V4L2_CAP_DEVICE_CAPS   = 0x80000000
    # VIDIOC_QUERYCAP = _IOR('V', 0, struct v4l2_capability) — 104-byte struct.
    VIDIOC_QUERYCAP = (2 << 30) | (104 << 16) | (ord('V') << 8) | 0

    try:
        fd = os.open(f'/dev/video{index}', os.O_RDWR | os.O_NONBLOCK)
    except OSError:
        # Can't probe (no device node / no permission) — don't filter it out.
        return True
    try:
        buf = bytearray(104)
        fcntl.ioctl(fd, VIDIOC_QUERYCAP, buf, True)
        # capabilities @ offset 84, device_caps @ offset 88 (u32 little-endian).
        capabilities = int.from_bytes(buf[84:88], 'little')
        device_caps  = int.from_bytes(buf[88:92], 'little')
        # Prefer per-node device_caps when the driver provides it.
        caps = device_caps if (capabilities & V4L2_CAP_DEVICE_CAPS) else capabilities
        return bool(caps & V4L2_CAP_VIDEO_CAPTURE)
    except OSError:
        return False
    finally:
        os.close(fd)


def _scan_usb_devices() -> list[dict]:
    """
    Scan for locally-attached cameras with their real device names.

    Linux   → human-readable names from sysfs (capture nodes only).
    Windows → DirectShow device names (pygrabber).
    macOS   → system_profiler SPCameraDataType (real names, no permission needed).
    Other   → sequential fallback names.
    """
    if sys.platform.startswith('linux'):
        devices = []
        video_dir = '/sys/class/video4linux'
        if os.path.isdir(video_dir):
            for entry in sorted(os.listdir(video_dir)):
                if entry.startswith('video'):
                    try:
                        index = int(entry[5:])
                        # Skip metadata/output-only nodes that can't capture —
                        # otherwise each camera appears twice and the non-capture
                        # node fails to stream.
                        if not _linux_can_capture(index):
                            continue
                        name_path = os.path.join(video_dir, entry, 'name')
                        if os.path.isfile(name_path):
                            with open(name_path) as f:
                                name = _clean_device_name(f.read().strip())
                            devices.append({'index': index, 'name': name})
                    except (ValueError, OSError):
                        pass
        return devices

    if sys.platform == 'win32':
        names = _windows_camera_names()
        if names:
            return [{'index': i, 'name': n} for i, n in enumerate(names)]
        return [{'index': i, 'name': f'Camera {i}'} for i in range(4)]

    if sys.platform == 'darwin':
        names = _macos_camera_names()
        if names:
            return [{'index': i, 'name': n} for i, n in enumerate(names)]
        # system_profiler failed/returned nothing — fall through to the
        # same generic last-resort fallback every other platform uses below.

    # Fallback for other platforms (and macOS if system_profiler failed)
    return [{'index': i, 'name': f'Camera {i}'} for i in range(4)]


def _clean_device_name(name: str) -> str:
    """Collapse the duplicated device names v4l2 commonly reports.

    Linux UVC drivers expose names like ``"Integrated Camera: Integrated C"``
    or ``"HD Webcam: HD Webcam"`` — the same name twice (often truncated). Keep
    a single clean copy so the UI doesn't show the name twice.
    """
    if not name:
        return name
    name = name.strip()
    # 1. "A: B" where the halves are the same / one is a prefix of the other.
    if ':' in name:
        left, right = (s.strip() for s in name.split(':', 1))
        if left and right:
            a, b = left.lower(), right.lower()
            if a.startswith(b) or b.startswith(a):
                return left if len(left) >= len(right) else right
    # 2. A phrase repeated back-to-back, e.g. "HD Webcam HD Webcam".
    words = name.split()
    n = len(words)
    if n >= 2 and n % 2 == 0:
        half = n // 2
        if words[:half] == words[half:]:
            return ' '.join(words[:half])
    return name


def _get_video_device_name(index: int) -> str:
    """Real device name for a camera index (platform-aware)."""
    if sys.platform.startswith('linux'):
        name_path = f'/sys/class/video4linux/video{index}/name'
        try:
            with open(name_path) as f:
                return _clean_device_name(f.read().strip())
        except (OSError, FileNotFoundError):
            pass
    elif sys.platform == 'win32':
        names = _windows_camera_names()
        if 0 <= index < len(names):
            return _clean_device_name(names[index])
    elif sys.platform == 'darwin':
        names = _macos_camera_names()
        if 0 <= index < len(names):
            return _clean_device_name(names[index])
    return f'Camera {index}'


# ── Embedding cache management ────────────────────────────────────────────────

def refresh_embeddings() -> None:
    """Reload all embeddings + names + person types from DB."""
    from ..database import SessionLocal
    from ..models import Person
    from .storage_service import load_embeddings

    db = SessionLocal()
    try:
        new_embs  = load_embeddings(db)
        persons   = db.query(Person).all()
        new_names = {p.id: p.name        for p in persons}
        new_types = {p.id: (p.person_type or 'military') for p in persons}
        new_archived = {p.id for p in persons if getattr(p, 'is_archived', 0)}
        with _cache_lock:
            _emb_cache.clear()
            _emb_cache.update(new_embs)
            _name_cache.clear()
            _name_cache.update(new_names)
            _type_cache.clear()
            _type_cache.update(new_types)
            _archived_cache.clear()
            _archived_cache.update(new_archived)
        logger.info(f'Embedding cache refreshed — {len(new_names)} persons '
                    f'({len(new_archived)} archived)')
    except Exception as e:
        logger.error(f'refresh_embeddings: {e}')
    finally:
        db.close()


# ── Continuous auto-enrolment ───────────────────────────────────────────────
# When a registered person is confidently recognised on the live feed we keep
# learning their face: the embedding is appended to their gallery so future
# matches get stronger. Strictly capped + throttled so the DB never bloats and
# a wrong match can't drift an identity.
_AUTOENROLL_INTERVAL = 30.0   # min seconds between auto-enrolls per person
_AUTOENROLL_MAX      = 20      # max embeddings a person can accumulate this way
_AUTOENROLL_MIN_SIM  = 0.55    # only learn from high-confidence matches
_last_autoenroll: dict = {}


def _auto_enroll(person_id, embedding, sim):
    if person_id is None or sim < _AUTOENROLL_MIN_SIM:
        return
    now = time.time()
    if now - _last_autoenroll.get(person_id, 0.0) < _AUTOENROLL_INTERVAL:
        return
    with _cache_lock:
        cur = _emb_cache.get(person_id)
        if cur is not None and len(cur) >= _AUTOENROLL_MAX:
            _last_autoenroll[person_id] = now   # cap reached — stop retrying
            return
    try:
        from ..database import SessionLocal
        from .storage_service import store_embedding
        db = SessionLocal()
        try:
            store_embedding(db, person_id, embedding)
        finally:
            db.close()
        with _cache_lock:
            _emb_cache.setdefault(person_id, []).append(
                np.asarray(embedding, dtype=np.float32))
        _last_autoenroll[person_id] = now
        logger.debug(f'Auto-enrolled embedding for person {person_id} (sim={sim:.2f})')
    except Exception as e:
        logger.debug(f'auto-enroll failed: {e}')


# ── Log worker (background thread) ───────────────────────────────────────────

def _start_log_worker() -> None:
    def _worker():
        while True:
            item = _log_q.get()
            if item is None:
                break
            try:
                # item = (person_id, name, person_type, status, sim, camera_source, face_bytes)
                _write_log(*item)
            except Exception as e:
                logger.error(f'Log worker error: {e}')

    threading.Thread(target=_worker, daemon=True, name='pehchan-log').start()


def _write_log(person_id, person_name, person_type, status, similarity, camera_source, face_bytes):
    """Write one DetectionLog row. Runs in the log-worker thread."""
    from ..database import SessionLocal
    from ..models import DetectionLog, Person
    from sqlalchemy import desc

    db = SessionLocal()
    try:
        now = datetime.datetime.utcnow()

        event_type = 'detection'
        if person_id:
            gap_start = now - datetime.timedelta(minutes=5)
            recent = (
                db.query(DetectionLog)
                .filter(
                    DetectionLog.person_id     == person_id,
                    DetectionLog.camera_source == camera_source,
                    DetectionLog.detected_at   >= gap_start,
                )
                .order_by(desc(DetectionLog.detected_at))
                .first()
            )
            if recent is None:
                event_type = 'entry'

        snapshot_path = None
        if face_bytes:
            subdir = str(person_id) if person_id else 'unknown'
            snap_dir = STORAGE_DIR / 'snapshots' / subdir
            snap_dir.mkdir(parents=True, exist_ok=True)
            fname = now.strftime('%Y%m%d_%H%M%S_%f') + '.jpg'
            (snap_dir / fname).write_bytes(face_bytes)
            snapshot_path = f'snapshots/{subdir}/{fname}'

        log = DetectionLog(
            person_id          = person_id,
            person_name        = person_name or 'UNKNOWN',
            person_type        = person_type,
            status             = status,
            similarity_score   = round(float(similarity), 4) if similarity else None,
            camera_source      = camera_source,
            detected_at        = now,
            event_type         = event_type,
            face_snapshot_path = snapshot_path,
        )
        db.add(log)
        db.commit()

        # Real-time alert — push onto the same event queue the camera-hotplug
        # SSE stream already drains (GET /cameras/events), so no new channel
        # or endpoint is needed; the browser's already-open EventSource just
        # needs a new listener for this event type.
        if person_id:
            p = db.query(Person).filter(Person.id == person_id).first()
            if p is not None and (p.person_type or '').lower() == 'suspect':
                try:
                    get_camera_manager().get_event_queue().put_nowait({
                        'type':               'suspect_detected',
                        'person_id':          person_id,
                        'person_name':        person_name,
                        'pehchaan_id':        p.pehchaan_id,
                        'threat_level':       p.threat_level,
                        'suspect_reason':     p.suspect_reason,
                        'camera_source':      camera_source,
                        'detected_at':        now.isoformat(),
                        'face_snapshot_path': snapshot_path,
                    })
                except Exception as e:
                    logger.error(f'suspect_detected alert push failed: {e}')
    except Exception as e:
        logger.error(f'_write_log error: {e}')
    finally:
        db.close()


def _queue_log(person_id, name, person_type, status, sim, camera_source, face_img):
    """Debounce + enqueue a log write. Non-blocking."""
    key  = (person_id if person_id is not None else 'unknown', camera_source)
    now  = time.time()
    last = _last_logged.get(key, 0)
    if now - last < _DEBOUNCE_SECS:
        return
    _last_logged[key] = now

    face_bytes = None
    if face_img is not None and getattr(face_img, 'size', 0) > 0:
        ok, buf = cv2.imencode('.jpg', face_img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if ok:
            face_bytes = buf.tobytes()

    try:
        _log_q.put_nowait((person_id, name, person_type, status, sim, camera_source, face_bytes))
    except _queue.Full:
        pass


# ── FrameReader ───────────────────────────────────────────────────────────────

class _FrameReader:
    """
    Dedicates one thread to continuously draining the camera buffer.

    Without this, cap.read() blocks in the inference loop. If inference takes
    50 ms but the camera sends 30 fps (33 ms/frame), frames pile up 17 ms per
    cycle. After 10 s the inference loop is showing video from 5 s ago.

    This thread reads as fast as the camera produces frames, always keeping
    only the latest. The inference thread calls read() whenever it is ready
    and instantly gets the freshest frame — never a buffered old one.

    OWNERSHIP RULE (critical for stability): this thread is the *only* code that
    ever calls self._cap.read() or self._cap.release(). cv2.VideoCapture is not
    thread-safe — releasing it from another thread while this one is mid-read()
    segfaults the whole Python process (which previously crashed the entire
    backend on every RTSP "stream lost"). So the reader releases its OWN capture
    when it stops; no one else touches it.
    """

    __slots__ = ('_cap', '_latest', '_ready', '_new', '_running', '_done', 'frames_produced',
                 '_camera_id', '_crashed', 'last_frame_ts')

    def __init__(self, cap: cv2.VideoCapture, camera_id=None):
        self._cap     = cap
        self._latest  = None          # latest frame ref; GIL makes assignment atomic
        self._ready   = threading.Event()
        # Set by the reader on every NEW frame, cleared by read() when it
        # consumes one. read() waits on this (not _ready, which stays set
        # forever) so the inference loop never re-processes the same frame:
        # previously it spun at 300-400 "fps" on a 30 fps camera, running
        # every detector + a JPEG encode ~10x per real frame, and a stalled
        # camera was indistinguishable from a healthy one.
        self._new     = threading.Event()
        # time.time() of the last frame actually delivered by the camera —
        # CameraSource._loop uses it to detect a stalled device.
        self.last_frame_ts = time.time()
        self._done    = threading.Event()   # set once the read loop has fully exited
        self._running = True
        self._camera_id = camera_id   # for log lines only — see _run's except clause
        # Set True (from _run's own thread, GIL-atomic like _latest/
        # frames_produced above) when the read loop dies from an unhandled
        # exception — see read()'s own comment for why this exists.
        self._crashed = False
        # LEVEL 17: total frames this reader has pulled off the camera —
        # compared against the inference loop's own consumed-frame count
        # to derive dropped_frames (see CameraSource._loop). A plain int,
        # incremented only from this reader's own thread — GIL makes the
        # increment atomic, same reliance every other counter in this
        # class already has (e.g. self._latest's ref swap above).
        self.frames_produced = 0
        threading.Thread(target=self._run, daemon=True, name='frame-drain').start()

    def _run(self) -> None:
        try:
            while self._running:
                try:
                    ret, frame = self._cap.read()
                    if not ret:
                        time.sleep(0.005)
                        continue
                    self._latest = frame  # atomic ref swap — old frame GC'd automatically
                    self.frames_produced += 1
                    self.last_frame_ts = time.time()
                    self._ready.set()
                    self._new.set()
                except Exception as e:
                    # Previously this exception propagated straight out of
                    # the loop with no application-level log line — the
                    # reader thread just died silently, making a camera
                    # failure invisible. Now it's logged with which camera
                    # was affected, then the loop is stopped: the
                    # surrounding try/finally below still releases the
                    # capture and sets _done exactly as on any other exit
                    # path, so nothing else about shutdown changes.
                    logger.exception(
                        f'[cam-{self._camera_id}] frame reader crashed: {e!r}'
                    )
                    self._crashed = True
                    break
        finally:
            # Sole owner releases the capture here — safe, single-threaded.
            _safe_release(self._cap)
            self._done.set()

    def read(self, timeout: float = 1.0):
        """Return (True, frame_copy) or (False, None) on timeout — or
        immediately once this reader has crashed (self._crashed), rather
        than continuing to return the same stale pre-crash frame forever
        (self._ready, once set, stays set — it's never cleared — so
        without this check a dead reader looked identical to a healthy
        one returning the same frame twice in a row). Reporting False
        here routes the caller (CameraSource._loop) into its existing
        reconnect/backoff logic, exactly as a real 'stream lost' ret=False
        already does — no separate recovery path needed."""
        if self._crashed:
            return False, None
        if not self._new.wait(timeout):
            return False, None
        self._new.clear()
        if not self._running:
            return False, None
        frame = self._latest
        if frame is None:
            return False, None
        return True, frame.copy()    # copy so reader thread can overwrite _latest freely

    def stop(self, join_timeout: float = 6.0) -> None:
        """Signal the reader to exit and release its capture. Blocks (briefly)
        until the read loop has actually returned, so the native cap is freed
        before the caller opens a new one."""
        self._running = False
        self._ready.set()            # unblock any waiting read() call
        self._new.set()
        # Wait for the loop to leave cap.read() and release. Bounded by the
        # capture's own read timeout (~5 s for RTSP), so this returns promptly.
        self._done.wait(join_timeout)


def _safe_release(cap) -> None:
    """Release a VideoCapture without ever raising — used off-thread because a
    corrupt HEVC decoder can make cap.release() block."""
    try:
        cap.release()
    except Exception:
        pass


def _log_reconnect_event(camera_id: int, camera_label: str, reason: str, attempt_number: int) -> None:
    """LEVEL 18: append-only audit log of camera reconnects — mirrors
    RuntimeManager._log_telemetry()'s own already-established pattern
    (SessionLocal() directly, never lets a logging failure block the
    actual reconnect)."""
    try:
        from ..database import SessionLocal
        from ..models import CameraReconnectEvent

        db = SessionLocal()
        try:
            db.add(CameraReconnectEvent(
                camera_id=camera_id, camera_label=camera_label,
                reason=reason, attempt_number=attempt_number,
            ))
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.warning(f'[cam-{camera_id}] failed to log reconnect event: {e!r}')


def _open_capture(url) -> cv2.VideoCapture:
    """
    Open a VideoCapture with the right backend and low-latency flags.
    Network streams (RTSP / HTTP) go through FFmpeg.
    """
    if isinstance(url, str):
        # IMPORTANT: keep the FFmpeg options decoder-safe.
        #
        # The earlier very aggressive low-latency flags
        # (fflags=nobuffer | flags=low_delay | max_delay=0 |
        # reorder_queue_size=0) made FFmpeg discard the H.265 parameter sets
        # (SPS/PPS) before a keyframe arrived. With an HEVC camera (e.g. most
        # HVR/DVRs) that produced an endless "SPS 0 does not exist" /
        # "PPS id out of range" flood — frames never decoded, the stream looked
        # permanently "lost", and the reconnect churn eventually froze the
        # backend. We now only force TCP + sane timeouts and let FFmpeg buffer
        # enough to assemble valid frames. Latency is still bounded by
        # CAP_PROP_BUFFERSIZE=1 (set in _open_cap).
        # (OPENCV_FFMPEG_LOGLEVEL / OPENCV_FFMPEG_CAPTURE_OPTIONS are set once
        # at module load time, above — not here; see that comment for why.)
        # Pass the interrupt-callback timeouts in the constructor params array so
        # OpenCV applies them AT OPEN TIME. The interrupt callback latches its
        # timeout when the stream opens; calling cap.set() afterwards is too late
        # — it leaves the default 30 s, which is why a dead RTSP source took 30 s
        # (not 5 s) to be detected as "stream lost".
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
        ])
    else:
        # USB camera index. Use the platform default backend:
        # Windows → MSMF (matches MFEnumDeviceSources index order used for names)
        # Linux   → V4L2, macOS → AVFoundation
        cap = cv2.VideoCapture(url)
    return cap



# ── AsyncDetector ─────────────────────────────────────────────────────────────

class AsyncDetector:
    """
    Runs face detection + recognition in a background thread, completely
    decoupled from the main MJPEG encoding loop.

    Usage
    -----
        ad = AsyncDetector(detector, recognizer)
        ad.push(frame)          # non-blocking
        result = ad.take()      # latest results or None
    """

    def __init__(self, detector, recognizer, camera_label=None, interval=None):
        self._detector    = detector
        self._recognizer  = recognizer
        self._camera_label = camera_label
        self._fifo        = deque(maxlen=1)
        self._result      = None
        self._version     = 0
        self._seen        = 0
        self._lock        = threading.Lock()
        self._running     = True
        # Minimum seconds between detection cycles — 0 (default) preserves the
        # original flat-out behavior; see FACE_DETECT_INTERVAL in config.py.
        self._interval    = FACE_DETECT_INTERVAL if interval is None else interval
        self._thread      = threading.Thread(target=self._run, daemon=True,
                                             name='async-detector')
        self._thread.start()

    def push(self, frame):
        """Send a frame for processing (non-blocking)."""
        self._fifo.append(frame)

    def take(self):
        """
        Return the latest detection+recognition result, or None if no new
        result is available since the last call.

        Returns (boxes, scores, kpss, face_info_list) or None.
        """
        with self._lock:
            if self._version != self._seen:
                self._seen = self._version
                return self._result
            return None

    def stop(self):
        self._running = False

    def _run(self):
        while self._running:
            try:
                frame = self._fifo.pop()
            except IndexError:
                time.sleep(0.005)
                continue

            if self._detector is None:
                continue

            t0 = time.time()
            try:
                boxes, scores, kpss = self._detector.detect(frame)

                # Min face size lowered 40→26 px: with higher capture resolution
                # a distant face still spans enough pixels for a usable crop, so
                # keep it instead of dropping it before recognition is even tried.
                valid = [
                    (b, s, k) for b, s, k in zip(boxes, scores, kpss)
                    if (b[2] - b[0]) >= 26 and (b[3] - b[1]) >= 26 and s >= 0.5
                ]

                face_info = []
                if valid and self._recognizer is not None:
                    face_info = self._run_recognition(frame, valid)

                # Publish only the filtered detections so the count stays in
                # lock-step with face_info. Returning the raw `boxes` here let
                # sub-threshold / tiny detections flash in and out frame-by-frame
                # (the classic box flicker) and mis-aligned them with labels.
                v_boxes  = [b for b, _, _ in valid]
                v_scores = [s for _, s, _ in valid]
                v_kpss   = [k for _, _, k in valid]

                with self._lock:
                    self._result = (v_boxes, v_scores, v_kpss, face_info)
                    self._version += 1

                telemetry.record_latency('face', time.time() - t0)

            except Exception as exc:
                logger.debug(f'AsyncDetector error: {exc}')
                telemetry.record_error('face', str(exc))

            if self._interval > 0:
                dt = time.time() - t0
                time.sleep(max(0.0, self._interval - dt))

    def _run_recognition(self, img, valid):
        """Run recognition on valid detections and queue log entries."""
        try:
            from insightface.utils import face_align
            _align = True
        except ImportError:
            _align = False

        face_info = []
        for box, score, kp in valid:
            x1, y1, x2, y2 = map(int, box)

            if score < 0.7:
                _crop = img[max(0, y1):y2, max(0, x1):x2]
                face_info.append({
                    'box': box, 'pid': None, 'name': None,
                    'sim': 0.0, 'status': 'unknown', 'person_type': None,
                    'emb': None,
                })
                _queue_log(None, 'UNKNOWN', None, 'unknown', 0.0,
                           self._camera_label,
                           _crop if _crop.size > 0 else None)
                continue

            try:
                if _align and kp is not None:
                    face_img = face_align.norm_crop(img, landmark=kp)
                else:
                    face_img = img[max(0, y1):y2, max(0, x1):x2]
                    if face_img.size == 0:
                        continue

                emb = self._recognizer.get_embedding(face_img)

                with _cache_lock:
                    from ..config import get_threshold as _get_thresh
                    pid, name, sim, status = match_embedding(
                        emb, dict(_emb_cache), dict(_name_cache), _get_thresh()
                    )
                    person_type = _type_cache.get(pid) if pid else None

                face_info.append({
                    'box': box, 'pid': pid, 'name': name, 'sim': sim,
                    'status': status, 'person_type': person_type,
                    # Keep the live embedding for unknowns so quick-register can
                    # build a gallery from the *same* pipeline that recognises.
                    'emb': np.asarray(emb, dtype=np.float32) if status == 'unknown' else None,
                })

                if status in ('known', 'uncertain'):
                    # Save the face cutout (not the full frame) so every log —
                    # known and unknown alike — stores a consistent face snapshot.
                    _queue_log(pid, name, person_type, status, sim,
                               self._camera_label, face_img)
                    if status == 'known':
                        # Keep learning this person's face from confident matches.
                        _auto_enroll(pid, emb, sim)
                else:
                    _queue_log(None, 'UNKNOWN', None, 'unknown', sim,
                               self._camera_label, face_img)

            except Exception as exc:
                logger.debug(f'AsyncDetector recognition error: {exc}')
                face_info.append({
                    'box': box, 'pid': None, 'name': None,
                    'sim': 0.0, 'status': 'unknown', 'person_type': None,
                    'emb': None,
                })

        return face_info


# ── CameraSource ──────────────────────────────────────────────────────────────

class _MPLandmarkWorker:
    """Per-camera background thread for the MediaPipe Hand / Holistic
    Landmarkers — same newest-frame-only shape as AsyncDetector /
    PoseEstimator. Results are stamped with the submitting frame's time so
    the camera loop can tell how old they are.

    Self-healing: after MP_MAX_CONSECUTIVE_ERRORS failed calls in a row the
    shared adapter is reset and rebuilt on the next call. A MediaPipe graph
    that has errored once can keep failing every later call ("Graph has
    errors") — previously that left hand/face landmarks dead until the
    backend was restarted, no matter how often the toggle was flipped."""

    def __init__(self, camera_id):
        self._camera_id = camera_id
        self._pending = None            # (frame, ts, hand_on, holo_on) — newest only
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._running = True
        self._hands: list = []
        self._hands_ts = 0.0
        self._holo: dict = {}
        self._holo_ts = 0.0
        self._errors = {'hand': 0, 'holistic': 0}
        threading.Thread(target=self._run, daemon=True, name=f'mp-landmarks-{camera_id}').start()

    def submit(self, frame, ts, hand_on, holo_on) -> None:
        self._pending = (frame, ts, hand_on, holo_on)   # GIL-atomic swap; older pending dropped
        self._event.set()

    def results(self):
        with self._lock:
            return self._hands, self._hands_ts, self._holo, self._holo_ts

    def stop(self) -> None:
        self._running = False
        self._event.set()

    def _call(self, kind, adapter_cls, frame):
        t0 = time.time()
        try:
            out = adapter_cls.get().detect(frame)
            telemetry.record_latency(f'mp_{kind}_landmarker', time.time() - t0)
            self._errors[kind] = 0
            return True, out
        except Exception as e:
            self._errors[kind] += 1
            telemetry.record_error(f'mp_{kind}_landmarker', str(e))
            if self._errors[kind] == 1 or self._errors[kind] % 50 == 0:
                logger.warning(f'[cam-{self._camera_id}] {kind} landmark error '
                               f'(#{self._errors[kind]}): {e!r}')
            if self._errors[kind] >= MP_MAX_CONSECUTIVE_ERRORS:
                logger.warning(f'[cam-{self._camera_id}] resetting {kind} landmarker '
                               f'after {self._errors[kind]} consecutive errors')
                adapter_cls.reset()
                self._errors[kind] = 0
            return False, None

    def _run(self) -> None:
        while self._running:
            if not self._event.wait(0.5):
                continue
            self._event.clear()
            job, self._pending = self._pending, None
            if job is None or not self._running:
                continue
            frame, ts, hand_on, holo_on = job
            if hand_on:
                ok, hands = self._call('hand', mp_landmarks.HandLandmarkerAdapter, frame)
                if ok:
                    with self._lock:
                        self._hands, self._hands_ts = hands, ts
            if holo_on:
                ok, holo = self._call('holistic', mp_landmarks.HolisticLandmarkerAdapter, frame)
                if ok:
                    with self._lock:
                        self._holo, self._holo_ts = holo, ts


class CameraSource:
    """One camera feed + inference in a background thread."""

    def __init__(self, source_id: int, url, label: str):
        self.source_id = source_id
        self.url       = url
        self.label     = label

        self._annotated: deque[bytes] = deque(maxlen=2)
        self._raw_frame = None
        self._lock = threading.Lock()
        self._reader: '_FrameReader | None' = None

        self.running        = False
        self.fps            = 0.0
        self.faces_detected = 0
        self._frame_count   = 0
        # LEVEL 17: System Info page telemetry — the camera's own reported
        # FPS (nominal, from the driver/stream) vs. self.fps above (the
        # inference loop's actual processing rate), plus a dropped-frame
        # counter. See _loop()'s per-tick delta computation.
        self.source_fps      = 0.0
        self.dropped_frames  = 0
        self._last_reader_produced = 0
        # LEVEL 18: cumulative reconnect count (survives across the
        # per-outage `reconnect_fails` backoff counter in _loop, which
        # resets to 0 once a frame arrives again) + a durable audit
        # trail row per reconnect (see _log_reconnect_event).
        self.total_reconnects = 0
        self.live_faces:   list = []   # [{'name': str, 'status': str, 'sim': float}]
        self.live_activity: list = []  # [{'name','state','posture','raw','confidence','long_idle'}]
        # LEVEL 4: most recent 100DOH cycle's normalized records (HandObjectRecord.to_dict()).
        # Off unless HAND_OBJECT_ENABLED — see the hand/object block in _loop.
        self.live_hand_object: list = []
        self._hand_object_last_run = 0.0
        # MediaPipe Hand / Holistic Landmarker — full results kept for drawing
        # every tick, compact summaries exposed via /stream/status.
        self._mp_hands: list = []
        self._mp_holistic: dict = {}
        self._mp_last_run = 0.0
        self._mp_worker: '_MPLandmarkWorker | None' = None
        self._mp_hands_ts = 0.0      # when self._mp_hands was produced
        self._mp_holistic_ts = 0.0   # when self._mp_holistic was produced
        self.live_hands: list = []
        self.live_holistic: dict = {}
        self._hand_object_worker_cursor = 0
        # LEVEL 5: hot/cold scheduling (alternate a worker currently mid-contact
        # with the plain round-robin) + the temporal contact-event tracker.
        self._hand_object_hot_cursor = 0
        self._hand_object_tick_parity = 0
        # LEVEL 16: min_event_seconds/merge_gap_seconds are settable via the
        # Settings page, but only take effect for a NEW tracker instance —
        # baked in at construction, not re-read per call. Restart required
        # to pick up a change; see LEVEL16_STATUS.md.
        self._contact_tracker = ContactEventTracker(
            source=f'camera:{source_id}',
            min_event_seconds=get_contact_min_event_seconds(),
            merge_gap_seconds=get_contact_merge_gap_seconds(),
        )
        self.live_contact_events: list = []
        # LEVEL 6: full-frame object detector — independent gating/interval
        # from the hand/object cycle above; no per-worker crop or round-robin
        # since an industrial object isn't necessarily near any worker.
        self.live_object_detections: list = []
        self._object_detector_last_run = 0.0
        # Ad-hoc, post-LEVEL 16: named-object re-identification — independent
        # interval from the object-detector cycle itself (matching is cheaper
        # but still not free; gated the same way REID_INTERVAL gates LEVEL
        # 12's embedding extraction). Off by default (OBJECT_NAMING_ENABLED).
        self._object_naming_last_run = 0.0
        # LEVEL 7: station/zone/machine context — cheap (pure geometry + in-
        # memory lookups, no model call), so no interval gating is needed;
        # computed every _loop iteration. Empty station list (the default,
        # no config/stations.yaml) makes this a correct, cheap no-op.
        self._station_dwell_tracker = StationDwellTracker()
        self.live_station_context: list = []
        # Phase 3: machine-zone tool interaction flagging — cheap (pure
        # set intersection over already-computed station membership +
        # object-detection associations), no interval gating needed, same
        # reasoning as the station-context cycle above.
        self._interaction_tracker = InteractionTracker(source=f'camera:{source_id}')
        # Phase 4: WORKING/IDLE/WAITING — a SEPARATE FactoryStateSmoother
        # instance from the Level 10 one above, so this simpler taxonomy's
        # debounce state never mixes with the 6-state system's. Reuses the
        # same min_segment_seconds config value for consistency of "how
        # long before a change is trusted" across both smoothers, rather
        # than introducing a second, near-duplicate setting.
        self._work_zone_state_smoother = FactoryStateSmoother(
            min_segment_seconds=get_factory_state_min_segment_seconds(),
        )
        self.live_work_zone_state: list = []
        self._work_zone_state_interval_history: deque = deque(maxlen=500)
        # LEVEL 8: feature fusion — consolidates everything above into one
        # stable, cached, per-worker feature vector. Cheap, no interval
        # gating, same reasoning as the station-context cycle.
        self._hand_motion_tracker = HandMotionTracker()
        self._latest_identity_sim_by_pid: dict = {}
        # Real-identity fix (Activity Dashboard): worker_track_id -> (person_id,
        # person_name), refreshed every tick from activity_results — lets the
        # Level 9-15 pipeline (keyed only by ephemeral worker_track_id) attach
        # a real name to closed FactoryStateIntervalRecord rows.
        self._latest_person_by_track: dict = {}
        self.live_feature_vectors: list = []
        self._live_feature_vector_objs: list = []
        # LEVEL 9: factory activity state — classifies each worker's Level 8
        # FeatureVector into VALUE_ADDED/NECESSARY_NVA/WAITING/IDLE/ABSENT/
        # UNKNOWN. Additive alongside the existing work_rule working/idle
        # verdict (used by ActivityLog/attendance) — not a replacement.
        self._factory_state_tracker = FactoryStateTracker()
        self.live_factory_state: list = []
        # LEVEL 10: temporal smoothing over the raw signal above — a
        # second, additive output. live_factory_state stays exactly as
        # Level 9 left it.
        # LEVEL 16: same restart-required reasoning as the contact tracker
        # above — these three are settable but only take effect for a NEW
        # smoother instance.
        self._factory_state_smoother = FactoryStateSmoother(
            min_segment_seconds=get_factory_state_min_segment_seconds(),
            unknown_grace_seconds=get_factory_state_unknown_grace_seconds(),
            min_confidence=get_factory_state_min_confidence(),
        )
        self.live_factory_state_smoothed: list = []
        # LEVEL 11: analytics — bounded histories of closed intervals (the
        # only place any of this history is retained; every prior tracker
        # here only ever exposed the *current* one) feeding pure metric
        # functions. Bounded per the project's "every queue must be
        # bounded" rule; real persistence is Level 14's job.
        self._factory_state_interval_history: deque = deque(maxlen=500)
        self._station_visit_history: deque = deque(maxlen=500)
        self.live_analytics: dict = {}
        # LEVEL 12: multi-camera spatial intelligence — cheap no-op with
        # zero CameraOverlap rows configured (the default). Per-worker
        # ReID interval gate mirrors HAND_OBJECT_INTERVAL's own per-worker
        # gating shape (avoids wasted repeated inference while a worker
        # dwells in a zone).
        self._reid_last_run_by_track: dict = {}
        self.live_worker_handoffs: list = []
        self._unknown_seq_counter = 0
        self._unknown_seq_map: dict[int, int] = {}
        self._unknown_crops: deque = deque(maxlen=60)
        self._recent_unknown: deque = deque(maxlen=150)

        # PECHAAN 2.0: Pose estimation + activity recognition
        self._pose_estimator = None
        self._activity_manager = None
        self._skeleton_edges = None
        self._prev_activity_states: dict[int, str] = {}  # person_id -> prev state
        self._last_activity_snap: dict[int, float] = {}  # person_id -> ts of last saved crop
        self._pose_initialized = False
        self._pose_engine = None   # which model this camera's worker is running
        if get_pose_enabled():
            self._init_pose()

    def _init_pose(self):
        """Spin up this camera's OWN pose worker + activity manager. The heavy
        ONNX sessions are shared process-wide; only the frame/result slots and
        track state are per-camera, so skeletons never bleed between cameras."""
        if self._pose_initialized:
            return
        try:
            from .pose_estimator import create_pose_estimator
            from .activity_classifier import create_activity_manager, SKELETON_EDGES
            from ..config import get_pose_engine
            engine = get_pose_engine()
            interval = POSE_INTERVAL_NETWORK if isinstance(self.url, str) else POSE_INTERVAL
            self._pose_estimator = create_pose_estimator(camera_id=self.source_id, interval=interval, engine=engine)
            if self._pose_estimator is None:
                logger.warning(f'Camera {self.source_id}: pose models unavailable — pose stays off')
                self._activity_manager = None
                self._skeleton_edges = None
                self._pose_initialized = False
                return
            self._pose_engine = getattr(self._pose_estimator, 'engine', engine)
            self._activity_manager = create_activity_manager()
            self._skeleton_edges = SKELETON_EDGES
            self._pose_initialized = True
            logger.info(f'Camera {self.source_id}: pose worker started (engine={self._pose_engine})')
        except Exception as e:
            logger.warning(f'Camera {self.source_id}: Pose init failed: {e}')
            self._pose_estimator = None
            self._activity_manager = None
            self._skeleton_edges = None

    def _cleanup_pose(self):
        """Stop THIS camera's pose worker only — never the shared model bundle."""
        if not self._pose_initialized and self._pose_estimator is None:
            return  # nothing to do — avoid log spam on repeated calls
        if self._pose_estimator is not None:
            try:
                self._pose_estimator.stop()
                self._pose_estimator.join(timeout=2.0)
            except Exception:
                pass
            self._pose_estimator = None
        self._activity_manager = None   # WeakSet drops it from the registry
        self._skeleton_edges = None
        self._pose_initialized = False
        logger.info(f'Camera {self.source_id}: Pose estimation disabled')

    def _pick_hand_object_worker(self, activity_results):
        """LEVEL 5: alternate hot/cold rather than plain round-robin. A
        worker currently mid-contact ("hot", per the tracker's own open-
        interval state) gets picked on alternating ticks so a short
        interaction gets fine-grained timing instead of being sampled once
        per interval*worker_count; idle ("cold") workers still advance
        through the full round-robin on the other ticks, so cold coverage
        degrades by at most 2x — never starved indefinitely by one long
        contact. With nobody hot, every tick is cold (unchanged from LEVEL 4).
        """
        hot = [
            a for a in activity_results
            if self._contact_tracker.has_open_interval_for_worker(a.get('track_id'))
        ]
        self._hand_object_tick_parity += 1
        if hot and self._hand_object_tick_parity % 2 == 0:
            act = hot[self._hand_object_hot_cursor % len(hot)]
            self._hand_object_hot_cursor += 1
            return act
        act = activity_results[self._hand_object_worker_cursor % len(activity_results)]
        self._hand_object_worker_cursor += 1
        return act

    def _run_hand_object_cycle(self, frame, activity_results, now_t, face_names=None) -> None:
        """LEVEL 4/5: at most one 100DOH call per HAND_OBJECT_INTERVAL, on
        one worker's body crop — not one call per worker per tick, so cost
        stays bounded regardless of how many workers are in frame. Requires
        pose enabled (the body bbox is the only worker-crop source in the
        live pipeline) and the vendored 100DOH checkout present. Never lets
        a 100DOH failure take down the camera's main loop.

        `face_names` (pid -> name, from the same tick's face tracker) lets
        the resulting HandObjectRecord/ContactEvent carry a real identity
        instead of only an ephemeral worker_track_id — see
        activity_classifier.ActivityManager.update(), which already
        resolves person_id per track; this just threads that through.
        """
        if not get_hand_object_enabled() or not activity_results:
            return
        if now_t - self._hand_object_last_run < get_hand_object_interval():
            return
        if not hand_object_available():
            return
        if not resource_scheduler.should_run('important', now_t):  # LEVEL 13
            return
        try:
            self._hand_object_last_run = now_t
            act = self._pick_hand_object_worker(activity_results)

            x1, y1, x2, y2 = [int(c) for c in act['bbox']]
            h, w = frame.shape[:2]
            margin = 20
            cx1, cy1 = max(0, x1 - margin), max(0, y1 - margin)
            cx2, cy2 = min(w, x2 + margin), min(h, y2 + margin)
            if cx2 - cx1 < 16 or cy2 - cy1 < 16:
                return
            crop = frame[cy1:cy2, cx1:cx2]

            _t0 = time.time()
            detections = HandObjectDetectorAdapter.get().detect(crop)
            telemetry.record_latency('hand_object', time.time() - _t0)
            pid = act.get('person_id')
            records = normalize_hand_object(
                detections,
                worker_track_id=act.get('track_id'),
                crop_origin=(cx1, cy1),
                camera_id=self.source_id,
                timestamp=now_t,
                person_id=pid,
                person_name=(face_names or {}).get(pid),
            )
            self.live_hand_object = [r.to_dict() for r in records]
            for rec in records:
                self._contact_tracker.record(rec)
            self.live_contact_events = self._contact_tracker.live_events(now_t)
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] hand/object cycle error: {e!r}')
            telemetry.record_error('hand_object', str(e))

    def _run_mp_landmark_cycle(self, frame, now_t) -> None:
        """MediaPipe Hand / Holistic Landmarker. Inference runs on this
        camera's own _MPLandmarkWorker thread, so model loading (~1 s on
        first use) and inference never stall the video loop; this method
        only hands the worker the newest frame (at most once per
        MP_LANDMARK_INTERVAL) and picks up its latest results. Toggles are
        read fresh every tick (no restart). Results older than
        MP_LANDMARK_MAX_AGE are dropped instead of drawn over a newer frame
        (a frozen skeleton in the wrong place is worse than none)."""
        hand_on = get_mp_hand_enabled() and mp_landmarks.hand_available()
        holo_on = get_mp_holistic_enabled() and mp_landmarks.holistic_available()
        worker = self._mp_worker
        if worker is not None:
            hands, hands_ts, holo, holo_ts = worker.results()
            if hands_ts > self._mp_hands_ts:
                self._mp_hands, self._mp_hands_ts = hands, hands_ts
                self.live_hands = mp_landmarks.summarize_hands(hands)
            if holo_ts > self._mp_holistic_ts:
                self._mp_holistic, self._mp_holistic_ts = holo, holo_ts
                self.live_holistic = mp_landmarks.summarize_holistic(holo) if holo else {}
        if not hand_on or (self._mp_hands and now_t - self._mp_hands_ts > MP_LANDMARK_MAX_AGE):
            self._mp_hands, self.live_hands = [], []
        if not holo_on or (self._mp_holistic and now_t - self._mp_holistic_ts > MP_LANDMARK_MAX_AGE):
            self._mp_holistic, self.live_holistic = {}, {}
        if not (hand_on or holo_on):
            return
        if now_t - self._mp_last_run < MP_LANDMARK_INTERVAL:
            return
        # 'important' (like 100DOH), not 'optional': ~10-15 ms per call and
        # explicitly switched on — 'optional' is shed at merely 'elevated'
        # CPU/RAM, which with several detectors on is nearly always.
        if not resource_scheduler.should_run('important', now_t):
            return
        if worker is None:
            worker = self._mp_worker = _MPLandmarkWorker(self.source_id)
        self._mp_last_run = now_t
        worker.submit(frame, now_t, hand_on, holo_on)

    def _stop_mp_worker(self) -> None:
        worker, self._mp_worker = self._mp_worker, None
        if worker is not None:
            worker.stop()

    def _on_signal_lost(self) -> None:
        """Camera stopped delivering frames: replace the frozen picture with
        a "signal lost" frame and drop every live detection derived from it,
        so the UI never shows stale faces/hands as if they were current."""
        self.fps = 0.0
        self.faces_detected = 0
        self.live_faces = []
        self.live_activity = []
        self._mp_hands, self.live_hands = [], []
        self._mp_holistic, self.live_holistic = {}, {}
        h, w = 720, 1280
        with self._lock:
            raw = self._raw_frame
            self._raw_frame = None
        if raw is not None:
            h, w = raw.shape[:2]
        img = np.zeros((h, w, 3), np.uint8)
        msg = 'Camera signal lost - reconnecting...'
        scale = max(0.6, w / 1280 * 1.1)
        (tw, th), _ = cv2.getTextSize(msg, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        cv2.putText(img, msg, ((w - tw) // 2, (h + th) // 2), cv2.FONT_HERSHEY_SIMPLEX,
                    scale, (200, 200, 200), 2, cv2.LINE_AA)
        ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            with self._lock:
                self._annotated.append(buf.tobytes())

    def _run_object_detector_cycle(self, frame, activity_results, now_t) -> None:
        """LEVEL 6 / Phase C: at most one object-detector PASS per
        OBJECT_DETECTOR_INTERVAL, on the FULL frame — not a worker crop, and
        no round-robin, since an industrial object isn't necessarily near
        any worker. A "pass" now means every LIVE-ELIGIBLE backend
        currently active in Settings (get_active_live_detectors() —
        Grounding DINO is never included here: it's ~25-30x slower than
        the other two and this whole cycle runs synchronously inside this
        camera's own tick thread, so a multi-second call would freeze
        face/pose/annotation for this camera too, not just object
        detection — confirmed with the user, its Settings toggle instead
        controls offline Analyse Video). Each active backend is called
        independently (one's failure doesn't drop the others), then their
        results are merged (merge_multi_model_detections — same physical
        object seen by 2 models becomes one record tagged with both,
        not a duplicate box) before the existing association step, which
        is purely geometric and doesn't care which model(s) produced a box.
        Independent gating/interval from the hand/object cycle above; one
        being disabled never affects the other. Association uses whatever
        worker/hand bboxes happen to be available this tick
        (self.live_hand_object may be a tick or two stale — its own
        interval is independent — that's an acceptable approximation for
        evidence, not a correctness requirement). Never lets a failure take
        down the camera's main loop.

        Staleness guard: whatever gate below ends up skipping this cycle
        (disabled, no live-eligible backend active, or resource_scheduler
        deferring the 'optional' tier), `self.live_object_detections` must
        not just sit at its last value forever — a paused/stalled detector
        would otherwise leave a box frozen on screen long after the object
        (or the camera itself) has moved, which reads as "the box doesn't
        follow the object." Once refreshes have stopped for longer than a
        few detection intervals, clear it — no data beats stale data."""
        stale_for = now_t - self._object_detector_last_run
        if self.live_object_detections and stale_for > _OBJECT_DETECTIONS_STALE_SECONDS:
            self.live_object_detections = []

        if not get_object_detector_enabled():
            return
        if stale_for < get_object_detector_interval():
            return
        active_live = get_active_live_detectors()
        if not active_live:
            return
        if not resource_scheduler.should_run('optional', now_t):  # LEVEL 13
            logger.debug(f'[cam-{self.source_id}] object detector cycle skipped — resource pressure: '
                         f'{resource_scheduler.get_pressure_level(now_t)}')
            return
        try:
            self._object_detector_last_run = now_t
            prompts = get_effective_detection_prompts()
            confidence = get_object_detector_confidence()
            all_records = []
            for backend_key, detector in active_live:
                try:
                    _t0 = time.time()
                    raw = detector.detect(frame, prompts=prompts, confidence=confidence)
                    telemetry.record_latency('object_detector', time.time() - _t0)
                except Exception as model_exc:
                    logger.debug(f'[cam-{self.source_id}] {backend_key} detect() failed: {model_exc!r}')
                    telemetry.record_error('object_detector', str(model_exc))
                    continue
                backend_records = normalize_objects(raw, camera_id=self.source_id, timestamp=now_t, exclude_classes={'person'})
                for r in backend_records:
                    r.detected_by = [backend_key]
                all_records.extend(backend_records)
            records = merge_multi_model_detections(all_records)

            worker_bboxes = {
                act['track_id']: tuple(act['bbox'])
                for act in activity_results
                if act.get('track_id') is not None
            }
            hand_bboxes = {
                f"{h.get('camera_id')}:{h.get('worker_track_id')}:{h.get('side')}": tuple(h['bbox'])
                for h in self.live_hand_object
            }
            associate_objects(records, worker_bboxes, hand_bboxes, OBJECT_ASSOCIATION_MAX_DISTANCE)

            if get_object_naming_enabled() and now_t - self._object_naming_last_run >= get_object_naming_interval():
                self._object_naming_last_run = now_t
                named_object_registry.annotate_objects(records, frame)

            self.live_object_detections = [r.to_dict() for r in records]
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] object detector cycle error: {e!r}')
            telemetry.record_error('object_detector', str(e))

    def _run_interaction_cycle(self, now_t) -> None:
        """Phase 3: machine-zone tool interaction flagging. An interaction
        is active for a worker when they're in a station (this tick's
        self.live_station_context, from _run_station_context_cycle earlier
        in this same tick) AND at least one object detection already
        associated with them (this tick's self.live_object_detections,
        just refreshed by _run_object_detector_cycle above — hence this
        cycle runs after it) has a class_label in that station's
        relevant_prompts. No new proximity threshold: "associated with
        them" is exactly what object_detection_normalizer.associate()
        already decided, gated by OBJECT_ASSOCIATION_MAX_DISTANCE.

        self.live_station_context itself is one tick "ahead" relative to
        self.live_object_detections (station context is computed before
        object detection refreshes each tick) — the same accepted
        staleness _run_object_detector_cycle's own docstring already
        documents for its object/hand association inputs, not a new
        problem introduced here. Never lets a failure take down the
        camera's main loop."""
        try:
            station_by_worker = {c['worker_track_id']: c for c in self.live_station_context}
            labels_by_worker: dict = {}
            for rec in self.live_object_detections:
                tid = rec.get('worker_track_id')
                if tid is None:
                    continue
                labels_by_worker.setdefault(tid, set()).add(rec.get('class_label'))

            # Every worker who's either currently in a station OR has a
            # nearby detection needs an update() call this tick — a worker
            # who leaves their zone (or whose tool disappears) must still
            # get their open interval closed, not left open forever.
            worker_ids = set(station_by_worker.keys()) | set(labels_by_worker.keys())
            for tid in worker_ids:
                ctx = station_by_worker.get(tid)
                station = None
                relevant = set()
                if ctx and ctx.get('station_id') is not None:
                    station = {'id': ctx['station_id'], 'name': ctx.get('station')}
                    relevant = set(ctx.get('relevant_prompts') or [])
                detected = labels_by_worker.get(tid, set())
                matched = detected & relevant
                person_id, person_name = self._latest_person_by_track.get(tid, (None, None))
                self._interaction_tracker.update(
                    tid, station, matched, now_t,
                    camera_id=self.source_id, person_id=person_id, person_name=person_name,
                )
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] interaction cycle error: {e!r}')

    def _run_work_zone_state_cycle(self, now_t) -> None:
        """Phase 4: classifies each worker into a simple WORKING/IDLE/
        WAITING taxonomy — distinct from and additive alongside LEVEL 9's
        richer 6-state factory_state_engine classification (the Activity
        Dashboard's existing "Factory Activity State" card stays on that
        system, untouched, confirmed with the user). WORKING = in a
        station and either currently interacting (Phase 3) or was within
        the last WORK_ZONE_INTERACTION_GRACE_SECONDS; IDLE = in a station
        without that; WAITING = not in any station. Runs after
        _run_interaction_cycle so it reads the freshest available
        InteractionTracker state (still one tick behind
        live_station_context — the same accepted lag already documented
        on _run_interaction_cycle itself, not a new problem). Debounced
        via a separate FactoryStateSmoother instance — its ABSENT/UNKNOWN
        special-casing never triggers for these three state names, leaving
        pure MIN_SEGMENT_SECONDS-style debounce so a momentary zone-
        boundary or detection blip doesn't flap the reported state. Never
        lets a failure take down the camera's main loop."""
        try:
            station_by_worker = {c['worker_track_id']: c for c in self.live_station_context}
            results = []
            for tid, ctx in station_by_worker.items():
                station_id = ctx.get('station_id')
                raw_state = classify_work_zone_state(
                    in_station=station_id is not None,
                    is_interacting=self._interaction_tracker.is_interacting(tid),
                    last_active_ts=self._interaction_tracker.last_active_ts(tid),
                    now=now_t,
                )
                smoothed = self._work_zone_state_smoother.update(tid, raw_state, 1.0, now_t)
                person_id, person_name = self._latest_person_by_track.get(tid, (None, None))
                results.append({
                    'worker_track_id': tid,
                    'camera_id': self.source_id,
                    'person_id': person_id,
                    'person_name': person_name,
                    'station_id': station_id,
                    **smoothed,
                })
            self.live_work_zone_state = results
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] work zone state cycle error: {e!r}')

    def _run_station_context_cycle(self, activity_results, now_t) -> None:
        """LEVEL 7: composes station/zone/machine data with this tick's
        hand/object and object-detector results into one context dict per
        worker — the literal exit-criterion computation. Cheap (pure
        geometry + in-memory lookups), so it runs every tick, no interval
        gating. With zero stations configured (the default), this is a
        correct, cheap no-op. Never lets a failure take down the camera's
        main loop."""
        try:
            stations = get_cached_stations()
            if not stations or not activity_results:
                self.live_station_context = []
                return
            contexts = []
            for act in activity_results:
                track_id = act.get('track_id')
                if track_id is None:
                    continue
                point = bbox_bottom_center(act['bbox'])
                contexts.append(
                    compute_worker_station_context(
                        worker_track_id=track_id,
                        worker_point=point,
                        stations=stations,
                        dwell_tracker=self._station_dwell_tracker,
                        hand_object_records=self.live_hand_object,
                        object_detection_records=self.live_object_detections,
                        now=now_t,
                        camera_id=self.source_id,
                    )
                )
            self.live_station_context = contexts
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] station context cycle error: {e!r}')

    def _matching_handoff_overlaps(self, point, overlaps: list) -> list:
        """Overlaps involving this camera whose zone (for THIS camera's
        role in that overlap) contains `point` — a worker not inside any
        configured zone is irrelevant to handoff entirely, so this list
        being empty is the common, cheap case."""
        matches = []
        for overlap in overlaps:
            if overlap['camera_a_id'] == self.source_id:
                zone = overlap['exit_zone_polygon']
            elif overlap['camera_b_id'] == self.source_id:
                zone = overlap['entry_zone_polygon']
            else:
                continue
            if zone and point_in_polygon(point, zone):
                matches.append(overlap)
        return matches

    def _run_handoff_cycle(self, frame, activity_results, now_t) -> None:
        """LEVEL 12: cross-camera worker continuity. Cheap no-op when no
        CameraOverlap rows are configured (the default) or when no
        worker's point falls inside a configured zone this tick. When
        REID_ENABLED, extracts an appearance embedding (interval-gated
        per worker) for workers inside a zone; always passes along the
        worker's face-matched person_id (act['person_id']) when
        available — the strongest handoff signal, per
        worker_identity_link.observe()'s own weighting. Never lets a
        failure take down the camera's main loop."""
        try:
            overlaps = get_camera_overlaps()
            if not overlaps or not activity_results:
                self.live_worker_handoffs = []
                return
            if not resource_scheduler.should_run('optional', now_t):  # LEVEL 13
                return

            # First pass: which workers are in a zone this tick, and which
            # of those are actually due for a fresh embedding. LEVEL 13:
            # batch every crop needing one into a single forward pass
            # instead of one ReID call per worker (a real win whenever
            # more than one worker is in a zone in the same tick).
            in_zone = []  # (act, track_id, point, matching_overlaps)
            crops_needing_embedding = []  # (index into in_zone, crop)
            h, w = frame.shape[:2]
            for act in activity_results:
                track_id = act.get('track_id')
                if track_id is None:
                    continue
                point = bbox_bottom_center(act['bbox'])
                matching = self._matching_handoff_overlaps(point, overlaps)
                if not matching:
                    continue
                idx = len(in_zone)
                in_zone.append((act, track_id, point, matching))

                if get_reid_enabled() and reid_available():
                    last_run = self._reid_last_run_by_track.get(track_id, 0.0)
                    if now_t - last_run >= get_reid_interval():
                        self._reid_last_run_by_track[track_id] = now_t
                        x1, y1, x2, y2 = [int(c) for c in act['bbox']]
                        cx1, cy1 = max(0, x1), max(0, y1)
                        cx2, cy2 = min(w, x2), min(h, y2)
                        if cx2 - cx1 >= 16 and cy2 - cy1 >= 16:
                            crops_needing_embedding.append((idx, frame[cy1:cy2, cx1:cx2]))

            embeddings_by_idx = {}
            if crops_needing_embedding:
                indices, crops = zip(*crops_needing_embedding)
                _t0 = time.time()
                batch = ReIDExtractorAdapter.get().extract_batch(list(crops))
                telemetry.record_latency('reid', time.time() - _t0)
                embeddings_by_idx = dict(zip(indices, batch))

            results = []
            for idx, (act, track_id, point, matching) in enumerate(in_zone):
                link = worker_identity_link.observe(
                    camera_id=self.source_id,
                    track_id=track_id,
                    point=point,
                    overlaps=matching,
                    embedding=embeddings_by_idx.get(idx),
                    person_id=act.get('person_id'),
                    now=now_t,
                    min_confidence=get_handoff_min_confidence(),
                )
                if link is not None:
                    results.append(link)
            self.live_worker_handoffs = results
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] handoff cycle error: {e!r}')
            telemetry.record_error('reid', str(e))

    def _run_feature_fusion_cycle(self, activity_results, now_t) -> None:
        """LEVEL 8: consolidates every Level 3-7 output above into one
        stable FeatureVector per worker and caches it (feature_cache) —
        the exit criterion's "temporal intelligence can operate from
        cached features without rerunning expensive perception models,"
        made structurally true (this is a pure function over already-
        computed values, no model calls). Cheap, no interval gating.
        Never lets a failure take down the camera's main loop."""
        try:
            if not activity_results:
                self.live_feature_vectors = []
                return
            station_by_worker = {c['worker_track_id']: c for c in self.live_station_context}
            vectors = []
            for act in activity_results:
                track_id = act.get('track_id')
                if track_id is None:
                    continue
                fv = compute_feature_vector(
                    worker_track_id=track_id,
                    camera_id=self.source_id,
                    act=act,
                    identity_sim_by_pid=self._latest_identity_sim_by_pid,
                    hand_object_records=self.live_hand_object,
                    object_detection_records=self.live_object_detections,
                    station_context=station_by_worker.get(track_id),
                    all_station_contexts=self.live_station_context,
                    hand_motion_tracker=self._hand_motion_tracker,
                    now=now_t,
                    # Live path has no real per-tick tracking/detection
                    # confidence today (a known, documented gap — see
                    # LEVEL8_STATUS.md) — 1.0 simply means "currently
                    # tracked this tick", not a real detection score.
                    worker_confidence=1.0,
                    worker_confidence_source='presence',
                )
                vectors.append(fv)
                feature_cache.put(fv)
            self._live_feature_vector_objs = vectors
            self.live_feature_vectors = [fv.to_dict() for fv in vectors]
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] feature fusion cycle error: {e!r}')

    def _run_factory_state_cycle(self, now_t) -> None:
        """LEVEL 9: classifies each worker's just-computed FeatureVector
        (above) into the richer VALUE_ADDED/NECESSARY_NVA/WAITING/IDLE/
        ABSENT/UNKNOWN taxonomy. Purely additive — no DB write, no change
        to the existing work_rule-driven ActivityLog/attendance path.
        Never lets a failure take down the camera's main loop."""
        try:
            results = []
            for fv in self._live_feature_vector_objs:
                verdict = classify_factory_state(fv)
                interval = self._factory_state_tracker.update(fv.worker_track_id, verdict['state'], now_t)
                results.append({
                    'worker_track_id': fv.worker_track_id,
                    'state': verdict['state'],
                    'confidence': verdict['confidence'],
                    'evidence': verdict['evidence'],
                    'start_ts': interval['start_ts'],
                    'duration_so_far': interval['duration_so_far'],
                    'is_new_interval': interval['is_new_interval'],
                })
            self.live_factory_state = results
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] factory state cycle error: {e!r}')

    def _run_factory_state_smoothing_cycle(self, now_t) -> None:
        """LEVEL 10: stabilizes the raw per-tick factory_state signal
        above into meaningful continuous intervals (hysteresis/minimum
        segment duration, an UNKNOWN grace period, a confidence floor,
        and an immediate-transition rule for ABSENT). Purely additive —
        live_factory_state is untouched. Never lets a failure take down
        the camera's main loop."""
        try:
            results = []
            for entry in self.live_factory_state:
                smoothed = self._factory_state_smoother.update(
                    entry['worker_track_id'], entry['state'], entry['confidence'], now_t,
                )
                results.append({'worker_track_id': entry['worker_track_id'], **smoothed})
            self.live_factory_state_smoothed = results
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] factory state smoothing cycle error: {e!r}')

    def _run_analytics_cycle(self, now_t) -> None:
        """LEVEL 11: turns closed intervals/events from Levels 5-10 into
        operational metrics (factory_analytics.py — pure functions over
        already-captured lists, never raw frame counts). Captures each
        just-closed factory-state interval (tagging it with the worker's
        current station_id — a snapshot at closure time, not a true
        whole-interval dominant-station computation) and each closed
        station visit into bounded histories, then computes one
        analytics snapshot. LEVEL 14: the same newly-closed
        intervals/events are also durably persisted (in-memory histories
        keep working exactly as before — this is a second, additive
        copy). Never lets a failure take down the camera's main loop."""
        new_intervals = []
        new_work_zone_intervals = []
        try:
            station_by_worker = {c['worker_track_id']: c for c in self.live_station_context}
            for entry in self.live_factory_state_smoothed:
                closed = entry.get('closed_interval')
                if closed is None:
                    continue
                station = station_by_worker.get(entry['worker_track_id'])
                person_id, person_name = self._latest_person_by_track.get(entry['worker_track_id'], (None, None))
                closed = {
                    **closed,
                    'camera_id': self.source_id,
                    'station_id': station.get('station_id') if station else None,
                    'person_id': person_id,
                    'person_name': person_name,
                }
                self._factory_state_interval_history.append(closed)
                new_intervals.append(closed)

            # Phase 4: same closed-interval capture, for the separate
            # WORKING/IDLE/WAITING taxonomy — live_work_zone_state entries
            # already carry camera_id/station_id/person_id/person_name
            # from _run_work_zone_state_cycle, so no extra lookup needed.
            for entry in self.live_work_zone_state:
                closed = entry.get('closed_interval')
                if closed is None:
                    continue
                closed = {
                    **closed,
                    'camera_id': entry.get('camera_id'),
                    'station_id': entry.get('station_id'),
                    'person_id': entry.get('person_id'),
                    'person_name': entry.get('person_name'),
                }
                self._work_zone_state_interval_history.append(closed)
                new_work_zone_intervals.append(closed)

            for visit in self._station_dwell_tracker.pop_closed_visits():
                self._station_visit_history.append(visit)

            self.live_analytics = compute_analytics_snapshot(
                list(self._factory_state_interval_history),
                list(self._station_visit_history),
                self._contact_tracker.live_events(now_t),
                now_t,
            )
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] analytics cycle error: {e!r}')

        try:
            new_contact_events = self._contact_tracker.pop_undrained()
            new_interaction_events = self._interaction_tracker.pop_undrained()
            self._persist_intelligence_records(
                new_intervals, new_contact_events, new_interaction_events, new_work_zone_intervals,
            )
        except Exception as e:
            logger.warning(f'[cam-{self.source_id}] intelligence persistence error: {e!r}')

    @staticmethod
    def _persist_intelligence_records(
        intervals: list, contact_events: list, interaction_events: list = (), work_zone_intervals: list = (),
    ) -> None:
        """LEVEL 14: durable copy of newly-closed factory-state intervals
        + contact events (+ Phase 3's interaction events, + Phase 4's
        work-zone-state intervals) — a short-lived DB session, only
        opened when there's actually something new to write (the common
        per-tick case is nothing closed this tick)."""
        if not intervals and not contact_events and not interaction_events and not work_zone_intervals:
            return
        from ..database import SessionLocal
        from ..models import ContactEventRecord, FactoryStateIntervalRecord, InteractionEventRecord, WorkZoneStateIntervalRecord
        import json

        db = SessionLocal()
        try:
            for iv in intervals:
                db.add(FactoryStateIntervalRecord(
                    worker_track_id=iv['worker_track_id'],
                    camera_id=iv.get('camera_id'),
                    person_id=iv.get('person_id'),
                    person_name=iv.get('person_name'),
                    state=iv['state'],
                    station_id=iv.get('station_id'),
                    start_ts=iv['start_ts'],
                    end_ts=iv['end_ts'],
                    duration=iv['duration'],
                ))
            for ev in contact_events:
                db.add(ContactEventRecord(
                    event_id=ev.event_id,
                    camera_id=ev.camera_id,
                    worker_track_id=ev.worker_track_id,
                    person_id=ev.person_id,
                    person_name=ev.person_name,
                    hand_id=ev.hand_id,
                    object_id=ev.object_id,
                    event_type=ev.event_type,
                    start_ts=ev.start_ts,
                    end_ts=ev.end_ts,
                    duration=ev.duration,
                    confidence=ev.confidence,
                    contact_state=ev.contact_state,
                    source=ev.source,
                ))
            for ev in interaction_events:
                db.add(InteractionEventRecord(
                    event_id=ev.event_id,
                    camera_id=ev.camera_id,
                    worker_track_id=ev.worker_track_id,
                    person_id=ev.person_id,
                    person_name=ev.person_name,
                    station_id=ev.station_id,
                    station_name=ev.station_name,
                    tool_labels_json=json.dumps(ev.tool_labels),
                    start_ts=ev.start_ts,
                    end_ts=ev.end_ts,
                    duration=ev.duration,
                    source=ev.source,
                ))
            for iv in work_zone_intervals:
                db.add(WorkZoneStateIntervalRecord(
                    worker_track_id=iv['worker_track_id'],
                    camera_id=iv.get('camera_id'),
                    person_id=iv.get('person_id'),
                    person_name=iv.get('person_name'),
                    state=iv['state'],
                    station_id=iv.get('station_id'),
                    start_ts=iv['start_ts'],
                    end_ts=iv['end_ts'],
                    duration=iv['duration'],
                ))
            db.commit()
        finally:
            db.close()

    def start(self):
        self.running = True
        threading.Thread(target=self._loop, daemon=True,
                         name=f'cam-{self.source_id}').start()

    def stop(self):
        self.running = False
        # Free the OS-level camera by stopping the reader, which releases its own
        # capture from inside its own thread (the only thread-safe place to do
        # so). NEVER call cap.release() here — doing it while the reader thread
        # is mid-read() segfaults the whole process.
        reader = self._reader
        if reader is not None:
            try:
                # Signal only (no join): this runs on the API/event-loop thread,
                # so we must not block. The reader releases its own capture as
                # soon as it leaves read() — safe without waiting here.
                reader.stop(join_timeout=0.0)
            except Exception:
                pass
        # Signal this camera's pose worker to exit (no join here — don't block
        # the event loop; the daemon thread ends on its next loop check).
        if self._pose_estimator is not None:
            try:
                self._pose_estimator.stop()
            except Exception:
                pass
        with self._lock:
            self._annotated.clear()
            self._raw_frame = None

    def get_annotated(self) -> bytes | None:
        with self._lock:
            return self._annotated[-1] if self._annotated else None

    def get_raw(self) -> bytes | None:
        with self._lock:
            frame = self._raw_frame
        if frame is None:
            return None
        ok, buf = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
        return buf.tobytes() if ok else None

    def get_unknown_crops(self, max_count: int = 12) -> list:
        """Return up to max_count best-quality unknown face crop images (JPEG bytes)."""
        with self._lock:
            crops = list(self._unknown_crops)
        crops.sort(key=lambda t: t[0], reverse=True)
        return [t[1] for t in crops[:max_count]]

    def crop_face(self, box) -> bytes | None:
        """Crop the latest raw frame at the given [x1,y1,x2,y2] box (padded) and
        return it as JPEG bytes — used to register the exact face the user
        clicked on the live feed."""
        with self._lock:
            frame = self._raw_frame
        if frame is None:
            return None
        try:
            h, w = frame.shape[:2]
            x1, y1, x2, y2 = (int(v) for v in box)
            pad = max(15, max(x2 - x1, y2 - y1) // 5)
            cx1, cy1 = max(0, x1 - pad), max(0, y1 - pad)
            cx2, cy2 = min(w, x2 + pad), min(h, y2 + pad)
            crop = frame[cy1:cy2, cx1:cx2]
            if crop.size == 0:
                return None
            ok, buf = cv2.imencode('.jpg', crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
            return buf.tobytes() if ok else None
        except Exception:
            return None

    @staticmethod
    def _iou(a, b) -> float:
        ax1, ay1, ax2, ay2 = a
        bx1, by1, bx2, by2 = b
        ix1, iy1 = max(ax1, bx1), max(ay1, by1)
        ix2, iy2 = min(ax2, bx2), min(ay2, by2)
        iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
        inter = iw * ih
        if inter <= 0:
            return 0.0
        ua = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
        return inter / ua if ua > 0 else 0.0

    def gather_unknown_embeddings(self, box=None, anchor=None, thr: float = 0.45,
                                  max_n: int = 12) -> list:
        """Return recent live unknown embeddings of ONE person — the clicked
        face. Target by box overlap when given, otherwise by similarity to the
        anchor embedding. These come straight from the recognition pipeline."""
        with self._lock:
            items = list(self._recent_unknown)
        out = []
        if box is not None:
            ranked = sorted(
                ((self._iou(box, it['box']), it) for it in items),
                key=lambda t: t[0], reverse=True,
            )
            for iou, it in ranked:
                if iou <= 0.2:
                    break
                out.append(it['emb'])
                if len(out) >= max_n:
                    break
        if not out and anchor is not None:
            a = np.asarray(anchor, dtype=np.float32)
            for it in reversed(items):
                if float(np.dot(it['emb'], a)) >= thr:
                    out.append(it['emb'])
                    if len(out) >= max_n:
                        break
        return out

    def latest_unknown_anchor(self, box):
        """Best-overlap recent unknown embedding for a clicked live-face box."""
        with self._lock:
            items = list(self._recent_unknown)
        best, best_iou = None, 0.0
        for it in items:
            iou = self._iou(box, it['box'])
            if iou > best_iou:
                best, best_iou = it, iou
        return best['emb'] if (best and best_iou > 0.2) else None

    # ── Inference loop ────────────────────────────────────────────────────────

    def _loop(self):
        cap           = self._open_cap()
        reader        = _FrameReader(cap, camera_id=self.source_id)
        self._reader  = reader   # stop() signals this reader to release its cap
        self.source_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self._last_reader_produced = 0

        detector   = self._load_detector()
        recognizer = self._load_recognizer()

        async_detector = AsyncDetector(detector, recognizer,
                                       camera_label=self.label)

        is_network = isinstance(self.url, str)
        t0, fps_cnt = time.time(), 0

        tracker   = ByteTrackFaceTracker(camera_id=self.source_id)
        reconnect_fails = 0
        # USB/built-in camera stall recovery (time-based, not read-count
        # based): a camera that stops delivering frames — macOS interrupting
        # the capture session when a display is (dis)connected, the lid
        # closing in clamshell mode, another app grabbing the device, a USB
        # hiccup — is reopened after USB_STALL_SECONDS with a short capped
        # backoff, instead of after ~2 minutes as before.
        _usb_reopen_attempts = 0
        _next_usb_reopen = 0.0
        _signal_lost = False

        while self.running:
            ret, frame = reader.read(timeout=3.0 if is_network else 1.0)

            if not ret:
                # Network stream dropped — tear down and reconnect
                if is_network:
                    # reader.stop() blocks until the reader thread has left
                    # cap.read() and released the old capture ITSELF. This is the
                    # fix for the segfault: the capture is never released while a
                    # thread is reading it, so the process no longer crashes here.
                    reader.stop()

                    # Capped linear backoff (2,4,…,30 s). Without this, an
                    # unreachable/undecodable camera reconnected in a tight loop,
                    # leaking FFmpeg threads + file descriptors until the whole
                    # backend hung. Backoff keeps it idle-cheap and recoverable.
                    reconnect_fails += 1
                    wait = min(2.0 * reconnect_fails, 30.0)
                    logger.warning(
                        f'[cam-{self.source_id}] Stream lost — reconnecting in '
                        f'{wait:.0f}s (attempt {reconnect_fails})')
                    if not self._sleep_interruptible(wait):
                        break    # stopped while waiting — exit cleanly

                    cap          = self._open_cap()
                    reader       = _FrameReader(cap, camera_id=self.source_id)
                    self._reader = reader    # stop() now targets the fresh reader
                    self.source_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                    self._last_reader_produced = 0
                    self.total_reconnects += 1
                    _log_reconnect_event(self.source_id, self.label, 'network_stream_lost', reconnect_fails)
                    if not cap.isOpened():
                        logger.error(f'[cam-{self.source_id}] Reconnect failed')
                    continue
                # USB / built-in cam. No new frame for USB_STALL_SECONDS →
                # the device has stalled: show a "signal lost" frame (not a
                # frozen picture with stale detections on it), then reopen
                # the capture itself with capped backoff (1, 2, 4, 8, 10 s).
                # Reopening also covers the Windows post-restart race where
                # the OS hasn't released the previous handle yet.
                now_s = time.time()
                stalled_for = now_s - reader.last_frame_ts
                if stalled_for < USB_STALL_SECONDS:
                    continue
                if not _signal_lost:
                    _signal_lost = True
                    logger.warning(
                        f'[cam-{self.source_id}] no frames for {stalled_for:.1f}s — '
                        f'camera stalled, reconnecting')
                    self._on_signal_lost()
                if now_s < _next_usb_reopen:
                    continue
                _usb_reopen_attempts += 1
                reader.stop(join_timeout=2.0)
                if not self.running:
                    break
                cap = self._open_cap(resolve_by_name=True)
                reader = _FrameReader(cap, camera_id=self.source_id)
                self._reader = reader
                self.source_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                self._last_reader_produced = 0
                self.total_reconnects += 1
                _log_reconnect_event(self.source_id, self.label, 'usb_stalled', _usb_reopen_attempts)
                _next_usb_reopen = time.time() + min(2.0 ** (_usb_reopen_attempts - 1), 10.0)
                if not cap.isOpened():
                    logger.warning(
                        f'[cam-{self.source_id}] USB camera unavailable — retry '
                        f'{_usb_reopen_attempts} in {_next_usb_reopen - time.time():.0f}s')
                continue

            # A decodable frame arrived → the stream is healthy again.
            reconnect_fails = 0
            if _signal_lost:
                logger.info(f'[cam-{self.source_id}] camera signal restored')
            _signal_lost = False
            _usb_reopen_attempts = 0
            _next_usb_reopen = 0.0

            # Mirror for front-facing USB webcams; not needed for phone/RTSP
            if not is_network:
                frame = cv2.flip(frame, 1)

            self._frame_count += 1
            fps_cnt           += 1
            elapsed = time.time() - t0
            if elapsed >= 1.0:
                self.fps = round(fps_cnt / elapsed, 1)
                fps_cnt  = 0
                t0       = time.time()

            # LEVEL 17: how many frames the camera delivered between this
            # read and the last one, beyond the single one just processed —
            # a real, cheap dropped-frame count (this reader deliberately
            # keeps only the latest frame; see _FrameReader's docstring).
            produced_now = reader.frames_produced
            self.dropped_frames += max(0, (produced_now - self._last_reader_produced) - 1)
            self._last_reader_produced = produced_now

            # Stash the latest raw frame for /snapshot (encoded lazily in get_raw)
            with self._lock:
                self._raw_frame = frame

            annotated = frame.copy()
            now_t = time.time()
            activity_results = []  # populated below when pose runs this tick; [] otherwise —
                                    # object detection (further down) must still work either way.

            # Presence watchdog for Daily Review's "missing" gaps — must run every
            # tick regardless of whether the face detector or pose are healthy this
            # frame, or a person whose pose/face pipeline dies never gets their
            # stale-open ActivityLog row closed at all.
            global _last_absence_scan
            if now_t - _last_absence_scan >= _ABSENCE_SCAN_INTERVAL_SECS:
                _last_absence_scan = now_t
                _scan_for_absent_persons()

            # Push to async detector
            async_detector.push(frame)

            if detector is not None:
                try:
                    result = async_detector.take()

                    if result is not None:
                        _boxes, _scores, _kpss, face_info = result
                        new_pboxes = [
                            (int(b[0]), int(b[1]), int(b[2]), int(b[3]))
                            for b in _boxes
                        ]

                        # Capture best-quality crops of unknown faces for quick-register.
                        # Each crop is scored by quality = det_confidence × size × sharpness
                        # so get_unknown_crops() returns the sharpest/largest/clearest first
                        # — works even when the person is far away.
                        if new_pboxes:
                            h_f, w_f = frame.shape[:2]
                            for _ci, (_raw_box, _info) in enumerate(zip(new_pboxes, face_info)):
                                if _info.get('status') == 'unknown':
                                    _bx1, _by1, _bx2, _by2 = _raw_box
                                    _fdim = max(_bx2 - _bx1, _by2 - _by1)
                                    if _fdim >= 32:
                                        _pad = max(15, _fdim // 5)
                                        _cx1, _cy1 = max(0, _bx1 - _pad), max(0, _by1 - _pad)
                                        _cx2, _cy2 = min(w_f, _bx2 + _pad), min(h_f, _by2 + _pad)
                                        _crop = frame[_cy1:_cy2, _cx1:_cx2]
                                        if _crop.size > 0:
                                            _ok_c, _buf_c = cv2.imencode(
                                                '.jpg', _crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
                                            if _ok_c:
                                                _conf = float(_scores[_ci]) if _ci < len(_scores) else 0.5
                                                try:
                                                    _g = cv2.cvtColor(_crop, cv2.COLOR_BGR2GRAY)
                                                    _sharp = float(cv2.Laplacian(_g, cv2.CV_64F).var())
                                                except Exception:
                                                    _sharp = 0.0
                                                # Normalise components to ~0..1 and combine.
                                                _q = _conf * min(_fdim / 160.0, 1.0) * min(_sharp / 250.0, 1.0)
                                                _jpeg = _buf_c.tobytes()
                                                self._unknown_crops.append((_q, _jpeg))
                                                _emb = _info.get('emb')
                                                if _emb is not None:
                                                    self._recent_unknown.append({
                                                        'ts': now_t, 'box': _raw_box,
                                                        'emb': _emb, 'jpeg': _jpeg,
                                                    })

                        # Feed detections into the ByteTrack-based tracker —
                        # it handles association, Kalman-smoothed motion, and
                        # (via _apply_identity) label persistence.
                        tracker.update(new_pboxes, face_info, now_t)
                    else:
                        # No new async result yet this frame — tell the
                        # tracker nothing fresh happened so its Kalman filter
                        # ages/predicts existing tracks instead of adding
                        # boxes. This replaces the old optical-flow glide.
                        tracker.update([], [], now_t)

                    for dead_id in tracker.cull(now_t):
                        self._unknown_seq_map.pop(dead_id, None)

                    # PECHAAN 2.0: Pose estimation + activity recognition (per camera)
                    face_names = {}  # pid -> name, refreshed below when skeletons are available
                    pose_enabled = get_pose_enabled(self.source_id)
                    # Rebuild this camera's worker if the user switched the live pose model.
                    if pose_enabled and self._pose_initialized:
                        try:
                            from ..config import get_pose_engine as _gpe
                            if _gpe() != self._pose_engine:
                                logger.info(f'Camera {self.source_id}: pose engine {self._pose_engine} -> {_gpe()}')
                                self._cleanup_pose()
                        except Exception:
                            pass
                    if pose_enabled and not self._pose_initialized:
                        self._init_pose()
                    if pose_enabled and self._pose_estimator and self._activity_manager:
                        try:
                            # Optionally skip pose on cameras with nobody in view
                            if not (POSE_SKIP_IF_NO_FACES and not tracker.active()):
                                self._pose_estimator.submit(frame)
                            # Get latest pose results
                            skeletons = self._pose_estimator.get()

                            if skeletons:
                                # Prepare face data for matching
                                face_boxes = [tr.box for tr in tracker.active()]
                                face_person_ids = [tr.pid for tr in tracker.active()]
                                face_names = {tr.pid: tr.name for tr in tracker.active() if tr.pid}
                                # LEVEL 8: identity confidence per pid, for the feature-fusion
                                # cycle below — Level 3's FaceTrack.sim is already exactly the
                                # value needed; built here since this is the one place
                                # tracker.active() + pid are already both in scope together.
                                self._latest_identity_sim_by_pid = {tr.pid: tr.sim for tr in tracker.active() if tr.pid}

                                # Evidence for the "phone (est.)" flag: LEVEL 6's object
                                # detector (self.live_object_detections) already associates a
                                # 'phone'-class detection with a worker_track_id — one tick
                                # stale here (its own interval is independent, same documented
                                # tolerance _run_object_detector_cycle already accepts for
                                # hand/object association). activity_classifier.py — not this
                                # orchestration code — decides what a sustained signal means.
                                phone_nearby_by_track = {
                                    o['worker_track_id']: True
                                    for o in self.live_object_detections
                                    if o.get('class_label') == 'phone' and o.get('worker_track_id') is not None
                                }

                                # Run activity classification
                                activity_results = self._activity_manager.update(
                                    skeletons, face_boxes, face_person_ids,
                                    phone_nearby_by_track=phone_nearby_by_track,
                                )
                                self._latest_person_by_track = {
                                    act['track_id']: (act.get('person_id'), face_names.get(act.get('person_id')))
                                    for act in activity_results
                                    if act.get('track_id') is not None
                                }

                                self._run_hand_object_cycle(frame, activity_results, now_t, face_names)
                                try:
                                    for h in self.live_hand_object:
                                        label = f"{h.get('side', '?')} hand · {h.get('contact_state', '?')}"
                                        self._draw_object_box(annotated, h['bbox'], label, None, _COL_HAND_OBJECT)
                                        if h.get('object_bbox'):
                                            self._draw_object_box(annotated, h['object_bbox'], 'held object', h.get('object_confidence'), _COL_HAND_OBJECT)
                                except Exception as hde:
                                    logger.debug(f'[cam-{self.source_id}] hand/object draw error: {hde!r}')

                                live_act = []
                                for act in activity_results:
                                    state = act['state']
                                    role = act['role']
                                    posture = (act.get('posture') or 'UNKNOWN').upper()
                                    long_idle = act.get('long_idle', False)
                                    working = act.get('working', state == 'working')
                                    smoking = (state == 'smoking')
                                    on_phone = (state == 'phone')
                                    move_pct = int(round(float(act.get('move_score', 0)) * 100))
                                    still_s = int(act.get('still_seconds', 0))
                                    pid = act.get('person_id')
                                    tid = act.get('track_id')
                                    pname = face_names.get(pid) or (f'Person {pid}' if pid else f'#{tid} Unknown')

                                    # verdict-coloured overlay (matches #analyze)
                                    try:
                                        if smoking:
                                            col = (0, 200, 255)
                                        elif on_phone:
                                            col = (200, 80, 220)    # purple/magenta — phone (est.)
                                        elif posture == 'LYING' or not working:
                                            col = (60, 60, 235)      # red — not working
                                        else:
                                            col = (80, 200, 60)      # green — working
                                        self._draw_skeleton(annotated, act['keypoints'], act['scores'],
                                                            act['valid'], self._skeleton_edges, color=col)
                                        bx1, by1, bx2, by2 = [int(c) for c in act['bbox']]
                                        cv2.rectangle(annotated, (bx1, by1), (bx2, by2), col, 2)
                                        if smoking:
                                            l2 = 'SMOKING? (est.)'
                                        elif on_phone:
                                            l2 = 'PHONE? (est.)'
                                        elif posture == 'LYING':
                                            l2 = 'LYING - NOT WORKING'
                                        elif working:
                                            l2 = 'WALKING' if posture == 'WALKING' else 'WORKING'
                                        else:
                                            l2 = f'NOT WORKING {still_s}s' if still_s else 'NOT WORKING'
                                        lines = [f'#{tid} {pname} - {posture}', l2, f'move {move_pct:02d}%']
                                        # Phase 3: previous tick's interaction result (this tick's
                                        # _run_interaction_cycle hasn't run yet at badge-draw time —
                                        # the same one-tick lag already accepted elsewhere for
                                        # object-detection-derived overlays in this codebase).
                                        active_tools = self._interaction_tracker.active_tool_labels(tid)
                                        if active_tools:
                                            lines.append(f'⚡ {", ".join(active_tools)}')
                                        self._draw_activity_badge(annotated, bx1, by1, bx2, lines, col)
                                    except Exception as de:
                                        logger.warning(f'[cam-{self.source_id}] activity draw error: {de!r}')

                                    live_act.append({
                                        'track_id': tid, 'name': pname, 'state': state,
                                        'raw': act.get('raw', state),
                                        'verdict': 'working' if working else 'not_working',
                                        'work_reason': act.get('work_reason', ''),
                                        'posture': posture, 'move_score': round(float(act.get('move_score', 0)), 2),
                                        'still_seconds': still_s,
                                        'confidence': round(float(act.get('confidence', 0)), 2),
                                        'long_idle': bool(long_idle), 'role': role,
                                        'identified': bool(pid), 'person_id': pid,
                                    })

                                    # Persist transitions for known people (posture stored lower-case)
                                    if pid:
                                        with _last_seen_lock:
                                            _last_seen_by_person[pid] = now_t
                                        prev_rec = self._prev_activity_states.get(pid, {})
                                        prev_state = prev_rec.get('state')
                                        self._log_activity_transition(
                                            pid, pname, role, act['raw'], state, act['confidence'],
                                            self.label, posture=posture.lower(), long_idle=long_idle,
                                            prev_state=prev_state,
                                            prev_posture=prev_rec.get('posture'),
                                            prev_long_idle=prev_rec.get('long_idle', False),
                                        )
                                        self._prev_activity_states[pid] = {
                                            'state': state, 'posture': posture.lower(), 'long_idle': long_idle
                                        }
                                        # Daily-Review filmstrip: periodic (or on-transition) person crop
                                        if ACTIVITY_SNAPSHOT_ENABLED:
                                            due = (now_t - self._last_activity_snap.get(pid, 0.0)) >= ACTIVITY_SNAPSHOT_INTERVAL
                                            on_tr = ACTIVITY_SNAPSHOT_ON_TRANSITION and prev_state and prev_state != state
                                            if due or on_tr:
                                                self._last_activity_snap[pid] = now_t
                                                try:
                                                    self._save_activity_snapshot(
                                                        pid, annotated, act['bbox'],
                                                        'not_working' if not working else ('smoking' if smoking else 'working'),
                                                        posture.lower(),
                                                    )
                                                except Exception as se:
                                                    logger.debug(f'[cam-{self.source_id}] activity snap: {se!r}')

                                # bottom-left HUD summary (matches #analyze)
                                try:
                                    w_n = sum(1 for a in live_act if a['verdict'] == 'working')
                                    nw_n = len(live_act) - w_n
                                    ly_n = sum(1 for a in live_act if a['posture'] == 'LYING')
                                    hud = f'working {w_n} | not working {nw_n} | lying {ly_n}'
                                    fh, fw = annotated.shape[:2]
                                    (tw, th), _ = cv2.getTextSize(hud, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
                                    ov = annotated.copy()
                                    cv2.rectangle(ov, (12, fh - th - 20), (24 + tw, fh - 8), (18, 20, 26), -1)
                                    cv2.addWeighted(ov, 0.55, annotated, 0.45, 0, annotated)
                                    cv2.putText(annotated, hud, (18, fh - 16),
                                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (235, 235, 245), 1, cv2.LINE_AA)
                                except Exception:
                                    pass

                                self.live_activity = live_act
                            else:
                                self.live_activity = []

                        except Exception as e:
                            logger.warning(f'[cam-{self.source_id}] pose pipeline error: {e!r}')
                    elif not pose_enabled and self._pose_initialized:
                        # Pose was disabled at runtime - clean up
                        self._cleanup_pose()
                        self.live_activity = []

                    self._run_station_context_cycle(activity_results, now_t)
                    self._run_handoff_cycle(frame, activity_results, now_t)
                    self._run_feature_fusion_cycle(activity_results, now_t)
                    self._run_factory_state_cycle(now_t)
                    self._run_factory_state_smoothing_cycle(now_t)
                    self._run_analytics_cycle(now_t)

                    # Draw from the tracker + publish live state.
                    active = tracker.active()
                    self.faces_detected = len(active)
                    live = []
                    for tr in active:
                        x1, y1, x2, y2 = tr.box
                        is_arch = tr.pid in _archived_cache
                        seq = None
                        if tr.status == 'unknown':
                            if tr.track_id not in self._unknown_seq_map:
                                self._unknown_seq_counter += 1
                                self._unknown_seq_map[tr.track_id] = self._unknown_seq_counter
                            seq = self._unknown_seq_map[tr.track_id]
                        self._draw(annotated, x1, y1, x2, y2,
                                   tr.name, tr.sim, tr.status, archived=is_arch,
                                   unknown_seq=seq)
                        if tr.status == 'unknown':
                            live.append({'name': 'UNKNOWN', 'unknown_seq': seq,
                                         'status': 'unknown',
                                         'sim': 0.0, 'person_type': None, 'archived': False,
                                         'box': [int(x1), int(y1), int(x2), int(y2)]})
                        else:
                            live.append({'name': tr.name, 'status': tr.status,
                                         'sim': round(float(tr.sim or 0), 4),
                                         'person_type': tr.person_type,
                                         'archived': is_arch})
                    self.live_faces = live

                except Exception as exc:
                    logger.debug(f'[cam-{self.source_id}] process: {exc}')

            # LEVEL 6 fix: object detection must never depend on the FACE
            # detector's health (it used to live nested inside `if detector is
            # not None:` above — a `detector`-init failure, or any unrelated
            # exception earlier in that block, silently skipped it too, even
            # though it needs only the raw frame). Runs every tick, on its own,
            # with whatever worker association `activity_results` from this
            # tick's pose pass happens to offer (possibly none — that's an
            # already-accepted degradation, not a new one).
            try:
                self._run_object_detector_cycle(frame, activity_results, now_t)
                for o in self.live_object_detections:
                    named = o.get('matched_name')
                    label = named or o.get('class_label', 'object')
                    # Phase C: tag the burned-in box with which model(s)
                    # produced it — always shown, not just when 2+ models
                    # are active, so the label's shape doesn't change
                    # depending on how many backends happen to be toggled on.
                    model_tag = '+'.join(_DETECTOR_SHORT_NAME.get(b, b) for b in (o.get('detected_by') or []))
                    if model_tag:
                        label = f'{label} [{model_tag}]'
                    color = _COL_NAMED_OBJECT if named else _COL_OBJECT
                    self._draw_object_box(annotated, o['bbox'], label, o.get('confidence'), color)
            except Exception as ode:
                logger.debug(f'[cam-{self.source_id}] object detection cycle error: {ode!r}')

            # MediaPipe Hand / Holistic Landmarker (Settings → Pipeline).
            # Full-frame, independent of face/pose health like object detection.
            try:
                self._run_mp_landmark_cycle(frame, now_t)
                if self._mp_holistic:
                    mp_landmarks.draw_holistic(annotated, self._mp_holistic)
                if self._mp_hands:
                    mp_landmarks.draw_hands(annotated, self._mp_hands)
            except Exception as mpe:
                logger.debug(f'[cam-{self.source_id}] mediapipe landmark cycle error: {mpe!r}')

            # Phase 3: runs after object detection so it sees this tick's
            # freshest live_object_detections (see _run_interaction_cycle's
            # own docstring for the accepted one-tick staleness on the
            # station-context side).
            self._run_interaction_cycle(now_t)
            # Annotate this tick's live_activity (already finalized above,
            # before the interaction tracker had run) with the result —
            # additive fields only, so anything already reading
            # live_activity/`/stream/status` for name/state/posture is
            # unaffected. Powers the Live Feed person badge.
            for act in self.live_activity:
                tid = act.get('track_id')
                tools = self._interaction_tracker.active_tool_labels(tid) if tid is not None else []
                act['interacting'] = bool(tools)
                act['interacting_tools'] = tools

            # Phase 4: runs after the interaction cycle above so it reads
            # the freshest available InteractionTracker state.
            self._run_work_zone_state_cycle(now_t)

            ok, buf = cv2.imencode('.jpg', annotated, [cv2.IMWRITE_JPEG_QUALITY, 82])
            if ok:
                with self._lock:
                    self._annotated.append(buf.tobytes())

        # The reader owns and releases its capture — single-threaded, crash-free.
        reader.stop()
        self._reader = None
        # Previously leaked: each Stop/Start left this camera's face-detection
        # thread polling forever.
        async_detector.stop()
        self._stop_mp_worker()
        # Tear down this camera's pose worker so its thread dies with the camera.
        self._cleanup_pose()
        with self._lock:
            self._annotated.clear()
            self._raw_frame = None

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Sleep in small slices, returning False early if the source is stopped
        (so a 30 s reconnect backoff never delays shutdown)."""
        end = time.time() + seconds
        while self.running and time.time() < end:
            time.sleep(min(0.25, end - time.time()))
        return self.running

    def _resolve_usb_index(self) -> None:
        """macOS renumbers AVFoundation devices when cameras appear or
        disappear (an iPhone via Continuity Camera, a display with a built-in
        camera, a USB webcam) — index 0 may no longer be the camera this
        source was added as. If this source's label matches exactly one
        currently listed device, re-point self.url at that device's index."""
        if sys.platform != 'darwin' or not isinstance(self.url, int):
            return
        try:
            names = _macos_camera_names()
        except Exception:
            return
        wanted = _clean_device_name((self.label or '').strip())
        matches = [i for i, n in enumerate(names) if n == wanted]
        if len(matches) == 1 and matches[0] != self.url:
            logger.info(f'[cam-{self.source_id}] "{self.label}" moved from device '
                        f'{self.url} to {matches[0]} — following it')
            self.url = matches[0]

    def _open_cap(self, resolve_by_name: bool = False) -> cv2.VideoCapture:
        if resolve_by_name:
            self._resolve_usb_index()
        cap = _open_capture(self.url)
        if not cap.isOpened():
            logger.error(f'[cam-{self.source_id}] Cannot open: {self.url}')
            return cap
        # Minimize OS-level buffer depth
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        # For USB webcams: request MJPEG codec, higher resolution and 60 fps.
        # MJPG must be set before the resolution so the driver can deliver the
        # larger frame at speed (raw YUV often can't sustain 720p+ over USB).
        # Higher capture resolution puts more pixels on a face → it stays
        # recognisable from further away.
        if isinstance(self.url, int):
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
            if CAMERA_CAPTURE_WIDTH > 0 and CAMERA_CAPTURE_HEIGHT > 0:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH,  CAMERA_CAPTURE_WIDTH)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_CAPTURE_HEIGHT)
            cap.set(cv2.CAP_PROP_FPS, 60)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            logger.info(f'[cam-{self.source_id}] capture resolution: {w}x{h}')
        return cap

    # ── Drawing ───────────────────────────────────────────────────────────────

    @staticmethod
    def _draw(frame, x1, y1, x2, y2, name, sim, status, archived=False, unknown_seq=None):
        if archived and status in ('known', 'uncertain'):
            # Archived personnel are still recognised but flagged in orange.
            color = _COL_ARCHIVED
            label = f'{name} (ARCHIVED)'
        elif status == 'known':
            color = _COL_KNOWN
            label = f'{name} ({sim:.2f})'
        elif status == 'uncertain':
            color = _COL_UNCERTAIN
            label = f'? {name} ({sim:.2f})'
        else:
            color = _COL_UNKNOWN
            label = f'#{unknown_seq} UNKNOWN' if unknown_seq else 'UNKNOWN'

        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

        font, scale, thick = cv2.FONT_HERSHEY_SIMPLEX, 0.65, 2
        (tw, th), bl = cv2.getTextSize(label, font, scale, thick)
        pad = 5
        ly  = y1 - th - bl - pad * 2 if y1 > th + bl + pad * 2 + 4 else y2 + 2
        cv2.rectangle(frame, (x1, ly), (x1 + tw + pad * 2, ly + th + bl + pad * 2), color, -1)
        cv2.putText(frame, label, (x1 + pad, ly + th + pad),
                    font, scale, (255, 255, 255), thick, cv2.LINE_AA)

        # Quality indicator dot
        if status == 'known' and sim >= 0.80:
            dot = (0, 220, 0)
        elif status in ('known', 'uncertain') and sim >= 0.68:
            dot = (0, 200, 200)
        else:
            dot = (0, 0, 220)
        cv2.circle(frame, (x2 - 8, y1 + 8), 5, dot, -1)

    @staticmethod
    def _draw_skeleton(frame, keypoints, scores, valid, edges, conf_thresh=0.3, color=None):
        """Draw COCO-17 skeleton on frame. `color` (BGR) tints the bones to match
        the working/not-working verdict; joints stay white-cored for contrast."""
        edge_color = color if color is not None else (255, 128, 0)
        for i, j in edges:
            if valid[i] and valid[j] and scores[i] > conf_thresh and scores[j] > conf_thresh:
                pt1 = (int(keypoints[i][0]), int(keypoints[i][1]))
                pt2 = (int(keypoints[j][0]), int(keypoints[j][1]))
                cv2.line(frame, pt1, pt2, edge_color, 2, cv2.LINE_AA)
        for i in range(len(keypoints)):
            if valid[i] and scores[i] > conf_thresh:
                pt = (int(keypoints[i][0]), int(keypoints[i][1]))
                cv2.circle(frame, pt, 3, (255, 255, 255), -1, cv2.LINE_AA)
                cv2.circle(frame, pt, 2, edge_color, -1, cv2.LINE_AA)

    @staticmethod
    def _draw_object_box(frame, bbox, label, confidence, color):
        """Draws one industrial-object / hand-object detection box —
        mirrors _draw()'s label-bar style but simpler (no quality dot,
        no archived/known/uncertain states). Previously these detections
        (LEVEL 4/6) were computed every tick but never actually drawn
        onto the live feed — only exposed via a separate JSON endpoint
        nothing on the Live Feed page ever queried. This is the fix."""
        x1, y1, x2, y2 = [int(c) for c in bbox]
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        text = f'{label} {confidence:.2f}' if confidence is not None else label
        font, scale, thick = cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1
        (tw, th), bl = cv2.getTextSize(text, font, scale, thick)
        pad = 4
        ly = max(0, y1 - th - bl - pad * 2)
        cv2.rectangle(frame, (x1, ly), (x1 + tw + pad * 2, ly + th + bl + pad * 2), color, -1)
        cv2.putText(frame, text, (x1 + pad, ly + th + pad),
                    font, scale, (255, 255, 255), thick, cv2.LINE_AA)

    @staticmethod
    def _draw_activity_badge(frame, x1, y1, x2, lines, color):
        """Multi-line translucent activity badge above a person box (#analyze style)."""
        font = cv2.FONT_HERSHEY_SIMPLEX
        fs = 0.44
        line_h = 16
        pad = 5
        bw = max(130, max(cv2.getTextSize(t, font, fs, 1)[0][0] for t in lines) + pad * 2)
        bh = len(lines) * line_h + pad * 2
        fh, fw = frame.shape[:2]
        by1 = y1 - bh - 2 if y1 - bh > 4 else y1 + 4
        bx1 = min(max(0, x1), fw - bw - 2)
        by2 = by1 + bh
        ov = frame.copy()
        cv2.rectangle(ov, (bx1, by1), (bx1 + bw, by2), (20, 24, 30), -1)
        cv2.addWeighted(ov, 0.72, frame, 0.28, 0, frame)
        cv2.rectangle(frame, (bx1, by1), (bx1 + bw, by2), color, 1)
        ty = by1 + pad + 11
        for k, t in enumerate(lines):
            c = color if k == 1 else (240, 240, 245)
            cv2.putText(frame, t, (bx1 + pad, ty), font, fs, c, 1, cv2.LINE_AA)
            ty += line_h

    def _save_activity_snapshot(self, person_id, annotated, bbox, verdict, posture):
        """Crop the person (skeleton + badge already drawn) and store a small JPEG
        + an activity_snapshots row for the Daily-Review filmstrip.

        `taken_at` is stored in naive UTC — the same convention
        `ActivityLog.started_at` already uses (`_log_activity_transition`'s
        own `datetime.datetime.utcnow()`). This used to store naive LOCAL
        time instead (`datetime.datetime.now()`), while
        `activity.py`'s `_day_bounds()`/`daily_snapshots()` query it against
        UTC day boundaries — a real ~5.5h (IST) offset bug that silently
        hid every snapshot from the Daily Review filmstrip. `day`/the
        on-disk filename still use LOCAL time (human-readable grouping),
        just no longer the column FastAPI actually queries by range."""
        h, w = annotated.shape[:2]
        x1, y1, x2, y2 = [int(c) for c in bbox]
        mx = int((x2 - x1) * 0.14) + 6
        my = int((y2 - y1) * 0.14) + 6
        cx1, cy1 = max(0, x1 - mx), max(0, y1 - my)
        cx2, cy2 = min(w, x2 + mx), min(h, y2 + my)
        if cx2 - cx1 < 24 or cy2 - cy1 < 40:
            return
        crop = annotated[cy1:cy2, cx1:cx2]
        if crop.size == 0:
            return
        if crop.shape[1] > ACTIVITY_SNAPSHOT_MAX_WIDTH:
            s = ACTIVITY_SNAPSHOT_MAX_WIDTH / float(crop.shape[1])
            crop = cv2.resize(crop, (ACTIVITY_SNAPSHOT_MAX_WIDTH, int(crop.shape[0] * s)))
        ok, buf = cv2.imencode('.jpg', crop, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if not ok:
            return
        now_utc = datetime.datetime.utcnow()
        now_local = now_utc + datetime.timedelta(minutes=_activity_tz_offset_minutes())
        day = now_local.strftime('%Y-%m-%d')
        rel_dir = f'activity_snapshots/{person_id}/{day}'
        abs_dir = STORAGE_DIR / rel_dir
        abs_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{now_local.strftime('%H%M%S')}_{int(now_local.microsecond/1000):03d}_cam{self.source_id}.jpg"
        (abs_dir / fname).write_bytes(buf.tobytes())
        rel_path = f'{rel_dir}/{fname}'
        try:
            from ..database import SessionLocal
            from ..models import ActivitySnapshot
            db = SessionLocal()
            try:
                db.add(ActivitySnapshot(
                    person_id=person_id, day=day, taken_at=now_utc,
                    verdict=verdict, posture=posture, camera_source=self.label,
                    path=rel_path,
                ))
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.debug(f'activity_snapshot db insert: {e!r}')

    def _log_activity_transition(self, person_id, person_name, role, activity, state,
                                  confidence, camera_source, posture="unclear", long_idle=False,
                                  prev_state=None, prev_posture=None, prev_long_idle=False):
        """Log activity state transition to database (transition-only logging)."""
        # Determine if a meaningful transition occurred. `_scan_for_absent_persons`
        # may have just force-closed this person's previously-open row after a
        # >2min absence — in that case a fresh row must open even if they've
        # resumed the exact same state, or the closed row would never get a
        # successor and Daily Review would show a hole where the ongoing
        # activity should be.
        with _last_seen_lock:
            forced_reopen = person_id in _force_new_row_for_person
            if forced_reopen:
                _force_new_row_for_person.discard(person_id)
        state_changed = (state != prev_state) or forced_reopen
        posture_changed = (posture != prev_posture and state == "idle")
        long_idle_flipped = (bool(long_idle) != bool(prev_long_idle) and state == "idle")

        if not state_changed and not posture_changed and not long_idle_flipped:
            return  # No transition
            
        now = datetime.datetime.utcnow()
        try:
            from ..database import SessionLocal
            from ..models import ActivityLog
            db = SessionLocal()
            try:
                # Find open activity log for this person
                prev_log = db.query(ActivityLog).filter(
                    ActivityLog.person_id == person_id,
                    ActivityLog.ended_at.is_(None)
                ).order_by(ActivityLog.started_at.desc()).first()
                
                # If only long_idle flag flipped or posture refined on an ongoing idle log, update in-place
                if not state_changed and prev_log and prev_log.state == "idle":
                    prev_log.long_idle = 1 if long_idle else 0
                    if posture != "unclear":
                        prev_log.posture = posture
                    db.commit()
                    return
                
                # State changed or posture changed across categories: close prior log and create fresh
                if prev_log:
                    prev_log.ended_at = now
                
                log = ActivityLog(
                    person_id=person_id,
                    person_name=person_name,
                    role=role,
                    activity=activity,
                    state=state,
                    posture=posture,
                    long_idle=1 if long_idle else 0,
                    confidence=confidence,
                    camera_source=camera_source,
                    started_at=now,
                    ended_at=None,
                )
                db.add(log)
                db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.error(f'Activity log error: {e}')

    @staticmethod
    def _bkey(x1, y1, x2, y2) -> str:
        return f'{(x1 + x2) // 20}_{(y1 + y2) // 20}'

    @staticmethod
    def _load_detector():
        try:
            return FaceDetector()
        except Exception as e:
            logger.warning(f'FaceDetector unavailable: {e}')
            return None

    @staticmethod
    def _load_recognizer():
        try:
            return get_recognizer()
        except Exception as e:
            logger.warning(f'Recognizer unavailable: {e}')
            return None


# ── Camera discovery background thread ────────────────────────────────────────

class _CameraDiscovery:
    """
    Background thread that polls _scan_usb_devices() every 8 seconds and
    pushes camera_discovered / camera_removed events onto the manager's
    event queue.
    """

    def __init__(self, manager: 'CameraManager'):
        self._manager   = manager
        self._previous  = []
        self._running   = True
        self._thread    = threading.Thread(target=self._run, daemon=True,
                                           name='camera-discovery')
        self._thread.start()

    def stop(self):
        self._running = False

    def _run(self):
        time.sleep(2)  # initial delay so the system settles
        while self._running:
            time.sleep(8)
            try:
                current = _scan_usb_devices()
            except Exception:
                continue

            prev_indices = {d['index'] for d in self._previous}
            curr_indices = {d['index'] for d in current}

            # Newly appeared cameras
            for d in current:
                if d['index'] not in prev_indices:
                    try:
                        self._manager._event_queue.put_nowait({
                            'type':  'camera_discovered',
                            'index': d['index'],
                            'name':  d['name'],
                        })
                    except _queue.Full:
                        pass

            # Removed cameras — drop the source(s) whose configured USB index is
            # exactly the unplugged device (match on source value, not id, so we
            # never remove an unrelated camera that happens to share the id).
            for d in self._previous:
                if d['index'] not in curr_indices:
                    for sid, cfg in list(self._manager._config.items()):
                        if cfg.get('source') == d['index']:
                            self._manager.remove_source(sid)
                    try:
                        self._manager._event_queue.put_nowait({
                            'type':  'camera_removed',
                            'index': d['index'],
                            'name':  d['name'],
                        })
                    except _queue.Full:
                        pass

            self._previous = current


# ── CameraManager ─────────────────────────────────────────────────────────────

class CameraManager:
    def __init__(self):
        self._sources:     dict[int, CameraSource] = {}
        # Persisted config keyed by id: {id, source, label, enabled}. Mirrors
        # instance/cameras.json so cameras survive a restart and auto-start.
        self._config:      dict[int, dict] = {}
        self._init_lock    = threading.Lock()
        self._ready        = False
        # Low-frequency notification bus (camera hotplug + suspect alerts),
        # drained by the /cameras/events SSE endpoint. Bounded so a producer
        # never blocks if nobody's listening; producers use put_nowait and
        # drop-on-full rather than blocking put().
        self._event_queue  = _queue.Queue(maxsize=200)

    def ensure_ready(self):
        with self._init_lock:
            if self._ready:
                return
            _start_log_worker()
            refresh_embeddings()

            from .camera_store import load_cameras, save_cameras
            cams = load_cameras()
            if not cams:
                # First run / no config yet — seed from static config, then persist
                # so subsequent edits & restarts are remembered.
                cams = [{
                    'id': 0,
                    'source': CAMERA_INDEX,
                    'label': _get_video_device_name(CAMERA_INDEX),
                    'enabled': True,
                }]
                for i, url in enumerate(CCTV_RTSP_URLS, start=1):
                    cams.append({'id': i, 'source': url, 'label': f'CCTV {i}', 'enabled': True})
                save_cameras(cams)

            # Drop entries that share a source (a stale config from before
            # duplicate-add was blocked) — keep the first of each source.
            seen_sources: set[str] = set()
            deduped = []
            for cam in cams:
                key = str(cam['source'])
                if key in seen_sources:
                    continue
                seen_sources.add(key)
                deduped.append(cam)
            if len(deduped) != len(cams):
                save_cameras(deduped)
            cams = deduped

            # Assign a stable display position to any entry missing one, then
            # add cameras in that order so the grid reflects the saved sequence.
            changed = False
            for idx, cam in enumerate(cams):
                if 'position' not in cam:
                    cam['position'] = idx
                    changed = True
            cams.sort(key=lambda c: c.get('position', 0))
            if changed:
                save_cameras(cams)

            for cam in cams:
                self._config[cam['id']] = dict(cam)
                self._add(cam['id'], cam['source'], cam['label'], autostart=cam['enabled'])

            self._discovery = _CameraDiscovery(self)
            self._ready = True

    def _persist(self):
        from .camera_store import save_cameras
        save_cameras(list(self._config.values()))

    def _add(self, sid, url, label, autostart=True):
        src = CameraSource(sid, url, label)
        if autostart:
            src.start()
        self._sources[sid] = src
        logger.info(f'Camera {"started" if autostart else "registered"}: {label} → {url}')

    def get_annotated(self, camera_id: int = 0) -> bytes | None:
        src = self._sources.get(camera_id)
        return src.get_annotated() if src else None

    def get_raw(self, camera_id: int = 0) -> bytes | None:
        src = self._sources.get(camera_id)
        return src.get_raw() if src else None

    def status(self) -> dict:
        primary     = self._sources.get(0)
        total_faces = sum(s.faces_detected for s in self._sources.values())
        live_faces  = []
        live_activity = []
        live_objects = []
        live_hands = []
        live_holistic = []
        # Phase L: which station(s) currently have at least one worker
        # inside them, right now — derived from live_station_context (LEVEL
        # 7, already computed every tick by _run_station_context_cycle, but
        # never surfaced past this class until now). Station ids are the
        # Station table's own primary key, unique across every camera, so a
        # flat set (not grouped per camera) is all the Live Feed overlay
        # needs to color a zone green.
        occupied_station_ids = set()
        # Zone Work State card rework: per-configured-zone occupant/nearby
        # breakdown by NAME, not just an aggregate WORKING/IDLE/WAITING
        # duration with no zone identity at all. Seeded from every
        # configured station (so an empty zone still shows up), then
        # filled in per camera below by joining live_station_context
        # (worker_track_id, station_id/nearest_station_id, distance,
        # dwell) with live_activity (track_id -> person name/id) on
        # track_id — both are computed in the same tick, same camera.
        from ..config import ZONE_NEARBY_MAX_DISTANCE
        zones_by_id = {
            s['id']: {
                'id': s['id'], 'name': s['name'], 'camera_id': s.get('camera_id'),
                'occupants': [], 'nearby': [],
            }
            for s in get_cached_stations()
        }
        for sid, src in self._sources.items():
            for f in src.live_faces:
                live_faces.append({**f, 'camera': src.label, 'camera_id': sid})
            for a in getattr(src, 'live_activity', []):
                live_activity.append({**a, 'camera': src.label, 'camera_id': sid})
            # Ad-hoc: object detections were computed every tick since
            # LEVEL 6 but never surfaced here — the Live Feed page had no
            # way to show them (only a burned-in box, no queryable list
            # for naming/UI). 'person' is filtered out: this app already
            # has dedicated, better person-tracking (face + pose +
            # ByteTrack) — the generic object detector's own 'person'
            # class is pure redundant noise here, not a useful object.
            for o in getattr(src, 'live_object_detections', []):
                if o.get('class_label') == 'person':
                    continue
                live_objects.append({**o, 'camera': src.label, 'camera_id': sid})
            for hd in getattr(src, 'live_hands', []) or []:
                live_hands.append({**hd, 'camera': src.label, 'camera_id': sid})
            holo = getattr(src, 'live_holistic', None)
            if holo and holo.get('present'):
                live_holistic.append({**holo, 'camera': src.label, 'camera_id': sid})

            activity_by_track = {
                a.get('track_id'): a for a in getattr(src, 'live_activity', []) if a.get('track_id') is not None
            }
            for c in getattr(src, 'live_station_context', []):
                station_id = c.get('station_id')
                if station_id is not None:
                    occupied_station_ids.add(station_id)
                act = activity_by_track.get(c.get('worker_track_id'), {})
                who = {
                    'worker_track_id': c.get('worker_track_id'),
                    'person_id': act.get('person_id'),
                    'person_name': act.get('name'),
                    'identified': bool(act.get('identified')),
                    'state': act.get('verdict'),
                    'posture': act.get('posture'),
                    'camera_id': sid,
                    'camera': src.label,
                }
                if station_id is not None and station_id in zones_by_id:
                    who['dwell_seconds'] = c.get('dwell_seconds')
                    zones_by_id[station_id]['occupants'].append(who)
                else:
                    nearest_id = c.get('nearest_station_id')
                    dist = c.get('distance_to_nearest_station')
                    if nearest_id is not None and nearest_id in zones_by_id and dist is not None and dist <= ZONE_NEARBY_MAX_DISTANCE:
                        who['distance'] = dist
                        zones_by_id[nearest_id]['nearby'].append(who)

        # Report the *real* active execution provider and threshold rather than
        # static config, so Super-Admin sees whether the GPU is actually in use.
        from . import face_engine
        from ..config import get_threshold
        try:
            from .runtime_service import get_runtime_manager
            provider_label = get_runtime_manager().active_provider_label()
        except Exception:
            provider_label = 'CPU'

        return {
            'fps':            primary.fps if primary else 0.0,
            'faces_detected': total_faces,
            'active_sources': len(self._sources),
            'model':          loaded_model_name(),
            'threshold':      get_threshold(),
            'cuda':           face_engine.using_gpu(),
            'provider':       provider_label,
            'live_faces':     live_faces,
            'live_activity':  live_activity,
            'live_objects':   live_objects,
            'pose_enabled':   get_pose_enabled(),
            'object_detector_enabled': get_object_detector_enabled(),
            'live_hands':     live_hands,
            'live_holistic':  live_holistic,
            'mp_hand_enabled': get_mp_hand_enabled(),
            'mp_holistic_enabled': get_mp_holistic_enabled(),
            'occupied_station_ids': sorted(occupied_station_ids),
            'zones': list(zones_by_id.values()),
        }

    def _position(self, sid: int) -> int:
        # Fall back to the id so cameras without a stored position stay stable.
        return self._config.get(sid, {}).get('position', sid)

    def list_cameras(self) -> list:
        items = [
            {
                'id':    sid,
                'label': src.label,
                'source': self._config.get(sid, {}).get('source', src.url),
                'active': src.running,
                'state': 'active' if src.running else 'stopped',
                'position': self._position(sid),
                'camera_type': self._config.get(sid, {}).get('camera_type', 'both'),
            }
            for sid, src in self._sources.items()
        ]
        items.sort(key=lambda c: (c['position'], c['id']))
        return items

    def telemetry(self) -> list:
        """LEVEL 17/18: per-camera telemetry for the System Info page —
        source_fps (the camera's own reported rate), effective_fps
        (self.fps — the inference loop's actual processing rate),
        dropped_frames (real, cumulative), queue_depth, and
        total_reconnects (LEVEL 18 — a durable per-event audit trail also
        exists, see CameraReconnectEvent). This architecture deliberately
        keeps only the single latest frame (see _FrameReader's docstring)
        rather than a real multi-item queue, so queue_depth is honestly
        always 0/1, not a fabricated backlog count."""
        items = [
            {
                'id': sid,
                'label': src.label,
                'running': src.running,
                'source_fps': src.source_fps,
                'effective_fps': src.fps,
                'dropped_frames': src.dropped_frames,
                'queue_depth': 1 if src.running else 0,
                'total_reconnects': src.total_reconnects,
            }
            for sid, src in self._sources.items()
        ]
        items.sort(key=lambda c: c['id'])
        return items

    def reorder(self, order_ids: list) -> list:
        """Set camera display order from a list of ids (first = top of grid).
        Ids not in the list keep their relative order after the listed ones."""
        with self._init_lock:
            known = list(self._sources.keys())
            seen, ordered = set(), []
            for cid in order_ids:
                try:
                    cid = int(cid)
                except (ValueError, TypeError):
                    continue
                if cid in self._sources and cid not in seen:
                    ordered.append(cid); seen.add(cid)
            # Append any cameras the caller didn't mention, preserving current order.
            for cid in sorted(known, key=self._position):
                if cid not in seen:
                    ordered.append(cid)
            for pos, cid in enumerate(ordered):
                if cid in self._config:
                    self._config[cid]['position'] = pos
                else:
                    self._config[cid] = {'id': cid, 'position': pos}
            self._persist()
        return self.list_cameras()

    def update_source(self, camera_id: int, label: str = None, camera_type: str = None) -> dict | None:
        """Update camera metadata (label, camera_type). Returns updated config or None."""
        cfg = self._config.get(camera_id)
        if cfg is None:
            return None
        if label is not None:
            cfg['label'] = str(label)
            src = self._sources.get(camera_id)
            if src:
                src.label = str(label)
        if camera_type is not None:
            from .camera_store import VALID_CAMERA_TYPES
            if camera_type in VALID_CAMERA_TYPES:
                cfg['camera_type'] = camera_type
        self._persist()
        return {
            'id': cfg['id'],
            'label': cfg['label'],
            'source': cfg['source'],
            'camera_type': cfg.get('camera_type', 'both'),
        }

    def add_source(self, url, label: str, camera_type: str = 'both') -> int:
        """Add a new camera source at runtime. Returns the source_id.

        If a camera with the same source already exists it is returned as-is
        rather than added again — prevents duplicate USB indices / URLs (a
        second open of the same /dev/videoN fails anyway).
        """
        from .camera_store import VALID_CAMERA_TYPES
        ct = camera_type if camera_type in VALID_CAMERA_TYPES else 'both'
        with self._init_lock:
            for sid, cfg in self._config.items():
                if str(cfg.get('source')) == str(url):
                    return sid
            next_id = max([*self._sources.keys(), *self._config.keys()], default=-1) + 1
            self._config[next_id] = {
                'id': next_id, 'source': url, 'label': label, 'enabled': True,
                'camera_type': ct,
            }
            self._add(next_id, url, label)
            self._persist()
            return next_id

    def remove_source(self, camera_id: int):
        """Stop and remove a camera source by id."""
        src = self._sources.pop(camera_id, None)
        if src:
            src.stop()
            logger.info(f'Camera {camera_id} removed')
        if self._config.pop(camera_id, None) is not None:
            self._persist()

    def refresh(self):
        """Force-reload embeddings after a registration / deletion."""
        refresh_embeddings()

    def stop_source(self, camera_id: int):
        src = self._sources.get(camera_id)
        if src:
            src.stop()
            logger.info(f'Camera {camera_id} stopped by user')
        if camera_id in self._config:
            self._config[camera_id]['enabled'] = False
            self._persist()

    def start_source(self, camera_id: int):
        src = self._sources.get(camera_id)
        if src and not src.running:
            # Replace with a fresh CameraSource instead of reusing the stopped one.
            # Reusing the same object causes the old background thread (still winding
            # down its reader.read timeout) to see running=True again and continue
            # looping with a released cap, which blocks the new thread's frames.
            new_src = CameraSource(src.source_id, src.url, src.label)
            self._sources[camera_id] = new_src
            new_src.start()
            logger.info(f'Camera {camera_id} restarted by user')
        if camera_id in self._config:
            self._config[camera_id]['enabled'] = True
            self._persist()

    def stop_all(self):
        """Stop every camera source and release hardware — called on server shutdown."""
        for src in list(self._sources.values()):
            src.stop()
        self._sources.clear()
        try:
            self._discovery.stop()
        except Exception:
            pass
        logger.info('All cameras stopped and released')

    def scan_usb(self) -> list[dict]:
        """Return list of discovered USB camera devices."""
        return _scan_usb_devices()

    def get_unknown_crops(self, camera_id: int, max_count: int = 12) -> list:
        """Get buffered unknown face crop images from a camera source."""
        src = self._sources.get(camera_id)
        return src.get_unknown_crops(max_count) if src else []

    def crop_face(self, camera_id: int, box) -> bytes | None:
        """Crop the live frame of a camera at the given box (the clicked face)."""
        src = self._sources.get(camera_id)
        return src.crop_face(box) if src else None

    def gather_unknown_embeddings(self, camera_id: int, box=None, anchor=None,
                                  thr: float = 0.45, max_n: int = 12) -> list:
        """Recent live embeddings of the clicked unknown person from a camera."""
        src = self._sources.get(camera_id)
        return src.gather_unknown_embeddings(box, anchor, thr, max_n) if src else []

    def latest_unknown_anchor(self, camera_id: int, box):
        """Best-overlap recent unknown embedding for a clicked live-face box."""
        src = self._sources.get(camera_id)
        return src.latest_unknown_anchor(box) if src else None

    def get_event_queue(self) -> _queue.Queue:
        """Return the event queue for SSE camera discovery events."""
        return self._event_queue


def prune_activity_snapshots(days: int | None = None) -> int:
    """Delete Daily-Review activity snapshots (rows + files) older than N days."""
    cutoff_days = days if days is not None else ACTIVITY_SNAPSHOT_RETENTION_DAYS
    cutoff = datetime.datetime.now() - datetime.timedelta(days=max(1, cutoff_days))
    removed = 0
    try:
        from ..database import SessionLocal
        from ..models import ActivitySnapshot
        db = SessionLocal()
        try:
            old = db.query(ActivitySnapshot).filter(ActivitySnapshot.taken_at < cutoff).all()
            for row in old:
                try:
                    (STORAGE_DIR / row.path).unlink(missing_ok=True)
                except Exception:
                    pass
                db.delete(row)
                removed += 1
            db.commit()
        finally:
            db.close()
    except Exception as e:
        logger.warning(f'prune_activity_snapshots: {e!r}')
    # sweep empty day folders
    try:
        base = STORAGE_DIR / 'activity_snapshots'
        if base.is_dir():
            for pdir in base.iterdir():
                for ddir in (pdir.iterdir() if pdir.is_dir() else []):
                    try:
                        if ddir.is_dir() and not any(ddir.iterdir()):
                            ddir.rmdir()
                    except Exception:
                        pass
    except Exception:
        pass
    if removed:
        logger.info(f'Pruned {removed} activity snapshots older than {cutoff_days}d')
    return removed


# ── Singleton ─────────────────────────────────────────────────────────────────

_manager:  CameraManager | None = None
_mgr_lock = threading.Lock()


def get_camera_manager() -> CameraManager:
    global _manager
    if _manager is None:
        with _mgr_lock:
            if _manager is None:
                _manager = CameraManager()
    _manager.ensure_ready()
    return _manager

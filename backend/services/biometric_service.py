"""
biometric_service.py — the FingerprintAdapter abstraction the Check
In/Check Out feature is built around. The frontend and the attendance
business logic never talk to hardware directly; they go through this
module, which picks a concrete adapter:

  - MockFingerprintAdapter — for development/demo, on any machine
    (including this Mac, which cannot run Mantra's driver at all — see
    MFS110Adapter's own docstring). Its "captures" are deterministic
    bytes tied to whichever person the dev UI says to simulate, so the
    whole identify/check-in/check-out flow is genuinely, correctly
    testable end-to-end without real hardware.
  - MFS110Adapter — a clearly separated, documented stub for the real
    Mantra MFS110 integration. NOT implemented against real hardware in
    this session: Mantra ships no macOS driver/SDK at all (confirmed —
    the device only supports Windows x86/x64, Linux, and Android), and
    the vendor's own Windows driver .exe cannot run on this development
    machine. When this runs on the actual Windows/Linux kiosk PC with
    the scanner attached, this adapter would talk to Mantra's local RD
    Service HTTP API (or native SDK on Linux) running on that same
    machine — see its docstring for the concrete integration point.

Disclosed limitation: real minutiae-based fingerprint matching
(identify_person's actual algorithm) is Mantra's own proprietary SDK,
not something hand-rolled in Python here — mirroring this codebase's
own established pattern of never reimplementing a vendor's core
recognition math (InsightFace for faces, Ultralytics for objects, OSNet
for Re-ID are all used as-is, never reimplemented). The mock path does
real byte-equality matching against enrolled templates, which is a
correct identify operation for its own deterministic template format;
the real adapter's matching would delegate to Mantra's matcher.
"""
import os
import threading
import time
from dataclasses import dataclass
from typing import Optional

from ..config import logger
from ..database import SessionLocal
from ..models import FingerprintEnrollment


@dataclass
class CaptureResult:
    template: bytes
    quality: float   # 0..1, mirrors the MFS110's own built-in quality check


class FingerprintAdapter:
    """Interface every concrete adapter implements. Not an ABC — this
    codebase's other adapters (ObjectDetectorAdapter, ReIDExtractorAdapter,
    etc.) are plain duck-typed classes too, no abstract base needed for
    two implementations."""

    def connect(self) -> None:
        raise NotImplementedError

    def disconnect(self) -> None:
        raise NotImplementedError

    def get_status(self) -> dict:
        """{'connected': bool, 'state': str, 'adapter': str}. `state` is
        one of: 'ready' | 'scanning' | 'processing' | 'disconnected' | 'error'."""
        raise NotImplementedError

    def capture(self, simulate_person_id: Optional[int] = None) -> CaptureResult:
        """`simulate_person_id` is honored only by MockFingerprintAdapter
        (there is no such concept on real hardware — a real scanner
        captures whatever finger is actually placed on it)."""
        raise NotImplementedError


class MockFingerprintAdapter(FingerprintAdapter):
    """Development/demo adapter — no hardware required. Deterministic:
    the same simulate_person_id always produces the same template bytes,
    so identify_person() below can do a real (if simplified) match
    against whatever was saved at enrollment time."""

    def __init__(self):
        self._connected = True

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def get_status(self) -> dict:
        return {
            'connected': self._connected,
            'state': 'ready' if self._connected else 'disconnected',
            'adapter': 'mock',
        }

    def capture(self, simulate_person_id: Optional[int] = None) -> CaptureResult:
        if not self._connected:
            raise RuntimeError('Scanner not connected')
        if simulate_person_id is None:
            raise RuntimeError('MockFingerprintAdapter requires simulate_person_id in dev mode')
        # Deterministic, opaque "template" — a real scan never produces
        # human-readable bytes like this; this is a mock-only shortcut.
        template = f'mock-fingerprint-template::person-{simulate_person_id}'.encode('utf-8')
        return CaptureResult(template=template, quality=0.95)


class MFS110Adapter(FingerprintAdapter):
    """Real Mantra MFS110 integration boundary — a documented stub, not
    a working implementation. Cannot be exercised in this session: no
    macOS driver/SDK exists for this device (confirmed against the
    vendor's own supported-OS list — Windows x86/x64, Linux, Android
    only), and the vendor's Windows driver .exe cannot run on this Mac.

    When deployed on the real Windows/Linux kiosk PC with the scanner
    attached, this would talk to Mantra's local RD Service HTTP API
    (typically http://localhost:11100/..., a UIDAI-mandated local
    service the Mantra driver installs) to trigger a capture and
    receive a signed PID/template block, or to Mantra's native Linux
    SDK. `RD_SERVICE_URL` below is where that integration point lives.
    """

    RD_SERVICE_URL = os.getenv('MFS110_RD_SERVICE_URL', 'https://localhost:11100')

    def connect(self) -> None:
        raise NotImplementedError(
            'MFS110Adapter is a documented integration stub — see this class\'s '
            'docstring. Real hardware integration requires the Mantra driver/RD '
            'Service running on a Windows or Linux machine with the scanner attached.'
        )

    def disconnect(self) -> None:
        pass

    def get_status(self) -> dict:
        """Honest best-effort probe of the local RD Service, not a fake
        'always ready' — reports 'disconnected' when unreachable, which
        on this Mac (no driver/service can ever run here) is always."""
        try:
            import urllib.request
            urllib.request.urlopen(self.RD_SERVICE_URL, timeout=0.5)
            return {'connected': True, 'state': 'ready', 'adapter': 'mfs110'}
        except Exception:
            return {'connected': False, 'state': 'disconnected', 'adapter': 'mfs110'}

    def capture(self, simulate_person_id: Optional[int] = None) -> CaptureResult:
        raise NotImplementedError(
            'MFS110Adapter.capture() is not implemented — requires the real Mantra '
            'RD Service/SDK on a Windows or Linux kiosk PC. See class docstring.'
        )


_adapter_lock = threading.Lock()
_adapter_instance: Optional[FingerprintAdapter] = None


def get_adapter() -> FingerprintAdapter:
    """Lazy singleton, mirrors every other adapter's .get()-style shape
    in this codebase. Picks Mock vs MFS110 via BIOMETRIC_ADAPTER env var
    (default 'mock' — safe on any machine, including this one)."""
    global _adapter_instance
    if _adapter_instance is not None:
        return _adapter_instance
    with _adapter_lock:
        if _adapter_instance is None:
            kind = os.getenv('BIOMETRIC_ADAPTER', 'mock').lower()
            if kind == 'mfs110':
                _adapter_instance = MFS110Adapter()
            else:
                _adapter_instance = MockFingerprintAdapter()
                _adapter_instance.connect()
            logger.info(f'biometric_service: using {kind!r} adapter')
        return _adapter_instance


def reset_adapter() -> None:
    """For tests."""
    global _adapter_instance
    with _adapter_lock:
        _adapter_instance = None


# ── Enrollment + identification ─────────────────────────────────────────────

def enroll_template(person_id: int, template: bytes, device_id: Optional[str] = None) -> int:
    db = SessionLocal()
    try:
        row = FingerprintEnrollment(person_id=person_id, template=template, device_id=device_id)
        db.add(row)
        db.commit()
        db.refresh(row)
        return row.id
    finally:
        db.close()


def has_enrollment(person_id: int) -> bool:
    db = SessionLocal()
    try:
        return db.query(FingerprintEnrollment).filter(
            FingerprintEnrollment.person_id == person_id
        ).first() is not None
    finally:
        db.close()


def identify_person(template: bytes) -> Optional[int]:
    """Matches a captured template against every enrolled template.
    Real minutiae-based matching is Mantra's own proprietary algorithm
    (see module docstring) — this does exact byte-equality, which is
    correct for MockFingerprintAdapter's own deterministic template
    format. A real adapter's identify path would delegate to Mantra's
    matcher instead of this function."""
    db = SessionLocal()
    try:
        rows = db.query(FingerprintEnrollment).all()
        for row in rows:
            if row.template == template:
                return row.person_id
        return None
    finally:
        db.close()

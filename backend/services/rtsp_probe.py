"""
Minimal RTSP client that performs the Digest-auth handshake by hand.

Why this exists
---------------
OpenCV/FFmpeg authenticates RTSP internally, but when it fails (wrong channel,
bad credentials, a fussy HVR digest implementation) all you get is a silent
"stream lost". This probe talks RTSP directly so we can tell the user *exactly*
what is wrong: unreachable host, bad password, wrong channel path, or the real
video codec (H.264 vs H.265).

It follows the digest rules exactly:
  1. One TCP connection for the whole session.
  2. OPTIONS first → server replies 401 carrying realm + nonce.
  3. Every later request reuses that same nonce on the same socket.
  4. The Digest `uri` is the full rtsp://host:port/path.
  5. response = MD5( MD5(user:realm:pass) : nonce : MD5(method:uri) )
     (plus the qop=auth variant when the camera asks for it).
"""

import re
import socket
import hashlib
from urllib.parse import urlparse, unquote


def _md5(s: str) -> str:
    return hashlib.md5(s.encode('utf-8')).hexdigest()


def parse_rtsp_url(url: str):
    """Return (host, port, request_uri, user, password).

    request_uri is the full rtsp://host:port/path[?query] WITHOUT credentials —
    that is what both the request line and the Digest `uri` must use (point 4).
    """
    p = urlparse(url)
    if p.scheme != 'rtsp':
        raise ValueError('URL must start with rtsp://')
    host = p.hostname
    if not host:
        raise ValueError('No host in RTSP URL')
    port = p.port or 554
    user = unquote(p.username) if p.username else ''
    pwd  = unquote(p.password) if p.password else ''
    path = p.path or '/'
    if p.query:
        path += '?' + p.query
    request_uri = f'rtsp://{host}:{port}{path}'
    return host, port, request_uri, user, pwd


def _build_digest_header(method, uri, user, pwd, realm, nonce,
                         qop=None, nc='00000001', cnonce='2f3c8a1b') -> str:
    """Digest response per point 5 (with optional RFC-2617 qop=auth form)."""
    ha1 = _md5(f'{user}:{realm}:{pwd}')
    ha2 = _md5(f'{method}:{uri}')
    if qop:
        resp = _md5(f'{ha1}:{nonce}:{nc}:{cnonce}:{qop}:{ha2}')
        return (f'Digest username="{user}", realm="{realm}", nonce="{nonce}", '
                f'uri="{uri}", response="{resp}", qop={qop}, nc={nc}, '
                f'cnonce="{cnonce}"')
    resp = _md5(f'{ha1}:{nonce}:{ha2}')
    return (f'Digest username="{user}", realm="{realm}", nonce="{nonce}", '
            f'uri="{uri}", response="{resp}"')


def _recv_response(sock: socket.socket) -> tuple[str, str]:
    """Read one full RTSP response: headers, then Content-Length bytes of body."""
    data = b''
    while b'\r\n\r\n' not in data:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    head, _, body = data.partition(b'\r\n\r\n')
    headers = head.decode('latin-1', 'replace')
    m = re.search(r'Content-Length:\s*(\d+)', headers, re.I)
    if m:
        need = int(m.group(1))
        while len(body) < need:
            chunk = sock.recv(4096)
            if not chunk:
                break
            body += chunk
    return headers, body.decode('latin-1', 'replace')


def _status_code(headers: str) -> int:
    # First line: "RTSP/1.0 200 OK"
    try:
        return int(headers.split('\r\n', 1)[0].split()[1])
    except (IndexError, ValueError):
        return 0


def _parse_challenge(headers: str):
    """Pull realm, nonce, qop out of a WWW-Authenticate: Digest header."""
    line = ''
    for h in headers.split('\r\n'):
        if h.lower().startswith('www-authenticate') and 'digest' in h.lower():
            line = h
            break
    if not line:
        return None, None, None
    realm = re.search(r'realm="([^"]*)"', line)
    nonce = re.search(r'nonce="([^"]*)"', line)
    qop   = re.search(r'qop="?([^",]+)"?', line)
    return (realm.group(1) if realm else None,
            nonce.group(1) if nonce else None,
            qop.group(1).strip() if qop else None)


def _sdp_codec(sdp: str) -> str | None:
    low = sdp.lower()
    if 'h265' in low or 'hevc' in low:
        return 'H265'
    if 'h264' in low:
        return 'H264'
    m = re.search(r'a=rtpmap:\d+\s+([A-Za-z0-9.\-]+)/', sdp)
    return m.group(1) if m else None


def probe_rtsp(url: str, timeout: float = 5.0) -> dict:
    """
    Diagnose an RTSP URL. Returns:
      ok            – True if DESCRIBE succeeded (stream is usable)
      reachable     – TCP connected
      authenticated – credentials accepted
      status        – last RTSP status code
      codec         – 'H264' / 'H265' / None  (from the SDP)
      message       – human-readable explanation
    """
    result = {'ok': False, 'reachable': False, 'authenticated': False,
              'status': None, 'codec': None, 'message': ''}

    try:
        host, port, uri, user, pwd = parse_rtsp_url(url)
    except ValueError as e:
        result['message'] = str(e)
        return result

    # 1) One TCP connection for the whole session.
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except Exception as e:
        result['message'] = f'Cannot reach {host}:{port} — {e}. Check IP/port, network, and port-forwarding.'
        return result
    result['reachable'] = True
    sock.settimeout(timeout)

    try:
        cseq = 1
        # 2) OPTIONS with no auth → expect 401 carrying realm + nonce.
        sock.sendall(
            f'OPTIONS {uri} RTSP/1.0\r\nCSeq: {cseq}\r\n'
            f'User-Agent: PECHAAN-Probe\r\n\r\n'.encode())
        headers, _ = _recv_response(sock)
        status = _status_code(headers)

        realm = nonce = qop = None
        if status == 401:
            realm, nonce, qop = _parse_challenge(headers)
            if not (realm and nonce):
                result['status'] = 401
                result['message'] = 'Camera requires auth but sent no Digest challenge.'
                return result
        elif status not in (200, 0):
            result['status'] = status
            result['message'] = f'OPTIONS returned {status}.'
            # still try DESCRIBE below

        # 3+4+5) DESCRIBE reusing the SAME nonce on the SAME socket, digest URI
        # = full rtsp://host:port/path.
        cseq += 1
        auth = ''
        if realm and nonce:
            auth = ('Authorization: '
                    + _build_digest_header('DESCRIBE', uri, user, pwd, realm, nonce, qop)
                    + '\r\n')
        sock.sendall(
            f'DESCRIBE {uri} RTSP/1.0\r\nCSeq: {cseq}\r\n'
            f'Accept: application/sdp\r\n{auth}'
            f'User-Agent: PECHAAN-Probe\r\n\r\n'.encode())
        headers, body = _recv_response(sock)
        status = _status_code(headers)
        result['status'] = status

        if status == 200:
            result['ok'] = True
            result['authenticated'] = True
            result['codec'] = _sdp_codec(body)
            codec = result['codec'] or 'unknown'
            note = ' (H.265 — set the sub-stream to H.264 for lighter recognition)' \
                   if result['codec'] == 'H265' else ''
            result['message'] = f'Connected — credentials valid, codec {codec}{note}.'
        elif status == 401:
            result['message'] = 'Authentication failed — wrong username/password (remember @ → %40).'
        elif status in (404, 451):
            result['message'] = 'Stream path not found — wrong channel. Try /Streaming/Channels/101 or 102, 201, …'
        else:
            result['message'] = f'DESCRIBE returned {status}.'
        return result

    except socket.timeout:
        result['message'] = 'Timed out talking to the camera (reachable but no RTSP reply).'
        return result
    except Exception as e:
        result['message'] = f'Probe error: {e}'
        return result
    finally:
        try:
            sock.sendall(f'TEARDOWN {uri} RTSP/1.0\r\nCSeq: 99\r\n\r\n'.encode())
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass

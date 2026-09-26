import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import { createPortal } from 'react-dom'
import LoadingSplash from '../components/LoadingSplash.jsx'
import { CardRaised, SunkenTray, Button3D, BtnTxt, PulseDot, Text3D, NeuBadge } from '../components/Neumorph.jsx'
import SuspectAlertModal from '../components/SuspectAlertModal.jsx'

// Relative (same-origin) so it works wherever the app is served — directly by
// the backend (port 8000) or via the Vite dev proxy. A hardcoded absolute URL
// breaks when the page is opened as localhost vs 127.0.0.1 (different origins),
// which silently blocks the cross-origin MJPEG <img>.
const API = ''

// Phase C: display names for detector backend keys — mirrors
// backend/services/adapters/open_vocab_detector.py's DETECTOR_BACKEND_INFO
// names (Settings' "Detection Models" cards, Phase B). Kept as a small
// local constant rather than an extra fetch, since it's presentational
// only and there are just three possible values.
const BACKEND_LABELS = { yolo_world: 'YOLO-World', yoloe: 'YOLOE', grounding_dino: 'Grounding DINO' }

/* ── helpers ──────────────────────────────────────────────────────────────── */
function relativeTime(iso) {
  if (!iso) return ''
  const dtStr = iso.endsWith('Z') ? iso : iso + 'Z'
  const diff = Math.floor((Date.now() - new Date(dtStr).getTime()) / 1000)
  if (diff < 5)    return 'just now'
  if (diff < 60)   return `${diff}s ago`
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  return `${Math.floor(diff / 3600)}h ago`
}

function statusColor(s) {
  if (s === 'known')     return 'var(--accent)'
  if (s === 'uncertain') return 'var(--warning)'
  return 'var(--danger)'
}

/* ── Snapshot modal (dark analysis overlay) ──────────────────────────────── */
function SnapshotModal({ data, onClose }) {
  const canvasRef = useRef(null)

  useEffect(() => {
    if (!canvasRef.current || !data?.faces?.length) return
    const img = new Image()
    img.onload = () => {
      const cv  = canvasRef.current
      cv.width  = img.naturalWidth
      cv.height = img.naturalHeight
      const ctx = cv.getContext('2d')
      ctx.drawImage(img, 0, 0)
      data.faces.forEach(face => {
        const [x1, y1, x2, y2] = face.bbox
        const color = face.unknown ? 'var(--danger)' : 'var(--accent)'
        ctx.strokeStyle = color; ctx.lineWidth = 2
        ctx.strokeRect(x1, y1, x2 - x1, y2 - y1)
        const label = face.unknown ? (face.unknown_seq ? `Unknown #${face.unknown_seq}` : 'UNKNOWN') : `${face.name} (${Math.round((face.similarity || 0) * 100)}%)`
        ctx.font = 'bold 13px Inter,sans-serif'
        const tw = ctx.measureText(label).width
        const ly = y1 > 24 ? y1 - 22 : y2 + 2
        ctx.fillStyle = color
        ctx.fillRect(x1, ly, tw + 12, 20)
        ctx.fillStyle = '#fff'
        ctx.fillText(label, x1 + 6, ly + 14)
      })
    }
    img.src = data.url
  }, [data])

  useEffect(() => {
    const h = e => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  return (
    <>
      <style>{`
        @keyframes modal-backdrop-in {
          from { opacity: 0; }
          to { opacity: 1; }
        }

        @keyframes modal-content-in {
          from {
            opacity: 0;
            transform: translateY(20px) scale(0.95);
            filter: blur(4px);
          }
          to {
            opacity: 1;
            transform: translateY(0) scale(1);
            filter: blur(0);
          }
        }

        @keyframes face-item-in {
          from {
            opacity: 0;
            transform: translateX(-8px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }
      `}</style>
      <div onClick={e => e.target === e.currentTarget && onClose()} style={{
        position: 'fixed',
        inset: 0,
        zIndex: 200,
        background: 'rgba(0, 0, 0, 0.75)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '16px',
        animation: 'modal-backdrop-in 0.3s ease both',
        backdropFilter: 'blur(3px)',
        willChange: 'opacity'
      }}>
        <div style={{
          background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
          border: '1.5px solid var(--border)',
          borderRadius: '14px',
          maxWidth: '800px',
          width: '100%',
          maxHeight: '90vh',
          overflow: 'auto',
          animation: 'modal-content-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
          boxShadow: '0 25px 50px rgba(0, 0, 0, 0.3), inset 0 0 1px rgba(255, 255, 255, 0.5)',
          willChange: 'transform, opacity'
        }}>
          {/* Header */}
          <div style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '18px 22px',
            borderBottom: '1.5px solid var(--border)',
            background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
            animation: 'face-item-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
            willChange: 'transform'
          }}>
            <span style={{
              color: 'var(--text)',
              fontWeight: 800,
              fontSize: '1rem',
              letterSpacing: '0.3px'
            }}>
              Snapshot Analysis
            </span>
            <button onClick={onClose} style={{
              background: 'none',
              border: 'none',
              color: 'var(--text-subtle)',
              cursor: 'pointer',
              fontSize: '1.3rem',
              transition: 'color 0.2s ease',
              fontFamily: 'inherit',
              padding: '2px 6px'
            }}
            onMouseOver={e => e.currentTarget.style.color = 'var(--text-muted)'}
            onMouseOut={e => e.currentTarget.style.color = 'var(--text-subtle)'}
            >
              ✕
            </button>
          </div>

          {/* Canvas */}
          <div style={{
            padding: '20px',
            textAlign: 'center',
            borderBottom: '1.5px solid var(--surface-3)',
            background: 'var(--surface-2)',
            animation: 'face-item-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.15s both',
            willChange: 'opacity'
          }}>
            <canvas ref={canvasRef} style={{
              maxWidth: '100%',
              borderRadius: '10px',
              border: '1.5px solid var(--border)',
              boxShadow: '0 4px 16px rgba(0, 0, 0, 0.08)',
              maxHeight: '400px'
            }} />
          </div>

          {/* Face list */}
          <div style={{
            padding: '20px 22px',
            animation: 'face-item-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.2s both',
            willChange: 'opacity'
          }}>
            {(!data?.faces?.length) ? (
              <p style={{
                color: 'var(--text-subtle)',
                fontSize: '0.9rem',
                margin: 0,
                textAlign: 'center',
                fontWeight: 500
              }}>
                No faces detected in this snapshot.
              </p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                {data.faces.map((face, i) => (
                  <div key={i} style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    background: face.unknown
                      ? 'linear-gradient(135deg, var(--danger-soft) 0%, var(--danger) 100%)'
                      : 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)',
                    borderRadius: '10px',
                    padding: '12px 16px',
                    border: `1.5px solid ${face.unknown ? 'var(--danger)' : 'var(--accent)'}`,
                    animation: `face-item-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${0.25 + i * 0.08}s both`,
                    willChange: 'opacity, transform',
                    transition: 'all 0.3s ease',
                    cursor: 'default'
                  }}
                  onMouseOver={e => {
                    e.currentTarget.style.boxShadow = face.unknown
                      ? '0 4px 16px rgba(239, 68, 68, 0.15)'
                      : '0 4px 16px var(--accent-soft)'
                    e.currentTarget.style.transform = 'translateY(-2px)'
                  }}
                  onMouseOut={e => {
                    e.currentTarget.style.boxShadow = 'none'
                    e.currentTarget.style.transform = 'translateY(0)'
                  }}
                  >
                    <div style={{ flex: 1 }}>
                      <div style={{
                        color: face.unknown ? 'var(--danger)' : 'var(--accent-strong)',
                        fontWeight: 800,
                        fontSize: '0.9rem',
                        letterSpacing: '0.3px',
                        marginBottom: '2px'
                      }}>
                        {face.unknown ? (face.unknown_seq ? `Unknown #${face.unknown_seq}` : 'UNKNOWN FACE') : `${face.name}`}
                      </div>
                      {!face.unknown && (
                        <div style={{
                          color: face.unknown ? 'var(--warning)' : 'var(--text-muted)',
                          fontSize: '0.8rem',
                          fontWeight: 600
                        }}>
                          Detected in frame
                        </div>
                      )}
                    </div>
                    {!face.unknown && (
                      <div style={{
                        background: 'var(--surface)',
                        border: face.unknown ? '1px solid var(--danger)' : '1px solid var(--accent)',
                        padding: '6px 12px',
                        borderRadius: '8px',
                        fontSize: '0.85rem',
                        fontWeight: 800,
                        color: face.unknown ? 'var(--danger)' : 'var(--accent-strong)',
                        whiteSpace: 'nowrap',
                        boxShadow: `0 2px 8px ${face.unknown ? 'rgba(239, 68, 68, 0.1)' : 'var(--accent-soft)'}`
                      }}>
                        {Math.round((face.similarity || 0) * 100)}%
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  )
}

/* ── Quick-register modal ─────────────────────────────────────────────────── */
const QUICK_NUMBER_FIELD = {
  military: 'regimental_number', civilian: 'personal_number',
  vip: 'vip_number', suspect: 'suspect_number',
}
const QUICK_DETAIL_FIELD = { vip: 'vip_notes', suspect: 'suspect_reason' }

function QuickRegisterModal({ cameraId, target, onClose, onSuccess }) {
  const [name,       setName]       = useState('')
  const [personType, setPersonType] = useState('military')
  const [number,     setNumber]     = useState('')
  const [detail,     setDetail]     = useState('')   // Visit notes / Restriction reason (optional)
  const [busy,       setBusy]       = useState(false)
  const [error,      setError]      = useState('')
  const [done,       setDone]       = useState(null)

  useEffect(() => {
    const h = e => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  const submit = async () => {
    setBusy(true); setError('')
    try {
      // Register the specific face the user clicked: a detection row (Recent
      // Events) or a live face box (Live Now). Route through that face's camera.
      const camId = target?.cameraId ?? cameraId
      const numKey = QUICK_NUMBER_FIELD[personType]
      const detailKey = QUICK_DETAIL_FIELD[personType]
      const r = await fetch(`/cameras/${camId}/quick-register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim(),
          person_type: personType,
          [numKey]: number.trim() || undefined,
          detection_id: target?.detectionId,
          box: target?.box,
          ...(detailKey && detail.trim() ? { [detailKey]: detail.trim() } : {}),
        }),
      })
      const data = await r.json()
      if (!r.ok) {
        setError(data.detail || 'Registration failed')
      } else {
        setDone(data)
        setTimeout(() => { onSuccess(data); onClose() }, 2800)
      }
    } catch {
      setError('Network error — check if backend is running')
    }
    setBusy(false)
  }

  const INPUT_STYLE = {
    width: '100%', padding: '9px 12px', borderRadius: '8px',
    border: '1.5px solid var(--border)', background: 'var(--surface)',
    color: 'var(--text)', fontSize: '0.88rem', fontWeight: 600,
    fontFamily: 'inherit', outline: 'none', transition: 'border-color 0.2s ease',
  }
  const TYPE_OPTS = [
    { id: 'military', label: 'Employee',   color: 'var(--accent)' },
    { id: 'civilian', label: 'Worker',     color: 'var(--success)' },
    { id: 'vip',      label: 'Visitor',    color: 'var(--secondary)' },
    { id: 'suspect',  label: 'Restricted', color: 'var(--danger)' },
  ]
  const numberLabel = {
    military: 'Employee ID No.', civilian: 'Worker ID No.',
    vip: 'Visitor Pass No.', suspect: 'Restricted Ref. No.',
  }[personType]
  const detailLabel = personType === 'vip' ? 'Visit notes (optional)'
    : personType === 'suspect' ? 'Reason for restriction (optional)' : null

  return (
    <div onClick={e => e.target === e.currentTarget && onClose()} style={{
      position: 'fixed', inset: 0, zIndex: 300,
      background: 'rgba(0,0,0,0.75)', backdropFilter: 'blur(4px)',
      display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '16px',
    }}>
      <div style={{
        background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
        border: '1.5px solid var(--border)', borderRadius: '16px',
        width: '100%', maxWidth: '420px',
        boxShadow: '0 25px 50px rgba(0,0,0,0.35)',
        animation: 'modal-content-in 0.35s cubic-bezier(0.16,1,0.3,1) both',
      }}>
        {/* Header */}
        <div style={{
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          padding: '18px 20px', borderBottom: '1.5px solid var(--border)',
        }}>
          <div>
            <div style={{ fontWeight: 800, fontSize: '0.95rem', color: 'var(--text)', letterSpacing: '0.2px' }}>
              Register from Live Feed
            </div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '3px', fontWeight: 600 }}>
              Enter the person number — if already registered, this links the face to that record
            </div>
          </div>
          <button onClick={onClose} style={{
            background: 'none', border: 'none', color: 'var(--text-subtle)',
            cursor: 'pointer', fontSize: '1.2rem', padding: '2px 6px', fontFamily: 'inherit',
          }}>✕</button>
        </div>

        {/* Body */}
        <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
          {done ? (
            <div style={{
              textAlign: 'center', padding: '20px 10px',
              display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '12px',
            }}>
              <div style={{
                width: '52px', height: '52px', borderRadius: '50%',
                background: 'linear-gradient(135deg, var(--success), var(--success))',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: '1.5rem', boxShadow: '0 4px 16px rgba(34,197,94,0.35)',
              }}>✓</div>
              <div style={{ fontWeight: 800, color: 'var(--success)', fontSize: '1rem' }}>
                {done.registration_status === 'pending_details' ? 'Face Captured' : 'Linked & Registered'}
              </div>
              <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem', fontWeight: 600 }}>
                <strong>{done.name}</strong> · {done.embedding_count} face sample{done.embedding_count !== 1 ? 's' : ''}
              </div>
              {done.pehchaan_id && (
                <div style={{ fontFamily: 'monospace', fontSize: '0.78rem', fontWeight: 700, color: 'var(--accent-strong)' }}>
                  {done.pehchaan_id}
                </div>
              )}
              {done.registration_status === 'pending_details' && (
                <div style={{ fontSize: '0.74rem', color: 'var(--warning)', fontWeight: 600 }}>
                  Add this person's details in the Personnel directory (Complete).
                </div>
              )}
            </div>
          ) : (
            <>
              {/* Name */}
              <div>
                <label style={{ fontSize: '0.72rem', fontWeight: 800, color: 'var(--text-subtle)',
                  textTransform: 'uppercase', letterSpacing: '0.08em', display: 'block', marginBottom: '6px' }}>
                  Full Name (optional)
                </label>
                <input
                  autoFocus
                  value={name}
                  onChange={e => setName(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && submit()}
                  placeholder="Leave blank to auto-name"
                  style={INPUT_STYLE}
                  onFocus={e => { e.target.style.borderColor = 'var(--accent)'; e.target.style.boxShadow = '0 0 0 3px var(--accent-ring)' }}
                  onBlur={e => { e.target.style.borderColor = 'var(--border)'; e.target.style.boxShadow = 'none' }}
                />
              </div>

              {/* Personnel Type */}
              <div>
                <label style={{ fontSize: '0.72rem', fontWeight: 800, color: 'var(--text-subtle)',
                  textTransform: 'uppercase', letterSpacing: '0.08em', display: 'block', marginBottom: '6px' }}>
                  Personnel Type
                </label>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px' }}>
                  {TYPE_OPTS.map(t => {
                    const sel = personType === t.id
                    return (
                      <button key={t.id} onClick={() => { setPersonType(t.id); setDetail('') }} style={{
                        padding: '9px 4px', borderRadius: '8px', cursor: 'pointer',
                        fontWeight: 700, fontSize: '0.78rem', fontFamily: 'inherit', letterSpacing: '0.3px',
                        border: `1.5px solid ${sel ? t.color : 'var(--border)'}`,
                        background: sel ? `${t.color}18` : 'var(--surface-3)',
                        color: sel ? t.color : 'var(--text-subtle)', transition: 'all 0.2s ease',
                      }}>
                        {t.icon} {t.label}
                      </button>
                    )
                  })}
                </div>
              </div>

              {/* Person number (links to an existing record if it matches) */}
              <div>
                <label style={{ fontSize: '0.72rem', fontWeight: 800, color: 'var(--text-subtle)',
                  textTransform: 'uppercase', letterSpacing: '0.08em', display: 'block', marginBottom: '6px' }}>
                  {numberLabel}
                </label>
                <input
                  value={number}
                  onChange={e => setNumber(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && submit()}
                  placeholder={personType === 'civilian' ? 'e.g. W-204517' : personType === 'vip' ? 'e.g. VIS-2026-014'
                    : personType === 'suspect' ? 'e.g. RST-2026-009' : 'e.g. EMP-14827'}
                  style={INPUT_STYLE}
                  onFocus={e => { e.target.style.borderColor = 'var(--accent)'; e.target.style.boxShadow = '0 0 0 3px var(--accent-ring)' }}
                  onBlur={e => { e.target.style.borderColor = 'var(--border)'; e.target.style.boxShadow = 'none' }}
                />
                <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '5px' }}>
                  If this number is already registered, the captured face is linked to that record.
                </div>
              </div>

              {detailLabel && (
                <div>
                  <label style={{ fontSize: '0.72rem', fontWeight: 800, color: 'var(--text-subtle)',
                    textTransform: 'uppercase', letterSpacing: '0.08em', display: 'block', marginBottom: '6px' }}>
                    {detailLabel}
                  </label>
                  <input
                    value={detail}
                    onChange={e => setDetail(e.target.value)}
                    onKeyDown={e => e.key === 'Enter' && submit()}
                    placeholder={personType === 'vip' ? 'e.g. escorted visit, gate 2' : 'Why this person is restricted'}
                    style={INPUT_STYLE}
                  />
                </div>
              )}

              {error && (
                <div style={{
                  background: 'var(--danger-soft)', border: '1.5px solid var(--danger)', borderRadius: '8px',
                  padding: '10px 14px', color: 'var(--danger)', fontSize: '0.82rem', fontWeight: 600,
                }}>
                  {error}
                </div>
              )}

              <button
                onClick={submit}
                disabled={busy}
                style={{
                  width: '100%', padding: '11px', borderRadius: '9px', cursor: 'pointer',
                  fontWeight: 800, fontSize: '0.88rem', fontFamily: 'inherit',
                  letterSpacing: '0.4px', textTransform: 'uppercase',
                  background: busy
                    ? 'var(--border)'
                    : 'linear-gradient(135deg, var(--accent-strong) 0%, var(--accent-strong) 100%)',
                  color: busy ? 'var(--text-subtle)' : '#fff',
                  border: 'none',
                  boxShadow: busy ? 'none' : '0 4px 12px var(--accent-ring)',
                  transition: 'all 0.2s ease',
                  display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px',
                }}
              >
                {busy ? (
                  <>
                    <div style={{
                      width: '14px', height: '14px',
                      border: '2px solid rgba(255,255,255,0.3)', borderTopColor: '#fff',
                      borderRadius: '50%', animation: 'spin 0.7s linear infinite',
                    }} />
                    Registering…
                  </>
                ) : 'Register Person'}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

/* ── Read-only machine-zone overlay, shared by GridTile/FullscreenCamera
    (the interactive draw/edit version lives inline in the main LiveFeed
    component, since it needs page-level draw-mode state). Pure display —
    no click handlers, no pointer-events, so it never blocks the
    Fullscreen/nav buttons layered above it. ─────────────────────────── */
function ZoneOverlay({ stations, naturalSize, objectFit = 'cover', showLabels = false, occupiedIds = [] }) {
  if (!naturalSize || !naturalSize.w || !stations.length) return null
  return (
    <svg
      viewBox={`0 0 ${naturalSize.w} ${naturalSize.h}`}
      preserveAspectRatio={objectFit === 'cover' ? 'xMidYMid slice' : 'xMidYMid meet'}
      style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none', zIndex: 5 }}
    >
      {stations.map(s => {
        // Phase L: green when someone's inside this zone right now
        // (status.occupied_station_ids, polled every second — see
        // CameraManager.status()'s live_station_context field) — a real,
        // live signal instead of the zone being a permanently-blue,
        // inert shape.
        const occupied = occupiedIds.includes(s.id)
        const fill = occupied ? 'rgba(34,197,94,0.24)' : 'rgba(14,165,233,0.16)'
        const stroke = occupied ? '#22c55e' : '#0ea5e9'
        return (
          <g key={s.id}>
            <polygon points={s.polygon.map(p => p.join(',')).join(' ')}
              fill={fill} stroke={stroke} strokeWidth={Math.max(1.5, naturalSize.w / 500)} />
            {showLabels && s.polygon.length > 0 && (
              <text x={s.polygon[0][0]} y={Math.max(14, s.polygon[0][1] - 8)}
                fill={stroke} fontSize={Math.max(14, naturalSize.w / 45)} fontWeight="700"
                style={{ paintOrder: 'stroke', stroke: 'rgba(0,0,0,0.6)', strokeWidth: 3 }}>
                {s.name}{occupied ? ' ●' : ''}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

/* ── Single tile in the multi-camera grid ─────────────────────────────────── */
function GridTile({ cam, onFullscreen, allStations = [], occupiedIds = [] }) {
  const [loaded, setLoaded] = useState(false)
  const [error,  setError]  = useState(false)
  const [retry,  setRetry]  = useState(0)
  const [naturalSize, setNaturalSize] = useState(null)
  const stopped = cam.state === 'stopped' || cam.active === false
  const camZones = allStations.filter(s => s.camera_id === cam.id)

  return (
    <div style={{
      position: 'relative', borderRadius: '12px', overflow: 'hidden',
      border: '1.5px solid var(--border)', background: 'var(--surface-2)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
    }}>
      {!stopped && !error && (
        <img
          key={`g-${cam.id}-${retry}`}
          src={`${API}/stream/${cam.id}`}
          alt={cam.label}
          onLoad={(e) => { setLoaded(true); setNaturalSize({ w: e.target.naturalWidth, h: e.target.naturalHeight }) }}
          onError={() => { setError(true); setLoaded(false); setTimeout(() => { setError(false); setRetry(n => n + 1) }, 4000) }}
          style={{ width: '100%', height: '100%', objectFit: 'cover', opacity: loaded ? 1 : 0, transition: 'opacity 0.4s ease' }}
        />
      )}
      {(stopped || error) && (
        <div style={{ color: 'var(--text-subtle)', fontSize: '0.8rem', fontWeight: 700 }}>
          {stopped ? '■ Stopped' : 'Reconnecting…'}
        </div>
      )}
      {!loaded && !stopped && !error && (
        <div style={{ position: 'absolute', color: 'var(--text-subtle)', fontSize: '0.78rem', fontWeight: 600 }}>Connecting…</div>
      )}

      {loaded && !stopped && !error && (
        <ZoneOverlay stations={camZones} naturalSize={naturalSize} objectFit="cover" occupiedIds={occupiedIds} />
      )}

      {/* Label */}
      <div style={{
        position: 'absolute', top: '8px', left: '8px', display: 'flex', alignItems: 'center', gap: '6px',
        background: 'rgba(0,0,0,0.6)', color: '#fff', padding: '4px 10px', borderRadius: '999px',
        fontSize: '0.7rem', fontWeight: 700, backdropFilter: 'blur(6px)', maxWidth: 'calc(100% - 60px)',
      }}>
        <span style={{ width: '7px', height: '7px', borderRadius: '50%', flexShrink: 0,
          background: stopped ? 'var(--danger)' : 'var(--success)' }} />
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{cam.label || `Camera ${cam.id}`}</span>
      </div>

      {/* Fullscreen */}
      <button onClick={onFullscreen} title="View fullscreen" style={{
        position: 'absolute', top: '8px', right: '8px', background: 'rgba(0,0,0,0.6)', color: '#fff',
        border: '1px solid rgba(255,255,255,0.18)', borderRadius: '8px', padding: '5px 9px',
        cursor: 'pointer', fontSize: '0.85rem', lineHeight: 1, backdropFilter: 'blur(6px)', fontFamily: 'inherit',
      }}>⤢</button>

      {/* Zone-count badge — shown regardless of stream/loaded state, so a
          stopped camera or one that hasn't connected yet never LOOKS like
          its zones were lost; they're a DB fact, independent of the feed. */}
      {camZones.length > 0 && (
        <div title={camZones.map(z => z.name).join(', ')} style={{
          position: 'absolute', bottom: '8px', left: '8px', zIndex: 6,
          background: 'rgba(14,165,233,0.9)', color: '#fff', padding: '3px 9px', borderRadius: '999px',
          fontSize: '0.65rem', fontWeight: 800, backdropFilter: 'blur(6px)',
        }}>
          ⬛ {camZones.length} zone{camZones.length !== 1 ? 's' : ''}
        </div>
      )}
    </div>
  )
}

/* ── 2×2 multi-camera grid with paging (4 feeds per page) ─────────────────── */
function CameraGrid({ cameras, page, setPage, onFullscreen, allStations = [], occupiedIds = [] }) {
  const PER   = 4
  const pages = Math.max(1, Math.ceil(cameras.length / PER))
  const safe  = Math.min(page, pages - 1)
  const shown = cameras.slice(safe * PER, safe * PER + PER)
  const touchX = useRef(null)

  const BTN = (enabled) => ({
    background: enabled ? 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)' : 'var(--surface-2)',
    border: '1.5px solid var(--border)', color: enabled ? 'var(--text-muted)' : 'var(--text-subtle)',
    borderRadius: '8px', padding: '7px 16px', cursor: enabled ? 'pointer' : 'not-allowed',
    fontSize: '0.8rem', fontWeight: 700, fontFamily: 'inherit', opacity: enabled ? 1 : 0.5,
  })

  return (
    <div
      style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', gap: '10px' }}
      onTouchStart={e => { touchX.current = e.touches[0].clientX }}
      onTouchEnd={e => {
        if (touchX.current == null) return
        const dx = e.changedTouches[0].clientX - touchX.current
        if (dx < -50 && safe < pages - 1) setPage(safe + 1)
        if (dx >  50 && safe > 0)         setPage(safe - 1)
        touchX.current = null
      }}
    >
      <div style={{ flex: 1, minHeight: 0, display: 'grid', gridTemplateColumns: '1fr 1fr', gridTemplateRows: '1fr 1fr', gap: '10px' }}>
        {shown.map(cam => (
          <GridTile key={cam.id} cam={cam} onFullscreen={() => onFullscreen(cam)} allStations={allStations} occupiedIds={occupiedIds} />
        ))}
        {Array.from({ length: PER - shown.length }).map((_, i) => (
          <div key={`empty-${i}`} style={{
            borderRadius: '12px', border: '1.5px dashed var(--border)', background: 'var(--surface-2)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: 'var(--text-subtle)', fontSize: '0.78rem', fontWeight: 600,
          }}>No camera</div>
        ))}
      </div>

      {pages > 1 && (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '14px', flexShrink: 0, paddingTop: '2px' }}>
          <button style={BTN(safe > 0)} disabled={safe === 0} onClick={() => setPage(safe - 1)}>‹ Prev</button>
          <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--text-muted)', letterSpacing: '0.04em' }}>
            Page {safe + 1} / {pages}
          </span>
          <button style={BTN(safe < pages - 1)} disabled={safe === pages - 1} onClick={() => setPage(safe + 1)}>Next ›</button>
        </div>
      )}
    </div>
  )
}

/* ── Fullscreen single-camera portal ──────────────────────────────────────── */
function FullscreenCamera({ cam, cameras, onNavigate, onClose, allStations = [], occupiedIds = [] }) {
  const [loaded, setLoaded] = useState(false)
  const [retry,  setRetry]  = useState(0)
  const [naturalSize, setNaturalSize] = useState(null)
  const containerRef = useRef(null)
  const keyHandlerRef = useRef(null)

  const camIdx = (cameras || []).findIndex(c => c.id === cam?.id)
  const camZones = allStations.filter(s => s.camera_id === cam?.id)

  // Keep a mutable ref so the global listener never has stale closures
  keyHandlerRef.current = (e) => {
    if (e.key === 'Escape' || e.key === 'f' || e.key === 'F') { e.preventDefault(); onClose(); return }
    const list = cameras || []
    if (e.key === 'ArrowLeft'  && camIdx > 0)               { e.preventDefault(); onNavigate(list[camIdx - 1]) }
    if (e.key === 'ArrowRight' && camIdx < list.length - 1) { e.preventDefault(); onNavigate(list[camIdx + 1]) }
  }

  // Stable global listener — reads the latest handler via ref
  useEffect(() => {
    const h = (e) => keyHandlerRef.current(e)
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [])

  const handleKeyDown = (e) => keyHandlerRef.current(e)

  const hasPrev = camIdx > 0
  const hasNext = camIdx < (cameras || []).length - 1

  const NAV_BTN = {
    position: 'absolute', top: '50%', transform: 'translateY(-50%)',
    background: 'rgba(0,0,0,0.55)', border: '1px solid rgba(255,255,255,0.22)', color: '#fff',
    borderRadius: '12px', padding: '16px 14px', cursor: 'pointer', fontSize: '1.6rem', lineHeight: 1,
    backdropFilter: 'blur(8px)', fontFamily: 'inherit', zIndex: 10, userSelect: 'none',
    transition: 'background 0.15s',
  }

  return createPortal(
    <div
      ref={containerRef}
      tabIndex={-1}
      onKeyDown={handleKeyDown}
      style={{ position: 'fixed', inset: 0, zIndex: 9999, background: '#000', display: 'flex', flexDirection: 'column', outline: 'none' }}
    >
      {/* Header bar */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 16px', background: 'rgba(0,0,0,0.65)', flexShrink: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <span style={{ color: '#fff', fontWeight: 700, letterSpacing: '0.04em', fontSize: '0.9rem' }}>
            {cam?.label || `Camera ${cam?.id}`}
          </span>
          {(cameras || []).length > 1 && (
            <span style={{ color: 'rgba(255,255,255,0.38)', fontSize: '0.72rem', fontWeight: 600 }}>
              {camIdx + 1} / {cameras.length}
            </span>
          )}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <span style={{ color: 'rgba(255,255,255,0.35)', fontSize: '0.7rem' }}>
            {(cameras || []).length > 1 ? '← → navigate  ·  ' : ''}F or ESC to exit
          </span>
          <button onClick={onClose} style={{
            background: 'rgba(255,255,255,0.12)', border: '1px solid rgba(255,255,255,0.2)', color: '#fff',
            borderRadius: '8px', padding: '6px 14px', cursor: 'pointer', fontWeight: 700,
            fontFamily: 'inherit', fontSize: '0.8rem',
          }}>✕ Exit</button>
        </div>
      </div>

      {/* Feed area */}
      <div style={{ flex: 1, position: 'relative', overflow: 'hidden' }}>
        <img
          key={`fs-${cam?.id}-${retry}`}
          src={`${API}/stream/${cam?.id}`}
          alt={cam?.label}
          onLoad={(e) => { setLoaded(true); setNaturalSize({ w: e.target.naturalWidth, h: e.target.naturalHeight }) }}
          onError={() => { setLoaded(false); setTimeout(() => setRetry(n => n + 1), 3000) }}
          style={{ width: '100%', height: '100%', objectFit: 'contain', opacity: loaded ? 1 : 0, transition: 'opacity 0.4s ease' }}
        />
        {!loaded && (
          <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'rgba(255,255,255,0.7)', fontSize: '0.9rem' }}>
            Connecting…
          </div>
        )}
        {loaded && (
          <ZoneOverlay stations={camZones} naturalSize={naturalSize} objectFit="contain" showLabels occupiedIds={occupiedIds} />
        )}

        {/* ← prev camera */}
        {hasPrev && (
          <button
            onClick={() => onNavigate(cameras[camIdx - 1])}
            title={cameras[camIdx - 1]?.label || `Camera ${cameras[camIdx - 1]?.id}`}
            style={{ ...NAV_BTN, left: '16px' }}
            onMouseOver={e => e.currentTarget.style.background = 'rgba(0,0,0,0.82)'}
            onMouseOut={e  => e.currentTarget.style.background = 'rgba(0,0,0,0.55)'}
          >‹</button>
        )}

        {/* → next camera */}
        {hasNext && (
          <button
            onClick={() => onNavigate(cameras[camIdx + 1])}
            title={cameras[camIdx + 1]?.label || `Camera ${cameras[camIdx + 1]?.id}`}
            style={{ ...NAV_BTN, right: '16px' }}
            onMouseOver={e => e.currentTarget.style.background = 'rgba(0,0,0,0.82)'}
            onMouseOut={e  => e.currentTarget.style.background = 'rgba(0,0,0,0.55)'}
          >›</button>
        )}

        {/* Camera name chip (bottom-centre) when navigating multi-camera */}
        {(cameras || []).length > 1 && (
          <div style={{
            position: 'absolute', bottom: '16px', left: '50%', transform: 'translateX(-50%)',
            background: 'rgba(0,0,0,0.52)', color: 'rgba(255,255,255,0.85)', borderRadius: '20px',
            padding: '4px 16px', fontSize: '0.75rem', fontWeight: 600,
            backdropFilter: 'blur(6px)', whiteSpace: 'nowrap', letterSpacing: '0.04em',
            border: '1px solid rgba(255,255,255,0.12)',
          }}>
            {cam?.label || `Camera ${cam?.id}`}
          </div>
        )}
      </div>
    </div>,
    document.body
  )
}

/* ══════════════════════════════════════════════════════════════════════════
   LiveFeed
   ══════════════════════════════════════════════════════════════════════════ */
export default function LiveFeed({ role = 'public' }) {
  const [cameras,      setCameras]      = useState([{ id: 0, label: 'Webcam', active: true }])
  const [selectedCam,  setSelectedCam]  = useState(0)
  const [streamLoaded, setStreamLoaded] = useState(false)
  const [streamError,  setStreamError]  = useState(false)
  const [retryCount,   setRetryCount]   = useState(0)
  const [status,       setStatus]       = useState(null)
  const [detections,   setDetections]   = useState([])
  const [modal,        setModal]        = useState(null)
  const [snapLoading,  setSnapLoading]  = useState(false)
  const [objectFit,    setObjectFit]    = useState('contain')
  const [quickRegOpen, setQuickRegOpen] = useState(false)
  const [quickRegTarget, setQuickRegTarget] = useState(null)
  const [suspectAlert, setSuspectAlert] = useState(null)
  const [viewMode,     setViewMode]     = useState('grid')   // 'single' | 'grid'
  const [gridPage,     setGridPage]     = useState(0)
  const [fullscreenCam, setFullscreenCam] = useState(null)
  const [purgeWarn,    setPurgeWarn]    = useState(null)   // advance auto-purge warning
  const [rightPanelOpen, setRightPanelOpen] = useState(true)
  const [poseOn,       setPoseOn]       = useState(null)   // body/pose overlay master switch
  const [poseBusy,     setPoseBusy]     = useState(false)
  const [poseEngine,   setPoseEngineState] = useState('rtmpose')
  const [poseEngines,  setPoseEngines]  = useState([])     // [{id,label}]
  const [objectDetectionOn, setObjectDetectionOn] = useState(null)   // industrial object detection master switch
  const [objectDetectionBusy, setObjectDetectionBusy] = useState(false)
  const [namingBusyKey, setNamingBusyKey] = useState(null)

  /* ── Phase 2: machine-zone drawing (Station polygons) ────────────────────── */
  const [zoneMode,        setZoneMode]        = useState(false)   // draw-a-new-zone mode on/off
  const [zonePoints,      setZonePoints]      = useState([])      // [[x,y], ...] in native frame coords
  const [zoneClosed,      setZoneClosed]      = useState(false)   // polygon finished, naming form open
  const [zoneName,        setZoneName]        = useState('')
  const [zoneRelevantPrompts, setZoneRelevantPrompts] = useState([])
  const [availablePrompts, setAvailablePrompts] = useState([])    // CUSTOM_DETECTION_PROMPTS, for the picker
  const [zonePromptInput, setZonePromptInput] = useState('')      // Phase A: free-text "add a tool" field
  // Phase A: the picker list as it was when this zone form was opened —
  // saveZone diffs against this (not the live availablePrompts state,
  // which this same form may have already appended to) to know exactly
  // which typed names are actually new to the global vocabulary.
  const startingAvailablePromptsRef = useRef([])
  const [allStations,     setAllStations]     = useState([])      // every camera's stations, unfiltered — Grid/Fullscreen views need other cameras' zones too, not just selectedCam's
  const [zoneSaving,      setZoneSaving]      = useState(false)
  const [zoneNaturalSize, setZoneNaturalSize] = useState(null)    // {w,h} — the live img's native resolution
  const svgRef = useRef(null)

  const showCamCtrl = role === 'superadmin'
  const imgKey      = `${selectedCam}-${retryCount}`

  /* ── Derived state (above all useEffect blocks) ─────────────────────────── */
  const selectedCamObj = cameras.find(c => c.id === selectedCam) || cameras[0]
  const isStopped = selectedCamObj?.state === 'stopped'

  const selectedCamRef = useRef(selectedCam)
  selectedCamRef.current = selectedCam
  const camerasRef = useRef(cameras)
  camerasRef.current = cameras

  /* ── Body / pose overlay master switch + model selector ────────────────── */
  useEffect(() => {
    let alive = true
    fetch(`${API}/api/system/pose-settings`)
      .then(r => r.ok ? r.json() : null)
      .then(d => {
        if (!alive || !d) return
        setPoseOn(!!d.enabled)
        if (d.engine) setPoseEngineState(d.engine)
        if (Array.isArray(d.engines)) setPoseEngines(d.engines)
      })
      .catch(() => {})
    return () => { alive = false }
  }, [])

  const postPose = useCallback(async (body) => {
    setPoseBusy(true)
    try {
      const r = await fetch(`${API}/api/system/pose-settings`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (r.ok) {
        const d = await r.json()
        setPoseOn(!!d.enabled)
        if (d.engine) setPoseEngineState(d.engine)
      }
    } catch {}
    setPoseBusy(false)
  }, [])

  const togglePose = useCallback(() => {
    if (poseOn == null) return
    postPose({ enabled: !poseOn })
  }, [poseOn, postPose])

  /* ── Ad-hoc: Object Detection quick toggle (Live Feed page) ─────────────── */
  useEffect(() => {
    let alive = true
    fetch(`${API}/api/system/pipeline-settings`)
      .then(r => r.ok ? r.json() : null)
      .then(d => {
        if (!alive || !d) return
        setObjectDetectionOn(!!d.object_detector_enabled)
        setAvailablePrompts(Array.isArray(d.custom_detection_prompts) ? d.custom_detection_prompts : [])
      })
      .catch(() => {})
    return () => { alive = false }
  }, [])

  const toggleObjectDetection = useCallback(async () => {
    if (objectDetectionOn == null) return
    setObjectDetectionBusy(true)
    try {
      const r = await fetch(`${API}/api/system/pipeline-settings`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ object_detector_enabled: !objectDetectionOn }),
      })
      if (r.ok) {
        const d = await r.json()
        setObjectDetectionOn(!!d.object_detector_enabled)
      }
    } catch {}
    setObjectDetectionBusy(false)
  }, [objectDetectionOn])

  /* ── Ad-hoc: "Name this object" — crops the current raw frame at the
      detection's bbox and uploads it as a new named object's reference
      photo, mirroring VideoAnalyze.jsx's own client-side crop approach. */
  const nameLiveObject = useCallback(async (obj, key) => {
    const name = window.prompt('Name this object (e.g. "Bob\'s phone", "Wrench #3"):', '')
    if (name == null || !name.trim()) return
    setNamingBusyKey(key)
    try {
      const imgRes = await fetch(`${API}/snapshot?camera_id=${obj.camera_id}`)
      if (!imgRes.ok) throw new Error('Could not capture a frame')
      const blob = await imgRes.blob()
      const bitmap = await createImageBitmap(blob)
      const [x1, y1, x2, y2] = obj.bbox
      const cropW = Math.max(1, Math.round(x2 - x1))
      const cropH = Math.max(1, Math.round(y2 - y1))
      const canvas = document.createElement('canvas')
      canvas.width = cropW
      canvas.height = cropH
      canvas.getContext('2d').drawImage(bitmap, x1, y1, cropW, cropH, 0, 0, cropW, cropH)
      const cropBlob = await new Promise(res => canvas.toBlob(res, 'image/png'))
      const formData = new FormData()
      formData.append('name', name.trim())
      formData.append('file', cropBlob, 'object.png')
      const saveRes = await fetch(`${API}/api/named-objects`, { method: 'POST', body: formData })
      if (!saveRes.ok) {
        const errJson = await saveRes.json().catch(() => ({}))
        throw new Error(errJson.detail || 'Could not save named object')
      }
      alert(`Saved "${name.trim()}". It will be recognized automatically the next time it's detected.`)
    } catch (e) {
      alert(`Failed to save named object: ${e.message}`)
    } finally {
      setNamingBusyKey(null)
    }
  }, [])

  /* ── Auto-retry stream on error (handles camera warm-up on first load) ─── */
  useEffect(() => {
    if (!streamError || isStopped) return
    const t = setTimeout(() => {
      setStreamError(false)
      setRetryCount(n => n + 1)
    }, 5000)
    return () => clearTimeout(t)
  }, [streamError, isStopped])

  /* ── Advance warning before the scheduled auto-purge (≤ 3 days away) ────── */
  useEffect(() => {
    fetch(`${API}/retention/settings`)
      .then(r => r.ok ? r.json() : null)
      .then(d => {
        if (d && d.days_until_purge != null && d.days_until_purge <= 3) {
          if (localStorage.getItem('purgeWarnAck') !== d.next_purge) setPurgeWarn(d)
        }
      })
      .catch(() => {})
  }, [])

  const dismissPurgeWarn = () => {
    if (purgeWarn?.next_purge) localStorage.setItem('purgeWarnAck', purgeWarn.next_purge)
    setPurgeWarn(null)
  }

  const fetchCameras = useCallback(() => {
    fetch(`${API}/cameras`)
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setCameras(d))
      .catch(() => {})
  }, [])

  /* ── Fetch camera list (and re-poll so added cameras appear) ───────────── */
  useEffect(() => {
    fetchCameras()
    const t = setInterval(fetchCameras, 5000)
    return () => clearInterval(t)
  }, [fetchCameras])

  /* ── Poll stream status ────────────────────────────────────────────────── */
  useEffect(() => {
    const tick = async () => {
      try {
        const r = await fetch(`${API}/stream/status`, { signal: AbortSignal.timeout(1500) })
        if (r.ok) {
          const j = await r.json()
          setStatus(j)
          // MJPEG <img> onLoad is unreliable, so reveal the feed as soon as the
          // backend reports a running camera — frames are already flowing.
          if (j && (j.fps > 0 || j.active_sources > 0)) setStreamLoaded(true)
        }
      } catch {}
    }
    tick()
    const t = setInterval(tick, 1000)
    return () => clearInterval(t)
  }, [])

  /* ── Poll recent detections ────────────────────────────────────────────── */
  useEffect(() => {
    const tick = async () => {
      try {
        const r = await fetch(`${API}/detections/recent?limit=12`, { signal: AbortSignal.timeout(2000) })
        if (r.ok) setDetections(await r.json())
      } catch {}
    }
    tick()
    const t = setInterval(tick, 2000)
    return () => clearInterval(t)
  }, [])

  /* ── SSE camera events ─────────────────────────────────────────────────── */
  useEffect(() => {
    const es = new EventSource(`${API}/cameras/events`)
    es.addEventListener('camera_removed', e => {
      try {
        const data = JSON.parse(e.data)
        fetchCameras()
        if (data.camera_id === selectedCamRef.current) {
          const fallback = camerasRef.current.find(c => c.id !== data.camera_id)
          setSelectedCam(fallback?.id ?? 0)
          setStreamLoaded(false)
          setStreamError(false)
        }
      } catch {}
    })
    es.addEventListener('camera_discovered', () => {
      fetchCameras()
    })
    es.addEventListener('suspect_detected', e => {
      try { setSuspectAlert(JSON.parse(e.data)) } catch {}
    })
    return () => es.close()
  }, [fetchCameras])

  /* ── Camera switch ─────────────────────────────────────────────────────── */
  const handleCamSwitch = id => {
    if (id === selectedCam) return
    setSelectedCam(id)
    setStreamLoaded(false)
    setStreamError(false)
  }

  /* ── Reveal fallback ───────────────────────────────────────────────────────
     The multipart MJPEG <img> does not fire onLoad reliably across browsers.
     If no error has fired shortly after (re)mounting the stream, reveal it so
     frames that ARE arriving become visible instead of staying behind the
     "Connecting…" overlay forever. */
  useEffect(() => {
    if (isStopped || streamError) return
    const t = setTimeout(() => setStreamLoaded(true), 1800)
    return () => clearTimeout(t)
  }, [selectedCam, imgKey, isStopped, streamError])

  /* ── Stop / start ──────────────────────────────────────────────────────── */
  const toggleCamera = async () => {
    const action = isStopped ? 'start' : 'stop'
    try {
      const r = await fetch(`${API}/cameras/${selectedCam}/${action}`, { method: 'POST' })
      if (!r.ok) return
      if (isStopped) {
        setStreamLoaded(false)
        setStreamError(false)
        setRetryCount(n => n + 1)
      } else {
        setStreamLoaded(false)
      }
      fetchCameras()
    } catch {}
  }

  /* ── Snapshot ──────────────────────────────────────────────────────────── */
  const handleSnapshot = useCallback(async () => {
    setSnapLoading(true)
    try {
      const snapR = await fetch(`${API}/snapshot?camera_id=${selectedCam}`)
      if (!snapR.ok) return
      const blob = await snapR.blob()
      const url  = URL.createObjectURL(blob)
      const fd   = new FormData()
      fd.append('file', blob, 'snapshot.jpg')
      const recR   = await fetch(`${API}/recognize`, { method: 'POST', body: fd })
      const result = recR.ok ? await recR.json() : { faces: [] }
      setModal({ url, faces: result.faces || [] })
    } catch {}
    finally { setSnapLoading(false) }
  }, [selectedCam])

  /* ── Phase 2: machine-zone drawing ─────────────────────────────────────── */
  const fetchZones = useCallback(async () => {
    try {
      const r = await fetch(`${API}/api/stations`)
      if (!r.ok) return
      const all = await r.json()
      setAllStations(Array.isArray(all) ? all : [])
    } catch {}
  }, [])

  useEffect(() => { fetchZones() }, [fetchZones])

  // Zones for whichever camera is currently selected (single view) — Grid
  // and Fullscreen views read allStations directly and filter per-tile.
  const zones = useMemo(
    () => allStations.filter(s => s.camera_id === selectedCam),
    [allStations, selectedCam]
  )

  const resetZoneDraw = useCallback(() => {
    setZoneMode(false)
    setZonePoints([])
    setZoneClosed(false)
    setZoneName('')
    setZoneRelevantPrompts([])
    setZonePromptInput('')
  }, [])

  // The SVG's own getScreenCTM()/matrixTransform handle the screen-pixel ->
  // native-frame-pixel conversion (the overlay's viewBox is set to the live
  // img's naturalWidth/naturalHeight) — no manual scale-factor math to
  // maintain as the responsive layout resizes the displayed image.
  const handleZoneSvgClick = useCallback((e) => {
    if (!zoneMode || zoneClosed || !svgRef.current) return
    const svg = svgRef.current
    const pt = svg.createSVGPoint()
    pt.x = e.clientX
    pt.y = e.clientY
    const native = pt.matrixTransform(svg.getScreenCTM().inverse())
    setZonePoints(prev => [...prev, [Math.round(native.x), Math.round(native.y)]])
  }, [zoneMode, zoneClosed])

  const undoZonePoint = useCallback(() => setZonePoints(prev => prev.slice(0, -1)), [])
  const finishZonePolygon = useCallback(() => {
    if (zonePoints.length >= 3) {
      // Snapshot the picker as it stood before this form's own additions,
      // so saveZone can tell "typed just now" apart from "already a preset".
      startingAvailablePromptsRef.current = availablePrompts
      setZoneClosed(true)
    }
  }, [zonePoints, availablePrompts])

  const toggleZonePrompt = useCallback((p) => {
    setZoneRelevantPrompts(prev => prev.includes(p) ? prev.filter(x => x !== p) : [...prev, p])
  }, [])

  // Phase A: free-text tool naming — typing a name not already offered by
  // the pill picker adds it to this zone's selection AND (optimistically,
  // for immediate pill feedback) to the local picker list. The GLOBAL
  // detector vocabulary only gets updated when the zone is actually saved
  // (see saveZone) — typing here and cancelling the form must not mutate
  // shared config.
  const addZonePrompt = useCallback(() => {
    const name = zonePromptInput.trim().toLowerCase()
    if (!name) return
    setZoneRelevantPrompts(prev =>
      prev.some(p => p.toLowerCase() === name) ? prev : [...prev, name])
    setAvailablePrompts(prev =>
      prev.some(p => p.toLowerCase() === name) ? prev : [...prev, name])
    setZonePromptInput('')
  }, [zonePromptInput])

  const saveZone = useCallback(async () => {
    if (!zoneName.trim() || zonePoints.length < 3) return
    setZoneSaving(true)
    // Phase A: any typed-in tool name not already in the picker as it
    // stood when this form opened is new to the global detector
    // vocabulary — push it there first. Best-effort: a failure here
    // (e.g. offline) never blocks saving the zone itself, matching this
    // file's existing fire-and-forget style for secondary side effects.
    const starting = startingAvailablePromptsRef.current
    const newPrompts = zoneRelevantPrompts.filter(
      p => !starting.some(existing => existing.toLowerCase() === p.toLowerCase())
    )
    if (newPrompts.length > 0) {
      try {
        await fetch(`${API}/api/system/pipeline-settings`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ custom_detection_prompts: [...starting, ...newPrompts] }),
        })
      } catch {}
    }
    try {
      const r = await fetch(`${API}/api/stations`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: zoneName.trim(), camera_id: selectedCam,
          polygon: zonePoints, relevant_prompts: zoneRelevantPrompts,
        }),
      })
      if (r.ok) {
        resetZoneDraw()
        fetchZones()
      }
    } catch {}
    setZoneSaving(false)
  }, [zoneName, zonePoints, zoneRelevantPrompts, selectedCam, resetZoneDraw, fetchZones])

  // Two-click in-app confirm instead of window.confirm() — native confirm()
  // dialogs are silently suppressed (no dialog, no error, the call just
  // returns falsy) in some embedding contexts, e.g. an iframe or a desktop
  // webview without a "modals" allowance, which made the delete button
  // appear to do nothing at all. This never depends on that.
  const [zoneDeleteArmedId, setZoneDeleteArmedId] = useState(null)

  const requestDeleteZone = useCallback((id) => {
    setZoneDeleteArmedId(prev => (prev === id ? prev : id))
  }, [])

  const confirmDeleteZone = useCallback(async (id) => {
    setZoneDeleteArmedId(null)
    try {
      await fetch(`${API}/api/stations/${id}`, { method: 'DELETE' })
      fetchZones()
    } catch {}
  }, [fetchZones])

  return (
    <>
      <style>{`
        @keyframes live-pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.3; }
        }

        @keyframes detection-slide-in {
          from {
            opacity: 0;
            transform: translateY(-8px);
            filter: blur(2px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes alert-flash {
          0%, 100% {
            box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.4);
          }
          50% {
            box-shadow: 0 0 0 8px rgba(239, 68, 68, 0);
          }
        }

        @keyframes spin {
          to { transform: rotate(360deg); }
        }

        @keyframes camera-switch-in {
          from {
            opacity: 0;
            transform: scale(0.96);
            filter: blur(2px);
          }
          to {
            opacity: 1;
            transform: scale(1);
            filter: blur(0);
          }
        }

        @keyframes panel-slide-in {
          from {
            opacity: 0;
            transform: translateX(20px);
            filter: blur(4px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
            filter: blur(0);
          }
        }

        @keyframes header-fade-in {
          from {
            opacity: 0;
            transform: translateY(-8px);
            filter: blur(2px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        /* one equal-shape, equal-height control used across the Live header */
        .lf-ctl {
          height: 38px;
          min-width: 108px;
          padding: 0 16px;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          gap: 6px;
          border-radius: 10px;
          border: 1px solid var(--glass-border);
          background: var(--glass);
          -webkit-backdrop-filter: blur(14px) saturate(160%);
          backdrop-filter: blur(14px) saturate(160%);
          color: var(--text);
          font-family: var(--font-ui);
          font-size: 0.78rem;
          font-weight: 700;
          letter-spacing: 0.01em;
          white-space: nowrap;
          cursor: pointer;
          box-shadow: var(--shadow-sm), inset 0 1px 0 0 var(--glass-sheen);
          transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease, background 0.16s ease;
        }
        .lf-ctl:hover:not(:disabled)  { transform: translateY(-1px); border-color: var(--border-strong); }
        .lf-ctl:active:not(:disabled) { transform: translateY(1px) scale(0.985); }
        .lf-ctl:disabled              { opacity: 0.45; cursor: not-allowed; }
        .lf-ctl:focus-visible         { outline: none; box-shadow: 0 0 0 3.5px var(--accent-ring); }
        .lf-ctl-on {
          border-color: var(--success);
          background: color-mix(in srgb, var(--success) 16%, var(--glass));
          color: var(--success);
        }
        .lf-ctl-go   { border-color: var(--success); color: var(--success); }
        .lf-ctl-stop { border-color: var(--danger);  color: var(--danger); }
        .lf-ctl-select {
          -webkit-appearance: none; appearance: none;
          padding-right: 30px;
          background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%2394a3b8' stroke-width='3' stroke-linecap='round'%3E%3Cpath d='M6 9l6 6 6-6'/%3E%3C/svg%3E");
          background-repeat: no-repeat;
          background-position: right 12px center;
        }

        .cam-pill {
          transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
          will-change: transform, box-shadow, background;
        }

        .cam-pill:hover {
          transform: translateY(-2px);
          box-shadow: 0 4px 12px var(--accent-soft);
        }

        .cam-pill:active {
          transform: translateY(-1px);
        }

        .det-item {
          transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1);
          will-change: background, transform;
        }

        .det-item:hover {
          background: linear-gradient(90deg, var(--accent-soft) 0%, transparent 100%) !important;
          transform: translateX(2px);
        }

        .snap-btn {
          transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
          will-change: background, color, border-color, box-shadow, transform;
        }

        .snap-btn:hover:not(:disabled) {
          background: linear-gradient(135deg, var(--accent-strong) 0%, var(--accent-strong) 100%) !important;
          color: #fff !important;
          border-color: var(--accent-strong) !important;
          box-shadow: 0 4px 12px var(--accent-ring) !important;
          transform: translateY(-2px) !important;
        }

        .snap-btn:active:not(:disabled) {
          transform: translateY(-1px) !important;
        }

        .ph-btn:active:not(:disabled) {
          transform: scale(0.97);
        }
      `}</style>

      {/* ── Full-viewport container ───────────────────────────────────────── */}
      <div className="recording-tray" style={{
        display: 'flex', height: '100%', overflow: 'hidden', borderRadius: 0,
        animation: 'header-fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
      }}>

        {/* ════ LEFT — video area ══════════════════════════════════════════ */}
        <div style={{
          flex: 1,
          minWidth: 0,
          display: 'flex',
          flexDirection: 'column',
          padding: '14px 14px 14px 18px',
          gap: '10px',
          overflow: 'hidden',
          animation: 'header-fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.05s both',
          willChange: 'opacity'
        }}>

          {/* ── Advance auto-purge warning (red, bilingual) ──────────────── */}
          {purgeWarn && (
            <div style={{
              flexShrink: 0,
              padding: '12px 16px',
              borderRadius: '10px',
              background: 'rgba(239,68,68,0.12)',
              border: '1.5px solid var(--danger)',
              color: 'var(--danger)',
              display: 'flex',
              alignItems: 'flex-start',
              gap: '12px',
              fontSize: '0.82rem',
              lineHeight: 1.55,
              fontWeight: 600,
            }}>
              <span style={{ fontSize: '1.1rem', lineHeight: 1 }}>⚠</span>
              <div style={{ flex: 1 }}>
                <div>
                  On <strong>{new Date(purgeWarn.next_purge).toLocaleDateString()}</strong> all detection logs &amp;
                  face snapshots will be archived to <strong>{purgeWarn.export_path}</strong> and permanently
                  deleted from the system. Registered persons&apos; face data is not affected.
                </div>
                <div style={{ marginTop: '6px', color: 'var(--danger)' }}>
                  <strong>{new Date(purgeWarn.next_purge).toLocaleDateString()}</strong> को आपके सभी डिटेक्शन लॉग और
                  चेहरे के स्नैपशॉट <strong>{purgeWarn.export_path}</strong> में सहेजे जाएँगे और सिस्टम से स्थायी रूप
                  से हटा दिए जाएँगे। पंजीकृत व्यक्तियों के फेस डेटा पर कोई असर नहीं पड़ेगा।
                </div>
              </div>
              <button
                onClick={dismissPurgeWarn}
                style={{
                  flexShrink: 0,
                  background: 'var(--danger)', color: '#fff', border: 'none',
                  borderRadius: '7px', padding: '6px 16px', cursor: 'pointer',
                  fontSize: '0.8rem', fontWeight: 700,
                }}
              >
                OK
              </button>
            </div>
          )}

          {/* ── Header row 1: title + one equal-height control bar ─────────── */}
          <div style={{
            display: 'flex',
            alignItems: 'stretch',
            gap: '10px',
            flexShrink: 0,
            flexWrap: 'wrap',
            animation: 'header-fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
            willChange: 'opacity'
          }}>
            <CardRaised style={{ display: 'flex', alignItems: 'center', gap: '10px', flex: 1, minWidth: 240, padding: '10px 14px' }}>
              <div style={{
                width: '32px', height: '32px', borderRadius: '8px',
                background: 'linear-gradient(135deg, var(--accent-strong) 0%, var(--accent) 100%)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                flexShrink: 0,
              }}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M15 10l4.553-2.069A1 1 0 0 1 21 8.868V15.13a1 1 0 0 1-1.447.937L15 14" />
                  <rect x="2" y="7" width="13" height="10" rx="2" ry="2" fill="rgba(255,255,255,0.15)" stroke="#fff" />
                </svg>
              </div>
              <div style={{ minWidth: 0 }}>
                <Text3D as="h2" style={{ fontSize: '0.9rem', letterSpacing: '0.08em', margin: 0, lineHeight: 1 }}>
                  Live Camera Feed
                </Text3D>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '3px', fontWeight: 600 }}>
                  {selectedCamObj?.label} · {status ? `${status.fps} fps` : 'connecting…'}
                </div>
              </div>
            </CardRaised>

            {/* equal-height, equal-shape control cluster */}
            <div style={{ display: 'flex', alignItems: 'stretch', gap: '8px', flexWrap: 'wrap' }}>
              <button type="button" className="lf-ctl"
                onClick={() => setViewMode(m => m === 'single' ? 'grid' : 'single')}
                title={viewMode === 'single' ? 'Show multi-camera grid' : 'Show single camera'}>
                {viewMode === 'single' ? '▦ Grid' : '▢ Single'}
              </button>

              {role !== 'public' && poseOn != null && (
                <button type="button" className={`lf-ctl${poseOn ? ' lf-ctl-on' : ''}`}
                  onClick={togglePose} disabled={poseBusy}
                  title={poseOn ? 'Body detection ON — click to turn off' : 'Body detection OFF — click to turn on'}>
                  {poseBusy ? '…' : poseOn ? '◉ Body Detection' : '○ Body Detection'}
                </button>
              )}

              {role !== 'public' && objectDetectionOn != null && (
                <button type="button" className={`lf-ctl${objectDetectionOn ? ' lf-ctl-on' : ''}`}
                  onClick={toggleObjectDetection} disabled={objectDetectionBusy}
                  title={objectDetectionOn
                    ? 'Object detection ON (configurable tool/PPE vocabulary — see backend settings) — some extra processing lag. Click to turn off.'
                    : 'Object detection OFF — click to turn on (adds some lag)'}>
                  {objectDetectionBusy ? '…' : objectDetectionOn ? '◉ Object Detection' : '○ Object Detection'}
                </button>
              )}

              {showCamCtrl && viewMode === 'single' && (
                <button type="button" className={`lf-ctl${zoneMode ? ' lf-ctl-on' : ''}`}
                  onClick={() => (zoneMode ? resetZoneDraw() : setZoneMode(true))}
                  title={zoneMode ? 'Cancel drawing this machine zone' : 'Draw a new machine zone on this camera'}>
                  {zoneMode ? '✕ Cancel Zone' : '⬛ Draw Zone'}
                </button>
              )}

              {showCamCtrl && (
                <button type="button"
                  className={`lf-ctl ${isStopped ? 'lf-ctl-go' : 'lf-ctl-stop'}`}
                  onClick={toggleCamera}
                  title={isStopped ? 'Start selected camera' : 'Stop selected camera'}>
                  {isStopped ? '▶ Start' : '■ Stop'}
                </button>
              )}

              <button type="button" className="lf-ctl"
                onClick={handleSnapshot}
                disabled={!streamLoaded || snapLoading || isStopped || viewMode === 'grid'}>
                {snapLoading ? '⟳ Analyzing…' : '⧉ Snapshot'}
              </button>

              {role !== 'public' && poseOn && poseEngines.length > 0 && (
                <select className="lf-ctl lf-ctl-select"
                  value={poseEngine} disabled={poseBusy}
                  onChange={e => postPose({ engine: e.target.value })}
                  title="Which pose model runs the live body-detection overlay">
                  {poseEngines.map(en => (
                    <option key={en.id} value={en.id}>Model: {en.label}</option>
                  ))}
                </select>
              )}
            </div>
          </div>

          {/* ── Header row 2: camera selector + stop/start ───────────────── */}
          <div style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
            flexShrink: 0,
            animation: 'header-fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.15s both',
            willChange: 'opacity'
          }}>
            <CardRaised style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '10px 14px' }}>
              <span style={{
                fontSize: '0.7rem', fontWeight: 800, color: 'var(--text-subtle)',
                textTransform: 'uppercase', letterSpacing: '0.08em', flexShrink: 0,
              }}>
                Select
              </span>
              <div style={{ display: 'flex', gap: '6px', flex: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                {cameras.map((c, idx) => {
                  const isSelected = selectedCam === c.id
                  const isLive     = c.active && !(isStopped && isSelected)
                  return (
                    <Button3D key={c.id} onClick={() => handleCamSwitch(c.id)}
                      style={{
                        padding: '6px 13px', fontSize: '0.79rem', borderRadius: '7px',
                        background: isSelected ? 'linear-gradient(135deg, var(--accent-strong), var(--accent-strong))' : undefined,
                        color: isSelected ? '#fff' : undefined,
                        border: isSelected ? '1px solid var(--accent-strong)' : undefined,
                        animation: `camera-switch-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${idx * 0.04}s both`,
                      }}>
                      <span style={{
                        width: '6px', height: '6px', borderRadius: '50%', display: 'inline-block', flexShrink: 0,
                        background: isLive ? (isSelected ? 'rgba(255,255,255,0.9)' : 'var(--success)') : 'var(--border-strong)',
                        boxShadow: isLive && !isSelected ? '0 0 6px rgba(34,197,94,0.6)' : 'none',
                        animation: isLive ? 'live-pulse 1.4s ease-in-out infinite' : 'none',
                      }} />
                      {c.label}
                      {isSelected && isStopped && <span style={{ fontSize: '0.65rem', opacity: 0.7, fontWeight: 600 }}>· stopped</span>}
                    </Button3D>
                  )
                })}
              </div>
            </CardRaised>
          </div>

          {/* ── Multi-camera grid view ───────────────────────────────────── */}
          {viewMode === 'grid' && (
            <CameraGrid
              cameras={cameras}
              page={gridPage}
              setPage={setGridPage}
              onFullscreen={setFullscreenCam}
              allStations={allStations}
              occupiedIds={status?.occupied_station_ids || []}
            />
          )}

          {/* ── Stream container (single view) ───────────────────────────── */}
          {viewMode === 'single' && (
          <div className="card-raised" style={{
            flex: 1, minHeight: 0, position: 'relative',
            overflow: 'hidden', padding: 0,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            animation: 'camera-switch-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.2s both',
          }}>

            {/* Fullscreen current camera */}
            {streamLoaded && !isStopped && (
              <button
                onClick={() => setFullscreenCam(selectedCamObj)}
                title="View fullscreen"
                style={{
                  position: 'absolute', bottom: '12px', left: '12px', zIndex: 20,
                  background: 'rgba(0, 0, 0, 0.65)', backdropFilter: 'blur(8px)', color: '#fff',
                  border: '1px solid rgba(255, 255, 255, 0.15)', padding: '6px 11px',
                  borderRadius: '7px', fontSize: '0.78rem', cursor: 'pointer', lineHeight: 1, fontFamily: 'inherit',
                }}
              >⤢ Fullscreen</button>
            )}

            {/* Camera stopped state */}
            {isStopped && (
              <div style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '14px',
                animation: 'detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
                willChange: 'opacity'
              }}>
                <div style={{
                  width: '56px',
                  height: '56px',
                  borderRadius: '12px',
                  background: 'linear-gradient(135deg, var(--danger-soft) 0%, var(--surface-2) 100%)',
                  border: '2px solid var(--danger)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: '1.4rem',
                  color: 'var(--danger)',
                  boxShadow: '0 4px 12px rgba(239, 68, 68, 0.15)'
                }}>
                  ■
                </div>
                <div style={{ textAlign: 'center' }}>
                  <p style={{
                    color: 'var(--danger)',
                    fontWeight: 800,
                    fontSize: '0.95rem',
                    margin: '0 0 6px',
                    letterSpacing: '0.3px'
                  }}>
                    Camera Stopped
                  </p>
                  <p style={{
                    color: 'var(--text-subtle)',
                    fontSize: '0.8rem',
                    margin: 0,
                    maxWidth: '300px',
                    lineHeight: '1.5',
                    fontWeight: 500
                  }}>
                    {showCamCtrl ? 'Press Start to resume.' : 'Log in as admin to control the camera.'}
                  </p>
                </div>
              </div>
            )}

            {/* MJPEG stream */}
            {!isStopped && !streamError && (
              <img
                key={imgKey}
                src={`${API}/stream/${selectedCam}`}
                alt="Live camera feed"
                onLoad={(e) => {
                  setStreamLoaded(true)
                  setZoneNaturalSize({ w: e.target.naturalWidth, h: e.target.naturalHeight })
                }}
                onError={() => {
                  setStreamError(true)
                  setStreamLoaded(false)
                }}
                style={{
                  width: '100%',
                  height: '100%',
                  objectFit: objectFit,
                  display: 'block',
                  opacity: streamLoaded ? 1 : 0,
                  transition: 'opacity 0.5s cubic-bezier(0.16, 1, 0.3, 1)',
                  willChange: 'opacity'
                }}
              />
            )}

            {/* ── Phase 2: machine-zone overlay (draw new + show existing) ──── */}
            {viewMode === 'single' && !isStopped && !streamError && zoneNaturalSize && zoneNaturalSize.w > 0 && (
              <svg
                ref={svgRef}
                viewBox={`0 0 ${zoneNaturalSize.w} ${zoneNaturalSize.h}`}
                preserveAspectRatio={objectFit === 'cover' ? 'xMidYMid slice' : 'xMidYMid meet'}
                onClick={handleZoneSvgClick}
                style={{
                  position: 'absolute', inset: 0, width: '100%', height: '100%',
                  pointerEvents: zoneMode && !zoneClosed ? 'auto' : 'none',
                  cursor: zoneMode && !zoneClosed ? 'crosshair' : 'default',
                  zIndex: 15,
                }}
              >
                {!zoneMode && zones.map(z => {
                  // Phase L: same live-occupancy signal as ZoneOverlay —
                  // this editor surface shows the SAME saved zones, so it
                  // gets the same green-when-occupied treatment.
                  const occupied = (status?.occupied_station_ids || []).includes(z.id)
                  return (
                    <polygon key={z.id}
                      points={z.polygon.map(p => p.join(',')).join(' ')}
                      fill={occupied ? 'rgba(34,197,94,0.24)' : 'rgba(14,165,233,0.14)'}
                      stroke={occupied ? '#22c55e' : '#0ea5e9'}
                      strokeWidth={Math.max(1.5, zoneNaturalSize.w / 500)}
                    />
                  )
                })}
                {zoneMode && zonePoints.length > 0 && (
                  <polyline
                    points={zonePoints.map(p => p.join(',')).join(' ') + (zoneClosed ? ' ' + zonePoints[0].join(',') : '')}
                    fill={zoneClosed ? 'rgba(14,165,233,0.18)' : 'none'}
                    stroke="#0ea5e9" strokeWidth={Math.max(2, zoneNaturalSize.w / 400)}
                  />
                )}
                {zoneMode && zonePoints.map((p, i) => (
                  <circle key={i} cx={p[0]} cy={p[1]} r={Math.max(4, zoneNaturalSize.w / 160)}
                    fill="#0ea5e9" stroke="#fff" strokeWidth={2} />
                ))}
              </svg>
            )}

            {/* Draw-mode toolbar (point count, undo, finish) — offset below
                the LIVE badge (also top:12/left:12) so neither hides the
                other; a fixed offset rather than a conditional one since
                this must stay correct across every streamLoaded/isStopped
                combination, not just the common case. */}
            {zoneMode && !zoneClosed && (
              <div style={{
                position: 'absolute', top: '56px', left: '12px', zIndex: 20,
                display: 'flex', alignItems: 'center', gap: '8px',
              }}>
                <div style={{
                  background: 'rgba(0,0,0,0.65)', backdropFilter: 'blur(8px)', color: '#fff',
                  border: '1px solid rgba(255,255,255,0.15)', padding: '6px 11px',
                  borderRadius: '7px', fontSize: '0.78rem', lineHeight: 1,
                }}>
                  Click to place points ({zonePoints.length}) — need at least 3
                </div>
                <button type="button" className="lf-ctl" style={{ minWidth: 0, height: 32, padding: '0 12px' }}
                  onClick={undoZonePoint} disabled={zonePoints.length === 0}>
                  ↩ Undo
                </button>
                <button type="button" className="lf-ctl lf-ctl-go" style={{ minWidth: 0, height: 32, padding: '0 12px' }}
                  onClick={finishZonePolygon} disabled={zonePoints.length < 3}>
                  ✓ Finish
                </button>
              </div>
            )}

            {/* Naming form, shown once the polygon is closed — raised
                above the Fullscreen (bottom-left) and aspect-ratio Fit
                (bottom-right) buttons, which share this same bottom:12px
                row, so the form never sits on top of either. */}
            {zoneMode && zoneClosed && (
              <CardRaised style={{
                position: 'absolute', bottom: '56px', left: '12px', right: '12px', zIndex: 20,
                maxWidth: '420px', padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: '10px',
              }}>
                <input
                  type="text" placeholder="Machine / zone name (e.g. CNC Machine #3)"
                  value={zoneName} onChange={e => setZoneName(e.target.value)} autoFocus
                  style={{
                    width: '100%', boxSizing: 'border-box', padding: '8px 12px', borderRadius: '8px',
                    border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)',
                    fontSize: '0.85rem', fontFamily: 'inherit',
                  }}
                />
                <div>
                  <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-subtle)', marginBottom: '6px', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                    Relevant tools (optional)
                  </div>
                  <div style={{ display: 'flex', gap: '6px', marginBottom: availablePrompts.length > 0 ? '8px' : 0 }}>
                    <input
                      type="text" placeholder="Type a tool name (e.g. pipe wrench) and press Enter"
                      value={zonePromptInput} onChange={e => setZonePromptInput(e.target.value)}
                      onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addZonePrompt() } }}
                      style={{
                        flex: 1, minWidth: 0, boxSizing: 'border-box', padding: '6px 10px', borderRadius: '8px',
                        border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)',
                        fontSize: '0.8rem', fontFamily: 'inherit',
                      }}
                    />
                    <button type="button" className="lf-ctl" style={{ minWidth: 0, height: 'auto', padding: '0 12px' }}
                      onClick={addZonePrompt} disabled={!zonePromptInput.trim()}>
                      + Add
                    </button>
                  </div>
                  {availablePrompts.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                      {availablePrompts.map(p => {
                        const on = zoneRelevantPrompts.includes(p)
                        return (
                          <button key={p} type="button"
                            onClick={() => toggleZonePrompt(p)}
                            style={{
                              padding: '4px 10px', borderRadius: '999px', fontSize: '0.72rem', fontWeight: 700,
                              cursor: 'pointer', fontFamily: 'inherit',
                              border: `1px solid ${on ? 'var(--accent)' : 'var(--border)'}`,
                              background: on ? 'var(--accent-soft)' : 'var(--surface-2)',
                              color: on ? 'var(--accent)' : 'var(--text-subtle)',
                            }}>
                            {p}
                          </button>
                        )
                      })}
                    </div>
                  )}
                </div>
                <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
                  <button type="button" className="lf-ctl" onClick={resetZoneDraw} disabled={zoneSaving}>
                    Cancel
                  </button>
                  <button type="button" className="lf-ctl lf-ctl-go" onClick={saveZone} disabled={zoneSaving || !zoneName.trim()}>
                    {zoneSaving ? 'Saving…' : '✓ Save Zone'}
                  </button>
                </div>
              </CardRaised>
            )}

            {/* Existing-zones list (read/delete) — offset below the Faces
                badge (also top:12/right:12) for the same reason as the
                draw-mode toolbar above. Hidden when the camera is stopped
                (nothing to overlay it on, and its own persistence doesn't
                depend on this list being visible — see the Grid view's
                always-on "N zones" badge for that). */}
            {!zoneMode && !isStopped && zones.length > 0 && (
              <div style={{
                position: 'absolute', top: '56px', right: '12px', zIndex: 15,
                display: 'flex', flexDirection: 'column', gap: '6px', maxWidth: '220px',
              }}>
                {zones.map(z => {
                  const armed = zoneDeleteArmedId === z.id
                  return (
                    <div key={z.id} style={{
                      display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px',
                      background: armed ? 'rgba(220,38,38,0.85)' : 'rgba(0,0,0,0.65)', backdropFilter: 'blur(8px)', color: '#fff',
                      border: '1px solid rgba(255,255,255,0.15)', padding: '5px 8px 5px 10px',
                      borderRadius: '7px', fontSize: '0.72rem',
                    }}>
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{z.name}</span>
                      {showCamCtrl && (
                        <button type="button"
                          onClick={() => (armed ? confirmDeleteZone(z.id) : requestDeleteZone(z.id))}
                          onBlur={() => setZoneDeleteArmedId(prev => (prev === z.id ? null : prev))}
                          title={armed ? 'Click again to confirm delete' : 'Delete this zone'}
                          style={{
                            flexShrink: 0, background: 'transparent', border: 'none', color: '#fff',
                            cursor: 'pointer', fontSize: armed ? '0.68rem' : '0.85rem', fontWeight: armed ? 800 : 400,
                            lineHeight: 1, padding: '2px', whiteSpace: 'nowrap', fontFamily: 'inherit',
                          }}>
                          {armed ? 'Confirm?' : '✕'}
                        </button>
                      )}
                    </div>
                  )
                })}
              </div>
            )}

            {/* Connecting spinner */}
            {!isStopped && !streamLoaded && !streamError && (
              <div style={{
                position: 'absolute',
                inset: 0,
                background: 'var(--surface-2)',
                zIndex: 10,
                animation: 'detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
                willChange: 'opacity'
              }}>
                <LoadingSplash text={`Connecting to ${selectedCamObj?.label}…`} />
              </div>
            )}

            {/* Stream error */}
            {!isStopped && streamError && (
              <div style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '14px',
                animation: 'detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
                willChange: 'opacity'
              }}>
                <div style={{
                  width: '56px',
                  height: '56px',
                  borderRadius: '12px',
                  background: 'linear-gradient(135deg, var(--danger-soft) 0%, var(--surface-2) 100%)',
                  border: '2px solid var(--danger)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: '1.6rem',
                  color: 'var(--danger)',
                  boxShadow: '0 4px 12px rgba(239, 68, 68, 0.15)',
                  animation: 'alert-flash 2s ease-in-out infinite',
                  willChange: 'box-shadow'
                }}>
                  
                </div>
                <div style={{ textAlign: 'center' }}>
                  <p style={{
                    color: 'var(--danger)',
                    fontWeight: 800,
                    fontSize: '0.95rem',
                    margin: '0 0 6px',
                    letterSpacing: '0.3px'
                  }}>
                    Stream Unavailable
                  </p>
                  <p style={{
                    color: 'var(--text-subtle)',
                    fontSize: '0.8rem',
                    margin: '0 0 14px',
                    maxWidth: '300px',
                    lineHeight: '1.5',
                    fontWeight: 500
                  }}>
                    Backend offline or camera not accessible.
                  </p>
                  <button
                    onClick={() => {
                      setStreamError(false)
                      setRetryCount(n => n + 1)
                    }}
                    className="ph-btn"
                    style={{
                      background: 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)',
                      border: '1.5px solid var(--border)',
                      color: 'var(--text-muted)',
                      padding: '8px 18px',
                      borderRadius: '8px',
                      cursor: 'pointer',
                      fontSize: '0.83rem',
                      fontWeight: 700,
                      transition: 'all 0.3s ease',
                      textTransform: 'uppercase',
                      letterSpacing: '0.4px',
                      fontFamily: 'inherit',
                      boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04)',
                      willChange: 'background, box-shadow, transform'
                    }}
                    onMouseOver={e => {
                      e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border-strong) 100%)'
                      e.currentTarget.style.boxShadow = '0 4px 12px rgba(0, 0, 0, 0.08)'
                      e.currentTarget.style.transform = 'translateY(-2px)'
                    }}
                    onMouseOut={e => {
                      e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)'
                      e.currentTarget.style.boxShadow = '0 2px 8px rgba(0, 0, 0, 0.04)'
                      e.currentTarget.style.transform = 'translateY(0)'
                    }}
                  >
                    ↻ Retry
                  </button>
                </div>
              </div>
            )}

            {/* LIVE badge */}
            {streamLoaded && !isStopped && (
              <div style={{
                position: 'absolute',
                top: '12px',
                left: '12px',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                background: 'rgba(0, 0, 0, 0.65)',
                backdropFilter: 'blur(8px)',
                padding: '6px 12px',
                borderRadius: '999px',
                border: '1px solid rgba(255, 255, 255, 0.15)',
                animation: 'detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
                zIndex: 20,
                willChange: 'opacity'
              }}>
                <span style={{
                  width: '8px',
                  height: '8px',
                  borderRadius: '50%',
                  background: 'var(--danger)',
                  display: 'inline-block',
                  animation: 'live-pulse 1.4s ease-in-out infinite',
                  boxShadow: '0 0 8px rgba(239, 68, 68, 0.8)',
                  willChange: 'opacity'
                }} />
                <span style={{
                  color: '#fff',
                  fontSize: '0.7rem',
                  fontWeight: 800,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase'
                }}>
                  Live
                </span>
                <span style={{
                  color: 'rgba(255, 255, 255, 0.65)',
                  fontSize: '0.7rem',
                  fontWeight: 700,
                  letterSpacing: '0.2px'
                }}>
                  {selectedCamObj?.label}
                </span>
              </div>
            )}

            {/* Faces badge */}
            {streamLoaded && !isStopped && status?.faces_detected > 0 && (
              <div style={{
                position: 'absolute',
                top: '12px',
                right: '12px',
                background: 'var(--accent-strong)',
                backdropFilter: 'blur(8px)',
                padding: '6px 12px',
                borderRadius: '999px',
                fontSize: '0.7rem',
                fontWeight: 800,
                color: '#fff',
                letterSpacing: '0.08em',
                textTransform: 'uppercase',
                border: '1px solid rgba(255, 255, 255, 0.15)',
                animation: 'detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
                zIndex: 20,
                boxShadow: '0 4px 12px var(--accent-ring)',
                willChange: 'opacity'
              }}>
                {status.faces_detected} {status.faces_detected === 1 ? 'Face' : 'Faces'}
              </div>
            )}

            {/* Aspect Ratio Toggle */}
            {streamLoaded && !isStopped && (
              <button
                onClick={() => setObjectFit(prev => prev === 'contain' ? 'cover' : prev === 'cover' ? 'fill' : 'contain')}
                style={{
                  position: 'absolute',
                  bottom: '12px',
                  right: '12px',
                  background: 'rgba(0, 0, 0, 0.65)',
                  backdropFilter: 'blur(8px)',
                  color: '#fff',
                  border: '1px solid rgba(255, 255, 255, 0.15)',
                  padding: '6px 12px',
                  borderRadius: '7px',
                  fontSize: '0.7rem',
                  fontWeight: 700,
                  cursor: 'pointer',
                  zIndex: 20,
                  transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.4px',
                  fontFamily: 'inherit',
                  willChange: 'background, transform, box-shadow'
                }}
                onMouseOver={e => {
                  e.currentTarget.style.background = 'rgba(0, 0, 0, 0.8)'
                  e.currentTarget.style.boxShadow = '0 4px 12px rgba(0, 0, 0, 0.3)'
                  e.currentTarget.style.transform = 'translateY(-2px)'
                }}
                onMouseOut={e => {
                  e.currentTarget.style.background = 'rgba(0, 0, 0, 0.65)'
                  e.currentTarget.style.boxShadow = 'none'
                  e.currentTarget.style.transform = 'translateY(0)'
                }}
              >
                {objectFit === 'contain' ? 'Fit' : objectFit === 'cover' ? 'Crop' : '↔ Stretch'}
              </button>
            )}
          </div>
          )}
        </div>

        {/* ════ RIGHT — detections panel ═══════════════════════════════════ */}
        <div style={{
          display: 'flex', flexShrink: 0,
          animation: 'panel-slide-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
        }}>
          {/* Collapse toggle strip */}
          <div style={{
            width: '30px', flexShrink: 0,
            display: 'flex', flexDirection: 'column', alignItems: 'center',
            paddingTop: '14px',
            background: 'var(--surface)',
            borderLeft: '1px solid var(--border)',
            cursor: 'pointer',
            transition: 'background 0.15s ease',
          }}
            onClick={() => setRightPanelOpen(v => !v)}
            onMouseOver={e => e.currentTarget.style.background = 'var(--surface-3)'}
            onMouseOut={e => e.currentTarget.style.background = 'var(--surface)'}
            title={rightPanelOpen ? 'Collapse panel' : 'Expand panel'}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ color: 'var(--text-muted)', transition: 'transform 0.24s ease' }}>
              <polyline points={rightPanelOpen ? "9 18 15 12 9 6" : "15 18 9 12 15 6"} />
            </svg>
          </div>

          {/* Content */}
          <div className="card-raised" style={{
            width: rightPanelOpen ? '220px' : '0px',
            flexShrink: 0, borderRadius: 0,
            display: 'flex', flexDirection: 'column', overflow: 'hidden',
            transition: 'width 0.24s cubic-bezier(0.16,1,0.3,1)',
          }}>

          {/* Suspect / Scammer alert banner */}
          {(() => {
            const alerts = (status?.live_faces || []).filter(f => f.person_type === 'suspect' || f.person_type === 'scammer')
            if (!alerts.length) return null
            return (
              <div style={{
                padding: '10px 14px',
                flexShrink: 0,
                background: 'linear-gradient(135deg, var(--danger-soft) 0%, var(--surface-2) 100%)',
                borderBottom: '2px solid var(--danger)',
                animation: 'alert-flash 1.5s ease-in-out infinite',
                willChange: 'box-shadow'
              }}>
                <div style={{
                  fontSize: '0.62rem',
                  fontWeight: 800,
                  color: 'var(--danger)',
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  marginBottom: '7px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px'
                }}>
                  <span style={{
                    width: '7px',
                    height: '7px',
                    borderRadius: '50%',
                    background: 'var(--danger)',
                    display: 'inline-block',
                    animation: 'live-pulse 0.8s ease-in-out infinite',
                    willChange: 'opacity'
                  }} />
                  {alerts.some(a => a.person_type === 'scammer') ? 'FLAGGED PERSON' : 'RESTRICTED'}
                </div>
                {alerts.map((f, i) => (
                  <div key={i} style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '7px',
                    marginBottom: i < alerts.length - 1 ? '5px' : 0,
                    animation: `detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${i * 0.06}s both`,
                    willChange: 'opacity, transform'
                  }}>
                    <span style={{ fontSize: '0.95rem', flexShrink: 0 }}>
                      {f.person_type === 'scammer' ? '' : ''}
                    </span>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{
                        fontSize: '0.8rem',
                        fontWeight: 800,
                        color: 'var(--danger)',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap'
                      }}>
                        {f.name}
                      </div>
                    </div>
                    <span style={{
                      fontSize: '0.65rem',
                      fontWeight: 800,
                      padding: '2px 7px',
                      borderRadius: '5px',
                      background: 'var(--danger-soft)',
                      color: 'var(--danger)',
                      flexShrink: 0,
                      textTransform: 'uppercase'
                    }}>
                      {Math.round(f.sim * 100)}%
                    </span>
                  </div>
                ))}
              </div>
            )
          })()}

          {/* Live Now strip */}
          {status?.live_faces?.length > 0 && (
            <div style={{
              padding: '10px 14px',
              flexShrink: 0,
              background: 'linear-gradient(135deg, var(--success-soft) 0%, var(--surface-2) 100%)',
              borderBottom: '1.5px solid var(--success)'
            }}>
              <div style={{
                fontSize: '0.6rem',
                fontWeight: 800,
                color: 'var(--success)',
                letterSpacing: '0.1em',
                textTransform: 'uppercase',
                marginBottom: '8px',
                display: 'flex',
                alignItems: 'center',
                gap: '6px'
              }}>
                <span style={{
                  width: '6px',
                  height: '6px',
                  borderRadius: '50%',
                  background: 'var(--success)',
                  display: 'inline-block',
                  animation: 'live-pulse 1.4s ease-in-out infinite',
                  willChange: 'opacity'
                }} />
                Live Now
              </div>
              {status.live_faces.map((f, i, arr) => (
                <div key={i} style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginBottom: i < arr.length - 1 ? '6px' : 0,
                  animation: `detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${i * 0.05}s both`,
                  willChange: 'opacity, transform'
                }}>
                  <span style={{
                    fontSize: '0.78rem',
                    fontWeight: 800,
                    color: f.status === 'known'
                      ? (f.person_type === 'suspect' ? 'var(--warning)' : f.person_type === 'scammer' ? 'var(--danger)' : 'var(--accent)')
                      : f.status === 'uncertain' ? 'var(--warning)'
                      : 'var(--danger)',
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    maxWidth: f.status === 'unknown' ? '90px' : '140px',
                    letterSpacing: '0.2px'
                  }}>
                    {f.status === 'unknown'
                      ? (f.unknown_seq ? `Unknown #${f.unknown_seq}` : 'UNKNOWN')
                      : f.status === 'uncertain'
                      ? `? ${f.name}`
                      : f.name}
                  </span>
                  {f.status === 'unknown' ? (
                    <button
                      onClick={() => { setQuickRegTarget({ box: f.box, cameraId: f.camera_id ?? selectedCam }); setQuickRegOpen(true) }}
                      title="Register this unknown person"
                      style={{
                        flexShrink: 0,
                        padding: '3px 8px',
                        borderRadius: '6px',
                        border: '1.5px solid var(--success)',
                        background: 'var(--success-soft)',
                        color: 'var(--success)',
                        fontSize: '0.65rem',
                        fontWeight: 800,
                        cursor: 'pointer',
                        fontFamily: 'inherit',
                        letterSpacing: '0.3px',
                        textTransform: 'uppercase',
                        transition: 'all 0.2s ease',
                        whiteSpace: 'nowrap',
                      }}
                      onMouseOver={e => { e.currentTarget.style.boxShadow = '0 2px 8px rgba(34,197,94,0.3)'; e.currentTarget.style.transform = 'translateY(-1px)' }}
                      onMouseOut={e => { e.currentTarget.style.boxShadow = 'none'; e.currentTarget.style.transform = 'translateY(0)' }}
                    >
                      + Register
                    </button>
                  ) : (
                    <span style={{
                      fontSize: '0.68rem',
                      fontWeight: 800,
                      color: f.sim >= 0.7 ? 'var(--success)' : 'var(--warning)',
                      background: 'var(--surface)',
                      borderRadius: '5px',
                      padding: '2px 7px',
                      flexShrink: 0,
                      boxShadow: '0 1px 3px rgba(0, 0, 0, 0.08)',
                      textTransform: 'uppercase',
                      letterSpacing: '0.3px'
                    }}>
                      {Math.round(f.sim * 100)}%
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Ad-hoc — Detected Objects strip (phone, bottle, tool, etc — 'person'
              excluded since face/pose already track people). Only shown when
              the object detector is on and has found something, or when it's
              on but has found nothing yet (so it's clear the feature is active,
              not silently broken). */}
          {objectDetectionOn && (
            <div style={{
              padding: '10px 14px', flexShrink: 0,
              background: 'linear-gradient(135deg, rgba(14,165,233,0.12) 0%, var(--surface-2) 100%)',
              borderBottom: '1.5px solid var(--accent)',
            }}>
              <div style={{
                fontSize: '0.6rem', fontWeight: 800, color: 'var(--accent)',
                letterSpacing: '0.1em', textTransform: 'uppercase', marginBottom: '8px',
                display: 'flex', alignItems: 'center', gap: '6px',
              }}>
                <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--accent)', animation: 'live-pulse 1.4s ease-in-out infinite' }} />
                Detected Objects
              </div>
              {(status?.live_objects?.length > 0) ? status.live_objects.map((o, i) => {
                const key = `${o.camera_id}-${i}`
                const label = o.matched_name || o.class_label
                const modelTag = (o.detected_by || []).map(b => BACKEND_LABELS[b] || b).join(' + ')
                return (
                  <div key={key} style={{
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                    marginBottom: i < status.live_objects.length - 1 ? '6px' : 0,
                  }}>
                    <div style={{ display: 'flex', flexDirection: 'column', minWidth: 0, maxWidth: '120px' }}>
                      <span style={{
                        fontSize: '0.78rem', fontWeight: 800,
                        color: o.matched_name ? 'var(--secondary)' : 'var(--accent)',
                        whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                      }}>
                        {label}
                      </span>
                      {modelTag && (
                        <span style={{
                          fontSize: '0.58rem', fontWeight: 700, color: 'var(--text-subtle)',
                          textTransform: 'uppercase', letterSpacing: '0.04em',
                          whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                        }}>
                          {modelTag}
                        </span>
                      )}
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span style={{
                        fontSize: '0.68rem', fontWeight: 800, color: 'var(--text-subtle)',
                        background: 'var(--surface)', borderRadius: '5px', padding: '2px 7px',
                      }}>
                        {Math.round((o.confidence || 0) * 100)}%
                      </span>
                      <button
                        onClick={() => nameLiveObject(o, key)}
                        disabled={namingBusyKey === key}
                        title="Name this object for future re-identification"
                        style={{
                          flexShrink: 0, padding: '3px 8px', borderRadius: '6px',
                          border: '1.5px solid var(--accent)', background: 'rgba(14,165,233,0.1)',
                          color: 'var(--accent)', fontSize: '0.65rem', fontWeight: 800, cursor: 'pointer',
                          fontFamily: 'inherit', letterSpacing: '0.3px', textTransform: 'uppercase',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {namingBusyKey === key ? '...' : (o.matched_name ? 'Re-name' : 'Name')}
                      </button>
                    </div>
                  </div>
                )
              }) : (
                <p style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', margin: 0 }}>
                  No objects detected right now — detection uses a configurable, swappable open-vocabulary model (see backend settings for the active tool/PPE vocabulary), not a fixed class list.
                </p>
              )}
            </div>
          )}

          {/* Live Activity strip — what each visible person is doing */}
          {status?.pose_enabled && (
            <div style={{
              padding: '10px 14px', flexShrink: 0,
              background: 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)',
              borderBottom: '1.5px solid var(--accent)',
            }}>
              <div style={{
                fontSize: '0.6rem', fontWeight: 800, color: 'var(--accent)',
                letterSpacing: '0.1em', textTransform: 'uppercase', marginBottom: '8px',
                display: 'flex', alignItems: 'center', gap: '6px',
              }}>
                <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--accent)', animation: 'live-pulse 1.4s ease-in-out infinite' }} />
                Live Activity
              </div>
              {(status.live_activity?.length > 0) ? status.live_activity.map((a, i, arr) => {
                const smoking = a.state === 'smoking'
                const notWorking = a.verdict === 'not_working' || a.posture === 'LYING'
                const c = smoking ? 'var(--warning)' : notWorking ? 'var(--danger)' : 'var(--success)'
                const label = smoking ? 'Smoking (est.)'
                  : a.posture === 'LYING' ? 'Lying · Not working'
                  : notWorking ? `Not working${a.still_seconds ? ` · ${a.still_seconds}s still` : ''}`
                  : (a.posture === 'WALKING' ? 'Walking' : 'Working')
                const pretty = a.posture && a.posture !== 'UNKNOWN'
                  ? a.posture[0] + a.posture.slice(1).toLowerCase() : null
                return (
                  <div key={i} style={{
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                    marginBottom: i < arr.length - 1 ? '7px' : 0, gap: '8px',
                  }}>
                    <span style={{ minWidth: 0, flex: 1 }}>
                      <span style={{ fontSize: '0.78rem', fontWeight: 800, color: a.identified ? 'var(--text)' : 'var(--text-subtle)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', display: 'block' }}>
                        {a.name}
                      </span>
                      <span style={{ fontSize: '0.62rem', color: 'var(--text-subtle)' }}>
                        {pretty ? `${pretty} · ` : ''}move {Math.round((a.move_score || 0) * 100)}%
                      </span>
                    </span>
                    <span style={{ display: 'flex', alignItems: 'center', gap: '5px', flexShrink: 0 }}>
                      {/* Phase 3: machine-zone tool interaction flag */}
                      {a.interacting && a.interacting_tools?.length > 0 && (
                        <span title={`Interacting with: ${a.interacting_tools.join(', ')}`} style={{
                          fontSize: '0.64rem', fontWeight: 800, color: 'var(--accent)',
                          background: 'var(--accent-soft)', border: '1px solid var(--accent)',
                          borderRadius: '5px', padding: '2px 7px',
                          textTransform: 'none', letterSpacing: '0.1px', whiteSpace: 'nowrap',
                        }}>
                          ⚡ {a.interacting_tools[0]}{a.interacting_tools.length > 1 ? ` +${a.interacting_tools.length - 1}` : ''}
                        </span>
                      )}
                      <span style={{
                        fontSize: '0.64rem', fontWeight: 800, color: c, background: 'var(--surface)',
                        borderRadius: '5px', padding: '2px 7px',
                        boxShadow: '0 1px 3px rgba(0,0,0,0.08)', textTransform: 'uppercase', letterSpacing: '0.3px',
                      }}>
                        {label}
                      </span>
                    </span>
                  </div>
                )
              }) : (
                <div style={{ fontSize: '0.7rem', color: 'var(--text-subtle)' }}>
                  Waiting for a full-body view… stand back so the camera sees your torso and legs.
                </div>
              )}
            </div>
          )}

          {status && status.pose_enabled === false && (
            <div style={{ padding: '9px 14px', flexShrink: 0, fontSize: '0.68rem', color: 'var(--text-subtle)', borderBottom: '1px solid var(--surface-3)' }}>
              Body detection is off — turn on <strong>Body Detection</strong> in the header to see skeletons and what each worker is doing.
            </div>
          )}

          {/* Panel header */}
          <div style={{
            padding: '12px 16px',
            borderBottom: '1.5px solid var(--surface-3)',
            flexShrink: 0,
            background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
            animation: 'header-fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.2s both',
            willChange: 'opacity'
          }}>
            <div style={{
              fontSize: '0.65rem',
              fontWeight: 800,
              color: 'var(--text-subtle)',
              letterSpacing: '0.1em',
              textTransform: 'uppercase',
              marginBottom: '4px'
            }}>
              Recent Events
            </div>
            {detections.length > 0 && (
              <div style={{
                fontSize: '0.7rem',
                color: 'var(--border-strong)',
                fontWeight: 600,
                letterSpacing: '0.2px'
              }}>
                {detections.length} events
              </div>
            )}
          </div>

          {/* Detection list */}
          <div style={{
            flex: 1,
            overflowY: 'auto',
            padding: '10px',
            display: 'flex',
            flexDirection: 'column',
            gap: '6px',
            animation: 'panel-slide-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.25s both',
            willChange: 'opacity'
          }}>
            {detections.length === 0 ? (
              <div style={{
                flex: 1,
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                padding: '28px 16px',
                gap: '10px',
                animation: 'detection-slide-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
                willChange: 'opacity'
              }}>
                <div style={{
                  width: '40px',
                  height: '40px',
                  borderRadius: '10px',
                  background: 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)',
                  border: '1.5px solid var(--border)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: '1.1rem',
                  boxShadow: '0 2px 8px rgba(0,0,0,0.06)'
                }}>
                  
                </div>
                <span style={{
                  fontSize: '0.78rem',
                  color: 'var(--text-subtle)',
                  textAlign: 'center',
                  fontWeight: 600,
                  lineHeight: '1.4'
                }}>
                  Waiting for detections…
                </span>
              </div>
            ) : (
              detections.map((d, i) => {
                const isSuspect = d.person_type === 'suspect'
                const isScammer = d.person_type === 'scammer'
                const alertBg   = isScammer ? 'linear-gradient(135deg, var(--danger-soft) 0%, var(--surface-2) 100%)' : isSuspect ? 'linear-gradient(135deg, var(--warning-soft) 0%, var(--surface-2) 100%)' : 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)'
                const alertBorder = isScammer ? 'var(--danger)' : isSuspect ? 'var(--warning)' : 'var(--border)'
                return (
                  <div key={d.id ?? i} className="det-item" style={{
                    background: alertBg,
                    border: `1.5px solid ${alertBorder}`,
                    borderRadius: '9px',
                    padding: '10px 12px',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'flex-start',
                    animation: i === 0 ? 'detection-slide-in 0.28s ease-out both' : 'none',
                    cursor: 'default',
                    transition: 'all 0.2s cubic-bezier(0.16, 1, 0.3, 1)',
                    willChange: 'background, transform, box-shadow'
                  }}
                  onMouseOver={e => {
                    e.currentTarget.style.boxShadow = isScammer
                      ? '0 4px 12px rgba(239, 68, 68, 0.15)'
                      : isSuspect
                      ? '0 4px 12px rgba(245, 158, 11, 0.15)'
                      : '0 4px 12px var(--accent-soft)'
                    e.currentTarget.style.transform = 'translateX(2px)'
                  }}
                  onMouseOut={e => {
                    e.currentTarget.style.boxShadow = 'none'
                    e.currentTarget.style.transform = 'translateX(0)'
                  }}
                  >
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '5px',
                        marginBottom: '4px',
                        flexWrap: 'wrap'
                      }}>
                        <span style={{
                          color: statusColor(d.status),
                          fontWeight: 800,
                          fontSize: '0.8rem',
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          maxWidth: '120px',
                          letterSpacing: '0.2px'
                        }}>
                          {d.status === 'uncertain' ? `? ${d.person_name}` : (d.person_name || 'UNKNOWN')}
                        </span>
                        {(isSuspect || isScammer) && (
                          <span style={{
                            fontSize: '0.58rem',
                            fontWeight: 800,
                            flexShrink: 0,
                            padding: '2px 6px',
                            borderRadius: '4px',
                            background: isScammer ? 'var(--danger)' : 'var(--warning-soft)',
                            color: isScammer ? 'var(--danger)' : 'var(--warning)',
                            textTransform: 'uppercase',
                            letterSpacing: '0.3px'
                          }}>
                            {isScammer ? 'FLAGGED' : 'RESTRICTED'}
                          </span>
                        )}
                      </div>
                      <div style={{
                        color: 'var(--text-subtle)',
                        fontSize: '0.7rem',
                        fontWeight: 600,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                        letterSpacing: '0.2px'
                      }}>
                        {d.camera_source} · {relativeTime(d.detected_at)}
                      </div>
                    </div>
                    {d.status === 'unknown' ? (
                      <button
                        onClick={() => { setQuickRegTarget({ detectionId: d.id }); setQuickRegOpen(true) }}
                        title="Register this unknown person"
                        style={{
                          flexShrink: 0,
                          padding: '4px 10px',
                          borderRadius: '6px',
                          border: '1.5px solid var(--success)',
                          background: 'var(--success-soft)',
                          color: 'var(--success)',
                          fontSize: '0.62rem',
                          fontWeight: 800,
                          cursor: 'pointer',
                          fontFamily: 'inherit',
                          letterSpacing: '0.3px',
                          textTransform: 'uppercase',
                          marginLeft: '7px',
                          transition: 'all 0.2s ease',
                          whiteSpace: 'nowrap',
                        }}
                        onMouseOver={e => { e.currentTarget.style.boxShadow = '0 2px 8px rgba(34,197,94,0.3)'; e.currentTarget.style.transform = 'translateY(-1px)' }}
                        onMouseOut={e => { e.currentTarget.style.boxShadow = 'none'; e.currentTarget.style.transform = 'translateY(0)' }}
                      >
                        + Register
                      </button>
                    ) : d.similarity_score != null && (
                      <span style={{
                        color: d.similarity_score >= 0.7 ? 'var(--success)' : 'var(--warning)',
                        fontSize: '0.7rem',
                        fontWeight: 800,
                        background: 'var(--surface)',
                        border: `1.5px solid ${d.similarity_score >= 0.7 ? 'var(--success)' : 'var(--warning)'}`,
                        padding: '3px 7px',
                        borderRadius: '5px',
                        flexShrink: 0,
                        marginLeft: '7px',
                        boxShadow: `0 2px 6px ${d.similarity_score >= 0.7 ? 'rgba(34, 197, 94, 0.1)' : 'rgba(245, 158, 11, 0.1)'}`,
                        textTransform: 'uppercase',
                        letterSpacing: '0.3px'
                      }}
                        title='Match similarity'
                      >
                        {`${Math.round(d.similarity_score * 100)}%`}
                      </span>
                    )}
                  </div>
                )
              })
            )}
          </div>
        </div>
        </div>
      </div>

      {modal && <SnapshotModal data={modal} onClose={() => setModal(null)} />}

      {suspectAlert && <SuspectAlertModal alert={suspectAlert} onClose={() => setSuspectAlert(null)} />}

      {quickRegOpen && (
        <QuickRegisterModal
          cameraId={selectedCam}
          target={quickRegTarget}
          onClose={() => { setQuickRegOpen(false); setQuickRegTarget(null) }}
          onSuccess={() => { setQuickRegOpen(false); setQuickRegTarget(null) }}
        />
      )}

      {fullscreenCam && (
        <FullscreenCamera
          cam={fullscreenCam}
          cameras={cameras}
          onNavigate={setFullscreenCam}
          onClose={() => setFullscreenCam(null)}
          allStations={allStations}
          occupiedIds={status?.occupied_station_ids || []}
        />
      )}
    </>
  )
}

/* ── Sub-components ───────────────────────────────────────────────────────── */

function StatusChip({ label, value }) {
  return (
    <CardRaised style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '7px 12px', cursor: 'default' }}>
      <span style={{ color: 'var(--text-subtle)', fontSize: '0.65rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
        {label}
      </span>
      <span style={{ color: 'var(--accent)', fontSize: '0.85rem', fontWeight: 800, letterSpacing: '0.3px' }}>
        {value}
      </span>
    </CardRaised>
  )
}

function InfoRow({ label, value, ok }) {
  return (
    <div style={{
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      padding: '8px 0',
      borderBottom: '1px solid var(--surface-3)',
      transition: 'all 0.2s ease',
      willChange: 'background'
    }}
    onMouseOver={e => e.currentTarget.style.background = 'var(--surface-2)'}
    onMouseOut={e => e.currentTarget.style.background = 'transparent'}
    >
      <span style={{
        color: 'var(--text-subtle)',
        fontSize: '0.78rem',
        fontWeight: 600,
        letterSpacing: '0.2px'
      }}>
        {label}
      </span>
      <span style={{
        fontSize: '0.8rem',
        fontWeight: 800,
        color: ok === true
          ? 'var(--success)'
          : ok === false
          ? 'var(--danger)'
          : 'var(--text-muted)',
        letterSpacing: '0.3px',
        textTransform: 'uppercase'
      }}>
        {value}
      </span>
    </div>
  )
}

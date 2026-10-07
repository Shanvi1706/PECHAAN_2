import { useState, useEffect, useCallback, useRef } from 'react'
import PersonsList       from './PersonsList.jsx'
import ArchivedPersons   from './ArchivedPersons.jsx'
import VideoAnalyze      from './VideoAnalyze.jsx'
import VehicleIntelligence from './VehicleIntelligence.jsx'
import CheckInOut        from './CheckInOut.jsx'
import Settings          from './Settings.jsx'
import SystemInfo        from './SystemInfo.jsx'
import AttendanceReport  from './AttendanceReport.jsx'
import Premises          from './Premises.jsx'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuInput } from '../components/Neumorph.jsx'

const CAMERA_TYPE_OPTIONS = [
  { value: 'entry', label: 'Entry' },
  { value: 'exit',  label: 'Exit'  },
  { value: 'both',  label: 'Both'  },
]

/* ── Camera-type segmented control (Entry / Exit / Both) ──────────────────────
   Replaces the old tiny native <select> — a row of clearly-sized pill buttons
   so it's easy to see and tap which direction a camera is configured as. */
function CameraTypeSegment({ value, onChange, size = 'md' }) {
  const dims = size === 'sm'
    ? { padding: '5px 10px', fontSize: '0.72rem', gap: '4px' }
    : { padding: '8px 14px', fontSize: '0.82rem', gap: '6px' }
  return (
    <div style={{ display: 'inline-flex', gap: dims.gap, flexWrap: 'wrap' }}>
      {CAMERA_TYPE_OPTIONS.map(opt => {
        const active = (value || 'both') === opt.value
        return (
          <button
            key={opt.value}
            type="button"
            onClick={() => onChange(opt.value)}
            style={{
              padding: dims.padding,
              minHeight: size === 'sm' ? '28px' : '36px',
              borderRadius: '8px',
              cursor: 'pointer',
              fontSize: dims.fontSize,
              fontWeight: 700,
              fontFamily: 'inherit',
              border: `1.5px solid ${active ? 'var(--accent)' : 'var(--border)'}`,
              background: active ? 'var(--accent-soft)' : 'var(--surface)',
              color: active ? 'var(--accent)' : 'var(--text-muted)',
              transition: 'all 0.15s ease',
            }}
          >
            {opt.label}
          </button>
        )
      })}
    </div>
  )
}

/* ── Camera Controls panel ────────────────────────────────────────────────── */
function CameraControls() {
  const [cameras, setCameras]   = useState([])
  const [busy,    setBusy]      = useState({})
  const [loading, setLoading]   = useState(true)

  // Drag-and-drop reorder state
  const [dragIdx, setDragIdx] = useState(null)  // row being dragged
  const [overIdx, setOverIdx] = useState(null)  // current drop target

  // ── Add-camera form ────────────────────────────────────────────────────────
  const [connType,   setConnType]   = useState('usb')   // 'usb' | 'rtsp' | 'rtmp'
  const [source,     setSource]     = useState('')
  const [label,      setLabel]      = useState('')
  const [cameraType, setCameraType] = useState('both')
  const [discovered, setDiscovered] = useState([])
  const [adding,     setAdding]     = useState(false)
  const [testing,    setTesting]    = useState(false)
  const [feedback,   setFeedback]   = useState(null)    // {ok, msg}
  const [editingType, setEditingType] = useState(null)   // camera id being type-edited
  const [pendingType, setPendingType] = useState('')     // pending camera_type value

  const refresh = useCallback(() => {
    fetch('/cameras')
      .then(r => r.ok ? r.json() : [])
      .then(list => { setCameras(list); setLoading(false) })
      .catch(() => setLoading(false))
  }, [])

  useEffect(() => {
    refresh()
    const t = setInterval(refresh, 5000)
    return () => clearInterval(t)
  }, [refresh])

  // Discover USB devices once when the USB tab is selected.
  useEffect(() => {
    if (connType !== 'usb') return
    fetch('/cameras/discover')
      .then(r => r.ok ? r.json() : [])
      .then(setDiscovered)
      .catch(() => setDiscovered([]))
  }, [connType])

  const PLACEHOLDER = {
    usb:  '0 · 1 · 2  (USB device index)',
    rtsp: 'rtsp://user:pass@192.168.1.x:554/stream',
    rtmp: 'rtmp://192.168.1.x:1935/live/stream',
  }[connType]

  async function testCamera() {
    const src = source.trim()
    if (!src) return
    setTesting(true); setFeedback(null)
    try {
      const r = await fetch('/cameras/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source: src }),
      })
      const d = await r.json()
      setFeedback({ ok: !!d.ok, msg: d.message || (d.ok ? 'Reachable.' : 'Could not connect.') })
    } catch {
      setFeedback({ ok: false, msg: 'Network error — is the backend running?' })
    }
    setTesting(false)
  }

  async function addCamera() {
    const src = source.trim()
    if (!src) return
    // Block adding a source that's already configured (a second open of the
    // same /dev/videoN or URL would fail anyway).
    if (cameras.some(c => String(c.source) === String(src))) {
      setFeedback({ ok: false, msg: 'That camera is already added.' })
      return
    }
    setAdding(true); setFeedback(null)
    try {
      // USB indices are sent as integers; RTSP/RTMP/HTTP URLs stay strings.
      const payloadSrc = connType === 'usb' && /^\d+$/.test(src) ? parseInt(src, 10) : src
      const name = label.trim() || (connType === 'usb' ? `Camera ${src}` : `${connType.toUpperCase()} ${src}`)
      const r = await fetch('/cameras/add', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ source: payloadSrc, label: name, camera_type: cameraType }),
      })
      if (r.ok) {
        setSource(''); setLabel(''); setCameraType('both'); setFeedback({ ok: true, msg: `Added "${name}".` })
        await refresh()
      } else {
        const d = await r.json().catch(() => ({}))
        setFeedback({ ok: false, msg: d.detail || 'Failed to add camera.' })
      }
    } catch {
      setFeedback({ ok: false, msg: 'Network error — is the backend running?' })
    }
    setAdding(false)
  }

  async function toggle(cam) {
    const action = cam.active ? 'stop' : 'start'
    setBusy(b => ({ ...b, [cam.id]: true }))
    try {
      await fetch(`/cameras/${cam.id}/${action}`, { method: 'POST' })
      await refresh()
    } finally {
      setBusy(b => ({ ...b, [cam.id]: false }))
    }
  }

  async function removeCamera(cam) {
    if (!window.confirm(`Remove camera "${cam.label || cam.id}"? This cannot be undone.`)) return
    setBusy(b => ({ ...b, [cam.id]: true }))
    try {
      await fetch(`/cameras/${cam.id}`, { method: 'DELETE' })
      await refresh()
    } finally {
      setBusy(b => ({ ...b, [cam.id]: false }))
    }
  }

  // ── Drag-and-drop reordering ────────────────────────────────────────────────
  // Use refs for drag state to avoid stale closures (onDrop reads dragIdxRef
  // directly instead of the React state, which may not have flushed yet).
  const dragIdxRef = useRef(null)

  async function persistOrder(next) {
    // Optimistic local update — the user sees the new order immediately.
    setCameras(next)
    try {
      const r = await fetch('/cameras/reorder', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ order: next.map(c => c.id) }),
      })
      if (!r.ok) throw new Error(`reorder returned ${r.status}`)
    } catch {
      // Don't revert — the 5s auto-refresh will sync with the server.
      // A jarring snap-back is worse than a few seconds of optimistic state.
    }
  }

  const onDrop = (toIdx) => {
    const from = dragIdxRef.current
    dragIdxRef.current = null
    setDragIdx(null); setOverIdx(null)
    if (from == null || from === toIdx) return
    const next = [...cameras]
    const [moved] = next.splice(from, 1)
    next.splice(toIdx, 0, moved)
    persistOrder(next)
  }

  return (
    <>
      <style>{`
        @keyframes camera-container-in {
          0% {
            opacity: 0;
            transform: translateY(12px);
            filter: blur(4px);
          }
          100% {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes camera-item-in {
          0% {
            opacity: 0;
            transform: translateX(-12px);
            filter: blur(2px);
          }
          100% {
            opacity: 1;
            transform: translateX(0);
            filter: blur(0);
          }
        }

        @keyframes status-indicator-pulse {
          0%, 100% {
            opacity: 1;
          }
          50% {
            opacity: 0.6;
          }
        }

        @keyframes status-dot-glow {
          0%, 100% {
            box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.4);
          }
          50% {
            box-shadow: 0 0 0 6px rgba(34, 197, 94, 0);
          }
        }

        @keyframes button-hover-glow {
          0% {
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
          }
          100% {
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
          }
        }

        @keyframes info-message-in {
          0% {
            opacity: 0;
            transform: translateY(8px);
            filter: blur(2px);
          }
          100% {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes loading-fade {
          0%, 100% {
            opacity: 0.6;
          }
          50% {
            opacity: 1;
          }
        }

        @keyframes header-fade-in {
          0% {
            opacity: 0;
            transform: translateY(-8px);
            filter: blur(3px);
          }
          100% {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }
      `}</style>

      <div style={{
        padding: '32px 40px',
        maxWidth: '1100px',
        margin: '0 auto',
        width: '100%'
      }}>
        {/* Header */}
        <div style={{
          marginBottom: '32px',
          animation: 'header-fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
          willChange: 'transform, opacity'
        }}>
          <h1 style={{
            fontSize: '1.35rem',
            fontWeight: 700,
            letterSpacing: '0.1em',
            color: 'var(--text)',
            margin: 0,
            textTransform: 'uppercase',
            fontFamily: "'Rajdhani', 'Inter', sans-serif",
            background: 'linear-gradient(135deg, var(--text) 0%, var(--text-muted) 100%)',
            WebkitBackgroundClip: 'text',
            WebkitTextFillColor: 'transparent',
            backgroundClip: 'text'
          }}>
            Camera Controls
          </h1>
          <p style={{
            color: 'var(--text-muted)',
            fontSize: '0.85rem',
            margin: '8px 0 0',
            lineHeight: '1.5',
            fontWeight: 500,
            maxWidth: '600px'
          }}>
            Add, configure, start, stop and remove cameras. Settings are saved on the
            backend and restored automatically when the system restarts.
          </p>
        </div>

        {/* ── Add camera ──────────────────────────────────────────────────── */}
        <CardRaised style={{ padding: '20px 22px', marginBottom: '24px' }}>
          <div style={{
            fontWeight: 800, fontSize: '0.82rem', letterSpacing: '0.06em',
            textTransform: 'uppercase', color: 'var(--text)', marginBottom: '14px',
          }}>
            Add a Camera
          </div>

          {/* Connection type */}
          <div style={{ display: 'flex', gap: '8px', marginBottom: '14px', flexWrap: 'wrap' }}>
            {[
              { id: 'usb',  label: 'USB / Webcam' },
              { id: 'rtsp', label: 'RTSP (CCTV)' },
              { id: 'rtmp', label: 'RTMP Receiver' },
            ].map(opt => {
              const on = connType === opt.id
              return (
                <Button3D key={opt.id} green={on}
                  onClick={() => { setConnType(opt.id); setFeedback(null) }}
                  style={{ padding: '7px 16px', fontSize: '0.8rem' }}>
                  {on ? <BtnTxt color="#fff">{opt.label}</BtnTxt> : <BtnTxt>{opt.label}</BtnTxt>}
                </Button3D>
              )
            })}
          </div>

          {/* Discovered USB chips — only those not already added */}
          {connType === 'usb' && discovered.length > 0 && (() => {
            const addedSources = new Set(cameras.map(c => String(c.source)))
            const available = discovered.filter(cam => !addedSources.has(String(cam.index)))
            return (
              <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap', alignItems: 'center', marginBottom: '12px' }}>
                <span style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-subtle)', textTransform: 'uppercase', letterSpacing: '0.4px' }}>
                  {available.length ? 'Available:' : 'Detected:'}
                </span>
                {available.length === 0 ? (
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-subtle)', fontWeight: 500 }}>
                    All detected cameras are already added.
                  </span>
                ) : available.map((cam, i) => (
                  <button
                    key={i}
                    onClick={() => { setSource(String(cam.index)); if (!label.trim()) setLabel(cam.name) }}
                    style={{
                      padding: '5px 11px', borderRadius: '6px', cursor: 'pointer',
                      fontSize: '0.75rem', fontWeight: 700, fontFamily: 'inherit',
                      border: `1.5px solid ${source === String(cam.index) ? 'var(--accent)' : 'var(--border)'}`,
                      background: source === String(cam.index) ? 'var(--accent-soft)' : 'var(--surface)',
                      color: 'var(--text-muted)',
                    }}
                  >
                    {cam.index} · {cam.name}
                  </button>
                ))}
              </div>
            )
          })()}

          {/* Source + label inputs */}
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
            <NeuInput value={source} onChange={e => setSource(e.target.value)}
              placeholder={PLACEHOLDER}
              onKeyDown={e => e.key === 'Enter' && addCamera()}
              style={{ flex: '1 1 280px', minWidth: '220px' }}
            />
            <NeuInput value={label} onChange={e => setLabel(e.target.value)}
              placeholder="Camera name (e.g. Front Door)"
              onKeyDown={e => e.key === 'Enter' && addCamera()}
              style={{ flex: '1 1 200px', minWidth: '160px' }}
            />
            <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <span style={{ fontSize: '0.62rem', fontWeight: 800, color: 'var(--text-subtle)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                Camera Type
              </span>
              <CameraTypeSegment value={cameraType} onChange={setCameraType} />
            </div>
            {(connType === 'rtsp' || connType === 'rtmp') && (
              <Button3D onClick={testCamera} disabled={!source.trim() || testing}>
                <BtnTxt>{testing ? 'Testing…' : 'Test'}</BtnTxt>
              </Button3D>
            )}
            <Button3D green onClick={addCamera} disabled={!source.trim() || adding}>
              <BtnTxt color="#fff">{adding ? 'Adding…' : 'Add Camera'}</BtnTxt>
            </Button3D>
          </div>

          {feedback && (
            <div style={{
              marginTop: '12px', fontSize: '0.8rem', fontWeight: 600,
              color: feedback.ok ? 'var(--success)' : 'var(--danger)',
            }}>
              {feedback.ok ? '✓ ' : '✕ '}{feedback.msg}
            </div>
          )}
        </CardRaised>

        {/* Content */}
        {loading ? (
          <div style={{
            color: 'var(--text-subtle)',
            fontSize: '0.9rem',
            padding: '48px 24px',
            textAlign: 'center',
            animation: 'camera-container-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
            willChange: 'opacity'
          }}>
            <div style={{
              width: '40px',
              height: '40px',
              borderRadius: '50%',
              border: '3px solid var(--border)',
              borderTopColor: 'var(--accent)',
              animation: 'spin 0.8s linear infinite',
              margin: '0 auto 16px',
              willChange: 'transform'
            }} />
            <span style={{ animation: 'loading-fade 1.5s ease-in-out infinite', display: 'inline-block' }}>
              Loading cameras…
            </span>
          </div>
        ) : cameras.length === 0 ? (
          <div style={{
            background: 'linear-gradient(135deg, var(--warning-soft) 0%, var(--surface-2) 100%)',
            border: '1.5px solid var(--warning)',
            borderRadius: '12px',
            padding: '20px 24px',
            color: 'var(--warning)',
            fontSize: '0.9rem',
            animation: 'camera-container-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
            willChange: 'transform, opacity',
            boxShadow: '0 4px 12px rgba(245, 158, 11, 0.1), inset 0 0 1px rgba(255, 255, 255, 0.5)',
            lineHeight: '1.6'
          }}>
            No cameras configured. Cameras start automatically when the system launches.
          </div>
        ) : (
          <div style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '14px',
            animation: 'camera-container-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
            willChange: 'transform, opacity'
          }}>
            {cameras.map((cam, idx) => (
              <div key={cam.id} style={{
                background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
                border: '1.5px solid var(--border)',
                borderRadius: '12px',
                padding: '18px 22px',
                boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04), inset 0 0 1px rgba(255, 255, 255, 0.8)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                flexWrap: 'wrap',
                gap: '16px',
                transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                animation: `camera-item-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) ${idx * 0.05}s both`,
                willChange: 'transform, opacity, box-shadow',
                position: 'relative',
                overflow: 'hidden',
                opacity: dragIdx === idx ? 0.4 : 1,
                outline: (overIdx === idx && dragIdx != null && dragIdx !== idx) ? '2px dashed var(--accent)' : 'none',
                outlineOffset: '2px',
              }}
              onDragOver={e => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; if (overIdx !== idx) setOverIdx(idx) }}
              onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOverIdx(null) }}
              onDrop={e => { e.preventDefault(); onDrop(idx) }}
              onMouseOver={e => {
                e.currentTarget.style.boxShadow = '0 4px 16px rgba(0, 0, 0, 0.08), inset 0 0 1px rgba(255, 255, 255, 0.8)'
                e.currentTarget.style.borderColor = 'var(--border-strong)'
                e.currentTarget.style.transform = 'translateY(-2px)'
              }}
              onMouseOut={e => {
                e.currentTarget.style.boxShadow = '0 2px 8px rgba(0, 0, 0, 0.04), inset 0 0 1px rgba(255, 255, 255, 0.8)'
                e.currentTarget.style.borderColor = 'var(--border)'
                e.currentTarget.style.transform = 'translateY(0)'
              }}
              >
                {/* Drag handle — grab here to reorder the dashboard grid sequence */}
                <div
                  draggable={true}
                  onDragStart={e => { e.stopPropagation(); dragIdxRef.current = idx; setDragIdx(idx); e.dataTransfer.effectAllowed = 'move' }}
                  onDragEnd={() => { dragIdxRef.current = null; setDragIdx(null); setOverIdx(null) }}
                  title="Drag to reorder"
                  style={{
                    display: 'flex', alignItems: 'center', gap: '8px',
                    cursor: 'grab', userSelect: 'none', marginRight: '2px',
                    color: 'var(--text-subtle)', alignSelf: 'stretch',
                  }}
                >
                  <span style={{ fontSize: '1.05rem', lineHeight: 1, letterSpacing: '-2px' }}>⠿</span>
                  <span style={{
                    fontSize: '0.62rem', fontWeight: 800, color: 'var(--text-subtle)',
                    minWidth: '14px', textAlign: 'center',
                  }}>{idx + 1}</span>
                </div>

                {/* Left Section - Camera Info */}
                <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flex: 1, minWidth: '200px' }}>
                  {/* Status Dot */}
                  <div style={{
                    width: '12px',
                    height: '12px',
                    borderRadius: '50%',
                    background: cam.active ? 'var(--success)' : 'var(--border-strong)',
                    boxShadow: cam.active ? '0 0 0 3px rgba(34, 197, 94, 0.2)' : 'none',
                    flexShrink: 0,
                    animation: cam.active ? 'status-dot-glow 2s ease-in-out infinite' : 'none',
                    willChange: 'box-shadow'
                  }} />
                  
                  {/* Camera Details */}
                  <div style={{ flex: 1 }}>
                    <div style={{
                      fontWeight: 700,
                      color: 'var(--text)',
                      fontSize: '0.95rem',
                      letterSpacing: '0.3px'
                    }}>
                      {cam.label || `Camera ${cam.id}`}
                    </div>
                    <div style={{
                      fontSize: '0.75rem',
                      color: 'var(--text-subtle)',
                      marginTop: '4px',
                      fontWeight: 500,
                      wordBreak: 'break-all'
                    }}>
                      {cam.source !== undefined && cam.source !== null && `${cam.source} • `}
                      ID: {cam.id} • {cam.active ? 'Active' : 'Inactive'}
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '8px', flexWrap: 'wrap' }}>
                      <span style={{ fontSize: '0.62rem', fontWeight: 800, color: 'var(--text-subtle)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                        Type
                      </span>
                      {editingType === cam.id ? (
                        <>
                          <CameraTypeSegment value={pendingType} onChange={setPendingType} size="sm" />
                          <button onClick={async () => {
                            await fetch(`/cameras/${cam.id}/update`, {
                              method: 'POST',
                              headers: { 'Content-Type': 'application/json' },
                              body: JSON.stringify({ camera_type: pendingType }),
                            })
                            setEditingType(null)
                            refresh()
                          }} style={{ padding: '5px 10px', borderRadius: '6px', border: '1px solid var(--success)',
                            background: 'var(--success-soft)', color: 'var(--success)', fontSize: '0.7rem',
                            fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit' }}>✓ Save</button>
                          <button onClick={() => setEditingType(null)}
                            style={{ padding: '5px 10px', borderRadius: '6px', border: '1px solid var(--danger)',
                              background: 'var(--danger-soft)', color: 'var(--danger)', fontSize: '0.7rem',
                              fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit' }}>✕ Cancel</button>
                        </>
                      ) : (
                        <>
                          <span style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text)', textTransform: 'capitalize' }}>
                            {cam.camera_type || 'both'}
                          </span>
                          <button onClick={() => { setEditingType(cam.id); setPendingType(cam.camera_type || 'both') }}
                            style={{ padding: '4px 12px', borderRadius: '6px', border: '1px solid var(--border)',
                              background: 'var(--surface)', color: 'var(--text-muted)', fontSize: '0.7rem',
                              fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit' }}>
                            Edit
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                </div>

                {/* Right Section - Status & Button */}
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                  {/* Status Badge */}
                  <span style={{
                    padding: '5px 14px',
                    borderRadius: '9999px',
                    fontSize: '0.75rem',
                    fontWeight: 700,
                    background: cam.active
                      ? 'linear-gradient(135deg, var(--success-soft) 0%, var(--success) 100%)'
                      : 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)',
                    color: cam.active ? 'var(--success)' : 'var(--text-muted)',
                    border: `1.5px solid ${cam.active ? 'var(--success)' : 'var(--border-strong)'}`,
                    boxShadow: cam.active ? '0 2px 8px rgba(34, 197, 94, 0.1)' : 'none',
                    animation: cam.active ? 'status-indicator-pulse 2s ease-in-out infinite' : 'none',
                    willChange: 'opacity, box-shadow',
                    textTransform: 'uppercase',
                    letterSpacing: '0.5px'
                  }}>
                    {cam.active ? '● Running' : '○ Stopped'}
                  </span>

                  {/* Toggle Button */}
                  <button
                    onClick={() => toggle(cam)}
                    disabled={busy[cam.id]}
                    style={{
                      padding: '8px 20px',
                      borderRadius: '8px',
                      border: 'none',
                      fontSize: '0.85rem',
                      fontWeight: 700,
                      cursor: busy[cam.id] ? 'not-allowed' : 'pointer',
                      opacity: busy[cam.id] ? 0.65 : 1,
                      background: cam.active
                        ? 'linear-gradient(135deg, var(--danger-soft) 0%, var(--danger) 100%)'
                        : 'linear-gradient(135deg, var(--success-soft) 0%, var(--success) 100%)',
                      color: cam.active ? 'var(--danger)' : 'var(--success)',
                      transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                      boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04)',
                      fontFamily: 'inherit',
                      textTransform: 'uppercase',
                      letterSpacing: '0.5px',
                      willChange: 'opacity, transform, box-shadow'
                    }}
                    onMouseOver={e => {
                      if (!busy[cam.id]) {
                        e.currentTarget.style.boxShadow = '0 4px 16px rgba(0, 0, 0, 0.08)'
                        e.currentTarget.style.transform = 'translateY(-2px)'
                      }
                    }}
                    onMouseOut={e => {
                      e.currentTarget.style.boxShadow = '0 2px 8px rgba(0, 0, 0, 0.04)'
                      e.currentTarget.style.transform = 'translateY(0)'
                    }}
                  >
                    {busy[cam.id] ? (
                      <span style={{ animation: 'loading-fade 1s ease-in-out infinite' }}>⟳</span>
                    ) : (
                      <>
                        <span>{cam.active ? '■' : '▶'}</span>
                        <span>{cam.active ? 'Stop' : 'Start'}</span>
                      </>
                    )}
                  </button>

                  {/* Remove button */}
                  <button
                    onClick={() => removeCamera(cam)}
                    disabled={busy[cam.id]}
                    title={`Remove ${cam.label || cam.id}`}
                    style={{
                      padding: '8px 12px',
                      borderRadius: '8px',
                      border: '1.5px solid var(--border)',
                      fontSize: '0.85rem',
                      fontWeight: 700,
                      cursor: busy[cam.id] ? 'not-allowed' : 'pointer',
                      opacity: busy[cam.id] ? 0.5 : 1,
                      background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
                      color: 'var(--text-subtle)',
                      transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                      fontFamily: 'inherit',
                      lineHeight: 1,
                      willChange: 'opacity, transform, box-shadow, color, background, border-color'
                    }}
                    onMouseOver={e => {
                      if (!busy[cam.id]) {
                        e.currentTarget.style.background = 'linear-gradient(135deg, var(--danger-soft) 0%, var(--surface-2) 100%)'
                        e.currentTarget.style.borderColor = 'var(--danger)'
                        e.currentTarget.style.color = 'var(--danger)'
                        e.currentTarget.style.boxShadow = '0 4px 12px rgba(239, 68, 68, 0.15)'
                        e.currentTarget.style.transform = 'translateY(-2px)'
                      }
                    }}
                    onMouseOut={e => {
                      if (!busy[cam.id]) {
                        e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)'
                        e.currentTarget.style.borderColor = 'var(--border)'
                        e.currentTarget.style.color = 'var(--text-subtle)'
                        e.currentTarget.style.boxShadow = 'none'
                        e.currentTarget.style.transform = 'translateY(0)'
                      }
                    }}
                  >
                    ✕
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Info Footer */}
        <div style={{
          marginTop: '28px',
          fontSize: '0.8rem',
          color: 'var(--text-muted)',
          padding: '14px 18px',
          background: 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)',
          borderRadius: '10px',
          border: '1.5px solid var(--accent)',
          animation: 'info-message-in 0.5s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
          willChange: 'transform, opacity',
          boxShadow: '0 2px 8px var(--accent-soft), inset 0 0 1px rgba(255, 255, 255, 0.6)',
          lineHeight: '1.6'
        }}>
          <span style={{ fontWeight: 700, color: 'var(--accent-strong)' }}>ℹAuto-Refresh:</span> Camera list refreshes every 5 seconds. Stopping a camera pauses face detection and live streaming for that source.
        </div>
      </div>
    </>
  )
}

/* ── Main dashboard ──────────────────────────────────────────────────────────── */
/* Navigation now lives entirely in the app sidebar; this component just renders
   the content for the requested `section`. No top tab bar, no logout button. */
export default function AdminDashboard({ role, section = 'persons' }) {
  return (
    <>
      <style>{`
        @keyframes content-fade-in {
          0% {
            opacity: 0;
            transform: translateY(12px);
            filter: blur(4px);
          }
          100% {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }
      `}</style>

      <div style={{
        display: 'flex',
        flexDirection: 'column',
        height: '100%',
        background: 'var(--surface)'
      }}>
        {/* Content Area — the active section, selected from the sidebar */}
        <div style={{
          flex: 1,
          overflowY: 'auto',
          animation: 'content-fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
          willChange: 'opacity'
        }}>
          {section === 'persons'  && <PersonsList />}
          {section === 'archived' && <ArchivedPersons />}
          {section === 'report'   && <AttendanceReport role={role} />}
          {section === 'premises' && <Premises />}
          {section === 'cameras'  && <CameraControls />}
          {section === 'analyze'  && <VideoAnalyze />}
          {section === 'vehicle-intel' && <VehicleIntelligence />}
          {section === 'checkinout' && <CheckInOut role={role} />}
          {section === 'system'   && role === 'superadmin' && <Settings />}
          {section === 'sysinfo'  && role === 'superadmin' && <SystemInfo />}
        </div>
      </div>
    </>
  )
}
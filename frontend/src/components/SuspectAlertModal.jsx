import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { AlertTriangle } from 'lucide-react'
import { TrafficLights } from './Neumorph.jsx'
import { playAlertSound } from '../utils/alertSound.js'

/* Real-time popup shown the instant a Suspect-flagged person is recognized on
   any camera (pushed via the 'suspect_detected' SSE event — see LiveFeed.jsx).
   Liquid Glass window with a red danger accent and macOS traffic lights. */
export default function SuspectAlertModal({ alert, onClose }) {
  const [snapshots, setSnapshots] = useState([])

  useEffect(() => {
    playAlertSound()
  }, [alert?.person_id, alert?.detected_at])

  useEffect(() => {
    const h = e => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  useEffect(() => {
    if (!alert?.person_id) return
    let cancelled = false
    fetch(`/detections?person_id=${alert.person_id}&page=1&page_size=4`)
      .then(r => r.json())
      .then(d => {
        if (cancelled) return
        const paths = (d.items || [])
          .map(it => it.face_snapshot_path)
          .filter(Boolean)
        setSnapshots(paths)
      })
      .catch(() => {})
    return () => { cancelled = true }
  }, [alert?.person_id])

  if (!alert) return null

  const dt = alert.detected_at ? new Date(
    alert.detected_at.endsWith('Z') ? alert.detected_at : alert.detected_at + 'Z'
  ) : null

  return createPortal(
    <>
      <style>{`
        @keyframes suspect-backdrop-in { from { opacity: 0; } to { opacity: 1; } }
        @keyframes suspect-window-in {
          from { opacity: 0; transform: translateY(18px) scale(0.96); }
          to   { opacity: 1; transform: translateY(0) scale(1); }
        }
        @keyframes suspect-danger-flash {
          0%, 100% { box-shadow: var(--shadow-lg), 0 0 0 0 rgba(220,38,38,0.5); }
          50%      { box-shadow: var(--shadow-lg), 0 0 0 12px rgba(220,38,38,0); }
        }
      `}</style>
      <div onClick={e => e.target === e.currentTarget && onClose()} style={{
        position: 'fixed', inset: 0, zIndex: 500,
        background: 'var(--overlay)',
        backdropFilter: 'blur(14px) saturate(140%)',
        WebkitBackdropFilter: 'blur(14px) saturate(140%)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '16px',
        animation: 'suspect-backdrop-in 0.22s ease both',
      }}>
        <div className="mac-window" style={{
          width: '100%', maxWidth: '460px', maxHeight: '90vh', overflow: 'auto',
          borderColor: 'var(--danger)',
          animation: 'suspect-window-in 0.32s cubic-bezier(0.16,1,0.3,1) both, suspect-danger-flash 1.7s ease-in-out infinite',
        }}>
          {/* Title bar */}
          <div className="mac-window-titlebar" style={{
            background: 'linear-gradient(180deg, var(--danger-soft) 0%, transparent 90%)',
            color: 'var(--danger)',
          }}>
            <TrafficLights onClose={onClose} />
            <AlertTriangle size={15} />
            <span style={{ fontWeight: 800, letterSpacing: '0.02em' }}>RESTRICTED PERSON DETECTED</span>
          </div>

          {/* Body */}
          <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div>
              <div style={{ fontWeight: 800, fontSize: '1.05rem', color: 'var(--text)' }}>
                {alert.person_name || 'Unknown'}
              </div>
              {alert.pehchaan_id && (
                <div style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: '0.72rem', fontWeight: 700, color: 'var(--accent)', marginTop: '2px' }}>
                  {alert.pehchaan_id}
                </div>
              )}
            </div>

            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              <InfoChip label="Camera" value={alert.camera_source} />
              {dt && <InfoChip label="Date" value={dt.toLocaleDateString()} />}
              {dt && <InfoChip label="Time" value={dt.toLocaleTimeString()} />}
              {alert.threat_level && <InfoChip label="Alert Level" value={alert.threat_level} danger />}
            </div>

            {alert.suspect_reason && (
              <div style={{
                background: 'var(--danger-soft)', border: '1px solid var(--danger)', borderRadius: 'var(--radius-sm)',
                padding: '10px 14px', color: 'var(--danger)', fontSize: '0.82rem', fontWeight: 600,
              }}>
                {alert.suspect_reason}
              </div>
            )}

            {snapshots.length > 0 && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(90px, 1fr))', gap: '8px' }}>
                {snapshots.map((p, i) => (
                  <img key={i} src={`/storage/${p}`} alt={`snapshot ${i + 1}`} style={{
                    width: '100%', aspectRatio: '1', objectFit: 'cover',
                    borderRadius: 'var(--radius-sm)', border: '1px solid var(--danger)',
                  }} />
                ))}
              </div>
            )}

            <button onClick={onClose} className="btn btn-danger" style={{ marginTop: '4px', width: '100%' }}>
              Dismiss
            </button>
          </div>
        </div>
      </div>
    </>,
    document.body
  )
}

function InfoChip({ label, value, danger }) {
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', gap: '1px',
      padding: '5px 10px', borderRadius: 'var(--radius-sm)',
      background: danger ? 'var(--danger-soft)' : 'var(--surface-2)',
      border: `1px solid ${danger ? 'var(--danger)' : 'var(--border)'}`,
    }}>
      <span style={{ fontSize: '0.6rem', fontWeight: 700, textTransform: 'uppercase',
        letterSpacing: '0.06em', color: danger ? 'var(--danger)' : 'var(--text-subtle)' }}>{label}</span>
      <span style={{ fontSize: '0.78rem', fontWeight: 700, color: danger ? 'var(--danger)' : 'var(--text)' }}>{value}</span>
    </div>
  )
}

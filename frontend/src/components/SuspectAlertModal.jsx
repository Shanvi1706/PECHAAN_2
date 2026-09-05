import { useEffect, useState } from 'react'
import { playAlertSound } from '../utils/alertSound.js'

/* Real-time popup shown the instant a Suspect-flagged person is recognized on
   any camera (pushed via the 'suspect_detected' SSE event — see LiveFeed.jsx).
   Modeled on the existing SnapshotModal overlay/close pattern in this app. */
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

  return (
    <>
      <style>{`
        @keyframes suspect-modal-backdrop-in { from { opacity: 0; } to { opacity: 1; } }
        @keyframes suspect-modal-content-in {
          from { opacity: 0; transform: translateY(20px) scale(0.95); }
          to   { opacity: 1; transform: translateY(0) scale(1); }
        }
        @keyframes suspect-alert-flash {
          0%, 100% { box-shadow: 0 0 0 0 rgba(220,38,38,0.55); }
          50%      { box-shadow: 0 0 0 10px rgba(220,38,38,0); }
        }
      `}</style>
      <div onClick={e => e.target === e.currentTarget && onClose()} style={{
        position: 'fixed', inset: 0, zIndex: 500,
        background: 'rgba(0,0,0,0.75)', backdropFilter: 'blur(3px)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '16px',
        animation: 'suspect-modal-backdrop-in 0.25s ease both',
      }}>
        <div style={{
          background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
          border: '2px solid #dc2626', borderRadius: '16px',
          width: '100%', maxWidth: '460px', maxHeight: '90vh', overflow: 'auto',
          animation: 'suspect-modal-content-in 0.35s cubic-bezier(0.16,1,0.3,1) both, suspect-alert-flash 1.6s ease-in-out infinite',
          boxShadow: '0 25px 50px rgba(0,0,0,0.4)',
        }}>
          {/* Header */}
          <div style={{
            display: 'flex', justifyContent: 'space-between', alignItems: 'center',
            padding: '16px 20px', borderBottom: '1.5px solid var(--border)',
            background: 'linear-gradient(135deg, #dc2626, #991b1b)',
            borderRadius: '14px 14px 0 0',
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <span style={{ fontSize: '1.1rem' }}>⚠</span>
              <span style={{ fontWeight: 800, fontSize: '0.95rem', color: '#fff', letterSpacing: '0.3px' }}>
                RESTRICTED PERSON DETECTED
              </span>
            </div>
            <button onClick={onClose} style={{
              background: 'none', border: 'none', color: '#fff',
              cursor: 'pointer', fontSize: '1.2rem', padding: '2px 6px', fontFamily: 'inherit',
            }}>✕</button>
          </div>

          {/* Body */}
          <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div>
              <div style={{ fontWeight: 800, fontSize: '1.05rem', color: 'var(--text)' }}>
                {alert.person_name || 'Unknown'}
              </div>
              {alert.pehchaan_id && (
                <div style={{ fontFamily: 'monospace', fontSize: '0.72rem', fontWeight: 700, color: 'var(--accent-strong)', marginTop: '2px' }}>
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
                background: '#fef2f2', border: '1.5px solid #fecaca', borderRadius: '8px',
                padding: '10px 14px', color: '#991b1b', fontSize: '0.82rem', fontWeight: 600,
              }}>
                {alert.suspect_reason}
              </div>
            )}

            {snapshots.length > 0 && (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(90px, 1fr))', gap: '8px' }}>
                {snapshots.map((p, i) => (
                  <img key={i} src={`/storage/${p}`} alt={`snapshot ${i + 1}`} style={{
                    width: '100%', aspectRatio: '1', objectFit: 'cover',
                    borderRadius: '8px', border: '1.5px solid #fca5a5',
                  }} />
                ))}
              </div>
            )}

            <button onClick={onClose} style={{
              marginTop: '4px', padding: '10px', borderRadius: '8px', border: 'none',
              background: '#dc2626', color: '#fff', fontWeight: 700, fontSize: '0.85rem',
              cursor: 'pointer', fontFamily: 'inherit',
            }}>
              Dismiss
            </button>
          </div>
        </div>
      </div>
    </>
  )
}

function InfoChip({ label, value, danger }) {
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', gap: '1px',
      padding: '5px 10px', borderRadius: '7px',
      background: danger ? '#fef2f2' : 'var(--surface-2)',
      border: `1px solid ${danger ? '#fca5a5' : 'var(--border)'}`,
    }}>
      <span style={{ fontSize: '0.6rem', fontWeight: 700, textTransform: 'uppercase',
        letterSpacing: '0.06em', color: danger ? '#dc2626' : 'var(--text-subtle)' }}>{label}</span>
      <span style={{ fontSize: '0.78rem', fontWeight: 700, color: danger ? '#dc2626' : 'var(--text)' }}>{value}</span>
    </div>
  )
}

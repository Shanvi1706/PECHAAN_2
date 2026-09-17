import { useState, useEffect, useRef, useMemo } from 'react'
import { createPortal } from 'react-dom'
import Pager from '../components/Pager.jsx'
import LoadingSplash from '../components/LoadingSplash.jsx'
import WebcamCapture from '../components/WebcamCapture.jsx'
import {
  CATEGORIES, RANKS_BY_CATEGORY, ARMS_SERVICES, GROUPS, CLASSES, TRADES,
  APPRENTICE_TRADES, CONTRACT_TYPES, BRANCH_SEED, COLLEGE_SEED,
  DESIGNATION_GROUPS, DESIGNATIONS_BY_GROUP, rankAbbr, STATUS_BADGES,
  VIP_CATEGORIES, THREAT_LEVELS, PERSONNEL_TYPES,
} from '../personnelData.js'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuInput, NeuSelect, ErrorState } from '../components/Neumorph.jsx'
import {
  Camera, Edit3, List, Move, Archive, Check, X,
  Upload, Download, RefreshCw, Fingerprint,
} from 'lucide-react'

const LOG_PAGE = 15

/* department / role summary line for a person */
function deptOf(p) {
  if (p.person_type === 'civilian') {
    // Industrial Personnel show their Trade; Non-Industrial Personnel have no
    // Trade, so fall back to Designation (stored on `appointment`); Interns
    // have neither, so fall back to Branch.
    return [p.group_hq, p.personnel_class, p.trade || p.appointment || p.branch].filter(Boolean).join(' · ')
  }
  if (p.person_type === 'vip') return p.vip_category || ''
  if (p.person_type === 'suspect') return [p.threat_level, p.suspect_reason].filter(Boolean).join(' · ')
  return [p.arm_service, p.unit].filter(Boolean).join(' · ')
}
function rankClassOf(p) {
  if (p.person_type === 'civilian') return p.personnel_class || ''
  if (p.person_type === 'vip' || p.person_type === 'suspect') return ''
  return rankAbbr(p.rank) || ''
}
function numberOf(p) {
  if (p.person_type === 'civilian') return p.personal_number || ''
  if (p.person_type === 'vip') return p.vip_number || ''
  if (p.person_type === 'suspect') return p.suspect_number || ''
  return p.regimental_number || ''
}

const STATUS_ICONS = { complete: Check, pending_details: X }

function StatusChip({ status }) {
  const b = STATUS_BADGES[status]
  if (!b) return null
  const Icon = STATUS_ICONS[status]
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '3px',
      fontSize: '0.6rem', fontWeight: 700, letterSpacing: '0.05em', textTransform: 'uppercase',
      padding: '2px 7px', borderRadius: '999px', background: b.bg, color: b.color, border: `1px solid ${b.border}` }}>
      {Icon && <Icon size={10} strokeWidth={2.5} />}
      {b.label}
    </span>
  )
}

/* ── Utilities ─────────────────────────────────────────────────────────────── */

function nameColor(n) {
  let h = 0
  for (let i = 0; i < n.length; i++) h = (h * 31 + n.charCodeAt(i)) & 0xffff
  return `hsl(${h % 360},55%,45%)`
}

function initials(n) {
  return n.trim().split(/\s+/).map(w => w[0] || '').join('').slice(0, 2).toUpperCase()
}

function relTime(dt) {
  if (!dt) return 'Never seen'
  const d = Date.now() - new Date(dt.endsWith('Z') ? dt : dt + 'Z').getTime()
  const m = Math.floor(d / 60000)
  if (m < 1)  return 'Just now'
  if (m < 60) return `${m}m ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h ago`
  const dy = Math.floor(h / 24)
  return dy < 7 ? `${dy}d ago` : new Date(dt).toLocaleDateString()
}

function fmtDt(dt) {
  if (!dt) return '—'
  const d = new Date(dt.endsWith('Z') ? dt : dt + 'Z')
  return d.toLocaleString('en-US', {
    month: 'numeric', day: 'numeric', year: 'numeric',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true,
  })
}

/* ── Button primitives ─────────────────────────────────────────────────────── */

function PrimaryBtn({ onClick, disabled, children }) {
  const [hov, setHov] = useState(false)
  return (
    <button onClick={onClick} disabled={disabled}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 6,
        padding: '9px 20px', borderRadius: '7px',
        cursor: disabled ? 'not-allowed' : 'pointer',
        background: hov && !disabled ? 'var(--accent-strong)' : 'var(--accent)',
        color: '#fff', fontSize: '0.82rem', fontWeight: 700,
        border: 'none', opacity: disabled ? 0.5 : 1,
        transition: 'background 150ms, opacity 150ms',
      }}>
      {children}
    </button>
  )
}

function GhostBtn({ onClick, disabled, children }) {
  const [hov, setHov] = useState(false)
  return (
    <button onClick={onClick} disabled={disabled}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 6,
        padding: '9px 20px', borderRadius: '7px',
        cursor: disabled ? 'not-allowed' : 'pointer',
        background: hov ? 'var(--border)' : 'var(--surface-3)',
        color: 'var(--text-muted)', fontSize: '0.82rem', fontWeight: 500,
        border: '1px solid var(--border)', opacity: disabled ? 0.5 : 1,
        transition: 'background 150ms',
      }}>
      {children}
    </button>
  )
}

function PageBtn({ onClick, disabled, children }) {
  const [hov, setHov] = useState(false)
  return (
    <button onClick={onClick} disabled={disabled}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 4,
        padding: '5px 14px', borderRadius: '5px',
        background: hov && !disabled ? 'var(--border)' : 'var(--surface-3)',
        border: '1px solid var(--border)',
        color: disabled ? 'var(--border-strong)' : 'var(--text-muted)',
        fontSize: '0.8rem', cursor: disabled ? 'default' : 'pointer',
        transition: 'background 150ms',
      }}>
      {children}
    </button>
  )
}

function ActionBtn({ variant, onClick, flex, children }) {
  const [hov, setHov] = useState(false)
  const cfg = {
    cyan:  { bg: 'var(--info-soft)', bgH: 'var(--info-soft)', border: 'var(--accent)', color: 'var(--accent-strong)' },
    slate: { bg: 'var(--surface-2)', bgH: 'var(--surface-3)', border: 'var(--border)', color: hov ? 'var(--text)' : 'var(--text-muted)' },
    amber: { bg: 'var(--warning-soft)', bgH: 'var(--warning-soft)', border: 'var(--warning)', color: 'var(--warning)' },
    red:   { bg: 'var(--danger-soft)', bgH: 'var(--danger-soft)', border: 'var(--danger)', color: 'var(--danger)' },
  }[variant]
  return (
    <button onClick={onClick}
      onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 4,
        justifyContent: 'center',
        flex: flex ? 1 : undefined,
        padding: flex ? '7px 0' : '7px 12px',
        background: hov ? cfg.bgH : cfg.bg,
        border: `1px solid ${cfg.border}`,
        borderRadius: '6px', color: cfg.color,
        fontSize: '0.75rem', fontWeight: 600, cursor: 'pointer',
        transition: 'background 150ms, color 150ms',
      }}>
      {children}
    </button>
  )
}

/* ── Status badge ──────────────────────────────────────────────────────────── */

function StatusBadge({ status }) {
  const cfg = {
    known:     { bg: 'var(--info-soft)', border: 'var(--accent)',  color: 'var(--accent-strong)' },
    uncertain: { bg: 'var(--warning-soft)', border: 'var(--warning)',  color: 'var(--warning)' },
    unknown:   { bg: 'var(--danger-soft)', border: 'var(--danger)',  color: 'var(--danger)' },
  }[status] || { bg: 'var(--surface-2)', border: 'var(--border)', color: 'var(--text-muted)' }
  return (
    <span style={{
      fontSize: '0.63rem', fontWeight: 700, letterSpacing: '0.07em',
      textTransform: 'uppercase', padding: '2px 7px', borderRadius: '9999px',
      background: cfg.bg, border: `1px solid ${cfg.border}`, color: cfg.color,
    }}>
      {status}
    </span>
  )
}

/* ── Modal overlay ─────────────────────────────────────────────────────────── */

function ModalOverlay({ children, onClose, wide }) {
  return createPortal(
    <div
      style={{
        position: 'fixed', inset: 0, zIndex: 200,
        background: 'var(--overlay)', backdropFilter: 'blur(12px) saturate(140%)', WebkitBackdropFilter: 'blur(12px) saturate(140%)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        padding: '24px',
        animation: 'modal-bg-in 0.18s ease both',
      }}
      onClick={e => e.target === e.currentTarget && onClose?.()}
    >
      <div className="glass-panel" style={{
        padding: '28px', width: '100%',
        maxWidth: wide ? '700px' : '490px',
        maxHeight: '88vh', overflowY: 'auto',
        borderTop: '2px solid var(--accent)',
        animation: 'modal-in 0.18s ease both',
      }}>
        {children}
      </div>
    </div>,
    document.body
  )
}

/* ── PersonCard ────────────────────────────────────────────────────────────── */

function PersonCard({ person, onAddPhotos, onArchive, onViewLog, onTransfer, onEdit, onComplete, onAssignRole, onEnrollFingerprint, currentRole }) {
  const [hov, setHov] = useState(false)

  const color = nameColor(person.name)
  const dept  = deptOf(person)
  const rc    = rankClassOf(person)
  const num   = numberOf(person)

  const ROLE_OPTIONS = [
    { value: '', label: '— Select Role —' },
    { value: 'carpenter', label: 'Carpenter' },
    { value: 'welder', label: 'Welder' },
    { value: 'security', label: 'Security' },
    { value: 'laborer', label: 'Laborer' },
  ]

  return (
    <CardRaised onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        border: `1px solid ${hov ? 'var(--accent)' : 'var(--glass-border)'}`,
        padding: '18px',
        display: 'flex', flexDirection: 'column', gap: '12px',
        transform: hov ? 'translateY(-2px)' : 'translateY(0)',
        transition: 'border-color 200ms, transform 200ms, box-shadow 200ms',
      }}>
      {/* Avatar + identity */}
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: '12px' }}>
        <div style={{ width: '44px', height: '44px', borderRadius: '50%', background: color, flexShrink: 0,
          display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '0.85rem', fontWeight: 700,
          color: '#fff', userSelect: 'none' }}>
          {initials(person.name)}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '7px', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '0.95rem', fontWeight: 700, color: 'var(--text)', whiteSpace: 'nowrap',
              overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {rc ? `${rc} ` : ''}{person.name}
            </span>
            {(() => {
              const ti = PERSONNEL_TYPES.find(t => t.id === person.person_type) || PERSONNEL_TYPES[0]
              return (
                <span style={{ fontSize: '0.58rem', fontWeight: 700, padding: '2px 6px', borderRadius: '999px',
                  background: ti.bg, color: ti.color, border: `1px solid ${ti.border}`, textTransform: 'uppercase' }}>
                  {ti.abbr}
                </span>
              )
            })()}
          </div>
          {person.pehchaan_id && (
            <div style={{ fontFamily: 'monospace', fontSize: '0.68rem', fontWeight: 700,
              color: 'var(--accent-strong)', marginTop: '3px', whiteSpace: 'nowrap', overflow: 'hidden',
              textOverflow: 'ellipsis' }}>
              {person.pehchaan_id}
            </div>
          )}
          {dept && (
            <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '2px',
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {dept}{person.appointment ? ` · ${person.appointment}` : ''}
            </div>
          )}
        </div>
      </div>

      {/* meta chips */}
      <div style={{ display: 'flex', gap: '5px', flexWrap: 'wrap' }}>
        <StatusChip status={person.registration_status} />
        {num && (
          <span style={chip}>{num}</span>
        )}
        <span style={chip}>{person.embedding_count} {person.embedding_count === 1 ? 'photo' : 'photos'}</span>
        <span style={chip}>{relTime(person.last_seen)}</span>
        {!person.phone && person.person_type === 'civilian' && (
          <span style={chipWarn}>Phone incomplete</span>
        )}
      </div>

      {/* Actions */}
      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
        <ActionBtn variant="cyan" flex onClick={() => onAddPhotos(person)}><Camera size={14} strokeWidth={1.5} /> Photos</ActionBtn>
        {person.registration_status === 'pending_details'
          ? <ActionBtn variant="red" flex onClick={() => onComplete(person)}><X size={14} strokeWidth={1.5} /> Incomplete</ActionBtn>
          : <ActionBtn variant="slate" flex onClick={() => onEdit(person)}><Edit3 size={14} strokeWidth={1.5} /> Edit</ActionBtn>}
        <ActionBtn variant="slate" onClick={() => onViewLog(person)}><List size={14} strokeWidth={1.5} /> Log</ActionBtn>
        {person.person_type !== 'vip' && person.person_type !== 'suspect' && (
          <ActionBtn variant="slate" onClick={() => onTransfer(person)}><Move size={14} strokeWidth={1.5} /> Transfer</ActionBtn>
        )}
        <ActionBtn variant="amber" onClick={() => onArchive(person)}><Archive size={14} strokeWidth={1.5} /> Archive</ActionBtn>
        <ActionBtn variant="slate" onClick={() => onEnrollFingerprint(person)}><Fingerprint size={14} strokeWidth={1.5} /> Enroll Fingerprint</ActionBtn>
      </div>

      {/* Activity Role Assignment (PECHAAN 2.0) */}
      <div style={{ display: 'flex', gap: '8px', alignItems: 'center', paddingTop: '8px', borderTop: '1px solid var(--surface-3)' }}>
        <span style={{ fontSize: '0.65rem', fontWeight: 700, color: 'var(--text-subtle)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
          Activity Role:
        </span>
        <select
          value={currentRole || ''}
          onChange={e => onAssignRole(person.id, e.target.value)}
          style={{
            flex: 1, maxWidth: '200px',
            padding: '6px 10px', borderRadius: '6px',
            border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)',
            fontSize: '0.75rem', fontWeight: 600,
          }}
        >
          {ROLE_OPTIONS.map(opt => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
        </select>
        {currentRole && (
          <span style={{
            fontSize: '0.6rem', fontWeight: 700, padding: '2px 8px', borderRadius: '999px',
            background: 'var(--accent-soft)', color: 'var(--accent)', border: '1px solid var(--accent)',
            textTransform: 'capitalize'
          }}>
            {currentRole}
          </span>
        )}
      </div>
    </CardRaised>
  )
}

const chip = {
  fontSize: '0.65rem', fontWeight: 600, padding: '2px 8px', borderRadius: '9999px',
  background: 'var(--surface-2)', color: 'var(--text-subtle)', border: '1px solid var(--border)',
}
const chipWarn = {
  fontSize: '0.65rem', fontWeight: 600, padding: '2px 8px', borderRadius: '9999px',
  background: 'var(--warning-soft)', color: 'var(--warning)', border: '1px solid var(--warning)',
}

/* ── Add Photos modal ──────────────────────────────────────────────────────── */

function AddPhotosModal({ person, onClose, onDone }) {
  const [tab,         setTab]         = useState('upload') // 'upload' | 'webcam'
  const [files,       setFiles]       = useState([])
  const [dragging,    setDragging]    = useState(false)
  const [uploading,   setUploading]   = useState(false)
  const [progress,    setProgress]    = useState(0)
  const [result,      setResult]      = useState(null)
  const fileInput = useRef()

  const addFiles = nf => {
    const imgs = Array.from(nf).filter(f => f.type.startsWith('image/'))
    setFiles(prev => {
      const seen = new Set(prev.map(x => x.file.name + x.file.size))
      return [...prev, ...imgs.filter(f => !seen.has(f.name + f.size))
        .map(f => ({ file: f, preview: URL.createObjectURL(f), status: null, reason: '' }))]
    })
  }

  const addCaptured = file => {
    setFiles(prev => [
      ...prev,
      { file, preview: URL.createObjectURL(file), status: null, reason: '' },
    ])
  }

  const removeFile = i => setFiles(prev => {
    const next = [...prev]
    URL.revokeObjectURL(next[i].preview)
    next.splice(i, 1)
    return next
  })

  const upload = async () => {
    if (!files.length || uploading) return
    setUploading(true); setProgress(0)
    let prog = 0
    const tick = setInterval(() => { prog = Math.min(86, prog + 3 + Math.random() * 5); setProgress(prog) }, 110)
    const fd = new FormData()
    files.forEach(({ file }) => fd.append('files', file))
    try {
      const r    = await fetch(`/persons/${person.id}/embeddings`, { method: 'POST', body: fd })
      const data = await r.json()
      clearInterval(tick); setProgress(100)
      setFiles(prev => prev.map(f => {
        const rej = (data.reasons || []).find(rj => rj.filename === f.file.name)
        return rej ? { ...f, status: 'err', reason: rej.reason } : { ...f, status: 'ok' }
      }))
      setResult({ accepted: data.accepted, rejected: data.rejected })
    } catch {
      clearInterval(tick); setProgress(0); setUploading(false)
    }
  }

  const webcamCount = files.filter(f => f.file.name.startsWith('webcam_')).length

  return (
    <ModalOverlay onClose={result ? undefined : onClose} wide={tab === 'webcam'}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <div>
          <div style={{ fontSize: '0.65rem', letterSpacing: '0.12em', textTransform: 'uppercase', color: 'var(--accent)', marginBottom: '3px' }}>
            Add Photos
          </div>
          <div style={{ fontSize: '1rem', fontWeight: 600, color: 'var(--text)' }}>{person.name}</div>
        </div>

        {result && (
          <div style={{
            padding: '10px 14px', borderRadius: '8px', fontSize: '0.82rem', fontWeight: 500,
            background: result.accepted > 0 ? 'var(--info-soft)' : 'var(--danger-soft)',
            border: `1px solid ${result.accepted > 0 ? 'var(--accent)' : 'var(--danger)'}`,
            color: result.accepted > 0 ? 'var(--accent-strong)' : 'var(--danger)',
          }}>
            {result.accepted > 0 && `${result.accepted} photo${result.accepted > 1 ? 's' : ''} added`}
            {result.rejected > 0 && ` · ${result.rejected} rejected`}
          </div>
        )}

        {!result && (
          <div style={{ display: 'flex', gap: '0', background: 'var(--surface-3)', borderRadius: '8px', padding: '3px' }}>
            {[
              { id: 'upload', label: 'Upload Photos' },
              { id: 'webcam', label: 'Capture with Camera' },
            ].map(t => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                style={{
                  flex: 1, padding: '8px 14px', borderRadius: '6px',
                  border: 'none', cursor: 'pointer', fontSize: '0.8rem', fontWeight: 600,
                  background: tab === t.id ? 'var(--surface)' : 'transparent',
                  color: tab === t.id ? 'var(--text)' : 'var(--text-muted)',
                  boxShadow: tab === t.id ? '0 1px 4px rgba(0,0,0,0.08)' : 'none',
                  transition: 'all 180ms',
                }}
              >
                {t.label}
              </button>
            ))}
          </div>
        )}

        {!result && tab === 'upload' && (
          <div
            onDragOver={e => { e.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={e => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files) }}
            onClick={() => fileInput.current?.click()}
            style={{
              border: `2px dashed ${dragging ? 'var(--accent)' : 'var(--border)'}`,
              borderRadius: '10px', padding: '26px', textAlign: 'center', cursor: 'pointer',
              background: dragging ? 'var(--accent-soft)' : 'var(--surface-2)',
              transition: 'border-color 200ms, background 200ms',
            }}
          >
            <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
              Drop face photos here or{' '}
              <span style={{ color: 'var(--accent)', textDecoration: 'underline' }}>click to browse</span>
            </div>
            <div style={{ fontSize: '0.7rem', color: 'var(--border-strong)', marginTop: '4px' }}>
              JPG / PNG / WEBP · Multiple files allowed
            </div>
            <input ref={fileInput} type="file" accept="image/*" multiple style={{ display: 'none' }}
              onChange={e => addFiles(e.target.files)} />
          </div>
        )}

        {!result && tab === 'webcam' && (
          <WebcamCapture onCapture={addCaptured} captureCount={webcamCount} />
        )}

        {files.length > 0 && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '8px', maxHeight: '220px', overflowY: 'auto' }}>
            {files.map((f, i) => (
              <div key={i} style={{
                position: 'relative', aspectRatio: '1', borderRadius: '6px', overflow: 'hidden',
                border: `1px solid ${f.status === 'ok' ? 'var(--success)' : f.status === 'err' ? 'var(--danger)' : 'var(--border)'}`,
              }}>
                <img src={f.preview} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                {f.status === 'ok' && (
                  <div style={{ position: 'absolute', inset: 0, background: 'rgba(34,197,94,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <span style={{ fontSize: '1.1rem', color: 'var(--success)', fontWeight: 700 }}>✓</span>
                  </div>
                )}
                {f.status === 'err' && (
                  <div title={f.reason} style={{ position: 'absolute', inset: 0, background: 'rgba(239,68,68,0.2)', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', cursor: 'help', gap: '2px' }}>
                    <span style={{ fontSize: '1.1rem', color: 'var(--danger)', fontWeight: 700 }}>✗</span>
                    <span style={{ fontSize: '0.55rem', color: 'var(--danger)', textAlign: 'center', padding: '0 3px', lineHeight: 1.2 }}>
                      {f.reason}
                    </span>
                  </div>
                )}
                {!f.status && !uploading && (
                  <button onClick={e => { e.stopPropagation(); removeFile(i) }} style={{
                    position: 'absolute', top: '3px', right: '3px', width: '18px', height: '18px', borderRadius: '50%',
                    background: 'rgba(0,0,0,0.5)', border: 'none', color: '#fff',
                    fontSize: '0.6rem', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  }}>✕</button>
                )}
              </div>
            ))}
          </div>
        )}

        {uploading && (
          <div style={{ height: '4px', background: 'var(--border)', borderRadius: '2px', overflow: 'hidden' }}>
            <div style={{ height: '100%', background: 'var(--accent)', borderRadius: '2px', width: `${progress}%`, transition: 'width 0.18s ease' }} />
          </div>
        )}

        <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
          <GhostBtn onClick={result ? onDone : onClose} disabled={uploading && !result}>
            {result ? 'Done' : 'Cancel'}
          </GhostBtn>
          {!result && (
            <PrimaryBtn onClick={upload} disabled={files.length === 0 || uploading}>
              {uploading ? 'Uploading…' : `Upload ${files.length > 0 ? files.length + ' ' : ''}Photo${files.length !== 1 ? 's' : ''}`}
            </PrimaryBtn>
          )}
        </div>
      </div>
    </ModalOverlay>
  )
}

/* ── Detection log modal ───────────────────────────────────────────────────── */

function LogModal({ person, onClose }) {
  const [logs,    setLogs]    = useState([])
  const [total,   setTotal]   = useState(0)
  const [page,    setPage]    = useState(1)
  const [loading, setLoading] = useState(true)
  const [filter,  setFilter]  = useState('all')

  useEffect(() => {
    const h = e => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  useEffect(() => {
    setLoading(true)
    fetch(`/detections?person_id=${person.id}&page=${page}&page_size=${LOG_PAGE}`)
      .then(r => r.json())
      .then(d => { setLogs(d.items || []); setTotal(d.total || 0); setLoading(false) })
      .catch(() => setLoading(false))
  }, [person.id, page])

  const pages = Math.max(1, Math.ceil(total / LOG_PAGE))

  const entryCount     = logs.filter(l => l.event_type === 'entry').length
  const detectionCount = logs.filter(l => l.event_type === 'detection').length
  const avgConf        = logs.length > 0
    ? logs.reduce((s, l) => s + (l.similarity_score || 0), 0) / logs.length
    : 0

  const displayed = filter === 'all' ? logs : logs.filter(l => l.event_type === filter)

  return createPortal(
    <div
      onClick={e => e.target === e.currentTarget && onClose()}
      style={{
        position: 'fixed', inset: 0, zIndex: 200,
        background: 'var(--surface)',
        display: 'flex', alignItems: 'flex-start', justifyContent: 'center',
        padding: '0',
        overflowY: 'auto',
        animation: 'modal-bg-in 0.18s ease both',
      }}
    >
      <div style={{
        background: 'var(--surface)', border: 'none', borderRadius: '0',
        width: '100vw', maxWidth: 'none', height: '100vh',
        boxShadow: 'none',
        animation: 'modal-in 0.22s cubic-bezier(0.16,1,0.3,1) both',
        display: 'flex', flexDirection: 'column',
        maxHeight: 'none',
        overflow: 'hidden',
      }}>

        {/* ─ Sticky header ─ */}
        <div style={{
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          padding: '18px 24px', borderBottom: '1px solid var(--border)',
          background: 'var(--surface)', flexShrink: 0,
        }}>
          <div>
            <div style={{
              fontSize: '0.63rem', letterSpacing: '0.12em', textTransform: 'uppercase',
              color: 'var(--accent)', marginBottom: '3px', fontWeight: 700,
            }}>Detection Log</div>
            <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text)', display: 'flex', alignItems: 'center', gap: '8px' }}>
              {person.name}
              <span style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', fontWeight: 400 }}>
                {total} event{total !== 1 ? 's' : ''}
              </span>
            </div>
          </div>
          <GhostBtn onClick={onClose}>✕ Close</GhostBtn>
        </div>

        {/* ─ Stats bar ─ */}
        {!loading && logs.length > 0 && (
          <div style={{ display: 'flex', borderBottom: '1px solid var(--border)', flexShrink: 0 }}>
            {[
              { label: 'Total Events', value: total,      color: 'var(--accent)' },
              { label: 'Entries',      value: entryCount, color: 'var(--success)' },
              { label: 'Detections',   value: detectionCount, color: 'var(--text-muted)' },
              { label: 'Avg Confidence', value: `${(avgConf * 100).toFixed(0)}%`,
                color: avgConf >= 0.7 ? 'var(--success)' : 'var(--warning)' },
            ].map(({ label, value, color }, i, arr) => (
              <div key={label} style={{
                flex: 1, textAlign: 'center', padding: '11px 4px',
                borderRight: i < arr.length - 1 ? '1px solid var(--border)' : 'none',
                background: 'var(--surface-2)',
              }}>
                <div style={{ fontSize: '1.2rem', fontWeight: 800, color, lineHeight: 1 }}>{value}</div>
                <div style={{ fontSize: '0.58rem', color: 'var(--text-subtle)', textTransform: 'uppercase', letterSpacing: '0.07em', marginTop: '3px' }}>{label}</div>
              </div>
            ))}
          </div>
        )}

        {/* ─ Filter tabs ─ */}
        {!loading && logs.length > 0 && (
          <div style={{
            display: 'flex', gap: '6px', padding: '10px 20px',
            borderBottom: '1px solid var(--surface-3)', flexShrink: 0, background: 'var(--surface)',
          }}>
            {[
              { key: 'all',       label: 'All events' },
              { key: 'entry',     label: '● Entry' },
              { key: 'detection', label: '● Detection' },
            ].map(({ key, label }) => (
              <button key={key} onClick={() => setFilter(key)} style={{
                padding: '4px 13px', borderRadius: '999px', cursor: 'pointer',
                fontSize: '0.7rem', fontWeight: 600, border: 'none',
                background: filter === key ? 'var(--accent)' : 'var(--surface-3)',
                color: filter === key ? '#fff' : 'var(--text-muted)',
                transition: 'all 150ms',
              }}>{label}</button>
            ))}
          </div>
        )}

        {/* ─ Scrollable card list ─ */}
        <div style={{ overflowY: 'auto', flex: 1 }}>
          {loading ? (
            <div style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {Array.from({ length: 5 }).map((_, i) => (
                <div key={i} style={{
                  height: '62px', borderRadius: '9px',
                  background: 'var(--surface-2)', border: '1px solid var(--surface-3)',
                  animation: `pulse 1.5s ease-in-out ${i * 0.1}s infinite`,
                }} />
              ))}
            </div>
          ) : displayed.length === 0 ? (
            <div style={{ padding: '48px', textAlign: 'center', color: 'var(--text-subtle)', fontSize: '0.82rem' }}>
              No {filter !== 'all' ? filter + ' ' : ''}events recorded yet
            </div>
          ) : (
            <div style={{ padding: '10px 16px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
              {displayed.map((log, i) => (
                <div key={log.id} style={{
                  display: 'flex', alignItems: 'center', gap: '12px',
                  padding: '11px 14px', borderRadius: '9px',
                  background: i % 2 === 0 ? 'var(--surface-2)' : 'var(--surface)',
                  border: '1px solid var(--surface-3)',
                  transition: 'background 120ms',
                }}>

                  {/* Timeline dot */}
                  <div style={{
                    width: '8px', height: '8px', borderRadius: '50%', flexShrink: 0,
                    background: log.event_type === 'entry' ? 'var(--success)' : 'var(--border-strong)',
                    boxShadow: log.event_type === 'entry' ? '0 0 5px rgba(34,197,94,0.45)' : 'none',
                  }} />

                  {/* Time */}
                  <div style={{
                    minWidth: '152px', flexShrink: 0,
                    fontSize: '0.74rem', color: 'var(--text-muted)', fontFamily: 'monospace',
                  }}>
                    {fmtDt(log.detected_at)}
                  </div>

                  {/* Status badge */}
                  <div style={{ flexShrink: 0 }}>
                    <StatusBadge status={log.status} />
                  </div>

                  {/* Similarity bar + % */}
                  {log.similarity_score != null ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: '5px', flex: 1, minWidth: 0 }}>
                      <div style={{ width: '52px', height: '4px', background: 'var(--border)', borderRadius: '2px', overflow: 'hidden', flexShrink: 0 }}>
                        <div style={{
                          height: '100%', borderRadius: '2px',
                          width: `${(log.similarity_score * 100).toFixed(0)}%`,
                          background: log.similarity_score >= 0.7 ? 'var(--success)' : 'var(--warning)',
                        }} />
                      </div>
                      <span style={{
                        fontSize: '0.72rem', fontWeight: 700, flexShrink: 0,
                        color: log.similarity_score >= 0.7 ? 'var(--success)' : 'var(--warning)',
                      }}>
                        {(log.similarity_score * 100).toFixed(1)}%
                      </span>
                    </div>
                  ) : <div style={{ flex: 1 }} />}

                  {/* Camera + event type */}
                  <div style={{ display: 'flex', gap: '6px', alignItems: 'center', flexShrink: 0 }}>
                    <span style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', whiteSpace: 'nowrap' }}>
                      {log.camera_source}
                    </span>
                    <span style={{
                      fontSize: '0.58rem', fontWeight: 700, letterSpacing: '0.06em',
                      textTransform: 'uppercase', padding: '2px 7px', borderRadius: '999px',
                      background: log.event_type === 'entry' ? 'rgba(34,197,94,0.1)' : 'var(--surface-3)',
                      color: log.event_type === 'entry' ? 'var(--success)' : 'var(--text-subtle)',
                      border: `1px solid ${log.event_type === 'entry' ? 'rgba(34,197,94,0.2)' : 'var(--border)'}`,
                    }}>
                      {log.event_type}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* ─ Sticky pagination footer ─ */}
        {pages > 1 && (
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '10px',
            padding: '12px 24px', borderTop: '1px solid var(--border)',
            background: 'var(--surface-2)', flexShrink: 0,
          }}>
            <PageBtn disabled={page === 1}     onClick={() => setPage(p => p - 1)}>← Prev</PageBtn>
            <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)', minWidth: '60px', textAlign: 'center' }}>
              {page} / {pages}
            </span>
            <PageBtn disabled={page === pages} onClick={() => setPage(p => p + 1)}>Next →</PageBtn>
          </div>
        )}
      </div>
    </div>,
    document.body
  )
}

/* ── Transfer modal ────────────────────────────────────────────────────────── */

function TransferModal({ person, onClose, onDone }) {
  const isMil = person.person_type !== 'civilian'
  const [f, setF] = useState(isMil
    ? { arm_service: person.arm_service || '', unit: person.unit || '', appointment: person.appointment || '' }
    : { group_hq: person.group_hq || '', section: person.section || '', trade: person.trade || '' })
  const [history, setHistory] = useState([])
  const [busy, setBusy] = useState(false)
  const set = k => e => setF(p => ({ ...p, [k]: e.target.value }))

  useEffect(() => {
    fetch(`/persons/${person.id}/history`).then(r => r.json())
      .then(d => setHistory(Array.isArray(d) ? d.filter(h => h.change_type === 'transfer') : [])).catch(() => {})
  }, [person.id])

  const submit = async () => {
    setBusy(true)
    try {
      const r = await fetch(`/persons/${person.id}/transfer`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(f),
      })
      if (r.ok) onDone()
    } finally { setBusy(false) }
  }

  return (
    <ModalOverlay onClose={busy ? undefined : onClose}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div>
          <div style={modalKicker}>Transfer / Posting</div>
          <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text)' }}>{person.name}</div>
        </div>
        {isMil ? (
          <>
            <ModalField label="Arm / Service">
              <input value={f.arm_service} onChange={set('arm_service')} list="t-arms" style={modalInput} />
              <datalist id="t-arms">{ARMS_SERVICES.map(a => <option key={a} value={a} />)}</datalist>
            </ModalField>
            <ModalField label="Unit"><input value={f.unit} onChange={set('unit')} style={modalInput} /></ModalField>
            <ModalField label="Appointment"><input value={f.appointment} onChange={set('appointment')} style={modalInput} /></ModalField>
          </>
        ) : (
          <>
            <ModalField label="Group">
              <input value={f.group_hq} onChange={set('group_hq')} list="tr-group" style={modalInput} />
              <datalist id="tr-group">{GROUPS.map(g => <option key={g} value={g} />)}</datalist>
            </ModalField>
            <ModalField label="Section"><input value={f.section} onChange={set('section')} style={modalInput} /></ModalField>
            <ModalField label="Trade"><input value={f.trade} onChange={set('trade')} style={modalInput} /></ModalField>
          </>
        )}

        {history.length > 0 && (
          <div style={{ background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: '8px', padding: '10px 12px', maxHeight: '120px', overflowY: 'auto' }}>
            <div style={{ fontSize: '0.62rem', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '6px' }}>Transfer history</div>
            {history.map(h => (
              <div key={h.id} style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                {h.field_changed}: <b>{h.old_value || '—'}</b> → <b>{h.new_value}</b> <span style={{ color: 'var(--text-subtle)' }}>({fmtDt(h.changed_at)})</span>
              </div>
            ))}
          </div>
        )}

        <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
          <GhostBtn onClick={onClose} disabled={busy}>Cancel</GhostBtn>
          <PrimaryBtn onClick={submit} disabled={busy}>{busy ? 'Saving…' : 'Transfer'}</PrimaryBtn>
        </div>
      </div>
    </ModalOverlay>
  )
}

/* ── Edit / Complete details modal ────────────────────────────────────────── */

function EditModal({ person, onClose, onDone }) {
  const isMil     = person.person_type === 'military' || !person.person_type
  const isCiv     = person.person_type === 'civilian'
  const isVip     = person.person_type === 'vip'
  const isSuspect = person.person_type === 'suspect'
  const complete = person.registration_status === 'pending_details'
  const [f, setF] = useState({
    name: person.name || '',
    regimental_number: person.regimental_number || '', category: person.category || '', rank: person.rank || '',
    arm_service: person.arm_service || '', unit: person.unit || '', appointment: person.appointment || '',
    section: person.section || '',
    personal_number: person.personal_number || '', group_hq: person.group_hq || '',
    personnel_class: person.personnel_class || '', trade: person.trade || '',
    // Non-Industrial Personnel store Designation Group / Designation on the
    // same `category` / `appointment` columns military uses — pre-fill from
    // there when editing an existing NIP record.
    designation_group: isCiv ? (person.category || '') : '',
    designation:       isCiv ? (person.appointment || '') : '',
    contract_end_date: person.contract_end_date || '', contractor_name: person.contractor_name || '',
    branch: person.branch || '', college: person.college || '', phone: person.phone || '',
    vip_number: person.vip_number || '', vip_category: person.vip_category || '', vip_notes: person.vip_notes || '',
    suspect_number: person.suspect_number || '', threat_level: person.threat_level || '',
    suspect_reason: person.suspect_reason || '', case_reference: person.case_reference || '',
  })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const set = k => e => setF(p => ({ ...p, [k]: e.target.value }))
  // Employee IDs end in a mandatory check-letter (e.g. "14827634L") — any
  // lowercase keystroke is upper-cased live, matching the Register form.
  const setRegimentalNumber = e => setF(p => ({ ...p, regimental_number: e.target.value.toUpperCase() }))
  const ranks = RANKS_BY_CATEGORY[f.category] || []
  const isIP          = f.personnel_class === 'IP'
  const isNIP         = f.personnel_class === 'NIP'
  const isApprentice  = f.personnel_class === 'Apprentice'
  const isOutsourcing = f.personnel_class === 'Outsourcing'
  const isIntern      = f.personnel_class === 'Intern'
  const designations = DESIGNATIONS_BY_GROUP[f.designation_group] || []

  const submit = async () => {
    if (isMil && f.regimental_number.trim() && !/[A-Za-z]$/.test(f.regimental_number.trim())) {
      setErr('Employee ID must end with a letter (e.g. EMP14827A)')
      return
    }
    setBusy(true); setErr('')
    const payload = {}
    let fields = []
    if (isMil) {
      fields = ['name', 'regimental_number', 'category', 'rank', 'arm_service', 'unit', 'appointment', 'section']
    } else if (isCiv) {
      // Interns have no unique-number field — skip 'personal_number'.
      fields = ['name', ...(isIntern ? [] : ['personal_number']),
                 'group_hq', 'personnel_class', 'section',
                 'contract_end_date', 'contractor_name', 'branch', 'college']
    } else if (isVip) {
      fields = ['name', 'vip_number', 'vip_category', 'vip_notes']
    } else if (isSuspect) {
      fields = ['name', 'suspect_number', 'threat_level', 'suspect_reason', 'case_reference']
    }
    fields.forEach(k => { payload[k] = f[k] })
    payload.phone = f.phone
    if (isCiv) {
      if (isIP || isApprentice || isOutsourcing) payload.trade = f.trade
      if (isNIP) { payload.category = f.designation_group; payload.appointment = f.designation }
    }
    try {
      const r = await fetch(`/persons/${person.id}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      })
      if (!r.ok) { const m = await r.json().catch(() => ({})); throw new Error(m.detail || 'Save failed') }
      onDone()
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }

  return (
    <ModalOverlay onClose={busy ? undefined : onClose}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <div>
          <div style={modalKicker}>{complete ? 'Complete Registration' : 'Edit Details'}</div>
          <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text)' }}>{person.name}</div>
          {person.pehchaan_id && <div style={{ fontFamily: 'monospace', fontSize: '0.7rem', color: 'var(--accent-strong)', marginTop: '2px' }}>{person.pehchaan_id}</div>}
        </div>
        <ModalField label="Full Name"><input value={f.name} onChange={set('name')} style={modalInput} /></ModalField>
        <ModalField label="Phone"><input value={f.phone} onChange={set('phone')} placeholder="optional" style={modalInput} /></ModalField>
        {isMil ? (
          <>
            <ModalField label="Employee ID No."><input value={f.regimental_number} onChange={setRegimentalNumber} style={modalInput} /></ModalField>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <ModalField label="Category">
                <select value={f.category} onChange={e => setF(p => ({ ...p, category: e.target.value, rank: '' }))} style={modalInput}>
                  <option value="">—</option>{CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </ModalField>
              <ModalField label="Rank">
                <select value={f.rank} onChange={set('rank')} style={modalInput}>
                  <option value="">—</option>{ranks.map(r => <option key={r} value={r}>{r} ({rankAbbr(r)})</option>)}
                </select>
              </ModalField>
            </div>
            <ModalField label="Arm / Service">
              <input value={f.arm_service} onChange={set('arm_service')} list="e-arms" style={modalInput} />
              <datalist id="e-arms">{ARMS_SERVICES.map(a => <option key={a} value={a} />)}</datalist>
            </ModalField>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <ModalField label="Unit"><input value={f.unit} onChange={set('unit')} style={modalInput} /></ModalField>
              <ModalField label="Appointment"><input value={f.appointment} onChange={set('appointment')} style={modalInput} /></ModalField>
            </div>
            <ModalField label="Section"><input value={f.section} onChange={set('section')} style={modalInput} /></ModalField>
          </>
        ) : isCiv ? (
          <>
            {!isIntern && (
              <ModalField label="Personal Number"><input value={f.personal_number} onChange={set('personal_number')} style={modalInput} /></ModalField>
            )}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
              <ModalField label="Group">
                <input value={f.group_hq} onChange={set('group_hq')} list="e-group" style={modalInput} />
                <datalist id="e-group">{GROUPS.map(g => <option key={g} value={g} />)}</datalist>
              </ModalField>
              <ModalField label="Category">
                <select value={f.personnel_class}
                  onChange={e => setF(p => ({ ...p, personnel_class: e.target.value, trade: '', designation_group: '', designation: '' }))}
                  style={modalInput}>
                  <option value="">—</option>{CLASSES.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </ModalField>
            </div>
            {isIP && (
              <ModalField label="Trade">
                <select value={f.trade} onChange={set('trade')} style={modalInput}>
                  <option value="">—</option>{TRADES.map(t => <option key={t} value={t}>{t}</option>)}
                </select>
              </ModalField>
            )}
            {isNIP && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                <ModalField label="Designation Group">
                  <select value={f.designation_group}
                    onChange={e => setF(p => ({ ...p, designation_group: e.target.value, designation: '' }))}
                    style={modalInput}>
                    <option value="">—</option>{DESIGNATION_GROUPS.map(g => <option key={g} value={g}>{g}</option>)}
                  </select>
                </ModalField>
                <ModalField label="Designation">
                  <select value={f.designation} onChange={set('designation')} style={modalInput} disabled={!f.designation_group}>
                    <option value="">—</option>{designations.map(d => <option key={d} value={d}>{d}</option>)}
                  </select>
                </ModalField>
              </div>
            )}
            {isApprentice && (
              <>
                <ModalField label="Trade">
                  <select value={f.trade} onChange={set('trade')} style={modalInput}>
                    <option value="">—</option>{APPRENTICE_TRADES.map(t => <option key={t} value={t}>{t}</option>)}
                  </select>
                </ModalField>
                <ModalField label="Contract End Date">
                  <input type="date" value={f.contract_end_date} onChange={set('contract_end_date')} style={modalInput} />
                </ModalField>
              </>
            )}
            {isOutsourcing && (
              <>
                <ModalField label="Contract Type">
                  <select value={f.trade} onChange={set('trade')} style={modalInput}>
                    <option value="">—</option>{CONTRACT_TYPES.map(t => <option key={t} value={t}>{t}</option>)}
                  </select>
                </ModalField>
                <ModalField label="Contractor / Firm Name">
                  <input value={f.contractor_name} onChange={set('contractor_name')} style={modalInput} />
                </ModalField>
              </>
            )}
            {isIntern && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                <ModalField label="Branch">
                  <input value={f.branch} onChange={set('branch')} list="e-branch" style={modalInput} />
                  <datalist id="e-branch">{BRANCH_SEED.map(b => <option key={b} value={b} />)}</datalist>
                </ModalField>
                <ModalField label="College">
                  <input value={f.college} onChange={set('college')} list="e-college" style={modalInput} />
                  <datalist id="e-college">{COLLEGE_SEED.map(c => <option key={c} value={c} />)}</datalist>
                </ModalField>
              </div>
            )}
            {!isIntern && (
              <ModalField label={isOutsourcing ? 'Location' : 'Section'}>
                <input value={f.section} onChange={set('section')} style={modalInput} />
              </ModalField>
            )}
          </>
        ) : isVip ? (
          <>
            <ModalField label="Visitor Pass No."><input value={f.vip_number} onChange={set('vip_number')} style={modalInput} /></ModalField>
            <ModalField label="Visitor Type">
              <select value={f.vip_category} onChange={set('vip_category')} style={modalInput}>
                <option value="">—</option>{VIP_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
              </select>
            </ModalField>
            <ModalField label="Notes"><input value={f.vip_notes} onChange={set('vip_notes')} style={modalInput} /></ModalField>
          </>
        ) : (
          <>
            <ModalField label="Restricted Ref. No."><input value={f.suspect_number} onChange={set('suspect_number')} style={modalInput} /></ModalField>
            <ModalField label="Alert Level">
              <select value={f.threat_level} onChange={set('threat_level')} style={modalInput}>
                <option value="">—</option>{THREAT_LEVELS.map(t => <option key={t} value={t}>{t}</option>)}
              </select>
            </ModalField>
            <ModalField label="Reason"><input value={f.suspect_reason} onChange={set('suspect_reason')} style={modalInput} /></ModalField>
            <ModalField label="Case / FIR Reference"><input value={f.case_reference} onChange={set('case_reference')} style={modalInput} /></ModalField>
          </>
        )}

        {err && <div style={{ color: 'var(--danger)', fontSize: '0.8rem', fontWeight: 600 }}>{err}</div>}
        <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
          <GhostBtn onClick={onClose} disabled={busy}>Cancel</GhostBtn>
          <PrimaryBtn onClick={submit} disabled={busy}>{busy ? 'Saving…' : 'Save'}</PrimaryBtn>
        </div>
      </div>
    </ModalOverlay>
  )
}

/* ── Report / export modal ────────────────────────────────────────────────── */

function ReportModal({ filters, onClose }) {
  const download = (format) => {
    const params = new URLSearchParams()
    params.set('format', format)
    Object.entries(filters).forEach(([k, v]) => { if (v) params.set(k, v) })
    window.location = `/persons/export?${params.toString()}`
  }

  const activeFilters = Object.entries(filters).filter(([, v]) => v)

  return (
    <ModalOverlay onClose={onClose}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <div>
          <div style={modalKicker}>Generate Report</div>
          <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text)' }}>Export Workers</div>
        </div>

        <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
          {activeFilters.length === 0 ? 'Exporting all personnel (no filters).'
            : <>Filters: {activeFilters.map(([k, v]) => `${k}=${v}`).join(' · ')}</>}
        </div>

        <div style={{ fontSize: '0.66rem', fontWeight: 700, textTransform: 'uppercase', color: 'var(--text-subtle)' }}>Format</div>
        <div style={{ display: 'flex', gap: '8px' }}>
          <PrimaryBtn onClick={() => download('csv')}>CSV</PrimaryBtn>
          <PrimaryBtn onClick={() => download('xlsx')}>Excel</PrimaryBtn>
          <PrimaryBtn onClick={() => download('pdf')}>PDF</PrimaryBtn>
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <GhostBtn onClick={onClose}>Close</GhostBtn>
        </div>
      </div>
    </ModalOverlay>
  )
}

/* ── Bulk import modal ─────────────────────────────────────────────────────── */

function ImportChoiceCard({ icon, title, desc, onClick }) {
  const [hov, setHov] = useState(false)
  return (
    <button onClick={onClick} onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        textAlign: 'left', padding: '18px', borderRadius: '10px', cursor: 'pointer',
        background: hov ? 'var(--surface-3)' : 'var(--surface-2)',
        border: `1.5px solid ${hov ? 'var(--accent)' : 'var(--border)'}`,
        transition: 'all 150ms', display: 'flex', flexDirection: 'column', gap: '8px',
      }}>
      <span style={{ fontSize: '1.6rem' }}>{icon}</span>
      <span style={{ fontSize: '0.9rem', fontWeight: 700, color: 'var(--text)' }}>{title}</span>
      <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', lineHeight: 1.4 }}>{desc}</span>
    </button>
  )
}

function ImportModal({ onClose, onDone }) {
  const [mode, setMode] = useState(null) // null | 'data' | 'photos'

  return (
    <ModalOverlay onClose={onClose} wide>
      {mode === null && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div>
            <div style={modalKicker}>Bulk Import</div>
            <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text)' }}>What do you want to import?</div>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
            <ImportChoiceCard icon="📄" title="Import Data" onClick={() => setMode('data')}
              desc="Upload an Excel roster (Apprentice / Outsourcing / IP) to create or update worker records — no photos." />
            <ImportChoiceCard icon="🖼️" title="Import Photos" onClick={() => setMode('photos')}
              desc="Upload a folder or ZIP file(s) of photos — filenames are scanned automatically for a phone/token/service number to find the right person." />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <GhostBtn onClick={onClose}>Cancel</GhostBtn>
          </div>
        </div>
      )}
      {mode === 'data'   && <ImportDataFlow   onBack={() => setMode(null)} onDone={onDone} />}
      {mode === 'photos' && <ImportPhotosFlow onBack={() => setMode(null)} onDone={onDone} />}
    </ModalOverlay>
  )
}

function ImportDataFlow({ onBack, onDone }) {
  // pick | loading | preview | unrecognized | committing | result | error
  const [stage,   setStage]   = useState('pick')
  const [preview, setPreview] = useState(null)
  const [result,  setResult]  = useState(null)
  const [errMsg,  setErrMsg]  = useState('')
  const fileInput = useRef()

  const handleFile = async (file) => {
    if (!file) return
    setStage('loading'); setErrMsg('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      const r = await fetch('/persons/import/xlsx/preview', { method: 'POST', body: fd })
      if (!r.ok) throw new Error(`Upload failed (${r.status})`)
      const data = await r.json()
      setPreview(data)
      setStage(data.format_detected ? 'preview' : 'unrecognized')
    } catch (e) {
      setErrMsg(e.message || 'Upload failed'); setStage('error')
    }
  }

  const confirmImport = async () => {
    if (!preview?.import_id) return
    setStage('committing')
    try {
      const r = await fetch(`/persons/import/xlsx/${preview.import_id}/commit`, { method: 'POST' })
      if (!r.ok) throw new Error(`Import failed (${r.status})`)
      setResult(await r.json())
      setStage('result')
    } catch (e) {
      setErrMsg(e.message || 'Import failed'); setStage('error')
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div>
        <div style={modalKicker}>Import Data</div>
        <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text)' }}>Upload Excel Roster</div>
      </div>

      {stage === 'pick' && (
        <>
          <div onClick={() => fileInput.current?.click()} style={dropZoneStyle}>
            <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              Click to choose an <strong>.xlsx</strong> file
            </div>
            <div style={{ fontSize: '0.72rem', color: 'var(--border-strong)', marginTop: '6px' }}>
              Apprentice Nominal Roll · Outsourcing Token List · IP RollReport — auto-detected
            </div>
            <input ref={fileInput} type="file" accept=".xlsx" style={{ display: 'none' }}
              onChange={e => handleFile(e.target.files?.[0])} />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <GhostBtn onClick={onBack}>← Back</GhostBtn>
          </div>
        </>
      )}

      {stage === 'loading'    && <LoadingSplash text="Reading spreadsheet…" />}
      {stage === 'committing' && <LoadingSplash text="Importing…" />}

      {stage === 'preview' && preview && (
        <>
          <div style={summaryBoxStyle}>
            <div style={{ fontSize: '0.82rem', fontWeight: 700, color: 'var(--text)' }}>
              Detected: {preview.format_detected}{' '}
              <span style={{ color: 'var(--text-subtle)', fontWeight: 500 }}>({preview.sheet_used})</span>
            </div>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '6px' }}>
              {preview.total_rows} row(s) found · <strong style={{ color: 'var(--success)' }}>{preview.will_create} to create</strong>
              {' · '}<strong style={{ color: 'var(--warning)' }}>{preview.will_update} to update</strong>
              {preview.errors.length > 0 && <> · <strong style={{ color: 'var(--danger)' }}>{preview.errors.length} skipped</strong></>}
            </div>
          </div>
          {preview.errors.length > 0 && (
            <details style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600 }}>View skipped rows</summary>
              <div style={{ maxHeight: '140px', overflowY: 'auto', marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                {preview.errors.map((e, i) => <div key={i}>Row {e.row}{e.name ? ` (${e.name})` : ''}: {e.reason}</div>)}
              </div>
            </details>
          )}
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <GhostBtn onClick={onBack}>← Back</GhostBtn>
            <PrimaryBtn onClick={confirmImport}>Confirm Import</PrimaryBtn>
          </div>
        </>
      )}

      {stage === 'unrecognized' && preview && (
        <>
          <div style={{ padding: '12px 14px', borderRadius: '8px', background: 'var(--danger-soft)', border: '1px solid var(--danger)', color: 'var(--danger)', fontSize: '0.8rem' }}>
            Couldn't detect a known roster format (Apprentice Nominal Roll / Outsourcing Token List / IP RollReport).
          </div>
          {preview.headers_found?.length > 0 && (
            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
              <div style={{ fontWeight: 700, marginBottom: '4px' }}>Columns found:</div>
              {preview.headers_found.map((h, i) => (
                <div key={i} style={{ marginBottom: '4px' }}><em>{h.sheet}</em>: {h.headers.join(', ')}</div>
              ))}
            </div>
          )}
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <GhostBtn onClick={onBack}>← Back</GhostBtn>
            <GhostBtn onClick={() => setStage('pick')}>Try another file</GhostBtn>
          </div>
        </>
      )}

      {stage === 'error' && (
        <>
          <div style={{ color: 'var(--danger)', fontSize: '0.85rem' }}>{errMsg}</div>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <GhostBtn onClick={onBack}>← Back</GhostBtn>
            <GhostBtn onClick={() => setStage('pick')}>Try again</GhostBtn>
          </div>
        </>
      )}

      {stage === 'result' && result && (
        <>
          <div style={{ padding: '12px 14px', borderRadius: '8px', background: 'var(--info-soft)', border: '1px solid var(--accent)', color: 'var(--accent-strong)', fontSize: '0.85rem', fontWeight: 600 }}>
            ✓ {result.created} created · {result.updated} updated
            {result.errors?.length > 0 && ` · ${result.errors.length} error(s)`}
          </div>
          {result.errors?.length > 0 && (
            <details style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600 }}>View errors</summary>
              <div style={{ maxHeight: '120px', overflowY: 'auto', marginTop: '8px' }}>
                {result.errors.map((e, i) => <div key={i}>{e.name || '(unnamed)'}: {e.reason}</div>)}
              </div>
            </details>
          )}
          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <PrimaryBtn onClick={onDone}>Done</PrimaryBtn>
          </div>
        </>
      )}
    </div>
  )
}

function ImportPhotosFlow({ onBack, onDone }) {
  const [stage,        setStage]        = useState('pick') // pick | running | result | error
  const [folderFiles,  setFolderFiles]  = useState(null)   // FileList from webkitdirectory picker
  const [zipFiles,     setZipFiles]     = useState([])     // File[]
  const [skipExisting, setSkipExisting] = useState(true)
  const [progress,     setProgress]     = useState({ processed: 0, total: 0 })
  const [results,      setResults]      = useState([])
  const [errMsg,       setErrMsg]       = useState('')
  const dirInput = useRef()
  const zipInput = useRef()
  const pollRef  = useRef()

  useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current) }, [])

  const pickedCount = (folderFiles ? folderFiles.length : 0) + zipFiles.length

  const addZips = (fileList) => {
    setZipFiles(prev => {
      const seen = new Set(prev.map(f => f.name + f.size))
      return [...prev, ...Array.from(fileList).filter(f => !seen.has(f.name + f.size))]
    })
  }

  const poll = (jobId) => {
    pollRef.current = setInterval(async () => {
      try {
        const r = await fetch(`/persons/import/images/jobs/${jobId}`)
        if (!r.ok) throw new Error('Lost track of the import job')
        const data = await r.json()
        setProgress({ processed: data.processed || 0, total: data.total || 0 })
        setResults(data.results || [])
        if (data.status === 'done') {
          clearInterval(pollRef.current); setStage('result')
        } else if (data.status === 'error') {
          clearInterval(pollRef.current); setErrMsg(data.error || 'Import failed'); setStage('error')
        }
      } catch (e) {
        clearInterval(pollRef.current); setErrMsg(e.message || 'Import failed'); setStage('error')
      }
    }, 1500)
  }

  const start = async () => {
    if (pickedCount === 0) return
    setStage('running'); setErrMsg(''); setProgress({ processed: 0, total: 0 }); setResults([])
    try {
      const fd = new FormData()
      zipFiles.forEach(f => fd.append('zips', f, f.name))
      if (folderFiles) {
        Array.from(folderFiles).forEach(f => {
          fd.append('files', f, f.name)
          fd.append('paths', f.webkitRelativePath || f.name)
        })
      }
      const params = new URLSearchParams({ skip_if_has_photos: String(skipExisting) })
      const r = await fetch(`/persons/import/images/jobs?${params.toString()}`, { method: 'POST', body: fd })
      if (!r.ok) throw new Error(`Upload failed (${r.status})`)
      const { job_id } = await r.json()
      poll(job_id)
    } catch (e) {
      setErrMsg(e.message || 'Upload failed'); setStage('error')
    }
  }

  const matched   = results.filter(r => r.status === 'matched')
  const skipped   = results.filter(r => r.status === 'skipped')
  const ambiguous = results.filter(r => r.status === 'ambiguous')
  const unmatched = results.filter(r => r.status === 'unmatched')
  const noPhotos  = results.filter(r => r.status === 'no_photos_found')
  const totalAccepted = matched.reduce((n, r) => n + (r.accepted || 0), 0)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div>
        <div style={modalKicker}>Import Photos</div>
        <div style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text)' }}>Upload Photos</div>
      </div>

      {stage === 'pick' && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
            <div onClick={() => dirInput.current?.click()} style={dropZoneStyle}>
              <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>📁 Choose a Folder</div>
              <div style={{ fontSize: '0.68rem', color: 'var(--border-strong)', marginTop: '6px', lineHeight: 1.4 }}>
                One subfolder per person — named with their Phone, Personal / Service / Token Number, any format
              </div>
              <input ref={dirInput} type="file" webkitdirectory="" directory="" multiple style={{ display: 'none' }}
                onChange={e => setFolderFiles(e.target.files)} />
            </div>
            <div onClick={() => zipInput.current?.click()} style={dropZoneStyle}>
              <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>🗜️ Choose ZIP file(s)</div>
              <div style={{ fontSize: '0.68rem', color: 'var(--border-strong)', marginTop: '6px', lineHeight: 1.4 }}>
                One or more zips — each can hold one person's photos, or several named subfolders for different people
              </div>
              <input ref={zipInput} type="file" accept=".zip" multiple style={{ display: 'none' }}
                onChange={e => addZips(e.target.files)} />
            </div>
          </div>

          {pickedCount > 0 && (
            <div style={summaryBoxStyle}>
              {folderFiles && <div>📁 Folder selected — {folderFiles.length} file(s)</div>}
              {zipFiles.length > 0 && <div>🗜️ {zipFiles.length} zip file(s) selected</div>}
            </div>
          )}

          <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.8rem', color: 'var(--text-muted)', cursor: 'pointer' }}>
            <input type="checkbox" checked={skipExisting} onChange={e => setSkipExisting(e.target.checked)} />
            Skip people who already have photos
          </label>

          <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', lineHeight: 1.5 }}>
            Every filename and folder name is scanned automatically for a phone number, token number, service number
            or any other ID — whichever it finds, in whatever format, is used to find the matching person. Nothing
            needs to be renamed first, and a zip with several people's photos in separate named subfolders is handled automatically too.
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <GhostBtn onClick={onBack}>← Back</GhostBtn>
            <PrimaryBtn onClick={start} disabled={pickedCount === 0}>Start Import</PrimaryBtn>
          </div>
        </>
      )}

      {stage === 'running' && (
        <>
          <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
            {progress.total ? `Processing ${progress.processed}/${progress.total}…` : 'Staging and extracting files…'}
          </div>
          <div style={{ height: '6px', background: 'var(--border)', borderRadius: '3px', overflow: 'hidden' }}>
            <div style={{ height: '100%', background: 'var(--accent)',
              width: `${progress.total ? (progress.processed / progress.total) * 100 : 8}%`, transition: 'width 0.3s ease' }} />
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)' }}>
            ✓ {matched.length} matched · ⊘ {skipped.length} skipped · ❔ {ambiguous.length} ambiguous · ✗ {unmatched.length} unmatched
          </div>
        </>
      )}

      {stage === 'error' && (
        <>
          <div style={{ color: 'var(--danger)', fontSize: '0.85rem' }}>{errMsg}</div>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <GhostBtn onClick={onBack}>← Back</GhostBtn>
            <GhostBtn onClick={() => setStage('pick')}>Try again</GhostBtn>
          </div>
        </>
      )}

      {stage === 'result' && (
        <>
          <div style={{ padding: '12px 14px', borderRadius: '8px', background: 'var(--info-soft)', border: '1px solid var(--accent)', color: 'var(--accent-strong)', fontSize: '0.85rem', fontWeight: 600 }}>
            ✓ {matched.length} matched ({totalAccepted} photo(s) added) · {skipped.length} already had photos
          </div>

          {matched.length > 0 && (
            <details style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600 }}>View matched</summary>
              <div style={{ maxHeight: '120px', overflowY: 'auto', marginTop: '6px', display: 'flex', flexDirection: 'column', gap: '3px' }}>
                {matched.map((r, i) => (
                  <div key={i}>{r.person_name} — {r.accepted} added{r.rejected ? `, ${r.rejected} rejected` : ''}</div>
                ))}
              </div>
            </details>
          )}

          {ambiguous.length > 0 && (
            <details style={{ fontSize: '0.75rem', color: 'var(--warning)' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 700 }}>{ambiguous.length} ambiguous — matched more than one person, skipped rather than guessing</summary>
              <div style={{ maxHeight: '120px', overflowY: 'auto', marginTop: '6px' }}>
                {ambiguous.map((r, i) => <div key={i}>{r.group} — tried: {r.candidates_tried.join(', ')}</div>)}
              </div>
            </details>
          )}

          {noPhotos.length > 0 && (
            <details style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600 }}>{noPhotos.length} had no usable photo files</summary>
              <div style={{ maxHeight: '120px', overflowY: 'auto', marginTop: '6px' }}>
                {noPhotos.map((r, i) => <div key={i}>{r.group} — {r.reason}</div>)}
              </div>
            </details>
          )}

          {unmatched.length > 0 && (
            <details open style={{ fontSize: '0.75rem', color: 'var(--danger)' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 700 }}>{unmatched.length} unmatched — no person found</summary>
              <div style={{ maxHeight: '160px', overflowY: 'auto', marginTop: '6px', display: 'flex', flexDirection: 'column', gap: '4px' }}>
                {unmatched.map((r, i) => (
                  <div key={i}>{r.group} — tried: {r.candidates_tried?.join(', ') || '(nothing recognizable found)'}</div>
                ))}
              </div>
              <div style={{ marginTop: '6px', color: 'var(--text-muted)' }}>
                If a number should exist, check it was included in an Import Data run — for example NIP records won't
                have a phone to match against until the NIP file includes one. Otherwise register these people first
                (Import Data or Register), then re-run Import Photos.
              </div>
            </details>
          )}

          <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <PrimaryBtn onClick={onDone}>Done</PrimaryBtn>
          </div>
        </>
      )}
    </div>
  )
}

const dropZoneStyle = {
  border: '2px dashed var(--border)', borderRadius: '10px', padding: '30px',
  textAlign: 'center', cursor: 'pointer', background: 'var(--surface-2)',
}
const summaryBoxStyle = {
  padding: '12px 14px', borderRadius: '8px', background: 'var(--surface-2)',
  border: '1px solid var(--border)', fontSize: '0.82rem', color: 'var(--text)',
}

function ModalField({ label, children }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
      <label style={{ fontSize: '0.66rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--text-muted)' }}>{label}</label>
      {children}
    </div>
  )
}
const modalKicker = { fontSize: '0.62rem', letterSpacing: '0.12em', textTransform: 'uppercase', color: 'var(--accent)', marginBottom: '3px', fontWeight: 700 }
const modalInput = { background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px', padding: '9px 12px', color: 'var(--text)', fontSize: '0.85rem', outline: 'none', width: '100%', fontFamily: 'inherit' }

/* ── PersonsList (main export) ─────────────────────────────────────────────── */

export default function PersonsList() {
  const [persons,  setPersons]  = useState([])
  const [roles, setRoles] = useState([])
  const [loading,  setLoading]  = useState(true)
  const [error,    setError]    = useState(null)
  const [search,   setSearch]   = useState('')
  const [typeF,    setTypeF]    = useState('')
  // Employee track — Department/Unit/Grade/Designation fields
  const [armF,     setArmF]     = useState('')
  const [catF,     setCatF]     = useState('')
  const [rankF,    setRankF]    = useState('')
  const [unitF,    setUnitF]    = useState('')
  const [milApptF, setMilApptF] = useState('')
  // Worker track — Group, Class (NIP/IP/Apprentice/etc.) → Trade or Designation
  const [grpF,     setGrpF]     = useState('')
  const [clsF,     setClsF]     = useState('')
  const [tradeF,   setTradeF]   = useState('')
  const [dsgGrpF,  setDsgGrpF]  = useState('')
  const [apptF,    setApptF]    = useState('')
  // Shared (Section is captured for both tracks in Register.jsx)
  const [sectionF, setSectionF] = useState('')
  const [statusF,  setStatusF]  = useState('') // '' | 'complete' | 'pending'
  // Single exclusive state (not two independent booleans) — otherwise turning
  // both on ANDs them together into their intersection (e.g. "missing both
  // number AND phone"), which silently shrinks the Phone Missing result down
  // to whatever Number Missing already had active, looking like it's broken.
  const [missingF, setMissingF] = useState('') // '' | 'number' | 'phone'
  const [addFor,   setAddFor]   = useState(null)
  const [archiveFor, setArchiveFor] = useState(null)
  const [busyArch, setBusyArch] = useState(false)
  const [logFor,   setLogFor]   = useState(null)
  const [transferFor, setTransferFor] = useState(null)
  const [editFor,  setEditFor]  = useState(null)
  const [enrollFor, setEnrollFor] = useState(null)
  const [showReport, setShowReport] = useState(false)
  const [showImport, setShowImport] = useState(false)
  const [page,     setPage]     = useState(1)
  const PAGE_SIZE = 24

  const load = () => {
    setLoading(true)
    setError(null)
    Promise.all([
      fetch('/persons').then(r => { if (!r.ok) throw new Error('Failed to load personnel'); return r.json() }),
      fetch('/api/activity/roles').then(r => r.ok ? r.json() : []).catch(() => [])
    ])
      .then(([personsData, rolesData]) => {
        setPersons(Array.isArray(personsData) ? personsData : [])
        setRoles(Array.isArray(rolesData) ? rolesData : [])
        setLoading(false)
      })
      .catch(e => { setError(e.message); setLoading(false) })
  }
  useEffect(() => { load() }, [])

  const confirmArchive = async () => {
    if (!archiveFor) return
    setBusyArch(true)
    try {
      await fetch(`/persons/${archiveFor.id}/archive`, { method: 'POST' })
      setPersons(prev => prev.filter(p => p.id !== archiveFor.id))
      setArchiveFor(null)
    } finally { setBusyArch(false) }
  }

  // Freeform-field option lists, derived from what's actually on record — same
  // approach as Register.jsx's Datalists (Unit/Appointment are free-text there).
  const uniqueUnits    = useMemo(() => [...new Set(persons.filter(p => p.person_type !== 'civilian').map(p => p.unit).filter(Boolean))].sort(), [persons])
  const uniqueMilAppts = useMemo(() => [...new Set(persons.filter(p => p.person_type !== 'civilian').map(p => p.appointment).filter(Boolean))].sort(), [persons])
  const uniqueSections = useMemo(() => [...new Set(persons.map(p => p.section).filter(Boolean))].sort(), [persons])

  const s = search.toLowerCase()
  // `excludeCls` lets the Category filter's own option counts reflect every
  // *other* active filter without zeroing themselves out the moment one is picked.
  const passesFilters = (p, { excludeCls } = {}) => {
    if (typeF && (p.person_type || 'military') !== typeF) return false
    if (armF && p.arm_service !== armF) return false
    if (catF && p.category !== catF) return false
    if (rankF && p.rank !== rankF) return false
    if (unitF && p.unit !== unitF) return false
    if (milApptF && p.appointment !== milApptF) return false
    if (grpF && p.group_hq !== grpF) return false
    if (!excludeCls && clsF && p.personnel_class !== clsF) return false
    if (tradeF && p.trade !== tradeF) return false
    if (dsgGrpF && p.category !== dsgGrpF) return false
    if (apptF && p.appointment !== apptF) return false
    if (sectionF && p.section !== sectionF) return false
    if (statusF === 'complete' && p.registration_status !== 'complete') return false
    if (statusF === 'pending' && p.registration_status === 'complete') return false
    if (missingF === 'number' && numberOf(p)) return false
    if (missingF === 'phone' && p.phone) return false
    if (!s) return true
    return [p.name, p.pehchaan_id, p.regimental_number, p.personal_number, p.unit, p.trade,
             p.branch, p.college, p.contractor_name, p.phone]
      .filter(Boolean).some(v => String(v).toLowerCase().includes(s))
  }
  const filtered = persons.filter(p => passesFilters(p))

  const clsCounts = useMemo(() => {
    const counts = {}
    persons.filter(p => passesFilters(p, { excludeCls: true })).forEach(p => {
      if (p.personnel_class) counts[p.personnel_class] = (counts[p.personnel_class] || 0) + 1
    })
    return counts
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [persons, typeF, armF, catF, rankF, unitF, milApptF, grpF, tradeF, dsgGrpF, apptF, sectionF, statusF, missingF, s])

  // Overall directory status breakdown — independent of active filters, so it
  // always reads as "what does the whole directory look like" (the filtered
  // result count right next to it covers "what am I looking at right now").
  const statusCounts = useMemo(() => {
    const c = { complete: 0, pending_face: 0, pending_details: 0 }
    persons.forEach(p => { c[p.registration_status] = (c[p.registration_status] || 0) + 1 })
    return c
  }, [persons])
  const pendingTotal = statusCounts.pending_face + statusCounts.pending_details

  // Independent of active filters, same as statusCounts — "what does the
  // whole directory look like", regardless of what's currently on screen.
  const numMissingCount   = useMemo(() => persons.filter(p => !numberOf(p)).length, [persons])
  const phoneMissingCount = useMemo(() => persons.filter(p => !p.phone).length, [persons])

  const ready     = statusCounts.complete
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage  = Math.min(page, pageCount)
  const pageItems = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const hasFilters = !!(search || typeF || catF || rankF || armF || unitF || milApptF ||
    grpF || clsF || tradeF || dsgGrpF || apptF || sectionF || statusF || missingF)

  const clearFilters = () => {
    setSearch(''); setTypeF(''); setCatF(''); setRankF(''); setArmF(''); setUnitF(''); setMilApptF('')
    setGrpF(''); setClsF(''); setTradeF(''); setDsgGrpF(''); setApptF(''); setSectionF(''); setStatusF('')
    setMissingF(''); setPage(1)
  }

  const reportFilters = { q: search, person_type: typeF, arm_service: armF, category: catF || dsgGrpF,
    group_hq: grpF, rank: rankF, unit: unitF, personnel_class: clsF, trade: tradeF,
    appointment: milApptF || apptF, section: sectionF }

  return (
    <div style={{ padding: '32px', maxWidth: '1280px', margin: '0 auto' }}>
      <style>{`
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }
        @keyframes modal-bg-in { from { opacity: 0; } to { opacity: 1; } }
        @keyframes modal-in { from { opacity: 0; transform: scale(0.94) translateY(16px); } to { opacity: 1; transform: scale(1) translateY(0); } }
        @keyframes card-enter { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: translateY(0); } }
      `}</style>

      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', marginBottom: '18px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '1.2rem', fontWeight: 700, letterSpacing: '0.08em', color: 'var(--text)', margin: 0 }}>
            PERSONNEL DIRECTORY
          </h1>
          {!loading && (
            <p style={{ color: 'var(--text-subtle)', fontSize: '0.78rem', margin: '5px 0 0' }}>
              {persons.length} registered{ready > 0 && ` · ${ready} recognition-ready`}
            </p>
          )}
        </div>
        {!loading && persons.length > 0 && (
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            <StatPill label="Total" value={persons.length} color="var(--text-muted)" onClick={() => setStatusF('')} active={!statusF} />
            <StatPill label="Complete" value={statusCounts.complete} color="var(--success)" onClick={() => setStatusF(statusF === 'complete' ? '' : 'complete')} active={statusF === 'complete'} />
            <StatPill label="Photo Pending" value={statusCounts.pending_face} color="var(--warning)" onClick={() => setStatusF(statusF === 'pending' ? '' : 'pending')} active={statusF === 'pending'} />
            <StatPill label="Details Pending" value={statusCounts.pending_details} color="var(--danger)" onClick={() => setStatusF(statusF === 'pending' ? '' : 'pending')} active={statusF === 'pending'} />
            <StatPill label="Unique ID Missing" value={numMissingCount} color="var(--danger)" onClick={() => setMissingF(v => v === 'number' ? '' : 'number')} active={missingF === 'number'} />
            <StatPill label="Phone Missing" value={phoneMissingCount} color="var(--danger)" onClick={() => setMissingF(v => v === 'phone' ? '' : 'phone')} active={missingF === 'phone'} />
          </div>
        )}
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
          <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search ID, name, number…"
            style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px',
              padding: '9px 14px', color: 'var(--text)', fontSize: '0.83rem', outline: 'none', flex: '1 1 200px', maxWidth: '230px' }}
            onFocus={e => e.target.style.borderColor = 'var(--accent)'} onBlur={e => e.target.style.borderColor = 'var(--border)'} />
          <GhostBtn onClick={() => setShowImport(true)}><Upload size={14} strokeWidth={2} /> Import</GhostBtn>
          <PrimaryBtn onClick={() => setShowReport(true)}><Download size={14} strokeWidth={2} /> Export / Report</PrimaryBtn>
        </div>
      </div>

      {/* Filter bar — Employee captures Grade → Designation, Department, Unit;
          Worker captures
          Group, Category (NIP/IP) → Trade (IP) or Designation Group → Designation (NIP). */}
      <div style={{ display: 'flex', gap: '8px', marginBottom: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
        <FilterSelect value={statusF} onChange={setStatusF}
          options={[['', 'All status'], ['complete', `Completed (${statusCounts.complete})`], ['pending', `Pending (${pendingTotal})`]]} />
        <FilterSelect value={typeF} onChange={v => {
            setTypeF(v); setArmF(''); setCatF(''); setRankF(''); setUnitF(''); setMilApptF('')
            setGrpF(''); setClsF(''); setTradeF(''); setDsgGrpF(''); setApptF('')
          }}
          options={[['', 'All types'], ['military', 'Employee'], ['civilian', 'Worker']]} />
        {typeF !== 'civilian' && (
          <>
            <FilterSelect value={catF} onChange={v => { setCatF(v); setRankF('') }} options={[['', 'All categories'], ...CATEGORIES.map(c => [c, c])]} />
            <FilterSelect value={rankF} onChange={setRankF}
              options={[['', catF ? 'All ranks' : 'Pick category first'], ...(RANKS_BY_CATEGORY[catF] || []).map(r => [r, rankAbbr(r)])]} />
            <FilterSelect value={armF} onChange={setArmF} options={[['', 'All arms'], ...ARMS_SERVICES.map(a => [a, a])]} />
            <FilterSelect value={unitF} onChange={setUnitF} options={[['', 'All units'], ...uniqueUnits.map(u => [u, u])]} />
            <FilterSelect value={milApptF} onChange={setMilApptF} options={[['', 'All appointments'], ...uniqueMilAppts.map(a => [a, a])]} />
          </>
        )}
        {typeF !== 'military' && (
          <>
            <FilterSelect value={grpF} onChange={setGrpF} options={[['', 'All groups'], ...GROUPS.map(g => [g, g])]} />
            <FilterSelect value={clsF} onChange={v => { setClsF(v); setTradeF(''); setDsgGrpF(''); setApptF('') }}
              options={[['', 'All categories'], ...CLASSES.map(c => [c, `${c} (${clsCounts[c] || 0})`])]} />
            {clsF === 'IP' && (
              <FilterSelect value={tradeF} onChange={setTradeF} options={[['', 'All trades'], ...TRADES.map(t => [t, t])]} />
            )}
            {clsF === 'NIP' && (
              <>
                <FilterSelect value={dsgGrpF} onChange={v => { setDsgGrpF(v); setApptF('') }}
                  options={[['', 'All designation groups'], ...DESIGNATION_GROUPS.map(g => [g, g])]} />
                <FilterSelect value={apptF} onChange={setApptF}
                  options={[['', dsgGrpF ? 'All designations' : 'Pick group first'], ...(DESIGNATIONS_BY_GROUP[dsgGrpF] || []).map(d => [d, d])]} />
              </>
            )}
          </>
        )}
        <FilterSelect value={sectionF} onChange={setSectionF} options={[['', 'All sections'], ...uniqueSections.map(sec => [sec, sec])]} />
        {hasFilters && (
          <GhostBtn onClick={clearFilters}><X size={14} strokeWidth={2} /> Clear</GhostBtn>
        )}
      </div>

      {!loading && (
        <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)', marginBottom: '14px' }}>
          Showing {filtered.length} of {persons.length}
        </div>
      )}

      {loading ? (
        <LoadingSplash text="Loading Workers..." />
      ) : error ? (
        <ErrorState message={error} onRetry={load} retryLabel="Retry" />
      ) : filtered.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '80px 24px' }}>
          <div style={{ fontSize: '0.9rem', color: 'var(--text-subtle)', marginBottom: '8px' }}>
            {hasFilters ? 'No personnel match the filters' : 'No personnel registered yet'}
          </div>
          {!hasFilters && <div style={{ fontSize: '0.8rem', color: 'var(--border-strong)' }}>Use the Register tab to add personnel.</div>}
        </div>
      ) : (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: '16px' }}>
            {pageItems.map((p, i) => {
              const currentRole = roles.find(r => r.person_id === p.id)?.role
              return (
                <div key={p.id} style={{ animation: `card-enter 0.3s cubic-bezier(0.16,1,0.3,1) ${i * 40}ms both` }}>
                  <PersonCard person={p}
                    onAddPhotos={setAddFor} onArchive={setArchiveFor} onViewLog={setLogFor}
                    onTransfer={setTransferFor} onEdit={setEditFor} onComplete={setEditFor}
                    onEnrollFingerprint={setEnrollFor}
                    onAssignRole={(personId, role) => {
                      fetch(`/api/activity/roles`, {
                        method: 'POST', headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ person_id: personId, role })
                      }).then(r => r.ok ? load() : r.json().then(e => alert(e.detail || 'Failed')))
                    }}
                    currentRole={currentRole}
                  />
                </div>
              )
            })}
          </div>
          <Pager page={safePage} pageCount={pageCount}
            onPrev={() => setPage(Math.max(1, safePage - 1))} onNext={() => setPage(Math.min(pageCount, safePage + 1))} />
        </>
      )}

      {/* Modals */}
      {addFor && <AddPhotosModal person={addFor} onClose={() => setAddFor(null)} onDone={() => { setAddFor(null); load() }} />}
      {archiveFor && <ArchiveModal person={archiveFor} busy={busyArch} onClose={() => !busyArch && setArchiveFor(null)} onConfirm={confirmArchive} />}
      {logFor && <LogModal person={logFor} onClose={() => setLogFor(null)} />}
      {transferFor && <TransferModal person={transferFor} onClose={() => setTransferFor(null)} onDone={() => { setTransferFor(null); load() }} />}
      {editFor && <EditModal person={editFor} onClose={() => setEditFor(null)} onDone={() => { setEditFor(null); load() }} />}
      {enrollFor && <EnrollFingerprintModal person={enrollFor} onClose={() => setEnrollFor(null)} />}
      {showReport && <ReportModal filters={reportFilters} onClose={() => setShowReport(false)} />}
      {showImport && <ImportModal onClose={() => setShowImport(false)} onDone={() => { setShowImport(false); load() }} />}
    </div>
  )
}

function StatPill({ label, value, color, onClick, active }) {
  const [hov, setHov] = useState(false)
  return (
    <button onClick={onClick} onMouseEnter={() => setHov(true)} onMouseLeave={() => setHov(false)}
      style={{
        display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer',
        padding: '6px 12px', borderRadius: '8px', border: `1px solid ${active ? color : 'var(--border)'}`,
        background: active ? 'var(--surface-2)' : (hov ? 'var(--surface-2)' : 'var(--surface)'),
        transition: 'background 150ms, border-color 150ms',
      }}>
      <span style={{ fontSize: '0.95rem', fontWeight: 800, color, lineHeight: 1 }}>{value}</span>
      <span style={{ fontSize: '0.62rem', fontWeight: 600, color: 'var(--text-subtle)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>{label}</span>
    </button>
  )
}

function FilterSelect({ value, onChange, options }) {
  return (
    <select value={value} onChange={e => onChange(e.target.value)}
      style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '8px',
        padding: '8px 12px', color: 'var(--text)', fontSize: '0.8rem', outline: 'none', cursor: 'pointer', fontFamily: 'inherit' }}>
      {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  )
}

/* ── Archive confirmation ──────────────────────────────────────────────────── */

function ArchiveModal({ person, busy, onClose, onConfirm }) {
  return (
    <ModalOverlay onClose={busy ? undefined : onClose}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '18px', alignItems: 'center', textAlign: 'center' }}>
        <div style={{ width: '48px', height: '48px', borderRadius: '50%', background: 'var(--warning-soft)', border: '1px solid var(--warning)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '1.3rem', color: 'var(--warning)' }}>⌬</div>
        <div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--text)', marginBottom: '8px' }}>Archive Workers</div>
          <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)', lineHeight: 1.5 }}>
            Move <span style={{ color: 'var(--text)', fontWeight: 600 }}>{person.name}</span> to the Archived list?
            <br />Their face data is <b>kept</b> — if seen on camera they appear with an <span style={{ color: 'var(--warning)', fontWeight: 700 }}>orange box</span>.
          </div>
        </div>
        <div style={{ display: 'flex', gap: '8px' }}>
          <GhostBtn onClick={onClose} disabled={busy}>Cancel</GhostBtn>
          <button onClick={onConfirm} disabled={busy} style={{ padding: '9px 20px', borderRadius: '7px', cursor: busy ? 'not-allowed' : 'pointer',
            background: 'var(--warning)', color: '#fff', fontSize: '0.82rem', fontWeight: 700, border: 'none', opacity: busy ? 0.6 : 1 }}>
            {busy ? 'Archiving…' : 'Archive'}
          </button>
        </div>
      </div>
    </ModalOverlay>
  )
}

/* ── Enroll Fingerprint modal (Check In/Check Out feature) ────────────────── */
/* Captures via the active biometric adapter (mock in dev — the MFS110's
   real driver only runs on Windows/Linux) and saves the resulting
   template. Never displays raw template bytes — only success/failure. */

function EnrollFingerprintModal({ person, onClose }) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null) // {ok: bool, message: string}

  const enroll = async () => {
    setBusy(true); setResult(null)
    try {
      const r = await fetch(`/api/attendance/fingerprint/enroll/${person.id}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ simulate_person_id: person.id }),
      })
      const data = await r.json().catch(() => ({}))
      if (r.ok) setResult({ ok: true, message: 'Fingerprint enrolled successfully.' })
      else setResult({ ok: false, message: data.detail || 'Enrollment failed.' })
    } catch {
      setResult({ ok: false, message: 'Network error — could not reach the scanner service.' })
    } finally { setBusy(false) }
  }

  return (
    <ModalOverlay onClose={busy ? undefined : onClose}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '18px', alignItems: 'center', textAlign: 'center' }}>
        <div style={{ width: '48px', height: '48px', borderRadius: '50%', background: 'var(--surface-2)', border: '1px solid var(--border)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--accent)' }}>
          <Fingerprint size={22} strokeWidth={1.5} />
        </div>
        <div>
          <div style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--text)', marginBottom: '8px' }}>Enroll Fingerprint</div>
          <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)', lineHeight: 1.5 }}>
            Enroll <span style={{ color: 'var(--text)', fontWeight: 600 }}>{person.name}</span> for MFS110
            fingerprint-based Check In / Check Out.
          </div>
        </div>

        {result && (
          <div style={{
            width: '100%', padding: '10px 14px', borderRadius: '8px', fontSize: '0.82rem', fontWeight: 500,
            background: result.ok ? 'var(--info-soft)' : 'var(--danger-soft)',
            border: `1px solid ${result.ok ? 'var(--accent)' : 'var(--danger)'}`,
            color: result.ok ? 'var(--accent-strong)' : 'var(--danger)',
          }}>
            {result.message}
          </div>
        )}

        <div style={{ display: 'flex', gap: '8px' }}>
          <GhostBtn onClick={onClose} disabled={busy}>{result?.ok ? 'Done' : 'Cancel'}</GhostBtn>
          {!result?.ok && (
            <PrimaryBtn onClick={enroll} disabled={busy}>
              {busy ? 'Scanning…' : 'Place Finger & Enroll'}
            </PrimaryBtn>
          )}
        </div>
      </div>
    </ModalOverlay>
  )
}



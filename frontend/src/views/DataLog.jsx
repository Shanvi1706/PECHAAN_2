import { useState, useEffect, useCallback } from 'react'
import LoadingSplash from '../components/LoadingSplash.jsx'
import SystemLogManager from '../components/SystemLogManager.jsx'
import { CATEGORIES, ARMS_SERVICES, GROUPS, RANKS_BY_CATEGORY, TRADES, ALL_DESIGNATIONS, rankAbbr } from '../personnelData.js'
import { CardRaised, SunkenTray, Button3D, BtnTxt, NeuInput, NeuSelect, Text3D, SegmentedControl } from '../components/Neumorph.jsx'

const STATIC = ''  // relative/same-origin — see LiveFeed.jsx note

/* ── helpers ─────────────────────────────────────────────────────────────── */
const isoToday    = () => new Date().toISOString().split('T')[0]
const iso7DaysAgo = () => {
  const d = new Date(); d.setDate(d.getDate() - 7)
  return d.toISOString().split('T')[0]
}
const fmtDate = iso => iso
  ? new Date(iso.endsWith('Z') ? iso : iso + 'Z').toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })
  : '—'
const fmtTime = iso => iso
  ? new Date(iso.endsWith('Z') ? iso : iso + 'Z').toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true })
  : '—'
const fmtPct  = v   => v != null ? `${(v * 100).toFixed(1)}%` : '—'

const STATUS_COLOR = { known: 'var(--accent)', uncertain: 'var(--warning)', unknown: 'var(--danger)' }
const EVENT_COLOR  = { entry: 'var(--success)', exit: 'var(--warning)', detection: 'var(--text-subtle)' }

/* Build the shared query string for /detections and /detections/export. */
function buildParams(f, extra = {}) {
  const p = new URLSearchParams(extra)
  if (f.personId)   p.set('person_id',   f.personId)
  if (f.status)     p.set('status',       f.status)
  if (f.camera)     p.set('camera',       f.camera)
  if (f.dateFrom)   p.set('date_from',    f.dateFrom)
  if (f.dateTo)     p.set('date_to',      f.dateTo)
  if (f.personType) p.set('person_type',  f.personType)
  if (f.category)   p.set('category',     f.category)
  if (f.armService) p.set('arm_service',  f.armService)
  if (f.groupHq)    p.set('group_hq',     f.groupHq)
  if (f.rank)        p.set('rank',        f.rank)
  if (f.unit)        p.set('unit',        f.unit)
  if (f.trade)       p.set('trade',       f.trade)
  if (f.section)     p.set('section',     f.section)
  if (f.appointment) p.set('appointment', f.appointment)
  return p.toString()
}

/* ── Badge ───────────────────────────────────────────────────────────────── */
function Badge({ text, color }) {
  return (
    <span style={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: '4px',
      padding: '4px 10px',
      borderRadius: '999px',
      fontSize: '0.7rem',
      fontWeight: 800,
      letterSpacing: '0.06em',
      border: `1.5px solid ${color}`,
      background: `${color}15`,
      color,
      textTransform: 'uppercase',
      animation: 'badge-fade-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
      willChange: 'opacity, transform',
      boxShadow: `0 2px 8px ${color}20`,
      transition: 'all 0.3s ease'
    }}
    onMouseOver={e => {
      e.currentTarget.style.boxShadow = `0 4px 12px ${color}30`
      e.currentTarget.style.transform = 'scale(1.05)'
    }}
    onMouseOut={e => {
      e.currentTarget.style.boxShadow = `0 2px 8px ${color}20`
      e.currentTarget.style.transform = 'scale(1)'
    }}
    >
      {text === 'entry' && '↙'}
      {text === 'exit' && '↗'}
      {text === 'detection' && '●'}
      {text === 'known' && '✓'}
      {text === 'uncertain' && '?'}
      {text === 'unknown' && '✕'}
      {text}
    </span>
  )
}

/* ── Stat card ───────────────────────────────────────────────────────────── */
function StatCard({ label, value, sub, accent }) {
  return (
    <CardRaised style={{ flex: 1, minWidth: '140px', padding: '18px 20px', cursor: 'default' }}>
      <div style={{
        color: 'var(--text-subtle)', fontSize: '0.72rem', fontWeight: 700,
        textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: '8px',
      }}>
        {label}
      </div>
      <div style={{
        color: accent || 'var(--accent)', fontSize: '1.9rem', fontWeight: 800, lineHeight: 1,
      }}>
        {value ?? '—'}
      </div>
      {sub && (
        <div style={{ color: 'var(--text-subtle)', fontSize: '0.72rem', marginTop: '6px', fontWeight: 500 }}>
          {sub}
        </div>
      )}
    </CardRaised>
  )
}

/* ── Skeleton rows ───────────────────────────────────────────────────────── */
function SkeletonRows({ n = 5 }) {
  return Array.from({ length: n }).map((_, i) => (
    <tr key={i} style={{ animation: `skeleton-row-in 0.4s ease ${i * 0.05}s both`, willChange: 'opacity' }}>
      {Array.from({ length: 9 }).map((_, j) => (
        <td key={j} style={{ padding: '12px 14px' }}>
          <div style={{
            height: '12px',
            borderRadius: '4px',
            background: 'var(--border)',
            width: j === 1 ? '80px' : j === 2 ? '60px' : '50px',
            animation: 'shimmer 1.4s ease-in-out infinite',
            willChange: 'opacity'
          }} />
        </td>
      ))}
    </tr>
  ))
}

/* ── Detail modal ────────────────────────────────────────────────────────── */
function DetailModal({ log, onClose, onViewLog }) {
  useEffect(() => {
    const h = e => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])

  if (!log) return null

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

        @keyframes detail-item-in {
          from {
            opacity: 0;
            transform: translateX(-8px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }

        @keyframes image-load {
          from {
            opacity: 0;
            transform: scale(0.95);
            filter: blur(4px);
          }
          to {
            opacity: 1;
            transform: scale(1);
            filter: blur(0);
          }
        }
      `}</style>
      <div
        onClick={e => e.target === e.currentTarget && onClose()}
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 200,
          background: 'rgba(0, 0, 0, 0.65)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '16px',
          animation: 'modal-backdrop-in 0.3s ease both',
          backdropFilter: 'blur(3px)',
          willChange: 'opacity'
        }}
      >
        <div style={{
          background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
          border: '1.5px solid var(--border)',
          borderRadius: '14px',
          width: '100%',
          maxWidth: '560px',
          maxHeight: '90vh',
          overflow: 'auto',
          boxShadow: '0 25px 50px rgba(0, 0, 0, 0.3), inset 0 0 1px rgba(255, 255, 255, 0.5)',
          animation: 'modal-content-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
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
            animation: 'detail-item-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
            willChange: 'transform'
          }}>
            <span style={{
              color: 'var(--text)',
              fontWeight: 800,
              fontSize: '1rem',
              letterSpacing: '0.3px'
            }}>
              Detection Detail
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

          {/* Content */}
          <div style={{
            padding: '22px 24px',
            display: 'flex',
            flexDirection: 'column',
            gap: '16px'
          }}>
            {/* Image */}
            {log.face_snapshot_path && (
              <div style={{
                textAlign: 'center',
                animation: 'detail-item-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.15s both',
                willChange: 'opacity, transform'
              }}>
                <img
                  src={`${STATIC}/storage/${log.face_snapshot_path}`}
                  alt="Face snapshot"
                  style={{
                    width: '160px',
                    height: '160px',
                    objectFit: 'cover',
                    borderRadius: '12px',
                    border: '2.5px solid var(--border)',
                    boxShadow: '0 4px 16px rgba(0, 0, 0, 0.1)',
                    animation: 'image-load 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
                    transition: 'transform 0.3s ease',
                    willChange: 'transform'
                  }}
                  onError={e => { e.currentTarget.style.display = 'none' }}
                  onMouseOver={e => e.currentTarget.style.transform = 'scale(1.05)'}
                  onMouseOut={e => e.currentTarget.style.transform = 'scale(1)'}
                />
              </div>
            )}

            {/* Details */}
            {[
              ['Person',     log.status === 'uncertain' ? `? ${log.person_name}` : log.person_name,
                           STATUS_COLOR[log.status] || 'var(--text)', ''],
              ['Status',     log.status,     STATUS_COLOR[log.status], ''],
              ['Event',      log.event_type, EVENT_COLOR[log.event_type], ''],
              ['Camera',     log.camera_source, 'var(--text-muted)', ''],
              ['Date',       fmtDate(log.detected_at), 'var(--text-muted)', ''],
              ['Time',       fmtTime(log.detected_at), 'var(--text-muted)', ''],
              ['Confidence', fmtPct(log.similarity_score),
                           log.similarity_score >= 0.8 ? 'var(--success)' : 'var(--text-muted)', ''],
            ].map(([lbl, val, col, icon], idx) => (
              <div key={lbl} style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '12px 0',
                borderBottom: '1px solid var(--surface-3)',
                animation: `detail-item-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${0.2 + idx * 0.04}s both`,
                willChange: 'opacity, transform',
                transition: 'all 0.2s ease'
              }}
              onMouseOver={e => {
                e.currentTarget.style.background = 'var(--surface-2)'
                e.currentTarget.style.borderRadius = '6px'
                e.currentTarget.style.padding = '12px 8px'
              }}
              onMouseOut={e => {
                e.currentTarget.style.background = 'transparent'
                e.currentTarget.style.borderRadius = '0'
                e.currentTarget.style.padding = '12px 0'
              }}
              >
                <span style={{
                  color: 'var(--text-subtle)',
                  fontSize: '0.85rem',
                  fontWeight: 700,
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  textTransform: 'uppercase',
                  letterSpacing: '0.5px'
                }}>
                  {icon} {lbl}
                </span>
                <span style={{
                  color: col,
                  fontSize: '0.9rem',
                  fontWeight: 800,
                  textTransform: 'capitalize',
                  letterSpacing: '0.3px'
                }}>
                  {val}
                </span>
              </div>
            ))}

            {/* Action button */}
            {log.person_id && (
              <button
                onClick={() => onViewLog(log.person_id)}
                style={{
                  background: 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)',
                  border: '1.5px solid var(--accent)',
                  color: 'var(--accent-strong)',
                  padding: '11px 0',
                  borderRadius: '8px',
                  cursor: 'pointer',
                  fontSize: '0.85rem',
                  fontWeight: 700,
                  width: '100%',
                  transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.5px',
                  fontFamily: 'inherit',
                  boxShadow: '0 2px 8px var(--accent-soft)',
                  animation: 'detail-item-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) 0.5s both',
                  willChange: 'background, box-shadow, transform'
                }}
                onMouseOver={e => {
                  e.currentTarget.style.background = 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)'
                  e.currentTarget.style.boxShadow = '0 4px 16px var(--accent-ring)'
                  e.currentTarget.style.transform = 'translateY(-2px)'
                }}
                onMouseOut={e => {
                  e.currentTarget.style.background = 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)'
                  e.currentTarget.style.boxShadow = '0 2px 8px var(--accent-soft)'
                  e.currentTarget.style.transform = 'translateY(0)'
                }}
              >
                View Person Log →
              </button>
            )}
          </div>
        </div>
      </div>
    </>
  )
}

/* ══════════════════════════════════════════════════════════════════════════
   DataLog
   ══════════════════════════════════════════════════════════════════════════ */
export default function DataLog({ role }) {
  const [filters, setFilters] = useState({
    dateFrom: iso7DaysAgo(),
    dateTo:   isoToday(),
    personId: '',
    status:   '',
    camera:   '',
    personType: '',
    category:   '',
    armService: '',
    groupHq:    '',
    rank:        '',
    unit:        '',
    trade:       '',
    section:     '',
    appointment: '',
  })
  const [applied, setApplied] = useState({ ...filters })

  const [page,    setPage]    = useState(1)
  const PAGE_SIZE = 20

  const [data,    setData]    = useState({ total: 0, items: [] })
  const [stats,   setStats]   = useState(null)
  const [persons, setPersons] = useState([])
  const [cameras, setCameras] = useState([])
  const [loading, setLoading] = useState(false)
  const [detail,  setDetail]  = useState(null)
  const [activeLogSection, setActiveLogSection] = useState('detections') // 'detections' | 'system'

  // Late Fee Calculator + Late Permission
  const [feeCalcPublic, setFeeCalcPublic] = useState(true)
  const [showFeeCalc,   setShowFeeCalc]   = useState(false)
  const [showPermReq,   setShowPermReq]   = useState(false)

  useEffect(() => {
    fetch('/persons').then(r => r.ok ? r.json() : []).then(setPersons).catch(() => {})
    fetch('/cameras').then(r => r.ok ? r.json() : []).then(setCameras).catch(() => {})
    fetch('/api/system/attendance-settings')
      .then(r => r.ok ? r.json() : null)
      .then(s => { if (s?.ui) setFeeCalcPublic(s.ui.late_fee_calc_public !== false) })
      .catch(() => {})
  }, [])

  const canSeeFeeCalc = role !== 'public' || feeCalcPublic

  const loadStats = useCallback(() => {
    fetch('/detections/stats')
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setStats(d))
      .catch(() => {})
  }, [])
  useEffect(() => { loadStats() }, [loadStats])

  const loadData = useCallback(async () => {
    setLoading(true)
    try {
      const params = buildParams(applied, { page, page_size: PAGE_SIZE })
      const r = await fetch(`/detections?${params}`)
      if (r.ok) setData(await r.json())
    } catch {}
    setLoading(false)
  }, [applied, page])
  useEffect(() => { loadData() }, [loadData])

  const applyFilters = () => { setApplied({ ...filters }); setPage(1) }
  const resetFilters = () => {
    const fresh = { dateFrom: iso7DaysAgo(), dateTo: isoToday(), personId: '', status: '',
      camera: '', personType: '', category: '', armService: '', groupHq: '',
      rank: '', unit: '', trade: '', section: '', appointment: '' }
    setFilters(fresh); setApplied(fresh); setPage(1)
  }

  // Server-side export honouring all active filters, in the chosen format.
  const exportAs = (format) => {
    const params = buildParams(applied, { format })
    window.location = `/detections/export?${params}`
  }

  const totalPages = Math.max(1, Math.ceil(data.total / PAGE_SIZE))

  return (
    <>
      <style>{`
        @keyframes shimmer {
          0%, 100% { opacity: 0.5; }
          50% { opacity: 1; }
        }

        @keyframes skeleton-row-in {
          from {
            opacity: 0;
            transform: translateY(8px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }

        @keyframes stat-card-in {
          from {
            opacity: 0;
            transform: translateY(12px) scale(0.95);
            filter: blur(4px);
          }
          to {
            opacity: 1;
            transform: translateY(0) scale(1);
            filter: blur(0);
          }
        }

        @keyframes badge-fade-in {
          from {
            opacity: 0;
            transform: scale(0.9);
            filter: blur(2px);
          }
          to {
            opacity: 1;
            transform: scale(1);
            filter: blur(0);
          }
        }

        @keyframes filter-bar-slide-down {
          from {
            opacity: 0;
            transform: translateY(-12px);
            filter: blur(3px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes table-fade-in {
          from {
            opacity: 0;
            transform: translateY(8px);
            filter: blur(3px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes table-row-in {
          from {
            opacity: 0;
            transform: translateX(-8px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }

        @keyframes page-indicator-pulse {
          0%, 100% {
            opacity: 0.7;
          }
          50% {
            opacity: 1;
          }
        }

        .det-row {
          cursor: pointer;
          transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
          will-change: background, transform;
        }

        .det-row:hover {
          background: linear-gradient(90deg, var(--accent-soft) 0%, transparent 100%) !important;
          transform: translateX(2px);
        }

        .det-row:hover td {
          background: transparent !important;
        }

        input:focus, select:focus {
          outline: none;
          border-color: var(--accent) !important;
          box-shadow: 0 0 0 3px var(--accent-ring) !important;
        }

        /* Fix native select dropdown background in dark mode */
        [data-theme='dark'] select,
        .dark select {
          color-scheme: dark;
          background-color: var(--surface-2) !important;
        }
        [data-theme='dark'] input[type="date"],
        .dark input[type="date"] {
          color-scheme: dark;
        }
      `}</style>

      <div style={{
        minHeight: '100%',
        display: 'flex',
        flexDirection: 'column',
        background: 'var(--surface)',
        animation: 'table-fade-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) both',
        willChange: 'opacity'
      }}>

        {/* ── Top Header Navigation Bar ──────────────────────────────────── */}
        <div style={{
          padding: '16px 28px 16px 56px',
          borderBottom: '1px solid var(--border)',
          background: 'var(--surface-2)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px'
        }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '1.15rem', fontWeight: 800, color: 'var(--text)' }}>
              Data &amp; System Logs
            </h2>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '2px' }}>
              Worker detection events, audit history, and real-time application process logs.
            </div>
          </div>

          <SegmentedControl
            value={activeLogSection}
            onChange={setActiveLogSection}
            options={[
              { value: 'detections', label: 'Face / Worker Detections' },
              { value: 'system', label: 'System & PM2 Logs' }
            ]}
          />
        </div>

        {activeLogSection === 'system' ? (
          <div style={{ padding: '20px 28px', flex: 1 }}>
            <SystemLogManager />
          </div>
        ) : (
          <>
            {/* ── Sticky filter bar ──────────────────────────────────────────── */}
            <div style={{
              position: 'sticky',
              top: '0px',
              zIndex: 40,
              background: 'var(--surface)',
              backdropFilter: 'blur(12px)',
              borderBottom: '1px solid var(--border)',
              boxShadow: '0 6px 20px var(--neu-dark), 0 -1px 0 var(--neu-light)',
              padding: '16px 28px',
              display: 'flex',
              gap: '12px',
              flexWrap: 'wrap',
              alignItems: 'flex-end',
              animation: 'filter-bar-slide-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
              willChange: 'transform, opacity, box-shadow'
            }}>
              <Label text="From">
                <input type="date" value={filters.dateFrom}
                  onChange={e => setFilters(f => ({ ...f, dateFrom: e.target.value }))}
                  style={inputStyle} />
              </Label>
          <Label text="To">
            <input type="date" value={filters.dateTo}
              onChange={e => setFilters(f => ({ ...f, dateTo: e.target.value }))}
              style={inputStyle} />
          </Label>
          <Label text="Person">
            <select value={filters.personId}
              onChange={e => setFilters(f => ({ ...f, personId: e.target.value }))}
              style={inputStyle}>
              <option value=''>All persons</option>
              {persons.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Label>
          <Label text="Status">
            <select value={filters.status}
              onChange={e => setFilters(f => ({ ...f, status: e.target.value }))}
              style={inputStyle}>
              <option value=''>All</option>
              <option value='known'>Known</option>
              <option value='uncertain'>Uncertain</option>
              <option value='unknown'>Unknown</option>
            </select>
          </Label>
          <Label text="Camera">
            <select value={filters.camera}
              onChange={e => setFilters(f => ({ ...f, camera: e.target.value }))}
              style={inputStyle}>
              <option value=''>All cameras</option>
              {cameras.map(c => <option key={c.id} value={c.label}>{c.label}</option>)}
            </select>
          </Label>
          <Label text="Type">
            <select value={filters.personType}
              onChange={e => setFilters(f => ({ ...f, personType: e.target.value, category: '', armService: '', groupHq: '', rank: '', unit: '', trade: '', appointment: '' }))}
              style={inputStyle}>
              <option value=''>All types</option>
              <option value='military'>Employee</option>
              <option value='civilian'>Worker</option>
            </select>
          </Label>
          {filters.personType !== 'civilian' && (
            <>
              <Label text="Category">
                <select value={filters.category}
                  onChange={e => setFilters(f => ({ ...f, category: e.target.value, rank: '' }))}
                  style={inputStyle}>
                  <option value=''>All categories</option>
                  {CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </Label>
              <Label text="Rank">
                <select value={filters.rank}
                  onChange={e => setFilters(f => ({ ...f, rank: e.target.value }))}
                  disabled={!filters.category}
                  style={inputStyle}>
                  <option value=''>{filters.category ? 'All ranks' : 'Pick category first'}</option>
                  {(RANKS_BY_CATEGORY[filters.category] || []).map(r => <option key={r} value={r}>{rankAbbr(r)}</option>)}
                </select>
              </Label>
              <Label text="Arm / Service">
                <select value={filters.armService}
                  onChange={e => setFilters(f => ({ ...f, armService: e.target.value }))}
                  style={inputStyle}>
                  <option value=''>All arms</option>
                  {ARMS_SERVICES.map(a => <option key={a} value={a}>{a}</option>)}
                </select>
              </Label>
              <Label text="Unit">
                <input value={filters.unit}
                  onChange={e => setFilters(f => ({ ...f, unit: e.target.value }))}
                  placeholder="Any unit" style={inputStyle} />
              </Label>
            </>
          )}
          {filters.personType !== 'military' && (
            <>
              <Label text="Group">
                <select value={filters.groupHq}
                  onChange={e => setFilters(f => ({ ...f, groupHq: e.target.value }))}
                  style={inputStyle}>
                  <option value=''>All groups</option>
                  {GROUPS.map(g => <option key={g} value={g}>{g}</option>)}
                </select>
              </Label>
              <Label text="Trade">
                <select value={filters.trade}
                  onChange={e => setFilters(f => ({ ...f, trade: e.target.value }))}
                  style={inputStyle}>
                  <option value=''>All trades</option>
                  {TRADES.map(t => <option key={t} value={t}>{t}</option>)}
                </select>
              </Label>
              <Label text="Designation">
                <select value={filters.appointment}
                  onChange={e => setFilters(f => ({ ...f, appointment: e.target.value }))}
                  style={inputStyle}>
                  <option value=''>All designations</option>
                  {ALL_DESIGNATIONS.map(d => <option key={d} value={d}>{d}</option>)}
                </select>
              </Label>
            </>
          )}
          <Label text="Section">
            <input value={filters.section}
              onChange={e => setFilters(f => ({ ...f, section: e.target.value }))}
              placeholder="Any section" style={inputStyle} />
          </Label>
          <div style={{ display: 'flex', gap: '10px', marginTop: 'auto', flexWrap: 'wrap' }}>
            <Button3D onClick={applyFilters} style={{ padding: '10px 20px', borderRadius: '8px', boxShadow: '6px 6px 14px var(--neu-dark), -6px -6px 14px var(--neu-light)' }}><BtnTxt style={{ fontWeight: 800 }}>▶ Apply</BtnTxt></Button3D>
            <Button3D onClick={resetFilters} style={{ padding: '10px 18px', borderRadius: '12px' }}><BtnTxt>Reset</BtnTxt></Button3D>
            <div style={{ width: '1px', background: 'var(--border)', alignSelf: 'stretch', margin: '0 4px' }} />
            {canSeeFeeCalc && (
              <Button3D onClick={() => setShowFeeCalc(true)} style={{ padding: '10px 18px', borderRadius: '12px' }}><BtnTxt>₹ Late Fee Calculator</BtnTxt></Button3D>
            )}
            <Button3D onClick={() => setShowPermReq(true)} style={{ padding: '10px 18px', borderRadius: '12px' }}><BtnTxt>📝 Request Late Permission</BtnTxt></Button3D>
            {role !== 'public' && (
              <>
                <div style={{ width: '1px', background: 'var(--border)', alignSelf: 'stretch', margin: '0 4px' }} />
                <Button3D onClick={() => exportAs('csv')} style={{ padding: '10px 18px', borderRadius: '12px' }}><BtnTxt>⬇ CSV</BtnTxt></Button3D>
                <Button3D onClick={() => exportAs('xlsx')} style={{ padding: '10px 18px', borderRadius: '12px' }}><BtnTxt>⬇ Excel</BtnTxt></Button3D>
                <Button3D onClick={() => exportAs('pdf')} style={{ padding: '10px 18px', borderRadius: '12px' }}><BtnTxt>⬇ PDF</BtnTxt></Button3D>
              </>
            )}
          </div>
        </div>

        <div className="recording-tray" style={{
          padding: '28px 32px',
          display: 'flex',
          flexDirection: 'column',
          gap: '24px',
          flex: 1,
          maxWidth: '1600px',
          margin: '0 auto',
          width: '100%'
        }}>

          {/* ── Stat cards ─────────────────────────────────────────────── */}
          <div style={{
            display: 'flex',
            gap: '14px',
            flexWrap: 'wrap',
            animation: 'table-fade-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
            willChange: 'opacity'
          }}>
            <StatCard label="Detections Today"  value={stats?.total_today}          sub="total events"       accent="var(--accent-strong)" />
            <StatCard label="Unique Persons"     value={stats?.unique_persons_today} sub="recognised today"   accent="var(--accent)" />
            <StatCard label="Unknown Faces"      value={stats?.unknown_today}        sub="unrecognised today" accent="var(--danger)" />
            <StatCard label="Most Active Camera" value={stats?.most_active_camera ?? '—'} sub="highest traffic" accent="var(--gold)" />
          </div>

          {/* ── Table ──────────────────────────────────────────────────── */}
          <div className="card-raised" style={{ overflow: 'hidden', padding: 0, animation: 'table-fade-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.15s both' }}>
            {/* Table toolbar */}
            <div style={{
              padding: '12px 18px',
              borderBottom: '1.5px solid var(--surface-3)',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
              animation: 'filter-bar-slide-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.2s both',
              willChange: 'transform'
            }}>
              <span style={{
                color: loading ? 'var(--accent)' : 'var(--text-subtle)',
                fontSize: '0.8rem',
                fontWeight: 600,
                animation: loading ? 'page-indicator-pulse 1.5s ease-in-out infinite' : 'none',
                willChange: loading ? 'opacity' : 'auto'
              }}>
                {loading ? (
                  <>
                    <span style={{ display: 'inline-block', width: '12px', height: '12px', borderRadius: '50%', border: '2px solid var(--border)', borderTopColor: 'var(--accent)', animation: 'spin 0.8s linear infinite', marginRight: '6px', verticalAlign: 'middle', willChange: 'transform' }} />
                    Loading…
                  </>
                ) : `${data.total.toLocaleString()} records`}
              </span>
              <span style={{
                color: 'var(--text-subtle)',
                fontSize: '0.8rem',
                fontWeight: 700,
                letterSpacing: '0.5px',
                textTransform: 'uppercase'
              }}>
                Page {page} / {totalPages}
              </span>
            </div>

            {/* Table */}
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                <thead>
                  <tr style={{
                    background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                    borderBottom: '1.5px solid var(--border)'
                  }}>
                    {['#', 'Person', 'Status', 'Camera', 'Date', 'Time', 'Confidence', 'Event', ''].map((h, idx) => (
                      <th key={h} style={{
                        padding: '12px 14px',
                        textAlign: 'left',
                        color: 'var(--text-subtle)',
                        fontWeight: 800,
                        fontSize: '0.7rem',
                        letterSpacing: '0.08em',
                        textTransform: 'uppercase',
                        whiteSpace: 'nowrap',
                        animation: `filter-bar-slide-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) ${0.25 + idx * 0.03}s both`,
                        willChange: 'opacity'
                      }}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {loading ? (
                    <SkeletonRows n={6} />
                  ) : data.items.length === 0 ? (
                    <tr>
                      <td colSpan={9} style={{
                        padding: '60px 20px',
                        textAlign: 'center',
                        color: 'var(--text-subtle)',
                        fontSize: '0.9rem',
                        fontWeight: 600,
                        animation: 'table-fade-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) both',
                        willChange: 'opacity'
                      }}>
                        No detections match the current filters.
                      </td>
                    </tr>
                  ) : data.items.map((d, i) => {
                    const color = STATUS_COLOR[d.status] || 'var(--text-muted)'
                    return (
                      <tr key={d.id} className="det-row" style={{
                        borderBottom: '1px solid var(--surface-3)',
                        animation: `table-row-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${Math.min(i, 19) * 0.03}s both`,
                        willChange: 'opacity, transform, background'
                      }}>
                        <td style={{ ...cell, color: 'var(--border-strong)', fontWeight: 700 }}>
                          {(page - 1) * PAGE_SIZE + i + 1}
                        </td>
                        <td style={{ ...cell, fontWeight: 800, color }}>
                          {d.status === 'uncertain' ? `? ${d.person_name}` : d.person_name}
                        </td>
                        <td style={cell}>
                          <Badge text={d.status} color={STATUS_COLOR[d.status] || 'var(--text-subtle)'} />
                        </td>
                        <td style={{ ...cell, color: 'var(--text-muted)', fontWeight: 600 }}>
                          {d.camera_source}
                        </td>
                        <td style={{ ...cell, color: 'var(--text-muted)', whiteSpace: 'nowrap', fontWeight: 700 }}>
                          {fmtDate(d.detected_at)}
                        </td>
                        <td style={{
                          ...cell,
                          color: 'var(--text-muted)',
                          whiteSpace: 'nowrap',
                          fontFamily: 'SF Mono, Monaco, Consolas, monospace',
                          fontWeight: 700,
                          fontSize: '0.78rem'
                        }}>
                          {fmtTime(d.detected_at)}
                        </td>
                        <td style={{
                          ...cell,
                          color: d.status === 'unknown'
                            ? 'var(--danger)'
                            : d.similarity_score >= 0.8 ? 'var(--success)' : 'var(--text-subtle)',
                          fontWeight: 800,
                          fontSize: '0.85rem'
                        }} title={d.status === 'unknown' ? 'Unrecognized confidence — how sure we are this face is not in the database' : 'Match similarity'}>
                          {d.status === 'unknown' ? '100%' : fmtPct(d.similarity_score)}
                        </td>
                        <td style={cell}>
                          <Badge
                            text={d.event_type}
                            color={EVENT_COLOR[d.event_type] || 'var(--text-subtle)'}
                          />
                        </td>
                        <td style={{ ...cell, textAlign: 'right' }}>
                          <button
                            onClick={() => setDetail(d)}
                            style={{
                              background: 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)',
                              border: '1.5px solid var(--border)',
                              color: 'var(--text-subtle)',
                              padding: '5px 10px',
                              borderRadius: '6px',
                              cursor: 'pointer',
                              fontSize: '0.76rem',
                              fontWeight: 700,
                              transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                              textTransform: 'uppercase',
                              letterSpacing: '0.5px',
                              fontFamily: 'inherit',
                              willChange: 'background, color, border-color, transform'
                            }}
                            onMouseEnter={e => {
                              e.currentTarget.style.color = 'var(--accent)'
                              e.currentTarget.style.borderColor = 'var(--accent)'
                              e.currentTarget.style.background = 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)'
                              e.currentTarget.style.boxShadow = '0 2px 8px var(--accent-soft)'
                              e.currentTarget.style.transform = 'translateY(-2px)'
                            }}
                            onMouseLeave={e => {
                              e.currentTarget.style.color = 'var(--text-subtle)'
                              e.currentTarget.style.borderColor = 'var(--border)'
                              e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)'
                              e.currentTarget.style.boxShadow = 'none'
                              e.currentTarget.style.transform = 'translateY(0)'
                            }}
                          >
                            View
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {!loading && data.total > PAGE_SIZE && (
              <div style={{
                padding: '14px 18px',
                borderTop: '1.5px solid var(--surface-3)',
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
                justifyContent: 'center',
                background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                animation: 'filter-bar-slide-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.3s both',
                willChange: 'transform'
              }}>
                <button
                  onClick={() => setPage(p => Math.max(1, p - 1))}
                  disabled={page === 1}
                  style={{
                    ...btnGhost,
                    opacity: page === 1 ? 0.4 : 1,
                    pointerEvents: page === 1 ? 'none' : 'auto',
                    animation: 'filter-bar-slide-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.32s both',
                    willChange: 'opacity'
                  }}
                >
                  ← Prev
                </button>
                <span style={{
                  color: 'var(--text-muted)',
                  fontSize: '0.82rem',
                  minWidth: '120px',
                  textAlign: 'center',
                  fontWeight: 700,
                  letterSpacing: '0.3px',
                  animation: 'page-indicator-pulse 2s ease-in-out infinite',
                  willChange: 'opacity'
                }}>
                  Page {page} / {totalPages}
                </span>
                <button
                  onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                  disabled={page >= totalPages}
                  style={{
                    ...btnGhost,
                    opacity: page >= totalPages ? 0.4 : 1,
                    pointerEvents: page >= totalPages ? 'none' : 'auto',
                    animation: 'filter-bar-slide-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.34s both',
                    willChange: 'opacity'
                  }}
                >
                  Next →
                </button>
              </div>
            )}
          </div>
        </div>
        </>
        )}
      </div>

      {detail && (
        <DetailModal
          log={detail}
          onClose={() => setDetail(null)}
          onViewLog={pid => {
            setDetail(null)
            setFilters(f => ({ ...f, personId: String(pid) }))
            setApplied(a => ({ ...a, personId: String(pid) }))
            setPage(1)
          }}
        />
      )}

      {showFeeCalc && <LateFeeCalcModal onClose={() => setShowFeeCalc(false)} />}
      {showPermReq && <RequestPermModal persons={persons} onClose={() => setShowPermReq(false)} />}
    </>
  )
}

/* ── micro helpers ────────────────────────────────────────────────────────── */

function Label({ text, children }) {
  return (
    <label style={{
      display: 'flex',
      flexDirection: 'column',
      gap: '6px',
      animation: 'filter-bar-slide-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
      willChange: 'opacity'
    }}>
      <span style={{
        color: 'var(--text-subtle)',
        fontSize: '0.7rem',
        fontWeight: 800,
        textTransform: 'uppercase',
        letterSpacing: '0.08em'
      }}>
        {text}
      </span>
      {children}
    </label>
  )
}

const inputStyle = {
  background: 'var(--surface)',
  border: 'none',
  color: 'var(--text)',
  padding: '9px 12px',
  borderRadius: '10px',
  fontSize: '0.83rem',
  fontWeight: 600,
  outline: 'none',
  cursor: 'pointer',
  fontFamily: 'inherit',
  transition: 'all 0.2s ease',
  boxShadow: 'inset 3px 3px 7px var(--neu-dark-soft), inset -3px -3px 7px var(--neu-light-soft)',
  willChange: 'box-shadow'
}

const btnPrimary = {
  background: 'linear-gradient(135deg, var(--accent-strong) 0%, var(--accent-strong) 100%)',
  border: 'none',
  color: '#fff',
  padding: '8px 18px',
  borderRadius: '7px',
  cursor: 'pointer',
  fontSize: '0.82rem',
  fontWeight: 700,
  transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
  textTransform: 'uppercase',
  letterSpacing: '0.5px',
  fontFamily: 'inherit',
  boxShadow: '0 2px 8px var(--accent-ring)',
  willChange: 'background, box-shadow, transform'
}

const btnGhost = {
  background: 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)',
  border: '1.5px solid var(--border)',
  color: 'var(--text-muted)',
  padding: '8px 18px',
  borderRadius: '7px',
  cursor: 'pointer',
  fontSize: '0.82rem',
  fontWeight: 700,
  transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
  textTransform: 'uppercase',
  letterSpacing: '0.5px',
  fontFamily: 'inherit',
  boxShadow: '0 2px 4px rgba(0, 0, 0, 0.02)',
  willChange: 'background, border-color, transform, box-shadow'
}

const cell = {
  padding: '12px 14px',
  borderBottom: '1px solid var(--surface-3)',
  verticalAlign: 'middle',
  animation: 'table-row-in 0.3s ease both',
  willChange: 'opacity'
}

/* ── Shared modal shell ───────────────────────────────────────────────────── */
function ModalShell({ title, subtitle, onClose, maxWidth = '560px', children }) {
  return (
    <div
      onClick={e => e.target === e.currentTarget && onClose()}
      style={{
        position: 'fixed', inset: 0, zIndex: 200, background: 'rgba(0, 0, 0, 0.65)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '16px',
        backdropFilter: 'blur(3px)',
      }}
    >
      <div style={{
        background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
        border: '1.5px solid var(--border)', borderRadius: '14px', width: '100%', maxWidth,
        maxHeight: '90vh', overflow: 'auto', boxShadow: '0 25px 50px rgba(0, 0, 0, 0.3)',
      }}>
        <div style={{
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          padding: '18px 22px', borderBottom: '1.5px solid var(--border)',
          position: 'sticky', top: 0, background: 'var(--surface)', zIndex: 1,
        }}>
          <div>
            <div style={{ fontSize: '1rem', fontWeight: 800, color: 'var(--text)' }}>{title}</div>
            {subtitle && <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)', marginTop: '2px' }}>{subtitle}</div>}
          </div>
          <button onClick={onClose} style={{
            background: 'none', border: 'none', color: 'var(--text-subtle)',
            fontSize: '1.5rem', cursor: 'pointer', lineHeight: 1, padding: '0 4px',
          }}>×</button>
        </div>
        <div style={{ padding: '22px' }}>{children}</div>
      </div>
    </div>
  )
}

/* ── Late Fee Calculator ──────────────────────────────────────────────────── */
const isoFirstOfMonth = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`
}

function LateFeeCalcModal({ onClose }) {
  const [start,   setStart]   = useState(isoFirstOfMonth())
  const [end,     setEnd]     = useState(isoToday())
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error,   setError]   = useState(null)
  const [openId,  setOpenId]  = useState(null)

  const load = useCallback(async () => {
    setLoading(true); setError(null)
    try {
      const p = new URLSearchParams({ start, end })
      const r = await fetch(`/api/reports/late-fee-summary?${p}`)
      if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || 'Failed to load') }
      setSummary(await r.json())
    } catch (e) { setError(e.message); setSummary(null) }
    setLoading(false)
  }, [start, end])
  useEffect(() => { load() }, [load])

  const persons = summary?.persons || []

  return (
    <ModalShell title="Late Fee Calculator" subtitle="Total fines by person over a date range" onClose={onClose} maxWidth="640px">
      <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: '16px' }}>
        <Label text="From"><input type="date" value={start} max={end} onChange={e => setStart(e.target.value)} style={inputStyle} /></Label>
        <Label text="To"><input type="date" value={end} min={start} max={isoToday()} onChange={e => setEnd(e.target.value)} style={inputStyle} /></Label>
        <button style={btnGhost} onClick={() => { setStart(isoFirstOfMonth()); setEnd(isoToday()) }}>This month</button>
      </div>

      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        padding: '14px 18px', borderRadius: '12px', marginBottom: '16px',
        background: 'linear-gradient(135deg, var(--surface-2), var(--surface-3))',
        border: '1.5px solid var(--border)',
      }}>
        <span style={{ fontSize: '0.78rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-subtle)' }}>Total fine till date</span>
        <span style={{ fontSize: '1.5rem', fontWeight: 900, color: 'var(--accent)' }}>₹{summary?.grand_total_fine ?? 0}</span>
      </div>

      {loading ? (
        <div style={{ padding: '30px', textAlign: 'center', color: 'var(--text-subtle)' }}>Loading…</div>
      ) : error ? (
        <div style={{ padding: '20px', textAlign: 'center', color: 'var(--danger)', fontWeight: 600 }}>{error}</div>
      ) : persons.length === 0 ? (
        <div style={{ padding: '30px', textAlign: 'center', color: 'var(--text-subtle)' }}>No fines in this range 🎉</div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          {persons.map(p => {
            const open = openId === p.person_id
            return (
              <div key={p.person_id} style={{ border: '1.5px solid var(--border)', borderRadius: '12px', overflow: 'hidden', background: 'var(--surface)' }}>
                <button onClick={() => setOpenId(open ? null : p.person_id)} style={{
                  width: '100%', display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  padding: '12px 16px', background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text)', fontFamily: 'inherit',
                }}>
                  <span style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                    <span style={{ transform: open ? 'rotate(90deg)' : 'none', transition: 'transform 0.2s', color: 'var(--text-subtle)', fontSize: '0.7rem' }}>▶</span>
                    <span style={{ fontWeight: 700 }}>{p.person_name}</span>
                    <span style={{ fontSize: '0.72rem', color: 'var(--text-subtle)' }}>{p.late_days.length} late day{p.late_days.length !== 1 ? 's' : ''}</span>
                  </span>
                  <span style={{ fontWeight: 900, color: 'var(--accent)' }}>₹{p.total_fine}</span>
                </button>
                {open && (
                  <div style={{ borderTop: '1px solid var(--surface-3)', padding: '4px 10px 8px' }}>
                    {p.late_days.map((d, i) => (
                      <div key={i} style={{
                        display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px',
                        padding: '7px 8px', borderBottom: i < p.late_days.length - 1 ? '1px solid var(--surface-3)' : 'none', fontSize: '0.8rem',
                      }}>
                        <span style={{ fontWeight: 600, flex: 1 }}>{fmtDate(d.date)}</span>
                        <span style={{ color: 'var(--text-subtle)' }}>in {d.entry_time || '—'}</span>
                        <span style={{ color: d.after_cutoff ? 'var(--danger)' : 'var(--warning)' }}>late {d.late_str}</span>
                        <span style={{ fontWeight: 800, color: 'var(--accent)', minWidth: '46px', textAlign: 'right' }}>₹{d.late_amount}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </ModalShell>
  )
}

/* ── Request Late Permission ──────────────────────────────────────────────── */
function RequestPermModal({ persons, onClose }) {
  const [personId,    setPersonId]    = useState('')
  const [date,        setDate]        = useState(isoToday())
  const [reason,      setReason]      = useState('')
  const [submittedBy, setSubmittedBy] = useState('')
  const [file,        setFile]        = useState(null)
  const [busy,        setBusy]        = useState(false)
  const [done,        setDone]        = useState(false)
  const [error,       setError]       = useState(null)

  const submit = async () => {
    if (!personId) { setError('Please select a person'); return }
    setBusy(true); setError(null)
    try {
      const fd = new FormData()
      fd.append('person_id', personId)
      fd.append('date', date)
      if (reason)      fd.append('reason', reason)
      if (submittedBy) fd.append('submitted_by', submittedBy)
      if (file)        fd.append('file', file)
      const r = await fetch('/api/late-permissions', { method: 'POST', body: fd })
      if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || 'Submission failed') }
      setDone(true)
    } catch (e) { setError(e.message) }
    setBusy(false)
  }

  if (done) {
    return (
      <ModalShell title="Request Submitted" onClose={onClose} maxWidth="440px">
        <div style={{ textAlign: 'center', padding: '10px 0' }}>
          <div style={{ fontSize: '2.5rem', marginBottom: '10px' }}>✅</div>
          <div style={{ fontWeight: 700, marginBottom: '6px', color: 'var(--text)' }}>Late permission request submitted</div>
          <div style={{ fontSize: '0.82rem', color: 'var(--text-subtle)', marginBottom: '18px' }}>
            An administrator will verify it. Once approved, the fine for that day will be waived.
          </div>
          <button style={btnPrimary} onClick={onClose}>Done</button>
        </div>
      </ModalShell>
    )
  }

  return (
    <ModalShell title="Request Late Permission" subtitle="Submit a permit for a late arrival — an admin will verify it" onClose={onClose} maxWidth="480px">
      <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <Label text="Person">
          <select value={personId} onChange={e => setPersonId(e.target.value)} style={inputStyle}>
            <option value="">Select a person…</option>
            {persons.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </Label>
        <Label text="Date">
          <input type="date" value={date} max={isoToday()} onChange={e => setDate(e.target.value)} style={inputStyle} />
        </Label>
        <Label text="Reason">
          <textarea value={reason} onChange={e => setReason(e.target.value)} rows={3}
            placeholder="e.g. had prior permission / medical / official duty"
            style={{ ...inputStyle, cursor: 'text', resize: 'vertical' }} />
        </Label>
        <Label text="Submitted by (optional)">
          <input value={submittedBy} onChange={e => setSubmittedBy(e.target.value)} placeholder="Your name"
            style={{ ...inputStyle, cursor: 'text' }} />
        </Label>
        <Label text="Proof document (optional)">
          <input type="file" accept="image/*,.pdf" onChange={e => setFile(e.target.files?.[0] || null)}
            style={{ ...inputStyle, cursor: 'pointer', padding: '7px 10px' }} />
        </Label>
        {error && <div style={{ color: 'var(--danger)', fontSize: '0.8rem', fontWeight: 600 }}>{error}</div>}
        <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', marginTop: '4px' }}>
          <button style={btnGhost} onClick={onClose} disabled={busy}>Cancel</button>
          <button style={{ ...btnPrimary, opacity: busy ? 0.6 : 1 }} onClick={submit} disabled={busy}>
            {busy ? 'Submitting…' : 'Submit Request'}
          </button>
        </div>
      </div>
    </ModalShell>
  )
}
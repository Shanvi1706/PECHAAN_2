import { useState, useEffect, useMemo } from 'react'
import { CardRaised, Button3D, BtnTxt, Text3D, SegmentedControl, NeuBadge } from '../components/Neumorph.jsx'
import { Armchair, UserCheck, AlertTriangle, Clock, Activity, Shield, Users, Cigarette, Smartphone, Download, FileSpreadsheet, FileText } from 'lucide-react'
import DailyReview from './DailyReview.jsx'

const PHONE_COLOR = '#c850dc'

const API = ''

function statusColor(s) {
  if (s === 'working') return 'var(--success)'
  if (s === 'smoking') return 'var(--warning)'
  if (s === 'phone') return PHONE_COLOR
  if (s === 'idle') return 'var(--warning)'
  return 'var(--text-subtle)'
}

/* LEVEL 15 — the newer VALUE_ADDED/NECESSARY_NVA/WAITING/IDLE/ABSENT/
   UNKNOWN taxonomy (Levels 9-11), additive alongside the working/not-
   working system above (that one keeps driving everything else on
   this page unchanged). */
const FACTORY_STATE_COLORS = {
  VALUE_ADDED: 'var(--success)',
  NECESSARY_NVA: 'var(--accent)',
  WAITING: 'var(--warning)',
  IDLE: 'var(--text-subtle)',
  ABSENT: 'var(--danger)',
  UNKNOWN: 'var(--text-muted)',
}

const FACTORY_STATE_LABELS = {
  VALUE_ADDED: 'Value-added',
  NECESSARY_NVA: 'Necessary NVA',
  WAITING: 'Waiting',
  IDLE: 'Idle',
  ABSENT: 'Absent',
  UNKNOWN: 'Unknown',
}

/* Phase 4 — the simpler WORKING/IDLE/WAITING taxonomy (machine-zone
   presence + tool interaction), additive alongside BOTH systems above —
   a separate table/endpoint, never merged with the 6-state one. */
const WORK_ZONE_STATE_COLORS = {
  WORKING: 'var(--success)',
  IDLE: 'var(--warning)',
  WAITING: 'var(--text-subtle)',
}

const WORK_ZONE_STATE_LABELS = {
  WORKING: 'Working',
  IDLE: 'Idle',
  WAITING: 'Waiting',
}

function StatusBadge({ status, posture, longIdle }) {
  const color = statusColor(status)
  const isSmoking = status === 'smoking'
  const isPhone = status === 'phone'
  return (
    <div style={{ display: 'flex', gap: '6px', alignItems: 'center', flexWrap: 'wrap' }}>
      <span className="badge-pill" style={{
        background: status === 'working' ? 'var(--success-soft)' : (status === 'idle' || isSmoking) ? 'var(--warning-soft)' : isPhone ? `${PHONE_COLOR}22` : 'var(--surface-3)',
        border: `1px solid ${color}`,
        color,
      }}>
        {isSmoking
          ? <Cigarette size={11} />
          : isPhone
          ? <Smartphone size={11} />
          : <span style={{ width: 6, height: 6, borderRadius: '50%', background: color }} />}
        {isSmoking ? 'smoking (est.)' : isPhone ? 'phone (est.)' : status}
      </span>
      {posture && posture !== 'unclear' && (
        <span className="badge-pill" style={{
          background: 'var(--surface-3)',
          border: '1px solid var(--glass-border-soft)',
          color: 'var(--text-muted)',
          textTransform: 'capitalize',
        }}>
          {posture}
        </span>
      )}
      {longIdle && (
        <span className="badge-pill" style={{
          background: 'var(--danger-soft)',
          border: '1px solid var(--danger)',
          color: 'var(--danger)',
        }}>
          &gt;5m Idle
        </span>
      )}
    </div>
  )
}

/* Small KPI tile for the daily strip */
function DayStat({ label, value, sub, accent, icon: IconComponent }) {
  return (
    <div className="glass-inset glass-lift" style={{ padding: '14px 16px', position: 'relative', overflow: 'hidden' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div style={{ fontSize: '0.62rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '5px' }}>
          {label}
        </div>
        {IconComponent && (
          <span style={{ color: accent || 'var(--text-subtle)', opacity: 0.6 }}>
            <IconComponent size={15} />
          </span>
        )}
      </div>
      <div style={{ fontSize: '1.35rem', fontWeight: 800, lineHeight: 1.1, color: accent || 'var(--text)' }}>
        {value}
      </div>
      {sub && <div style={{ fontSize: '0.66rem', color: 'var(--text-subtle)', marginTop: '3px' }}>{sub}</div>}
    </div>
  )
}

function fmtMinutes(sec) {
  if (!sec || sec < 60) return `${Math.round(sec || 0)}s`
  const m = Math.floor(sec / 60)
  if (m < 60) {
    const s = Math.round(sec % 60)
    return s > 0 ? `${m}m ${s}s` : `${m} min`
  }
  return `${Math.floor(m / 60)}h ${m % 60}m`
}

function LegendDot({ c }) {
  return <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2, background: c, verticalAlign: 'middle', marginRight: 3 }} />
}

/* tiny inline movement sparkline */
function Sparkline({ data = [], color = 'var(--accent)', w = 90, h = 22 }) {
  if (data.length < 2) return <div style={{ width: w, height: h, background: 'var(--surface-3)', borderRadius: 4 }} />
  const max = Math.max(100, ...data)
  const step = w / (data.length - 1)
  const pts = data.map((v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * h).toFixed(1)}`).join(' ')
  return (
    <svg width={w} height={h} style={{ display: 'block' }}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  )
}

/* one worker's day as a green/red/amber segmented bar (from /timeline rows) */
function DayBar({ rows = [] }) {
  const segs = useMemo(() => {
    if (!rows.length) return []
    const t0 = new Date(rows[0].started_at).getTime()
    const last = rows[rows.length - 1]
    const t1 = new Date(last.ended_at || Date.now()).getTime()
    const span = Math.max(1, t1 - t0)
    return rows.map(r => {
      const a = new Date(r.started_at).getTime()
      const b = new Date(r.ended_at || Date.now()).getTime()
      const st = (r.state || r.activity || '').toLowerCase()
      const col = st === 'working' ? 'var(--success)' : st === 'smoking' ? 'var(--warning)' : st === 'phone' ? PHONE_COLOR : 'var(--danger)'
      return { left: ((a - t0) / span) * 100, width: Math.max(0.4, ((b - a) / span) * 100), col, title: `${st} · ${new Date(a).toLocaleTimeString()}` }
    })
  }, [rows])
  return (
    <div style={{ flex: 1, height: 16, borderRadius: 5, background: 'var(--surface-3)', position: 'relative', overflow: 'hidden' }}>
      {segs.map((s, i) => (
        <div key={i} title={s.title} style={{ position: 'absolute', top: 0, bottom: 0, left: `${s.left}%`, width: `${s.width}%`, background: s.col }} />
      ))}
      {segs.length === 0 && <div style={{ fontSize: '0.6rem', color: 'var(--text-subtle)', textAlign: 'center', lineHeight: '16px' }}>no data</div>}
    </div>
  )
}

export default function ActivityDashboard({ role = 'public' }) {
  const [liveData, setLiveData] = useState([])
  const [liveNow, setLiveNow] = useState([])       // /stream/status live_activity (all cameras)
  const [liveZones, setLiveZones] = useState([])   // /stream/status zones — per-station occupant/nearby breakdown
  const [moveHist, setMoveHist] = useState({})     // name -> [move_score,...] sparkline
  const [summaryData, setSummaryData] = useState([])
  const [todayData, setTodayData] = useState([])
  const [dayTimelines, setDayTimelines] = useState({})  // person_id -> timeline rows for today
  const [roles, setRoles] = useState([])
  const [persons, setPersons] = useState([])
  const [loading, setLoading] = useState(true)
  const [dateRange, setDateRange] = useState({ start: '', end: '' })
  const [selectedRole, setSelectedRole] = useState('')
  const [idleTab, setIdleTab] = useState('all') // 'all' | 'sitting' | 'standing' | 'long_idle'
  const [error, setError] = useState('')

  // LEVEL 15 — additive: the newer factory-state taxonomy, alongside
  // (not replacing) the working/not-working data above.
  const [factoryStates, setFactoryStates] = useState([])
  const [factoryAnalytics, setFactoryAnalytics] = useState(null)

  // Phase 4 — additive: the simpler WORKING/IDLE/WAITING taxonomy, a
  // separate table/endpoint from the 6-state one above. The per-worker
  // "latest closed interval" list (workZoneStates) that used to back this
  // card's badges was replaced by the live, zone-named liveZones
  // breakdown above — only the aggregate time-breakdown endpoint is still
  // used here.
  const [workZoneAnalytics, setWorkZoneAnalytics] = useState(null)

  // Merged Daily Review — one page, two tabs (per the user's own "combine
  // these pages" ask). Clicking a person anywhere in Live Overview jumps
  // to Daily Review pre-selected to them + today.
  const [activeTab, setActiveTab] = useState('overview') // 'overview' | 'daily'
  const [reviewPersonId, setReviewPersonId] = useState(null)
  const [reviewNonce, setReviewNonce] = useState(0) // bumps so re-clicking the same person still jumps
  const openDailyReview = (personId) => {
    setReviewPersonId(personId)
    setReviewNonce(n => n + 1)
    setActiveTab('daily')
  }

  const today = new Date().toISOString().split('T')[0]

  useEffect(() => {
    // Default to today only — a rolling week-long default made the summary
    // table (and "why isn't this showing today's data" confusion) look like
    // it was showing stale/aggregated data on first load.
    setDateRange({ start: today, end: today })
  }, [])

  // Quick date-range presets — same pattern/labels as Attendance Report's
  // own preset row, for a consistent filtering experience across pages.
  const presetRange = (preset) => {
    const now = new Date()
    if (preset === 'today') return { start: today, end: today }
    if (preset === 'yesterday') {
      const d = new Date(now); d.setDate(d.getDate() - 1)
      const v = d.toISOString().split('T')[0]
      return { start: v, end: v }
    }
    if (preset === 'week') {
      const mon = new Date(now)
      mon.setDate(now.getDate() - ((now.getDay() + 6) % 7))
      return { start: mon.toISOString().split('T')[0], end: today }
    }
    if (preset === 'lastweek') {
      const sun = new Date(now); sun.setDate(now.getDate() - now.getDay())
      const mon = new Date(sun); mon.setDate(sun.getDate() - 6)
      return { start: mon.toISOString().split('T')[0], end: sun.toISOString().split('T')[0] }
    }
    if (preset === 'month') {
      return { start: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-01`, end: today }
    }
    return null
  }

  const applyDateRangePreset = (preset) => {
    const r = presetRange(preset)
    if (r) setDateRange(r)
  }

  // Which preset (if any) matches the current date range — drives the
  // pressed/active highlight so the row gives visible feedback instead of
  // looking like inert badges (badge-pill has no hover/selected state of
  // its own since it's normally used for static status labels).
  const activePreset = ['today', 'yesterday', 'week', 'lastweek', 'month'].find(p => {
    const r = presetRange(p)
    return r && r.start === dateRange.start && r.end === dateRange.end
  })

  const fetchLive = async () => {
    try {
      const r = await fetch(`${API}/api/activity/live`)
      if (r.ok) setLiveData(await r.json())
    } catch {}
    try {
      const s = await fetch(`${API}/stream/status`)
      if (s.ok) {
        const j = await s.json()
        const la = Array.isArray(j.live_activity) ? j.live_activity : []
        setLiveNow(la)
        setLiveZones(Array.isArray(j.zones) ? j.zones : [])
        setMoveHist(prev => {
          const next = { ...prev }
          la.forEach(a => {
            const arr = (next[a.name] || []).concat(Math.round((a.move_score || 0) * 100))
            next[a.name] = arr.slice(-40)
          })
          return next
        })
      }
    } catch {}
  }

  // LEVEL 15 — additive: current per-worker factory state + a recent
  // analytics window, from the newer intelligence endpoints (Level 14).
  const fetchFactoryIntelligence = async () => {
    try {
      const r = await fetch(`${API}/api/intelligence/current-states`)
      if (r.ok) setFactoryStates(await r.json())
    } catch {}
    try {
      const nowSec = Date.now() / 1000
      const params = new URLSearchParams({ start_ts_from: String(nowSec - 3600), start_ts_to: String(nowSec) })
      const r = await fetch(`${API}/api/intelligence/analytics?${params}`)
      if (r.ok) setFactoryAnalytics(await r.json())
    } catch {}
  }

  // Phase 4 — additive: a recent WORKING/IDLE/WAITING analytics window,
  // from its own dedicated intelligence endpoint (never merged with the
  // 6-state ones above). The per-worker "current state" half of this used
  // to come from /work-zone-states here too, but that only ever gave the
  // worker's last CLOSED interval with no zone name — replaced by the
  // live, zone-named breakdown in fetchLive()'s /stream/status read.
  const fetchWorkZoneIntelligence = async () => {
    try {
      const nowSec = Date.now() / 1000
      const params = new URLSearchParams({ start_ts_from: String(nowSec - 3600), start_ts_to: String(nowSec) })
      const r = await fetch(`${API}/api/intelligence/work-zone-analytics?${params}`)
      if (r.ok) setWorkZoneAnalytics(await r.json())
    } catch {}
  }

  const fetchDayTimelines = async (people) => {
    const picks = (people || []).slice(0, 12)
    const out = {}
    await Promise.all(picks.map(async p => {
      try {
        const r = await fetch(`${API}/api/activity/timeline/${p.person_id}?start=${today}&end=${today}`)
        if (r.ok) out[p.person_id] = await r.json()
      } catch {}
    }))
    setDayTimelines(out)
  }

  const fetchSummary = async () => {
    if (!dateRange.start || !dateRange.end) return
    try {
      const params = new URLSearchParams({ start: dateRange.start, end: dateRange.end })
      if (selectedRole) params.set('role', selectedRole)
      const r = await fetch(`${API}/api/activity/summary?${params}`)
      if (r.ok) setSummaryData(await r.json())
    } catch {}
  }

  const fetchToday = async () => {
    try {
      const r = await fetch(`${API}/api/activity/summary?start=${today}&end=${today}`)
      if (r.ok) {
        const j = await r.json()
        setTodayData(j)
        fetchDayTimelines(j)
      }
    } catch {}
  }

  const fetchRoles = async () => {
    try {
      const r = await fetch(`${API}/api/activity/roles`)
      if (r.ok) setRoles(await r.json())
    } catch {}
  }

  const fetchPersons = async () => {
    try {
      const r = await fetch(`${API}/persons?archived=false`)
      if (r.ok) setPersons(await r.json())
    } catch {}
  }

  const loadAll = async () => {
    setLoading(true)
    await Promise.all([
      fetchLive(), fetchSummary(), fetchToday(), fetchRoles(), fetchPersons(),
      fetchFactoryIntelligence(), fetchWorkZoneIntelligence(),
    ])
    setLoading(false)
  }

  useEffect(() => {
    loadAll()
    const interval = setInterval(() => { fetchLive(); fetchFactoryIntelligence(); fetchWorkZoneIntelligence() }, 3000)
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    fetchSummary(); fetchToday()
  }, [dateRange, selectedRole])

  /* ── Aggregates ────────────────────────────────────────────────────────── */
  const dayStats = useMemo(() => {
    const working = todayData.reduce((a, s) => a + (s.working_seconds || 0), 0)
    const idle    = todayData.reduce((a, s) => a + (s.not_working_seconds ?? s.idle_seconds ?? 0), 0)
    const sittingIdle = todayData.reduce((a, s) => a + (s.sitting_idle_seconds || 0), 0)
    const standingIdle = todayData.reduce((a, s) => a + (s.standing_idle_seconds || 0), 0)
    const lying = todayData.reduce((a, s) => a + (s.lying_seconds || 0), 0)
    const longIdleCount = todayData.reduce((a, s) => a + (s.long_idle_count || 0), 0)
    const smoking = todayData.reduce((a, s) => a + (s.smoking_seconds || 0), 0)
    const phone = todayData.reduce((a, s) => a + (s.phone_seconds || 0), 0)
    // live "now" counts come from the camera pose overlay (all cameras)
    const src = liveNow.length ? liveNow : liveData.map(p => ({ verdict: p.state === 'working' ? 'working' : 'not_working', state: p.state, posture: (p.posture || '').toUpperCase() }))
    const nowWorking = src.filter(a => a.verdict === 'working' && a.posture !== 'LYING' && a.state !== 'smoking' && a.state !== 'phone').length
    const nowNot     = src.filter(a => a.verdict === 'not_working' || a.posture === 'LYING').length
    const nowSmoking = src.filter(a => a.state === 'smoking').length
    const nowPhone   = src.filter(a => a.state === 'phone').length
    return {
      workers: todayData.length,
      activeNow: nowWorking,
      notWorkingNow: nowNot,
      smokingNow: nowSmoking,
      phoneNow: nowPhone,
      workingTime: fmtMinutes(working),
      idleTime: fmtMinutes(idle),
      notWorkingTime: fmtMinutes(idle),
      smokingTime: fmtMinutes(smoking),
      phoneTime: fmtMinutes(phone),
      sittingIdleTime: fmtMinutes(sittingIdle),
      standingIdleTime: fmtMinutes(standingIdle),
      lyingTime: fmtMinutes(lying),
      longIdleCount,
      pct: (working + idle) > 0 ? Math.round(working / (working + idle) * 100) : null,
    }
  }, [todayData, liveData, liveNow])

  /* ── Categorized idle lists ────────────────────────────────────────────── */
  const sittingIdleWorkers = useMemo(() => {
    return liveData
      .filter(p => p.state === 'idle' && p.posture === 'sitting')
      .sort((a, b) => (b.idle_seconds || 0) - (a.idle_seconds || 0))
  }, [liveData])

  const standingIdleWorkers = useMemo(() => {
    return liveData
      .filter(p => p.state === 'idle' && p.posture === 'standing')
      .sort((a, b) => (b.idle_seconds || 0) - (a.idle_seconds || 0))
  }, [liveData])

  const longIdleWorkers = useMemo(() => {
    return liveData
      .filter(p => p.state === 'idle' && ((p.idle_seconds || 0) >= 300 || p.long_idle))
      .sort((a, b) => (b.idle_seconds || 0) - (a.idle_seconds || 0))
  }, [liveData])

  const allIdleWorkers = useMemo(() => {
    return liveData
      .filter(p => p.state === 'idle')
      .sort((a, b) => (b.idle_seconds || 0) - (a.idle_seconds || 0))
  }, [liveData])

  const displayedIdleList = useMemo(() => {
    if (idleTab === 'sitting') return sittingIdleWorkers
    if (idleTab === 'standing') return standingIdleWorkers
    if (idleTab === 'long_idle') return longIdleWorkers
    return allIdleWorkers
  }, [idleTab, sittingIdleWorkers, standingIdleWorkers, longIdleWorkers, allIdleWorkers])

  // Real identity fix: factoryStates is keyed by an ephemeral worker_track_id
  // that gets reassigned every time the same person's tracking is briefly
  // lost and reacquired — collapse to one badge per real person_id (most
  // recent state wins), and fold every still-unresolved track into a single
  // honest "unidentified" count instead of a wall of "Worker N" noise.
  const identifiedFactoryStates = useMemo(() => {
    const byPerson = new Map()
    for (const s of factoryStates) {
      if (!s.person_id) continue
      const existing = byPerson.get(s.person_id)
      if (!existing || (s.end_ts || 0) > (existing.end_ts || 0)) byPerson.set(s.person_id, s)
    }
    return [...byPerson.values()]
  }, [factoryStates])
  const unidentifiedTrackCount = useMemo(
    () => new Set(factoryStates.filter(s => !s.person_id).map(s => s.worker_track_id)).size,
    [factoryStates]
  )

  const handleAssignRole = async (personId, roleValue) => {
    try {
      const r = await fetch(`${API}/api/activity/roles`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ person_id: personId, role: roleValue })
      })
      if (r.ok) {
        await loadAll()
      } else {
        const e = await r.json()
        setError(e.detail || 'Failed to assign role')
      }
    } catch { setError('Network error') }
  }

  const handleRemoveRole = async (personId) => {
    try {
      const r = await fetch(`${API}/api/activity/roles/${personId}`, { method: 'DELETE' })
      if (r.ok) await loadAll()
    } catch {}
  }

  const exportData = (fmt) => {
    const params = new URLSearchParams({ fmt, start: dateRange.start, end: dateRange.end })
    if (selectedRole) params.set('role', selectedRole)
    window.location = `${API}/api/activity/export?${params}`
  }

  const downloadPersonReport = (personId, fmt) => {
    const params = new URLSearchParams({ start: dateRange.start, end: dateRange.end, fmt })
    window.location = `${API}/api/activity/person/${personId}/report?${params}`
  }

  if (loading) {
    return <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>Loading Activity Dashboard…</div>
  }

  return (
    <div style={{ padding: '28px 24px 48px', display: 'flex', flexDirection: 'column', gap: '16px', maxWidth: 1500, margin: '0 auto', width: '100%' }}>
      {/* Header — title on its own row, tabs + controls wrap below */}
      <CardRaised style={{ padding: '22px 24px', display: 'flex', flexDirection: 'column', gap: '12px', flexShrink: 0, overflow: 'visible' }}>
        <div>
          <Text3D as="h2" style={{ margin: 0, fontSize: '1.25rem', lineHeight: 1.35, display: 'block' }}>Activity Dashboard</Text3D>
          <div style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', marginTop: '6px', fontWeight: 500 }}>
            Is each worker <strong>working</strong> or <strong>not working</strong> — from body posture + movement. Lying down is never working; a still sitter / stander becomes “not working” after ~15 s. AI-assisted estimates for human review.
          </div>
        </div>
        <SegmentedControl
          value={activeTab}
          onChange={setActiveTab}
          options={[
            { value: 'overview', label: 'Live Overview' },
            { value: 'daily', label: 'Daily Review' },
          ]}
        />
        {activeTab === 'overview' && (
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            {[['today', 'Today'], ['yesterday', 'Yesterday'], ['week', 'This Week'], ['lastweek', 'Last Week'], ['month', 'This Month']].map(([preset, label]) => {
              const isActive = activePreset === preset
              return (
                <button key={preset} type="button" onClick={() => applyDateRangePreset(preset)}
                  className="badge-pill" style={{
                    cursor: 'pointer',
                    padding: '7px 14px',
                    fontSize: '0.72rem',
                    border: isActive ? '1px solid var(--accent)' : '1px solid var(--border)',
                    background: isActive ? 'var(--accent-soft)' : 'var(--surface-solid)',
                    color: isActive ? 'var(--accent)' : 'var(--text-muted)',
                    transition: 'background 0.15s ease, color 0.15s ease, border-color 0.15s ease',
                  }}>
                  {label}
                </button>
              )
            })}
            <span style={{ color: 'var(--glass-border)' }}>|</span>
            <input type="date" value={dateRange.start}
              onChange={e => setDateRange(d => ({ ...d, start: e.target.value }))}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }} />
            <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>to</span>
            <input type="date" value={dateRange.end}
              onChange={e => setDateRange(d => ({ ...d, end: e.target.value }))}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }} />
            <select value={selectedRole} onChange={e => setSelectedRole(e.target.value)}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }}>
              <option value="">All Roles</option>
              <option value="carpenter">Carpenter</option>
              <option value="welder">Welder</option>
              <option value="security">Security</option>
              <option value="laborer">Laborer</option>
            </select>
            <div style={{ flex: 1 }} />
            <Button3D onClick={() => exportData('csv')}><BtnTxt>CSV</BtnTxt></Button3D>
            <Button3D onClick={() => exportData('xlsx')}><BtnTxt>Excel</BtnTxt></Button3D>
            <Button3D onClick={() => exportData('pdf')}><BtnTxt>PDF</BtnTxt></Button3D>
          </div>
        )}
      </CardRaised>

      {activeTab === 'daily' ? (
        <DailyReview key={`daily-${reviewNonce}`} role={role} initialPersonId={reviewPersonId} />
      ) : (
      <>
      {/* Today at a glance — Working vs Not-Working */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(168px, 1fr))', gap: '12px' }}>
        <DayStat label="Workers today" value={dayStats.workers} sub="with logged activity" accent="var(--accent)" icon={Users} />
        <DayStat label="Working now" value={dayStats.activeNow} sub={`${dayStats.notWorkingNow} not working`} accent="var(--success)" icon={Activity} />
        <DayStat label="Working time today" value={dayStats.workingTime} sub="sum across workers" accent="var(--success)" icon={Clock} />
        <DayStat label="Not-working today" value={dayStats.notWorkingTime} sub={`Sit ${dayStats.sittingIdleTime} · Stand ${dayStats.standingIdleTime} · Lying ${dayStats.lyingTime}`} accent="var(--danger)" icon={Armchair} />
        <DayStat label="Smoking breaks (est.)" value={dayStats.smokingNow} sub={`${dayStats.smokingTime} today`} accent="var(--warning)" icon={Cigarette} />
        <DayStat label="On phone (est.)" value={dayStats.phoneNow} sub={`${dayStats.phoneTime} today`} accent={PHONE_COLOR} icon={Smartphone} />
        <DayStat label="Working ratio" value={dayStats.pct == null ? '—' : `${dayStats.pct}%`} sub="working ÷ (working + not working)" accent={dayStats.pct != null && dayStats.pct >= 70 ? 'var(--success)' : 'var(--danger)'} />
      </div>

      {/* LEVEL 15 — additive: factory-state taxonomy (Levels 9-11), alongside
          the working/not-working system above, not replacing it. */}
      <CardRaised style={{ padding: '18px 20px' }}>
        <Text3D as="h3" style={{ margin: '0 0 4px', fontSize: '0.95rem' }}>Factory Activity State</Text3D>
        <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginBottom: '14px' }}>
          Value-added / necessary-NVA / waiting / idle / absent / unknown — last hour, from station + hand/object + pose evidence.
        </div>
        {factoryAnalytics && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: '10px', marginBottom: '16px' }}>
            {Object.entries(FACTORY_STATE_LABELS).map(([key, label]) => {
              const metricKey = `${key.toLowerCase()}_time`
              const seconds = factoryAnalytics.activity_time_breakdown?.[metricKey] ?? 0
              return (
                <DayStat key={key} label={label} value={fmtMinutes(seconds)} accent={FACTORY_STATE_COLORS[key]} />
              )
            })}
          </div>
        )}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
          {factoryStates.length === 0 && (
            <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)' }}>No worker states recorded yet.</div>
          )}
          {identifiedFactoryStates.map(s => (
            <span key={s.person_id} onClick={() => openDailyReview(s.person_id)} style={{ cursor: 'pointer' }} title="Open Daily Review for this person">
              <NeuBadge
                text={`${s.person_name} · ${FACTORY_STATE_LABELS[s.state] || s.state}`}
                color={FACTORY_STATE_COLORS[s.state] || 'var(--text-subtle)'}
              />
            </span>
          ))}
          {unidentifiedTrackCount > 0 && (
            <NeuBadge
              text={`${unidentifiedTrackCount} unidentified track${unidentifiedTrackCount === 1 ? '' : 's'}`}
              color="var(--text-subtle)"
            />
          )}
        </div>
      </CardRaised>

      {/* Phase 4 — additive: the simpler WORKING/IDLE/WAITING taxonomy
          (machine-zone presence + tool interaction), a separate card and
          data source from Factory Activity State above — never merged.
          Reworked to lead with the marked zones themselves (by name) and
          who's inside/near each one, live — the aggregate durations below
          only ever showed unlabeled totals with no zone identity at all. */}
      <CardRaised style={{ padding: '18px 20px' }}>
        <Text3D as="h3" style={{ margin: '0 0 4px', fontSize: '0.95rem' }}>Zone Work State</Text3D>
        <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginBottom: '14px' }}>
          Live — who's inside or near each marked zone right now, refreshed every few seconds.
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: workZoneAnalytics ? '16px' : 0 }}>
          {liveZones.length === 0 && (
            <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)' }}>No zones configured yet — draw one on Live Feed to get started.</div>
          )}
          {liveZones.map(z => (
            <div key={z.id} className="glass-inset" style={{ padding: '10px 12px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '8px' }}>
                <span style={{ fontWeight: 800, fontSize: '0.85rem' }}>{z.name}</span>
                <span style={{ fontSize: '0.65rem', fontWeight: 700, textTransform: 'uppercase', color: z.occupants.length ? 'var(--success)' : 'var(--text-subtle)' }}>
                  {z.occupants.length ? `${z.occupants.length} inside` : 'empty'}
                </span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '8px' }}>
                {z.occupants.map(o => (
                  <span key={`occ-${o.camera_id}-${o.worker_track_id}`}
                    onClick={() => o.person_id && openDailyReview(o.person_id)}
                    style={{ cursor: o.person_id ? 'pointer' : 'default' }}
                    title={o.person_id ? 'Open Daily Review for this person' : undefined}>
                    <NeuBadge
                      text={`${o.person_name || `Unidentified #${o.worker_track_id}`} · in zone ${o.dwell_seconds != null ? fmtMinutes(o.dwell_seconds) : ''}`}
                      color="var(--success)"
                    />
                  </span>
                ))}
                {z.nearby.map(o => (
                  <span key={`near-${o.camera_id}-${o.worker_track_id}`}
                    onClick={() => o.person_id && openDailyReview(o.person_id)}
                    style={{ cursor: o.person_id ? 'pointer' : 'default' }}
                    title={o.person_id ? 'Open Daily Review for this person' : undefined}>
                    <NeuBadge text={`${o.person_name || `Unidentified #${o.worker_track_id}`} · nearby`} color="var(--warning)" />
                  </span>
                ))}
                {z.occupants.length === 0 && z.nearby.length === 0 && (
                  <span style={{ fontSize: '0.7rem', color: 'var(--text-subtle)' }}>No one here right now</span>
                )}
              </div>
            </div>
          ))}
        </div>
        {workZoneAnalytics && (
          <>
            <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', margin: '4px 0 10px', borderTop: '1px solid var(--glass-border)', paddingTop: '12px' }}>
              Working / idle / waiting totals — last hour, from machine-zone presence + detected-tool interaction.
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: '10px' }}>
              {Object.entries(WORK_ZONE_STATE_LABELS).map(([key, label]) => {
                const metricKey = `${key.toLowerCase()}_time`
                const seconds = workZoneAnalytics.work_zone_time_breakdown?.[metricKey] ?? 0
                return (
                  <DayStat key={key} label={label} value={fmtMinutes(seconds)} accent={WORK_ZONE_STATE_COLORS[key]} />
                )
              })}
            </div>
          </>
        )}
      </CardRaised>

      {/* Live — who is working right now (posture + movement + time still) */}
      {liveNow.length > 0 && (
        <CardRaised style={{ padding: '16px 20px' }}>
          <Text3D as="h3" style={{ margin: '0 0 4px', fontSize: '0.95rem' }}>Right Now — Working vs Not Working</Text3D>
          <div style={{ fontSize: '0.7rem', color: 'var(--text-subtle)', marginBottom: '12px' }}>
            Live from the camera pose overlay. Movement score is 0–100%; a person still for &gt; ~15 s flips to “not working”.
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))', gap: '10px' }}>
            {liveNow.map((a, i) => {
              const nw = a.verdict === 'not_working' || a.posture === 'LYING'
              const col = a.state === 'smoking' ? 'var(--warning)' : a.state === 'phone' ? PHONE_COLOR : nw ? 'var(--danger)' : 'var(--success)'
              const hist = moveHist[a.name] || []
              return (
                <div key={i} className="glass-inset" onClick={() => a.person_id && openDailyReview(a.person_id)}
                  style={{ padding: '12px 14px', borderLeft: `3px solid ${col}`, cursor: a.person_id ? 'pointer' : 'default' }}
                  title={a.person_id ? 'Open Daily Review for this person' : undefined}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '8px' }}>
                    <span style={{ fontWeight: 800, fontSize: '0.88rem', color: a.identified ? 'var(--text)' : 'var(--text-subtle)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{a.name}</span>
                    <span style={{ fontSize: '0.62rem', fontWeight: 800, textTransform: 'uppercase', color: col }}>
                      {a.state === 'smoking' ? 'Smoking (est.)' : a.state === 'phone' ? 'Phone (est.)' : nw ? 'Not working' : 'Working'}
                    </span>
                  </div>
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '3px', textTransform: 'capitalize' }}>
                    {a.posture ? a.posture.toLowerCase() : 'unknown'}
                    {a.still_seconds ? ` · still ${a.still_seconds}s` : ''}
                    {a.work_reason ? ` · ${a.work_reason}` : ''}
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '8px' }}>
                    <Sparkline data={hist} color={col} />
                    <span style={{ fontSize: '0.72rem', fontWeight: 700, fontFamily: "'JetBrains Mono', monospace", color: col }}>
                      {Math.round((a.move_score || 0) * 100)}%
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        </CardRaised>
      )}

      {/* Per-person daily timeline bars */}
      {todayData.length > 0 && (
        <CardRaised style={{ padding: '18px 20px' }}>
          <Text3D as="h3" style={{ margin: '0 0 4px', fontSize: '0.95rem' }}>Today’s Timeline per Worker</Text3D>
          <div style={{ fontSize: '0.7rem', color: 'var(--text-subtle)', marginBottom: '12px' }}>
            <LegendDot c="var(--success)" /> Working &nbsp; <LegendDot c="var(--danger)" /> Not working &nbsp; <LegendDot c="var(--warning)" /> Smoking (est.) &nbsp; <LegendDot c={PHONE_COLOR} /> Phone (est.)
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {todayData.map(p => (
              <div key={p.person_id} onClick={() => openDailyReview(p.person_id)} title="Open Daily Review for this person"
                style={{ display: 'flex', alignItems: 'center', gap: '10px', cursor: 'pointer' }}>
                <span style={{ width: 120, fontSize: '0.76rem', fontWeight: 700, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{p.person_name}</span>
                <DayBar rows={dayTimelines[p.person_id] || []} />
                <span style={{ width: 46, textAlign: 'right', fontSize: '0.72rem', fontWeight: 800, color: p.working_pct >= 70 ? 'var(--success)' : p.working_pct >= 40 ? 'var(--warning)' : 'var(--danger)' }}>
                  {Math.round(p.working_pct)}%
                </span>
              </div>
            ))}
          </div>
        </CardRaised>
      )}

      {/* Posture & Idle Breakdown (Sitting Idle, Standing Idle, Long Idle > 5m) */}
      <CardRaised style={{ padding: '18px 20px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px', flexWrap: 'wrap', gap: '10px' }}>
          <div>
            <Text3D as="h3" style={{ margin: 0, fontSize: '0.95rem' }}>Current Idle Breakdown &amp; Durations</Text3D>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '2px' }}>
              Real-time posture classification (standing vs. sitting) and long-idle threshold (&gt; 5 min) monitoring.
            </div>
          </div>

          {/* macOS Segmented Picker for Idle Filter */}
          <SegmentedControl
            value={idleTab}
            onChange={setIdleTab}
            options={[
              { value: 'all', label: `All Idle (${allIdleWorkers.length})` },
              { value: 'sitting', label: `Sitting Idle (${sittingIdleWorkers.length})` },
              { value: 'standing', label: `Standing Idle (${standingIdleWorkers.length})` },
              { value: 'long_idle', label: `Long Idle >5m (${longIdleWorkers.length})` },
            ]}
          />
        </div>

        {/* Idle list tiles */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '12px' }}>
          {displayedIdleList.map((p) => {
            const isLong = p.long_idle || (p.idle_seconds || 0) >= 300
            return (
              <div
                key={p.person_id}
                className="glass-inset glass-lift"
                onClick={() => openDailyReview(p.person_id)}
                title="Open Daily Review for this person"
                style={{
                  padding: '14px 16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '8px',
                  cursor: 'pointer',
                  borderLeft: isLong ? '3px solid var(--danger)' : p.posture === 'sitting' ? '3px solid var(--warning)' : '3px solid var(--info)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: '0.9rem' }}>{p.person_name}</div>
                    <div style={{ fontSize: '0.7rem', color: 'var(--text-subtle)', textTransform: 'capitalize' }}>
                      Role: {p.role}
                    </div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{
                      fontWeight: 800,
                      fontSize: '0.95rem',
                      fontFamily: "'JetBrains Mono', monospace",
                      color: isLong ? 'var(--danger)' : 'var(--warning)',
                    }}>
                      {fmtMinutes(p.idle_seconds)}
                    </div>
                    <div style={{ fontSize: '0.62rem', color: 'var(--text-subtle)', textTransform: 'uppercase' }}>
                      Idle duration
                    </div>
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '4px' }}>
                  <span className="badge-pill" style={{
                    background: p.posture === 'sitting' ? 'var(--warning-soft)' : p.posture === 'standing' ? 'var(--info-soft)' : 'var(--surface-3)',
                    border: `1px solid ${p.posture === 'sitting' ? 'var(--warning)' : p.posture === 'standing' ? 'var(--info)' : 'var(--border)'}`,
                    color: p.posture === 'sitting' ? 'var(--warning)' : p.posture === 'standing' ? 'var(--info)' : 'var(--text-muted)',
                    textTransform: 'capitalize',
                  }}>
                    {p.posture === 'sitting' ? '🪑 Sitting Idle' : p.posture === 'standing' ? '🧍 Standing Idle' : '❓ Unclear Posture'}
                  </span>

                  {isLong ? (
                    <span className="badge-pill" style={{ background: 'var(--danger-soft)', border: '1px solid var(--danger)', color: 'var(--danger)' }}>
                      ⚠ &gt; 5 min Alert
                    </span>
                  ) : (
                    <span style={{ fontSize: '0.68rem', color: 'var(--text-subtle)' }}>
                      Cam: {p.camera_source || 'Live'}
                    </span>
                  )}
                </div>
              </div>
            )
          })}

          {displayedIdleList.length === 0 && (
            <div className="glass-inset" style={{ gridColumn: '1/-1', padding: '24px', textAlign: 'center', color: 'var(--text-subtle)', fontSize: '0.82rem' }}>
              {idleTab === 'long_idle' ? 'No workers currently idle for > 5 minutes.' :
               idleTab === 'sitting' ? 'No workers currently sitting idle.' :
               idleTab === 'standing' ? 'No workers currently standing idle.' :
               'No workers currently idle.'}
            </div>
          )}
        </div>
      </CardRaised>

      {/* Live Activity Cards */}
      <div>
        <div style={{ fontSize: '0.68rem', fontWeight: 800, letterSpacing: '0.1em', textTransform: 'uppercase', color: 'var(--text-subtle)', margin: '4px 0 10px' }}>
          All Live Pipeline Trackers (Working &amp; Idle)
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '12px' }}>
          {liveData.map((p) => (
            <CardRaised key={p.person_id} className="glass-lift" onClick={() => openDailyReview(p.person_id)} title="Open Daily Review for this person"
              style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '10px', cursor: 'pointer' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div style={{ fontWeight: 700, fontSize: '0.95rem' }}>{p.person_name}</div>
                  <div style={{ fontSize: '0.7rem', color: 'var(--text-subtle)', textTransform: 'capitalize' }}>{p.role}</div>
                </div>
                <StatusBadge status={p.state} posture={p.posture} longIdle={p.long_idle} />
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                <span>Raw: <strong style={{ color: 'var(--text)' }}>{p.activity}</strong></span>
                {p.state === 'idle' && (
                  <span>Idle Time: <strong style={{ color: p.long_idle ? 'var(--danger)' : 'var(--warning)' }}>{fmtMinutes(p.idle_seconds)}</strong></span>
                )}
                <span>Confidence: <strong style={{ color: 'var(--text)' }}>{(p.confidence * 100).toFixed(0)}%</strong></span>
              </div>
              <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)' }}>Camera: {p.camera_source}</div>
            </CardRaised>
          ))}
          {liveData.length === 0 && (
            <CardRaised className="glass-inset" style={{ gridColumn: '1/-1', padding: '40px', textAlign: 'center', color: 'var(--text-subtle)', fontSize: '0.85rem' }}>
              No current activity states yet. Enable Body / Pose Detection in Settings and assign roles to workers below.
            </CardRaised>
          )}
        </div>
      </div>

      {/* Summary table */}
      <CardRaised style={{ padding: '18px 20px' }}>
        <Text3D as="h3" style={{ margin: '0 0 12px', fontSize: '0.95rem' }}>Working vs Idle Summary ({dateRange.start} → {dateRange.end})</Text3D>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left' }}>
                {['Person', 'Role', 'Working Time', 'Idle (Standing)', 'Idle (Sitting)', 'Total Idle', 'Long Idle (>5m)', 'Smoking (est.)', 'Phone (est.)', 'Working %', 'Report'].map(h => (
                  <th key={h} style={{ padding: '9px 8px', fontSize: '0.64rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {summaryData.map((s) => (
                <tr key={s.person_id} onClick={() => openDailyReview(s.person_id)} title="Open Daily Review for this person"
                  style={{ borderBottom: '1px solid var(--surface-3)', cursor: 'pointer' }}>
                  <td style={{ padding: '9px 8px', fontWeight: 600 }}>{s.person_name}</td>
                  <td style={{ padding: '9px 8px' }}>
                    <span className="badge-pill badge-pill-green" style={{ textTransform: 'capitalize' }}>{s.role}</span>
                  </td>
                  <td style={{ padding: '9px 8px', color: 'var(--success)', fontWeight: 600 }}>{fmtMinutes(s.working_seconds)}</td>
                  <td style={{ padding: '9px 8px', color: 'var(--info)', fontWeight: 500 }}>{fmtMinutes(s.standing_idle_seconds)}</td>
                  <td style={{ padding: '9px 8px', color: 'var(--warning)', fontWeight: 500 }}>{fmtMinutes(s.sitting_idle_seconds)}</td>
                  <td style={{ padding: '9px 8px', color: 'var(--warning)', fontWeight: 600 }}>{fmtMinutes(s.idle_seconds)}</td>
                  <td style={{ padding: '9px 8px', fontWeight: 600, color: (s.long_idle_count || 0) > 0 ? 'var(--danger)' : 'var(--text-subtle)' }}>
                    {s.long_idle_count || 0}
                  </td>
                  <td style={{ padding: '9px 8px', fontWeight: 600, color: (s.smoking_seconds || 0) > 0 ? 'var(--warning)' : 'var(--text-subtle)' }}>
                    {(s.smoking_seconds || 0) > 0 ? `${fmtMinutes(s.smoking_seconds)} · ${s.smoking_episodes || 0}×` : '—'}
                  </td>
                  <td style={{ padding: '9px 8px', fontWeight: 600, color: (s.phone_seconds || 0) > 0 ? PHONE_COLOR : 'var(--text-subtle)' }}>
                    {(s.phone_seconds || 0) > 0 ? `${fmtMinutes(s.phone_seconds)} · ${s.phone_episodes || 0}×` : '—'}
                  </td>
                  <td style={{ padding: '9px 8px', fontWeight: 800, color: s.working_pct >= 70 ? 'var(--success)' : s.working_pct >= 40 ? 'var(--warning)' : 'var(--danger)' }}>
                    {s.working_pct.toFixed(1)}%
                  </td>
                  <td style={{ padding: '9px 8px' }} onClick={e => e.stopPropagation()}>
                    <div style={{ display: 'flex', gap: '4px' }}>
                      <button onClick={() => downloadPersonReport(s.person_id, 'csv')} title="Download CSV report for this person"
                        style={{ cursor: 'pointer', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text-muted)', borderRadius: '6px', padding: '5px', display: 'flex' }}>
                        <FileText size={13} />
                      </button>
                      <button onClick={() => downloadPersonReport(s.person_id, 'xlsx')} title="Download Excel report for this person"
                        style={{ cursor: 'pointer', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text-muted)', borderRadius: '6px', padding: '5px', display: 'flex' }}>
                        <FileSpreadsheet size={13} />
                      </button>
                      <button onClick={() => downloadPersonReport(s.person_id, 'pdf')} title="Download PDF report for this person"
                        style={{ cursor: 'pointer', border: '1px solid var(--accent)', background: 'var(--accent-soft)', color: 'var(--accent)', borderRadius: '6px', padding: '5px', display: 'flex' }}>
                        <Download size={13} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
              {summaryData.length === 0 && (
                <tr><td colSpan={11} style={{ padding: '22px', textAlign: 'center', color: 'var(--text-subtle)' }}>No data for the selected range.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <div style={{ marginTop: '14px', padding: '10px 14px', borderRadius: '8px', background: 'var(--surface-3)', fontSize: '0.68rem', color: 'var(--text-subtle)', lineHeight: 1.5 }}>
          <div><strong>Formula &amp; Derivation Standard:</strong></div>
          <div>• <code>working_pct = working_seconds ÷ (working_seconds + idle_seconds) × 100</code></div>
          <div>• <strong>Posture Classification:</strong> Standing (upright torso, straight knees &ge; 135°) vs. Sitting (knee flexion &le; 115°, hip angle &le; 125°) derived from torso-normalised 17-keypoint skeletal features.</div>
          <div>• <strong>Minor-Movement Band:</strong> Small weight shifts, scratching, and head turns below the movement threshold remain classified as non-productive idle and do not reset the idle timer.</div>
          <div>• <strong>Long-Idle Alert:</strong> Flagged when continuous idle duration exceeds 5 minutes (300 seconds).</div>
          <div>• <strong>Smoking (estimate):</strong> A sustained hand-to-mouth pose (wrist near the mouth, elbow sharply bent) held with low body motion. This is <em>not</em> cigarette detection — drinking, phone calls and eating can trigger it. Counted as neither working nor idle; shown for human review only, never for automatic penalty.</div>
          <div>• <strong>Phone (estimate):</strong> A 'phone'-class object detected near this worker's hand/body, sustained over a rolling window. This does <em>not</em> prove active use — a phone visible on a nearby surface can trigger it, same honesty caveat as the smoking estimate above.</div>
        </div>
      </CardRaised>

      {/* Role Assignment */}
      <CardRaised style={{ padding: '18px 20px' }}>
        <Text3D as="h3" style={{ margin: '0 0 4px', fontSize: '0.95rem' }}>Worker Role Assignment</Text3D>
        <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginBottom: '14px' }}>
          The role tunes the rule-based classifier (e.g. a welder crouching at a torch counts as working; a laborer requires sustained transport or lifting displacement).
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))', gap: '10px' }}>
          {persons.map(p => (
            <div key={p.id} className="glass-inset" style={{ display: 'flex', gap: '8px', alignItems: 'center', padding: '10px 12px' }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 600, fontSize: '0.85rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{p.name}</div>
                <div className="mono-chip" style={{ color: 'var(--text-subtle)' }}>{p.pehchaan_id || ''}</div>
              </div>
              <select
                value={roles.find(r => r.person_id === p.id)?.role || ''}
                onChange={e => e.target.value ? handleAssignRole(p.id, e.target.value) : handleRemoveRole(p.id)}
                style={{ padding: '7px 10px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.78rem' }}
              >
                <option value="">— Select Role —</option>
                <option value="carpenter">Carpenter</option>
                <option value="welder">Welder</option>
                <option value="security">Security</option>
                <option value="laborer">Laborer</option>
              </select>
            </div>
          ))}
        </div>
      </CardRaised>

      {error && (
        <div style={{ padding: '12px', background: 'var(--danger-soft)', border: '1px solid var(--danger)', borderRadius: '8px', color: 'var(--danger)' }}>
          {error}
        </div>
      )}
      </>
      )}
    </div>
  )
}

import { useState, useEffect, useMemo } from 'react'
import { CardRaised, Button3D, BtnTxt, Text3D, SegmentedControl } from '../components/Neumorph.jsx'
import { Armchair, UserCheck, AlertTriangle, Clock, Activity, Shield, Users, Cigarette } from 'lucide-react'

const API = ''

function statusColor(s) {
  if (s === 'working') return 'var(--success)'
  if (s === 'smoking') return 'var(--warning)'
  if (s === 'idle') return 'var(--warning)'
  return 'var(--text-subtle)'
}

function StatusBadge({ status, posture, longIdle }) {
  const color = statusColor(status)
  const isSmoking = status === 'smoking'
  return (
    <div style={{ display: 'flex', gap: '6px', alignItems: 'center', flexWrap: 'wrap' }}>
      <span className="badge-pill" style={{
        background: status === 'working' ? 'var(--success-soft)' : (status === 'idle' || isSmoking) ? 'var(--warning-soft)' : 'var(--surface-3)',
        border: `1px solid ${color}`,
        color,
      }}>
        {isSmoking
          ? <Cigarette size={11} />
          : <span style={{ width: 6, height: 6, borderRadius: '50%', background: color }} />}
        {isSmoking ? 'smoking (est.)' : status}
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

export default function ActivityDashboard({ role = 'public' }) {
  const [liveData, setLiveData] = useState([])
  const [summaryData, setSummaryData] = useState([])
  const [todayData, setTodayData] = useState([])
  const [roles, setRoles] = useState([])
  const [persons, setPersons] = useState([])
  const [loading, setLoading] = useState(true)
  const [dateRange, setDateRange] = useState({ start: '', end: '' })
  const [selectedRole, setSelectedRole] = useState('')
  const [idleTab, setIdleTab] = useState('all') // 'all' | 'sitting' | 'standing' | 'long_idle'
  const [error, setError] = useState('')

  const today = new Date().toISOString().split('T')[0]
  const weekAgo = new Date(Date.now() - 7*86400000).toISOString().split('T')[0]

  useEffect(() => {
    setDateRange({ start: weekAgo, end: today })
  }, [])

  const fetchLive = async () => {
    try {
      const r = await fetch(`${API}/api/activity/live`)
      if (r.ok) setLiveData(await r.json())
    } catch {}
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
      if (r.ok) setTodayData(await r.json())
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
    await Promise.all([fetchLive(), fetchSummary(), fetchToday(), fetchRoles(), fetchPersons()])
    setLoading(false)
  }

  useEffect(() => {
    loadAll()
    const interval = setInterval(fetchLive, 3000)
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    fetchSummary(); fetchToday()
  }, [dateRange, selectedRole])

  /* ── Aggregates ────────────────────────────────────────────────────────── */
  const dayStats = useMemo(() => {
    const working = todayData.reduce((a, s) => a + (s.working_seconds || 0), 0)
    const idle    = todayData.reduce((a, s) => a + (s.idle_seconds || 0), 0)
    const sittingIdle = todayData.reduce((a, s) => a + (s.sitting_idle_seconds || 0), 0)
    const standingIdle = todayData.reduce((a, s) => a + (s.standing_idle_seconds || 0), 0)
    const longIdleCount = todayData.reduce((a, s) => a + (s.long_idle_count || 0), 0)
    const smoking = todayData.reduce((a, s) => a + (s.smoking_seconds || 0), 0)
    const nowWorking = liveData.filter(p => p.state === 'working' || p.activity === 'working').length
    const nowIdle    = liveData.filter(p => p.state === 'idle').length
    const nowSmoking = liveData.filter(p => p.state === 'smoking').length
    return {
      workers: todayData.length,
      activeNow: nowWorking,
      idleNow: nowIdle,
      smokingNow: nowSmoking,
      workingTime: fmtMinutes(working),
      idleTime: fmtMinutes(idle),
      smokingTime: fmtMinutes(smoking),
      sittingIdleTime: fmtMinutes(sittingIdle),
      standingIdleTime: fmtMinutes(standingIdle),
      longIdleCount,
      pct: (working + idle) > 0 ? Math.round(working / (working + idle) * 100) : null,
    }
  }, [todayData, liveData])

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

  if (loading) {
    return <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>Loading Activity Dashboard…</div>
  }

  return (
    <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '16px', overflowY: 'auto', height: '100%' }}>
      {/* Header */}
      <CardRaised className="glass-topline" style={{ padding: '18px 20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '16px', flexWrap: 'wrap' }}>
          <div>
            <Text3D as="h2" style={{ margin: 0, fontSize: '1.15rem' }}>Activity Dashboard</Text3D>
            <div style={{ fontSize: '0.74rem', color: 'var(--text-subtle)', marginTop: '4px', fontWeight: 500 }}>
              Working, posture (sitting/standing) &amp; idle intelligence from pose analysis — AI-assisted estimates for human review.
            </div>
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <input
              type="date"
              value={dateRange.start}
              onChange={e => setDateRange(d => ({...d, start: e.target.value}))}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }}
            />
            <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>to</span>
            <input
              type="date"
              value={dateRange.end}
              onChange={e => setDateRange(d => ({...d, end: e.target.value}))}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }}
            />
            <select
              value={selectedRole}
              onChange={e => setSelectedRole(e.target.value)}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }}
            >
              <option value="">All Roles</option>
              <option value="carpenter">Carpenter</option>
              <option value="welder">Welder</option>
              <option value="security">Security</option>
              <option value="laborer">Laborer</option>
            </select>
            <Button3D onClick={() => exportData('csv')}><BtnTxt>CSV</BtnTxt></Button3D>
            <Button3D onClick={() => exportData('xlsx')}><BtnTxt>Excel</BtnTxt></Button3D>
          </div>
        </div>
      </CardRaised>

      {/* Today at a glance KPI Strip */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))', gap: '12px' }}>
        <DayStat label="Workers today" value={dayStats.workers} sub="with logged activity" accent="var(--accent)" icon={Users} />
        <DayStat label="Working now" value={dayStats.activeNow} sub="classified as working" accent="var(--success)" icon={Activity} />
        <DayStat label="Working time today" value={dayStats.workingTime} sub="sum across workers" icon={Clock} />
        <DayStat label="Idle time today" value={dayStats.idleTime} sub={`Sitting: ${dayStats.sittingIdleTime} · Stand: ${dayStats.standingIdleTime}`} accent="var(--warning)" icon={Armchair} />
        <DayStat label="Smoking breaks (est.)" value={dayStats.smokingNow} sub={`${dayStats.smokingTime} today · hand-to-mouth estimate`} accent="var(--warning)" icon={Cigarette} />
        <DayStat label="Activity ratio" value={dayStats.pct == null ? '—' : `${dayStats.pct}%`} sub="working ÷ total logged" accent={dayStats.pct != null && dayStats.pct >= 70 ? 'var(--success)' : 'var(--secondary)'} />
      </div>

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
                style={{
                  padding: '14px 16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '8px',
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
            <CardRaised key={p.person_id} className="glass-lift" style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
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
                {['Person', 'Role', 'Working Time', 'Idle (Standing)', 'Idle (Sitting)', 'Total Idle', 'Long Idle (>5m)', 'Smoking (est.)', 'Working %'].map(h => (
                  <th key={h} style={{ padding: '9px 8px', fontSize: '0.64rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {summaryData.map((s) => (
                <tr key={s.person_id} style={{ borderBottom: '1px solid var(--surface-3)' }}>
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
                  <td style={{ padding: '9px 8px', fontWeight: 800, color: s.working_pct >= 70 ? 'var(--success)' : s.working_pct >= 40 ? 'var(--warning)' : 'var(--danger)' }}>
                    {s.working_pct.toFixed(1)}%
                  </td>
                </tr>
              ))}
              {summaryData.length === 0 && (
                <tr><td colSpan={9} style={{ padding: '22px', textAlign: 'center', color: 'var(--text-subtle)' }}>No data for the selected range.</td></tr>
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
    </div>
  )
}

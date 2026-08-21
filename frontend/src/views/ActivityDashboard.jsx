import { useState, useEffect, useMemo } from 'react'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuSelect } from '../components/Neumorph.jsx'

const API = ''

function relativeTime(iso) {
  if (!iso) return ''
  const dtStr = iso.endsWith('Z') ? iso : iso + 'Z'
  const diff = Math.floor((Date.now() - new Date(dtStr).getTime()) / 1000)
  if (diff < 5) return 'just now'
  if (diff < 60) return `${diff}s ago`
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`
  return `${Math.floor(diff / 86400)}d ago`
}

function statusColor(s) {
  if (s === 'working') return 'var(--accent)'
  if (s === 'idle') return '#f59e0b'
  return '#6b7280'
}

function StatusBadge({ status }) {
  return (
    <span style={{
      fontSize: '0.65rem', fontWeight: 700, letterSpacing: '0.07em',
      textTransform: 'uppercase', padding: '3px 10px', borderRadius: '9999px',
      background: status === 'working' ? 'rgba(34,197,94,0.15)' : status === 'idle' ? 'rgba(245,158,11,0.15)' : 'rgba(107,114,128,0.15)',
      border: `1px solid ${statusColor(status)}`,
      color: statusColor(status),
    }}>
      {status}
    </span>
  )
}

export default function ActivityDashboard({ role = 'public' }) {
  const [liveData, setLiveData] = useState([])
  const [summaryData, setSummaryData] = useState([])
  const [roles, setRoles] = useState([])
  const [persons, setPersons] = useState([])
  const [loading, setLoading] = useState(true)
  const [dateRange, setDateRange] = useState({ start: '', end: '' })
  const [selectedRole, setSelectedRole] = useState('')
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
    await Promise.all([fetchLive(), fetchSummary(), fetchRoles(), fetchPersons()])
    setLoading(false)
  }

  useEffect(() => {
    loadAll()
    const interval = setInterval(fetchLive, 3000)
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    fetchSummary()
  }, [dateRange, selectedRole])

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
    const params = new URLSearchParams({ format: fmt, start: dateRange.start, end: dateRange.end })
    if (selectedRole) params.set('role', selectedRole)
    window.location = `${API}/api/activity/export?${params}`
  }

  if (loading) {
    return <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>Loading Activity Dashboard…</div>
  }

  return (
    <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <CardRaised style={{ padding: '16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
          <Text3D as="h2" style={{ margin: 0, fontSize: '1.1rem' }}>Activity Dashboard</Text3D>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <input type="date" value={dateRange.start} onChange={e => setDateRange(d => ({...d, start: e.target.value}))} style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)' }} />
            <span style={{ color: 'var(--text-muted)' }}>to</span>
            <input type="date" value={dateRange.end} onChange={e => setDateRange(d => ({...d, end: e.target.value}))} style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)' }} />
            <select value={selectedRole} onChange={e => setSelectedRole(e.target.value)} style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)' }}>
              <option value="">All Roles</option>
              <option value="carpenter">Carpenter</option>
              <option value="welder">Welder</option>
              <option value="security">Security</option>
              <option value="laborer">Laborer</option>
            </select>
            <Button3D onClick={() => exportData('csv')}><BtnTxt>Export CSV</BtnTxt></Button3D>
            <Button3D onClick={() => exportData('xlsx')}><BtnTxt>Export Excel</BtnTxt></Button3D>
          </div>
        </div>
      </CardRaised>

      {/* Live Activity Cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '12px' }}>
        {liveData.map((p, i) => (
          <CardRaised key={p.person_id} style={{ padding: '16px', display: 'flex', flexDirection: 'column', gap: '8px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: '0.95rem' }}>{p.person_name}</div>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase' }}>{p.role}</div>
              </div>
              <StatusBadge status={p.state} />
            </div>
            <div style={{ display: 'flex', gap: '12px', fontSize: '0.8rem' }}>
              <span>Activity: <strong>{p.activity}</strong></span>
              <span>Conf: {(p.confidence * 100).toFixed(0)}%</span>
            </div>
            <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Camera: {p.camera_source}</div>
          </CardRaised>
        ))}
        {liveData.length === 0 && (
          <CardRaised style={{ gridColumn: '1/-1', padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>
            No live activity data. Enable pose estimation and assign roles to workers.
          </CardRaised>
        )}
      </div>

      {/* Productivity Summary */}
      <CardRaised style={{ padding: '16px' }}>
        <Text3D as="h3" style={{ margin: '0 0 12px', fontSize: '0.9rem' }}>Productivity Summary ({dateRange.start} to {dateRange.end})</Text3D>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)', textAlign: 'left' }}>
                <th style={{ padding: '8px' }}>Person</th>
                <th style={{ padding: '8px' }}>Role</th>
                <th style={{ padding: '8px' }}>Working</th>
                <th style={{ padding: '8px' }}>Idle</th>
                <th style={{ padding: '8px' }}>Working %</th>
              </tr>
            </thead>
            <tbody>
              {summaryData.map((s, i) => (
                <tr key={s.person_id} style={{ borderBottom: '1px solid var(--surface-3)', background: i % 2 === 0 ? 'var(--surface-2)' : 'transparent' }}>
                  <td style={{ padding: '8px', fontWeight: 600 }}>{s.person_name}</td>
                  <td style={{ padding: '8px' }}><span style={{ textTransform: 'capitalize', fontSize: '0.7rem', background: 'var(--accent-soft)', color: 'var(--accent)', padding: '2px 8px', borderRadius: '999px' }}>{s.role}</span></td>
                  <td style={{ padding: '8px', color: 'var(--accent)' }}>{Math.floor(s.working_seconds / 60)} min</td>
                  <td style={{ padding: '8px', color: '#f59e0b' }}>{Math.floor(s.idle_seconds / 60)} min</td>
                  <td style={{ padding: '8px', fontWeight: 700, color: s.working_pct >= 70 ? 'var(--accent)' : s.working_pct >= 40 ? '#f59e0b' : '#ef4444' }}>
                    {s.working_pct.toFixed(1)}%
                  </td>
                </tr>
              ))}
              {summaryData.length === 0 && (
                <tr><td colSpan={5} style={{ padding: '20px', textAlign: 'center', color: 'var(--text-muted)' }}>No data for selected range.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </CardRaised>

      {/* Role Assignment */}
      <CardRaised style={{ padding: '16px' }}>
        <Text3D as="h3" style={{ margin: '0 0 12px', fontSize: '0.9rem' }}>Worker Role Assignment</Text3D>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))', gap: '10px' }}>
          {persons.map(p => (
            <div key={p.id} style={{ display: 'flex', gap: '8px', alignItems: 'center', padding: '10px', background: 'var(--surface-2)', borderRadius: '8px', border: '1px solid var(--border)' }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, fontSize: '0.85rem' }}>{p.name}</div>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{p.pehchaan_id || ''}</div>
              </div>
              <select
                value={roles.find(r => r.person_id === p.id)?.role || ''}
                onChange={e => e.target.value ? handleAssignRole(p.id, e.target.value) : handleRemoveRole(p.id)}
                style={{ padding: '6px 10px', borderRadius: '6px', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)', fontSize: '0.8rem' }}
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
        <div style={{ padding: '12px', background: 'rgba(239,68,68,0.1)', border: '1px solid #ef4444', borderRadius: '8px', color: '#ef4444' }}>
          {error}
        </div>
      )}
    </div>
  )
}
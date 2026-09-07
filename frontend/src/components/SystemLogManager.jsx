import { useState, useEffect, useRef, useCallback } from 'react'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuInput, NeuSelect, NeuToggle, Toast } from './Neumorph.jsx'
import {
  Download,
  Trash2,
  RefreshCw,
  Search,
  Filter,
  FileText,
  FolderDown,
  Terminal,
  Clock,
  HardDrive,
  CheckCircle2,
  AlertTriangle,
  Server
} from 'lucide-react'

const API = ''

export default function SystemLogManager() {
  const [logs, setLogs] = useState([])
  const [stats, setStats] = useState(null)
  const [pm2Info, setPm2Info] = useState(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [source, setSource] = useState('app')
  const [level, setLevel] = useState('ALL')
  const [search, setSearch] = useState('')
  const [dateFilter, setDateFilter] = useState('')
  const [toast, setToast] = useState(null)
  const [showFlushModal, setShowFlushModal] = useState(false)
  const [showCleanupModal, setShowCleanupModal] = useState(false)
  const [retentionDays, setRetentionDays] = useState(7)
  const [autoDownloadEnabled, setAutoDownloadEnabled] = useState(false)
  const [lastAutoSave, setLastAutoSave] = useState(null)
  
  const logContainerRef = useRef(null)

  const fetchStats = async () => {
    try {
      const r = await fetch(`${API}/api/logs/stats`)
      if (r.ok) setStats(await r.json())
    } catch {}
  }

  const fetchPm2 = async () => {
    try {
      const r = await fetch(`${API}/api/logs/pm2-info`)
      if (r.ok) setPm2Info(await r.json())
    } catch {}
  }

  const fetchLogs = useCallback(async (showIndicator = false) => {
    if (showIndicator) setRefreshing(true)
    try {
      const p = new URLSearchParams({ source, limit: dateFilter ? '2000' : '400' })
      if (level && level !== 'ALL') p.set('level', level)
      if (search.trim()) p.set('search', search.trim())
      if (dateFilter) p.set('date', dateFilter)

      const r = await fetch(`${API}/api/logs/recent?${p}`)
      if (r.ok) {
        const data = await r.json()
        setLogs(data)
      }
    } catch (e) {
      console.error(e)
    } finally {
      if (showIndicator) setRefreshing(false)
    }
  }, [source, level, search, dateFilter])

  const loadAll = async () => {
    setLoading(true)
    await Promise.all([fetchStats(), fetchPm2(), fetchLogs(false)])
    setLoading(false)
  }

  useEffect(() => {
    loadAll()
  }, [])

  useEffect(() => {
    fetchLogs(false)
  }, [source, level, search, dateFilter, fetchLogs])

  // Polling loop when autoRefresh is enabled
  useEffect(() => {
    if (!autoRefresh) return
    const interval = setInterval(() => {
      fetchLogs(false)
      fetchStats()
    }, 3500)
    return () => clearInterval(interval)
  }, [autoRefresh, fetchLogs])

  // Auto-download to system Downloads folder every 30 minutes if enabled
  useEffect(() => {
    if (!autoDownloadEnabled) return
    const autoSaveInterval = setInterval(async () => {
      try {
        const r = await fetch(`${API}/api/logs/auto-save-downloads`, { method: 'POST' })
        if (r.ok) {
          const res = await r.json()
          setLastAutoSave(new Date().toLocaleTimeString())
          setToast({ type: 'success', message: `Auto-saved log snapshot to Downloads (${res.filename})` })
        }
      } catch {}
    }, 30 * 60 * 1000)
    return () => clearInterval(autoSaveInterval)
  }, [autoDownloadEnabled])

  const handleDownload = (fmt = 'zip') => {
    const p = new URLSearchParams({ fmt, source })
    window.location.href = `${API}/api/logs/download?${p}`
    setToast({ type: 'success', message: `Downloading logs as ${fmt.toUpperCase()} archive...` })
  }

  const handleAutoSaveToDownloads = async () => {
    try {
      setRefreshing(true)
      const r = await fetch(`${API}/api/logs/auto-save-downloads`, { method: 'POST' })
      if (r.ok) {
        const data = await r.json()
        setLastAutoSave(new Date().toLocaleTimeString())
        setToast({ type: 'success', message: `Saved to ~/Downloads: ${data.filename}` })
      } else {
        setToast({ type: 'error', message: 'Failed to auto-save to Downloads' })
      }
    } catch {
      setToast({ type: 'error', message: 'Network error while saving logs' })
    } finally {
      setRefreshing(false)
    }
  }

  const handleFlush = async () => {
    try {
      const r = await fetch(`${API}/api/logs/flush?source=${source}`, { method: 'DELETE' })
      if (r.ok) {
        setShowFlushModal(false)
        setToast({ type: 'success', message: 'Logs flushed and emptied successfully' })
        await loadAll()
      } else {
        setToast({ type: 'error', message: 'Failed to flush logs' })
      }
    } catch {
      setToast({ type: 'error', message: 'Network error' })
    }
  }

  const handleCleanup = async () => {
    try {
      const r = await fetch(`${API}/api/logs/cleanup`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ max_days: Number(retentionDays) })
      })
      if (r.ok) {
        const data = await r.json()
        setShowCleanupModal(false)
        setToast({ type: 'success', message: `Cleaned ${data.deleted_count} rotated log file(s)` })
        await fetchStats()
      } else {
        setToast({ type: 'error', message: 'Failed to cleanup old logs' })
      }
    } catch {
      setToast({ type: 'error', message: 'Network error' })
    }
  }

  const getLevelBadgeStyle = (lvl) => {
    if (lvl === 'ERROR') return { background: 'var(--danger-soft)', color: 'var(--danger)', border: '1px solid var(--danger)' }
    if (lvl === 'WARNING' || lvl === 'WARN') return { background: 'var(--warning-soft)', color: 'var(--warning)', border: '1px solid var(--warning)' }
    return { background: 'var(--accent-soft)', color: 'var(--accent)', border: '1px solid color-mix(in srgb, var(--accent) 40%, transparent)' }
  }

  if (loading) {
    return (
      <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>
        Loading Log Management console...
      </div>
    )
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', height: '100%' }}>
      {toast && (
        <Toast
          type={toast.type}
          message={toast.message}
          onDismiss={() => setToast(null)}
        />
      )}

      {/* Header & Stats Strip */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '12px' }}>
        <div className="glass-inset glass-lift" style={{ padding: '14px 16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
            <span style={{ fontSize: '0.65rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>
              Log Files Disk Usage
            </span>
            <HardDrive size={15} style={{ color: 'var(--accent)', opacity: 0.8 }} />
          </div>
          <div style={{ fontSize: '1.4rem', fontWeight: 800, color: 'var(--text)' }}>
            {stats?.total_size_mb ?? 0} <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-muted)' }}>MB</span>
          </div>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '2px' }}>
            {stats?.total_files ?? 0} active &amp; rotated file(s)
          </div>
        </div>

        <div className="glass-inset glass-lift" style={{ padding: '14px 16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
            <span style={{ fontSize: '0.65rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>
              Auto-Download Status
            </span>
            <FolderDown size={15} style={{ color: autoDownloadEnabled ? 'var(--success)' : 'var(--text-subtle)' }} />
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ fontSize: '1.1rem', fontWeight: 800, color: autoDownloadEnabled ? 'var(--success)' : 'var(--text-muted)' }}>
              {autoDownloadEnabled ? 'Active (30m)' : 'Manual Only'}
            </span>
          </div>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '2px' }}>
            {lastAutoSave ? `Last: ${lastAutoSave}` : `Target: ${stats?.downloads_dir || '~/Downloads'}`}
          </div>
        </div>

        <div className="glass-inset glass-lift" style={{ padding: '14px 16px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
            <span style={{ fontSize: '0.65rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>
              Process Manager
            </span>
            <Server size={15} style={{ color: 'var(--secondary)', opacity: 0.8 }} />
          </div>
          <div style={{ fontSize: '1.2rem', fontWeight: 800, color: 'var(--secondary)' }}>
            PM2 Ecosystem
          </div>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '2px' }}>
            {pm2Info?.pm2_installed ? '✓ PM2 CLI available' : 'ecosystem.config.cjs ready'}
          </div>
        </div>
      </div>

      {/* Action Toolbar */}
      <CardRaised style={{ padding: '14px 18px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
          {/* Left: Filters */}
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <select
              value={source}
              onChange={e => setSource(e.target.value)}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }}
            >
              <option value="app">App Logs (app.log)</option>
              <option value="backend">Backend Out/Err</option>
              <option value="all">All Combined Logs</option>
            </select>

            <select
              value={level}
              onChange={e => setLevel(e.target.value)}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }}
            >
              <option value="ALL">All Levels</option>
              <option value="INFO">INFO Only</option>
              <option value="WARNING">WARNING</option>
              <option value="ERROR">ERROR Only</option>
            </select>

            <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
              <Search size={14} style={{ position: 'absolute', left: 9, color: 'var(--text-subtle)' }} />
              <input
                type="text"
                placeholder="Search log messages..."
                value={search}
                onChange={e => setSearch(e.target.value)}
                style={{ padding: '7px 12px 7px 28px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem', width: '180px' }}
              />
            </div>

            <input
              type="date"
              value={dateFilter}
              onChange={e => setDateFilter(e.target.value)}
              title="Show only this day's log lines"
              style={{ padding: '7px 10px', borderRadius: '8px', border: `1px solid ${dateFilter ? 'var(--accent)' : 'var(--border)'}`, background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }}
            />
            {dateFilter && (
              <Button3D onClick={() => setDateFilter('')} title="Clear date filter">
                <BtnTxt>All dates</BtnTxt>
              </Button3D>
            )}

            <Button3D onClick={() => fetchLogs(true)} disabled={refreshing} title="Refresh Logs">
              <RefreshCw size={13} className={refreshing ? 'animate-spin' : ''} />
              <BtnTxt>Refresh</BtnTxt>
            </Button3D>
          </div>

          {/* Right: Export & Delete Actions */}
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <Button3D green onClick={() => handleDownload('zip')} title="Download as ZIP to browser Downloads">
              <Download size={13} />
              <BtnTxt>Download Logs (ZIP)</BtnTxt>
            </Button3D>

            <Button3D onClick={handleAutoSaveToDownloads} title="Directly save archive into OS ~/Downloads folder">
              <FolderDown size={13} />
              <BtnTxt>Save to ~/Downloads</BtnTxt>
            </Button3D>

            <Button3D danger onClick={() => setShowFlushModal(true)} title="Flush / empty current log files">
              <Trash2 size={13} />
              <BtnTxt>Flush Logs</BtnTxt>
            </Button3D>

            <Button3D onClick={() => setShowCleanupModal(true)} title="Configure retention and prune old logs">
              <Clock size={13} />
              <BtnTxt>Prune Old Logs</BtnTxt>
            </Button3D>
          </div>
        </div>

        {/* Second row: Automation toggles */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '12px', paddingTop: '10px', borderTop: '1px solid var(--glass-border-soft)', flexWrap: 'wrap', gap: '8px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.78rem', color: 'var(--text-muted)', cursor: 'pointer' }}>
              <NeuToggle checked={autoRefresh} onChange={e => setAutoRefresh(e.target.checked)} />
              <span>Live Auto-Stream (3.5s)</span>
            </label>

            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.78rem', color: 'var(--text-muted)', cursor: 'pointer' }}>
              <NeuToggle checked={autoDownloadEnabled} onChange={e => setAutoDownloadEnabled(e.target.checked)} />
              <span>Auto-Save to Downloads every 30 min</span>
            </label>
          </div>

          <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)' }}>
            Showing <strong>{logs.length}</strong> recent entries
          </div>
        </div>
      </CardRaised>

      {/* Terminal / Log Stream Window */}
      <CardRaised style={{ padding: 0, overflow: 'hidden', flex: 1, display: 'flex', flexDirection: 'column' }}>
        {/* Terminal Header */}
        <div style={{
          padding: '10px 16px',
          background: 'var(--surface-solid)',
          borderBottom: '1px solid var(--border)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <div className="traffic-lights">
              <span className="tl-dot tl-close" />
              <span className="tl-dot tl-min" />
              <span className="tl-dot tl-max" />
            </div>
            <span style={{ fontSize: '0.75rem', fontFamily: "'JetBrains Mono', monospace", fontWeight: 700, color: 'var(--text-muted)', marginLeft: '6px' }}>
              PECHAAN Log Stream — {source}.log
            </span>
          </div>

          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <span className="badge-pill" style={{ background: 'var(--surface-3)', border: '1px solid var(--border)', fontSize: '0.65rem' }}>
              UTF-8
            </span>
          </div>
        </div>

        {/* Terminal Content */}
        <div
          ref={logContainerRef}
          style={{
            flex: 1,
            maxHeight: '480px',
            overflowY: 'auto',
            padding: '12px 16px',
            background: 'var(--bg-deep)',
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: '0.76rem',
            lineHeight: 1.6,
            color: 'var(--text)'
          }}
        >
          {logs.map((item, idx) => (
            <div
              key={idx}
              style={{
                display: 'grid',
                gridTemplateColumns: '150px 70px 1fr',
                gap: '8px',
                padding: '2px 0',
                borderBottom: '1px solid rgba(255,255,255,0.03)',
                alignItems: 'baseline'
              }}
            >
              <span style={{ color: 'var(--text-subtle)', whiteSpace: 'nowrap' }}>
                {item.timestamp}
              </span>
              <span>
                <span className="badge-pill" style={{ ...getLevelBadgeStyle(item.level), padding: '1px 6px', fontSize: '0.62rem' }}>
                  {item.level}
                </span>
              </span>
              <span style={{
                color: item.level === 'ERROR' ? 'var(--danger)' : item.level === 'WARNING' ? 'var(--warning)' : 'var(--text)',
                wordBreak: 'break-word'
              }}>
                {item.message || item.raw}
              </span>
            </div>
          ))}

          {logs.length === 0 && (
            <div style={{ padding: '30px', textAlign: 'center', color: 'var(--text-subtle)' }}>
              No log entries matching the selected filters.
            </div>
          )}
        </div>
      </CardRaised>

      {/* PM2 & Log Rotation Guide Card */}
      <CardRaised style={{ padding: '16px 20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
          <Terminal size={16} style={{ color: 'var(--accent)' }} />
          <Text3D as="h4" style={{ margin: 0, fontSize: '0.9rem' }}>PM2 &amp; Automatic Log Management Commands</Text3D>
        </div>
        <div style={{ fontSize: '0.74rem', color: 'var(--text-subtle)', lineHeight: 1.5, marginBottom: '10px' }}>
          Logs rotate automatically when reaching 10MB (keeping up to 10 backups). You can also run PM2 background service management using the commands below:
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '8px' }}>
          <div className="mono-chip" style={{ padding: '8px 10px', fontSize: '0.74rem', background: 'var(--surface-solid)' }}>
            <strong>pm2 start ecosystem.config.cjs</strong> — Start all services
          </div>
          <div className="mono-chip" style={{ padding: '8px 10px', fontSize: '0.74rem', background: 'var(--surface-solid)' }}>
            <strong>pm2 logs pechaan-backend</strong> — Stream logs in CLI
          </div>
          <div className="mono-chip" style={{ padding: '8px 10px', fontSize: '0.74rem', background: 'var(--surface-solid)' }}>
            <strong>pm2 flush</strong> — Clear all PM2 log files
          </div>
          <div className="mono-chip" style={{ padding: '8px 10px', fontSize: '0.74rem', background: 'var(--surface-solid)' }}>
            <strong>pm2 install pm2-logrotate</strong> — Auto-rotate &amp; prune
          </div>
        </div>
      </CardRaised>

      {/* Flush Confirmation Modal */}
      {showFlushModal && (
        <div onClick={() => setShowFlushModal(false)} style={{
          position: 'fixed', inset: 0, zIndex: 1000,
          background: 'var(--overlay)', backdropFilter: 'blur(8px)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '20px'
        }}>
          <div className="glass-panel" onClick={e => e.stopPropagation()} style={{ width: '100%', maxWidth: '420px', padding: '20px 24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--danger)', marginBottom: '12px' }}>
              <AlertTriangle size={20} />
              <h3 style={{ margin: 0, fontSize: '1rem', fontWeight: 800 }}>Flush Log Files?</h3>
            </div>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', lineHeight: 1.5, margin: '0 0 16px' }}>
              This will truncate and empty the contents of log files matching <strong>{source}</strong> (equivalent to <code>pm2 flush</code>). New incoming logs will continue to write normally.
            </p>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
              <Button3D onClick={() => setShowFlushModal(false)}>
                <BtnTxt>Cancel</BtnTxt>
              </Button3D>
              <Button3D danger onClick={handleFlush}>
                <BtnTxt>Confirm Flush</BtnTxt>
              </Button3D>
            </div>
          </div>
        </div>
      )}

      {/* Cleanup / Retention Modal */}
      {showCleanupModal && (
        <div onClick={() => setShowCleanupModal(false)} style={{
          position: 'fixed', inset: 0, zIndex: 1000,
          background: 'var(--overlay)', backdropFilter: 'blur(8px)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '20px'
        }}>
          <div className="glass-panel" onClick={e => e.stopPropagation()} style={{ width: '100%', maxWidth: '420px', padding: '20px 24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: 'var(--accent)', marginBottom: '12px' }}>
              <Clock size={20} />
              <h3 style={{ margin: 0, fontSize: '1rem', fontWeight: 800 }}>Prune Rotated Log Files</h3>
            </div>
            <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', lineHeight: 1.5, margin: '0 0 14px' }}>
              Delete archived and rotated log backups older than the specified retention window:
            </p>
            <div style={{ marginBottom: '16px' }}>
              <label style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-subtle)', textTransform: 'uppercase' }}>
                Retention Window
              </label>
              <select
                value={retentionDays}
                onChange={e => setRetentionDays(e.target.value)}
                style={{ width: '100%', marginTop: '4px', padding: '9px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)' }}
              >
                <option value={1}>Older than 1 day</option>
                <option value={3}>Older than 3 days</option>
                <option value={7}>Older than 7 days (Recommended)</option>
                <option value={14}>Older than 14 days</option>
                <option value={30}>Older than 30 days</option>
              </select>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px' }}>
              <Button3D onClick={() => setShowCleanupModal(false)}>
                <BtnTxt>Cancel</BtnTxt>
              </Button3D>
              <Button3D green onClick={handleCleanup}>
                <BtnTxt>Prune Now</BtnTxt>
              </Button3D>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

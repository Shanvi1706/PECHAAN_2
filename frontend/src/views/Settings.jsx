import { useState, useEffect, useRef, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuInput, NeuToggle, NeuBadge } from '../components/Neumorph.jsx'
import SystemLogManager from '../components/SystemLogManager.jsx'

/* ── Toggle switch ────────────────────────────────────────────────────────── */
function Toggle({ value, onChange }) {
  return <NeuToggle checked={value} onChange={e => onChange(e.target.checked)} />
}

/* ── Section wrapper ──────────────────────────────────────────────────────── */
function Section({ title, children, delay = 0 }) {
  return (
    <CardRaised className="glass-lift" style={{
      padding: 0, overflow: 'hidden',
      animation: `slide-in-up 0.5s ease-out ${delay}s both`,
    }}>
      <div style={{
        padding: '14px 20px',
        borderBottom: '1px solid var(--glass-border)',
        background: 'linear-gradient(135deg, var(--accent-soft), transparent)',
        display: 'flex',
        alignItems: 'center',
        gap: '8px',
      }}>
        <span style={{
          fontSize: '0.7rem',
          fontWeight: 800,
          letterSpacing: '0.1em',
          textTransform: 'uppercase',
          color: 'var(--text-muted)',
        }}>
          {title}
        </span>
      </div>
      <div>{children}</div>
    </CardRaised>
  )
}

/* ── Settings row ─────────────────────────────────────────────────────────── */
function Row({ label, description, children, last }) {
  const [hovering, setHovering] = useState(false)

  return (
    <div 
      onMouseEnter={() => setHovering(true)}
      onMouseLeave={() => setHovering(false)}
      style={{
        display: 'flex', 
        alignItems: 'center', 
        justifyContent: 'space-between',
        padding: '16px 20px',
        borderBottom: last ? 'none' : '1px solid var(--surface-3)',
        gap: '16px',
        background: hovering ? 'var(--accent-soft)' : 'var(--surface)',
        transition: 'all 200ms ease',
      }}>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ 
          fontSize: '0.9rem', 
          fontWeight: 600, 
          color: 'var(--text)', 
          lineHeight: 1.3,
          letterSpacing: '-0.01em',
        }}>
          {label}
        </div>
        {description && (
          <div style={{ 
            fontSize: '0.77rem', 
            color: 'var(--text-subtle)', 
            marginTop: '4px', 
            lineHeight: 1.4,
            fontWeight: 500,
          }}>
            {description}
          </div>
        )}
      </div>
      <div style={{ flexShrink: 0, transition: 'transform 0.2s ease' }}>
        {children}
      </div>
    </div>
  )
}

/* ── System info card ─────────────────────────────────────────────────────── */
function InfoCard({ label, value, accent }) {
  const [hovering, setHovering] = useState(false)

  return (
    <div
      onMouseEnter={() => setHovering(true)}
      onMouseLeave={() => setHovering(false)}
      style={{
        background: hovering 
          ? 'linear-gradient(135deg, var(--surface), var(--surface-2))' 
          : 'linear-gradient(135deg, var(--surface-2), var(--surface-3))',
        border: `2px solid ${hovering ? 'var(--border-strong)' : 'var(--border)'}`,
        borderRadius: '10px', 
        padding: '14px 16px',
        transition: 'all 200ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        cursor: 'default',
        transform: hovering ? 'translateY(-2px)' : 'translateY(0)',
        boxShadow: hovering ? '0 6px 12px rgba(0,0,0,0.08)' : '0 2px 6px rgba(0,0,0,0.04)',
      }}>
      <div style={{
        fontSize: '0.7rem', 
        fontWeight: 700, 
        textTransform: 'uppercase',
        letterSpacing: '0.08em', 
        color: 'var(--text-subtle)', 
        marginBottom: '6px',
      }}>
        {label}
      </div>
      <div style={{
        fontSize: '1.1rem',
        fontWeight: 800,
        color: accent || 'var(--text)',
        lineHeight: 1,
        letterSpacing: '-0.01em',
      }}>
        {value ?? '—'}
      </div>
    </div>
  )
}

/* ── Phase B: Detection Model card ────────────────────────────────────────── */
function ModelCard({ backend, onToggle }) {
  const [hovering, setHovering] = useState(false)
  const speedLabel = backend.benchmark_ms >= 1000
    ? `~${(backend.benchmark_ms / 1000).toFixed(1)}s/frame`
    : `~${backend.benchmark_ms}ms/frame`
  const speedColor = backend.benchmark_ms < 150 ? 'var(--success)'
    : backend.benchmark_ms < 500 ? 'var(--warning)' : 'var(--danger)'

  return (
    <div
      onMouseEnter={() => setHovering(true)}
      onMouseLeave={() => setHovering(false)}
      style={{
        background: hovering
          ? 'linear-gradient(135deg, var(--surface), var(--surface-2))'
          : 'linear-gradient(135deg, var(--surface-2), var(--surface-3))',
        border: `2px solid ${backend.active ? 'var(--accent)' : 'var(--border)'}`,
        borderRadius: '12px', padding: '16px', transition: 'all 200ms ease',
        display: 'flex', flexDirection: 'column', gap: '10px',
      }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: '8px' }}>
        <div style={{ fontSize: '1rem', fontWeight: 800, color: 'var(--text)' }}>{backend.name}</div>
        <Toggle value={backend.active} onChange={v => onToggle(backend.key, v)} />
      </div>
      <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', lineHeight: 1.4, minHeight: '2.8em' }}>
        {backend.description}
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
        <NeuBadge text={backend.license} color="var(--secondary)" />
        <NeuBadge text={speedLabel} color={speedColor} />
      </div>
    </div>
  )
}

/* ══════════════════════════════════════════════════════════════════════════
   Settings
   ══════════════════════════════════════════════════════════════════════════ */
export default function Settings() {
  const [sysInfo,       setSysInfo]       = useState(null)
  const [hwInfo,        setHwInfo]        = useState(null)
  const [runtime,       setRuntime]       = useState(null)
  const [threshold,     setThreshold]     = useState(0.68)
  const [saved,         setSaved]         = useState(false)
  const [rtSaving,      setRtSaving]      = useState(false)
  const [rtSaved,       setRtSaved]       = useState(false)
  const [confirmMode,   setConfirmMode]   = useState(null)
  const [retInfo,       setRetInfo]       = useState(null)
  const [retStatus,     setRetStatus]     = useState(null)
  const [retPath,       setRetPath]       = useState('')
  const [retSaving,     setRetSaving]     = useState(false)
  const [retSaved,      setRetSaved]      = useState(false)
  const [confirmPurge,  setConfirmPurge]  = useState(false)
  const [purging,       setPurging]       = useState(false)
  const [purgeReport,   setPurgeReport]   = useState(null)
  const [attendanceSettings, setAttendanceSettings] = useState(null)
  const [attendanceSaving, setAttendanceSaving] = useState(false)
  const [attendanceSaved, setAttendanceSaved] = useState(false)

  const [poseSettings, setPoseSettings] = useState(null)
  const [poseSaving, setPoseSaving] = useState(false)
  const [poseSaved, setPoseSaved] = useState(false)
  const [poseEngines, setPoseEngines] = useState([])   // [{id,label}] — which pose model runs globally, for every user
  const [poseEngineSaving, setPoseEngineSaving] = useState(false)

  /* ── Data Management (Super Export / Super Import) ────────────────────── */
  const [exportBusy,   setExportBusy]   = useState(false)
  const [exportStep,   setExportStep]   = useState('')
  const [importFile,   setImportFile]   = useState(null)
  const [previewData,  setPreviewData]  = useState(null)
  const [importBusy,   setImportBusy]   = useState(false)
  const [importResult, setImportResult] = useState(null)
  const [importError,  setImportError]  = useState('')

  const EXPORT_STEPS = [
    'Collecting worker data…',
    'Collecting attendance & activity logs…',
    'Collecting settings…',
    'Packing images…',
    'Creating archive…',
  ]

  const handleSuperExport = async () => {
    if (exportBusy) return
    setExportBusy(true); setExportStep(EXPORT_STEPS[0])
    // The server builds the whole ZIP in one request — cycle through friendly
    // step messages while we wait so progress feels alive without blocking.
    let i = 0
    const stepper = setInterval(() => {
      i = Math.min(i + 1, EXPORT_STEPS.length - 1)
      setExportStep(EXPORT_STEPS[i])
    }, 900)
    try {
      const r = await fetch('/api/backup/export')
      if (!r.ok) {
        const e = await r.json().catch(() => ({}))
        throw new Error(e.detail || `Export failed (${r.status})`)
      }
      const blob = await r.blob()
      const cd  = r.headers.get('Content-Disposition') || ''
      const m   = cd.match(/filename="?([^"]+)"?/)
      const name = m ? m[1] : `PECHAAN_Backup_${new Date().toISOString().slice(0,10)}.zip`
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url; a.download = name
      document.body.appendChild(a); a.click(); a.remove()
      URL.revokeObjectURL(url)
      setExportStep('Backup complete.')
    } catch (e) {
      setExportStep(`Export failed — ${e.message}`)
    } finally {
      clearInterval(stepper)
      setTimeout(() => { setExportBusy(false); setExportStep('') }, 2200)
    }
  }

  const handleImportPick = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    setImportResult(null); setImportError(''); setPreviewData(null)
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.zip')) {
      setImportError('Please choose a PECHAAN backup .zip file.'); return
    }
    setImportFile(file)
    try {
      const fd = new FormData()
      fd.append('file', file)
      const r = await fetch('/api/backup/preview', { method: 'POST', body: fd })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail || `Preview failed (${r.status})`)
      setPreviewData(d)
    } catch (err) {
      setImportFile(null)
      setImportError(err.message)
    }
  }

  const handleImportCommit = async () => {
    if (!importFile || importBusy) return
    setImportBusy(true); setImportError('')
    try {
      const fd = new FormData()
      fd.append('file', importFile)
      const r = await fetch('/api/backup/import', { method: 'POST', body: fd })
      const d = await r.json()
      if (!r.ok) throw new Error(d.detail?.message || d.detail || `Import failed (${r.status})`)
      setImportResult(d.result || d)
      setPreviewData(null); setImportFile(null)
    } catch (err) {
      setImportError(typeof err.message === 'string' ? err.message : 'Import failed')
    } finally {
      setImportBusy(false)
    }
  }

  const loadAttendanceSettings = useCallback(async () => {
    try {
      const r = await fetch('/api/system/attendance-settings')
      if (r.ok) setAttendanceSettings(await r.json())
    } catch {}
  }, [])

  const saveAttendanceSettings = async (patch) => {
    setAttendanceSaving(true); setAttendanceSaved(false
    )
    try {
      const r = await fetch('/api/system/attendance-settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      })
      if (r.ok) {
        setAttendanceSettings(await r.json())
        setAttendanceSaved(true); setTimeout(() => setAttendanceSaved(false), 2000)
      }
    } catch {}
    setAttendanceSaving(false)
  }

  const loadPoseSettings = useCallback(async () => {
    try {
      const r = await fetch('/api/system/pose-settings')
      if (r.ok) {
        const d = await r.json()
        setPoseSettings(d)
        if (Array.isArray(d.engines)) setPoseEngines(d.engines)
      }
    } catch {}
  }, [])

  const postPoseSettings = async (body) => {
    setPoseSaving(true); setPoseSaved(false)
    try {
      const r = await fetch('/api/system/pose-settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (r.ok) {
        const d = await r.json()
        setPoseSettings(d)
        if (Array.isArray(d.engines)) setPoseEngines(d.engines)
        setPoseSaved(true); setTimeout(() => setPoseSaved(false), 2000)
      }
    } catch {}
    setPoseSaving(false)
  }
  const savePoseSettings = (enabled) => postPoseSettings({ enabled })
  const savePoseEngine = async (engine) => {
    setPoseEngineSaving(true)
    await postPoseSettings({ engine })
    setPoseEngineSaving(false)
  }

  /* ── Models — Settings → Models (on-demand downloads) ────────────────────── */
  const [models, setModels] = useState([])
  const [modelActionBusy, setModelActionBusy] = useState({})   // {id: true} while a download/delete request is in flight

  const loadModels = useCallback(async () => {
    try {
      const r = await fetch('/api/system/models')
      if (r.ok) setModels(await r.json())
    } catch {}
  }, [])

  const startModelDownload = async (id) => {
    setModelActionBusy(b => ({ ...b, [id]: true }))
    try {
      await fetch(`/api/system/models/${id}/download`, { method: 'POST' })
      await loadModels()
    } catch {}
    setModelActionBusy(b => ({ ...b, [id]: false }))
  }

  const deleteModelFile = async (id) => {
    setModelActionBusy(b => ({ ...b, [id]: true }))
    try {
      await fetch(`/api/system/models/${id}`, { method: 'DELETE' })
      await loadModels()
    } catch {}
    setModelActionBusy(b => ({ ...b, [id]: false }))
  }

  const modelsDownloading = models.some(m => m.status === 'downloading')
  useEffect(() => {
    if (!modelsDownloading) return
    const t = setInterval(loadModels, 1500)
    return () => clearInterval(t)
  }, [modelsDownloading, loadModels])

  /* ── LEVEL 16: Pipeline / Sampling / Intelligence / Compute settings ────── */
  const [pipelineSettings, setPipelineSettings] = useState(null)
  const [samplingSettings, setSamplingSettings] = useState(null)
  const [intelligenceSettings, setIntelligenceSettings] = useState(null)
  const [schedulerSettings, setSchedulerSettings] = useState(null)

  const loadPipelineSettings = useCallback(async () => {
    try {
      const r = await fetch('/api/system/pipeline-settings')
      if (r.ok) setPipelineSettings(await r.json())
    } catch {}
  }, [])
  // Re-read MediaPipe model availability once a download/delete finishes.
  const mpModelsPresent = models.filter(m => m.category === 'mediapipe').map(m => `${m.id}:${m.present}`).join(',')
  useEffect(() => { if (mpModelsPresent) loadPipelineSettings() }, [mpModelsPresent, loadPipelineSettings])
  const postPipelineSettings = async (body) => {
    try {
      const r = await fetch('/api/system/pipeline-settings', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })
      if (r.ok) setPipelineSettings(await r.json())
    } catch {}
  }

  /* ── Phase B: Detection Models (multi-backend management) ───────────────── */
  const [detectorBackends, setDetectorBackends] = useState(null)   // { backends: [...], requires_restart }
  const [newPromptInput, setNewPromptInput] = useState('')

  const loadDetectorBackends = useCallback(async () => {
    try {
      const r = await fetch('/api/system/detector-backends')
      if (r.ok) setDetectorBackends(await r.json())
    } catch {}
  }, [])

  const toggleDetectorBackend = async (key, active) => {
    if (!detectorBackends) return
    const current = detectorBackends.backends.filter(b => b.active).map(b => b.key)
    const next = active ? [...new Set([...current, key])] : current.filter(k => k !== key)
    try {
      const r = await fetch('/api/system/detector-backends', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ active_backends: next }),
      })
      if (r.ok) setDetectorBackends(await r.json())
    } catch {}
  }

  const addCustomPrompt = () => {
    const name = newPromptInput.trim().toLowerCase()
    if (!name || !pipelineSettings) return
    const current = pipelineSettings.custom_detection_prompts || []
    if (current.some(p => p.toLowerCase() === name)) { setNewPromptInput(''); return }
    postPipelineSettings({ custom_detection_prompts: [...current, name] })
    setNewPromptInput('')
  }

  const removeCustomPrompt = (name) => {
    if (!pipelineSettings) return
    const current = pipelineSettings.custom_detection_prompts || []
    postPipelineSettings({ custom_detection_prompts: current.filter(p => p !== name) })
  }

  // Bug fix: every prompt (built-in default or user-typed) used an
  // identical remove button with no way back — someone tidying up could
  // silently wipe out "wrench", "screwdriver", etc. and then wonder why
  // real footage of those tools shows zero detections. This restores the
  // exact built-in list wholesale.
  const resetPromptsToDefaults = () => {
    if (!pipelineSettings) return
    postPipelineSettings({ custom_detection_prompts: pipelineSettings.default_detection_prompts || [] })
  }

  const loadSamplingSettings = useCallback(async () => {
    try {
      const r = await fetch('/api/system/sampling-settings')
      if (r.ok) setSamplingSettings(await r.json())
    } catch {}
  }, [])
  const postSamplingSettings = async (body) => {
    try {
      const r = await fetch('/api/system/sampling-settings', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })
      if (r.ok) setSamplingSettings(await r.json())
    } catch {}
  }

  const loadIntelligenceSettings = useCallback(async () => {
    try {
      const r = await fetch('/api/system/intelligence-settings')
      if (r.ok) setIntelligenceSettings(await r.json())
    } catch {}
  }, [])
  const postIntelligenceSettings = async (body) => {
    try {
      const r = await fetch('/api/system/intelligence-settings', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })
      if (r.ok) setIntelligenceSettings(await r.json())
    } catch {}
  }

  const loadSchedulerSettings = useCallback(async () => {
    try {
      const r = await fetch('/api/system/scheduler-settings')
      if (r.ok) setSchedulerSettings(await r.json())
    } catch {}
  }, [])
  const postSchedulerSettings = async (body) => {
    try {
      const r = await fetch('/api/system/scheduler-settings', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      })
      if (r.ok) setSchedulerSettings(await r.json())
    } catch {}
  }

  function RestartBadge() {
    return (
      <span className="badge-pill" style={{
        background: 'var(--warning-soft)', border: '1px solid var(--warning)',
        color: 'var(--warning)', marginLeft: '8px', fontSize: '0.62rem',
      }}>
        restart required
      </span>
    )
  }

  const [adminFeatures, setAdminFeatures] = useState({
    persons: true, archived: true, report: true, premises: true, cameras: true, analyze: true,
  })
  const debounceRef = useRef(null)

  /* ── Retention ─────────────────────────────────────────────────────────── */
  const loadRetention = useCallback(() => {
    fetch('/retention/settings')
      .then(r => r.ok ? r.json() : null)
      .then(d => { if (d) { setRetInfo(d); setRetPath(d.export_path || '') } })
      .catch(() => {})
    fetch('/retention/status')
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setRetStatus(d))
      .catch(() => {})
  }, [])

  const saveRetention = async (days, path) => {
    setRetSaving(true); setRetSaved(false)
    try {
      const r = await fetch('/retention/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ retention_days: days, export_path: path }),
      })
      if (r.ok) {
        const d = await r.json()
        setRetInfo(d); setRetPath(d.export_path || '')
        setRetSaved(true); setTimeout(() => setRetSaved(false), 2000)
      }
    } catch {}
    setRetSaving(false)
  }

  const handleArchiveNow = async () => {
    setConfirmPurge(false); setPurging(true); setPurgeReport(null)
    try {
      // Full archive + wipe of all logs, with a verification report so the
      // round-trip (saved to ZIP, then deleted) can be confirmed on any OS.
      const r = await fetch('/retention/test-purge', { method: 'POST' })
      if (r.ok) { const d = await r.json(); setPurgeReport(d) }
    } catch {}
    setPurging(false)
    loadRetention()
  }

  /* ── Load ──────────────────────────────────────────────────────────────── */
  const loadRuntime = useCallback(() => {
    fetch('/api/system/runtime')
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setRuntime(d))
      .catch(() => {})
  }, [])

  const loadHwInfo = useCallback(() => {
    fetch('/api/system/info')
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setHwInfo(d))
      .catch(() => {})
  }, [])

  useEffect(() => {
    fetch('/config')
      .then(r => r.ok ? r.json() : null)
      .then(d => { if (d) setThreshold(d.threshold) })
      .catch(() => {})

    fetch('/stream/status')
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setSysInfo(d))
      .catch(() => {})

    fetch('/api/system/admin-features')
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setAdminFeatures(d))
      .catch(() => {})

    loadRuntime()
    loadHwInfo()
    loadRetention()
    loadAttendanceSettings()
    loadPoseSettings()
    loadPipelineSettings()
    loadDetectorBackends()
    loadSamplingSettings()
    loadIntelligenceSettings()
    loadSchedulerSettings()
    loadModels()

    // Poll lightweight runtime endpoint (no subprocess) every 5s
    const rtTimer = setInterval(loadRuntime, 5000)
    // Refresh hardware info (includes nvidia-smi / WMI) less often — every 30s
    const hwTimer = setInterval(loadHwInfo, 30000)
    return () => { clearInterval(rtTimer); clearInterval(hwTimer) }
  }, [loadRuntime, loadHwInfo, loadRetention, loadPoseSettings, loadPipelineSettings, loadDetectorBackends, loadSamplingSettings, loadIntelligenceSettings, loadSchedulerSettings, loadModels])

  /* ── Admin page access (cyberjoar controls what admins can see) ────────────── */
  const handleFeatureToggle = async (id, val) => {
    setAdminFeatures(prev => ({ ...prev, [id]: val }))   // optimistic
    try {
      const r = await fetch('/api/system/admin-features', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ [id]: val }),
      })
      if (r.ok) setAdminFeatures(await r.json())
    } catch { /* keep optimistic state on network error */ }
  }

  /* ── Runtime mode switch ───────────────────────────────────────────────── */
  const handleRuntimeMode = async (mode) => {
    setConfirmMode(null)
    setRtSaving(true); setRtSaved(false)
    try {
      const r = await fetch('/api/system/runtime', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode }),
      })
      if (r.ok) {
        const d = await r.json()
        setRuntime(d)
        setRtSaved(true)
        setTimeout(() => setRtSaved(false), 2500)
      }
    } catch {}
    setRtSaving(false)
  }

  /* ── Threshold slider ──────────────────────────────────────────────────── */
  const handleThreshold = val => {
    setThreshold(val)
    setSaved(false)
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(async () => {
      try {
        const r = await fetch('/config', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ threshold: val }),
        })
        if (r.ok) {
          setSaved(true)
          setTimeout(() => setSaved(false), 2000)
        }
      } catch {}
    }, 600)
  }

  const thresholdPct = Math.round(threshold * 100)
  const sliderFill   = ((threshold - 0.30) / (0.95 - 0.30)) * 100

  return (
    <div style={{ 
      padding: '40px 32px', 
      maxWidth: '780px', 
      margin: '0 auto',
      minHeight: '100vh',
    }}>

      <style>{`
        @keyframes slide-in-up {
          from { 
            opacity: 0; 
            transform: translateY(20px);
          }
          to { 
            opacity: 1; 
            transform: translateY(0);
          }
        }

        @keyframes rt-badge-in { 
          from { 
            opacity: 0; 
            transform: scale(0.85) translateY(-4px);
          } 
          to { 
            opacity: 1; 
            transform: scale(1) translateY(0);
          } 
        }

        @keyframes live-pulse { 
          0%, 100% { 
            opacity: 1; 
          } 
          50% { 
            opacity: 0.4; 
          } 
        }

        @keyframes saved-in {
          from {
            opacity: 0;
            transform: translateX(-8px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }

        @keyframes models-indeterminate {
          0%   { transform: translateX(-100%); }
          100% { transform: translateX(350%); }
        }

        @keyframes button-press {
          0% { transform: scale(1); }
          50% { transform: scale(0.96); }
          100% { transform: scale(1); }
        }

        input[type='range'].pehchan-slider {
          -webkit-appearance: none; 
          appearance: none;
          width: 100%; 
          height: 5px; 
          border-radius: 3px; 
          outline: none; 
          cursor: pointer;
          background: linear-gradient(
            to right,
            var(--accent) 0%, var(--accent) ${sliderFill}%,
            var(--border) ${sliderFill}%, var(--border) 100%
          );
          box-shadow: inset 0 1px 2px rgba(0,0,0,0.05);
          transition: background 0.1s linear;
        }

        input[type='range'].pehchan-slider::-webkit-slider-thumb {
          -webkit-appearance: none;
          width: 20px; 
          height: 20px; 
          border-radius: 50%;
          background: linear-gradient(135deg, var(--accent), var(--accent-strong));
          border: 3px solid #fff;
          box-shadow: 0 2px 8px color-mix(in srgb, var(--accent) 50%, transparent);
          transition: all 200ms cubic-bezier(0.34, 1.56, 0.64, 1);
          cursor: grab;
        }

        input[type='range'].pehchan-slider::-webkit-slider-thumb:hover {
          transform: scale(1.15);
          box-shadow: 0 4px 12px color-mix(in srgb, var(--accent) 60%, transparent);
        }

        input[type='range'].pehchan-slider::-webkit-slider-thumb:active {
          cursor: grabbing;
          transform: scale(1.05);
        }

        input[type='range'].pehchan-slider::-moz-range-thumb {
          width: 18px; 
          height: 18px; 
          border-radius: 50%; 
          border: 3px solid #fff;
          background: linear-gradient(135deg, var(--accent), var(--accent-strong));
          box-shadow: 0 2px 8px color-mix(in srgb, var(--accent) 50%, transparent);
          cursor: grab;
          transition: all 200ms cubic-bezier(0.34, 1.56, 0.64, 1);
        }

        input[type='range'].pehchan-slider::-moz-range-thumb:hover {
          transform: scale(1.15);
        }

        input[type='range'].pehchan-slider::-moz-range-track {
          background: transparent;
          border: none;
        }
      `}</style>

      {/* Header */}
      <div style={{ 
        marginBottom: '36px',
        animation: 'slide-in-up 0.6s ease-out',
      }}>
        <h1 style={{ 
          fontSize: '1.5rem', 
          fontWeight: 800, 
          letterSpacing: '0.08em', 
          color: 'var(--text)', 
          margin: 0,
          textTransform: 'uppercase',
        }}>
          Settings
        </h1>
        <p style={{ 
          color: 'var(--text-subtle)', 
          fontSize: '0.9rem', 
          margin: '8px 0 0',
          fontWeight: 500,
          lineHeight: 1.5,
        }}>
          Configure live feed, recognition, and view system information.
        </p>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>

        {/* ── Recognition ───────────────────────────────────────────────── */}
        <Section title="Recognition" delay={0.05}>
          <Row
            label={
              <span style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <span>Similarity Threshold</span>
                <span style={{
                  fontSize: '0.82rem', 
                  fontWeight: 800, 
                  color: 'var(--accent)',
                  background: 'linear-gradient(135deg, var(--accent-soft), var(--accent-soft))',
                  border: '2px solid var(--accent)',
                  padding: '4px 10px', 
                  borderRadius: '6px',
                  animation: saved ? 'none' : 'none',
                  transition: 'all 200ms ease',
                }}>
                  {thresholdPct}%
                </span>
                {saved && (
                  <span style={{
                    fontSize: '0.75rem', 
                    color: 'var(--success)', 
                    fontWeight: 700,
                    animation: 'saved-in 0.3s ease both',
                  }}>
                    ✓ Saved
                  </span>
                )}
              </span>
            }
            description="Higher = stricter matching, fewer false positives. Lower = more permissive. Takes effect immediately."
            last
          >
            <div style={{ width: '200px', animation: 'slide-in-up 0.5s ease-out' }}>
              <input
                type="range"
                className="pehchan-slider"
                min={0.30} 
                max={0.95} 
                step={0.01}
                value={threshold}
                onChange={e => handleThreshold(parseFloat(e.target.value))}
              />
              <div style={{ 
                display: 'flex', 
                justifyContent: 'space-between', 
                marginTop: '8px',
                fontSize: '0.7rem',
                fontWeight: 600,
                color: 'var(--border-strong)',
                letterSpacing: '0.05em',
              }}>
                <span>Loose</span>
                <span>Strict</span>
              </div>
            </div>
          </Row>
        </Section>

        {/* ── Admin Access ──────────────────────────────────────────────── */}
        <Section title="Admin Access" delay={0.08}>
          {[
            { id: 'persons',  label: 'Workers',        desc: 'Let admin accounts view & manage registered workers.' },
            { id: 'archived', label: 'Archived',      desc: 'Let admin accounts view & restore archived personnel.' },
            { id: 'report',   label: 'Attendance',    desc: 'Let admin accounts view attendance reports.' },
            { id: 'premises', label: 'Premises',      desc: 'Let admin accounts view premises analytics.' },
            { id: 'cameras',  label: 'Cameras',       desc: 'Let admin accounts add & control cameras.' },
            { id: 'analyze',  label: 'Video Analyze', desc: 'Let admin accounts run video analysis.' },
            { id: 'checkinout', label: 'Check In / Out', desc: 'Let admin accounts use the Check In / Out kiosk.' },
            { id: 'vehicle-intel', label: 'Vehicle Intelligence', desc: 'Let admin accounts run vehicle detection & tracking.' },
          ].map((p, i, arr) => (
            <Row key={p.id} label={p.label} description={p.desc} last={i === arr.length - 1}>
              <Toggle
                value={adminFeatures[p.id] !== false}
                onChange={v => handleFeatureToggle(p.id, v)}
              />
            </Row>
          ))}
        </Section>

        {/* ── Attendance ──────────────────────────────────────────────── */}
        <Section title="Attendance" delay={0.09}>
          {!attendanceSettings ? (
            <div style={{ padding: '16px 20px', fontSize: '0.85rem', color: 'var(--text-subtle)', fontWeight: 500 }}>
              Loading…
            </div>
          ) : (
            <>
              <Row
                label="Grace Period (minutes)"
                description={
                  <>
                    Minutes after start time before entry is considered late (e.g. 09:15). Applies to all.<br />
                    <span style={{color:'var(--text-subtle)',fontSize:'0.72rem'}}>
                      शुरू होने के बाद कितने मिनट तक एंट्री लेट नहीं मानी जाएगी। सभी पर लागू।
                    </span>
                  </>
                }
              >
                <NeuInput type="number" min={0} max={120}
                  value={attendanceSettings?.general?.grace_min ?? 15}
                  onChange={e => saveAttendanceSettings({ general: { grace_min: Number(e.target.value) } })}
                  style={{ width: '80px', textAlign: 'center' }}
                />
              </Row>
              <Row
                label="Late Cutoff After (minutes)"
                description={
                  <>
                    Minutes after start time to mark as late_cutoff (e.g. 10:00 = 60 min after 09:00). RED in reports.<br />
                    <span style={{color:'var(--text-subtle)',fontSize:'0.72rem'}}>
                      शुरू होने के कितने मिनट बाद एंट्री को "लेट कट-ऑफ़" माना जाए — रिपोर्ट में RED दिखेगा।
                    </span>
                  </>
                }
              >
                <NeuInput type="number" min={0} max={240}
                  value={attendanceSettings?.general?.late_cutoff_after_min ?? 60}
                  onChange={e => saveAttendanceSettings({ general: { late_cutoff_after_min: Number(e.target.value) } })}
                  style={{ width: '80px', textAlign: 'center' }}
                />
              </Row>
              <Row
                label="Entry Start Time"
                description={
                  <>
                    Work day start time (HH:MM). Used for late calculation.<br />
                    <span style={{color:'var(--text-subtle)',fontSize:'0.72rem'}}>
                      काम शुरू होने का समय (HH:MM)। लेट कैलकुलेशन के लिए उपयोग होता है।
                    </span>
                  </>
                }
              >
                <NeuInput type="text"
                  value={attendanceSettings?.general?.entry_start_time ?? '09:00'}
                  onChange={e => saveAttendanceSettings({ general: { entry_start_time: e.target.value } })}
                  style={{ width: '100px', textAlign: 'center' }}
                />
              </Row>
              <Row
                label="Late Deduction (₹)"
                description={
                  <>
                    Flat fee deducted per late entry — applies to Worker-type records only.<br />
                    <span style={{color:'var(--text-subtle)',fontSize:'0.72rem'}}>
                      लेट एंट्री पर कटने वाला फ़्लैट चार्ज (₹)। केवल Worker प्रकार के रिकॉर्ड पर लागू।
                    </span>
                  </>
                }
                last
              >
                <NeuInput type="number" min={0} max={10000}
                  value={attendanceSettings?.civilians?.deduction_amount ?? 0}
                  onChange={e => saveAttendanceSettings({ civilians: { deduction_amount: Number(e.target.value) } })}
                  style={{ width: '100px', textAlign: 'center' }}
                />
              </Row>
            </>
          )}
        </Section>

        {/* ── Public Access ─────────────────────────────────────────────── */}
        <Section title="Public Access" delay={0.095}>
          <Row
            label="Late Fee Calculator (public)"
            description={
              <>
                Show the Late Fee Calculator on Data Log to logged-out (public) users. Off = only admin/superadmin.<br />
                <span style={{ color: 'var(--text-subtle)', fontSize: '0.72rem' }}>
                  डेटा लॉग पर लेट फ़ीस कैलकुलेटर सभी (लॉग-आउट पब्लिक) को दिखाएँ। बंद = केवल एडमिन/सुपरएडमिन।
                </span>
              </>
            }
            last
          >
            <Toggle
              value={attendanceSettings?.ui?.late_fee_calc_public !== false}
              onChange={v => saveAttendanceSettings({ ui: { late_fee_calc_public: v } })}
            />
          </Row>
        </Section>

        {/* ── System ────────────────────────────────────────────────────── */}
        <Section title="System" delay={0.1}>
          <div style={{ padding: '18px 20px' }}>
            {!sysInfo ? (
              <div style={{
                fontSize: '0.85rem', 
                color: 'var(--text-subtle)', 
                textAlign: 'center',
                padding: '20px 0',
                fontWeight: 500,
              }}>
                Backend is offline — start the FastAPI server to view system info.
              </div>
            ) : (
              <div style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))',
                gap: '12px',
              }}>
                <InfoCard label="Backend" value="Online" accent="var(--success)" />
                <InfoCard label="Cameras" value={`${sysInfo.active_sources} active`} />
                <InfoCard label="FPS" value={sysInfo.fps} accent="var(--warning)" />
                <InfoCard label="Faces Now" 
                  value={sysInfo.faces_detected}
                  accent={sysInfo.faces_detected > 0 ? 'var(--accent)' : 'var(--text-subtle)'} 
                />
                <InfoCard label="GPU"
                  value={sysInfo.cuda ? 'Enabled' : 'CPU only'}
                  accent={sysInfo.cuda ? 'var(--success)' : 'var(--text-subtle)'} 
                />
              </div>
            )}

            {/* Pose Estimation Toggle */}
            {poseSettings && (
              <div style={{ marginTop: '20px', paddingTop: '20px', borderTop: '1px solid var(--surface-3)' }}>
                <Row
                  label="Body / Pose Detection"
                  description="Master switch for real-time body-pose estimation (skeleton + working/idle/smoking overlay) on ALL camera feeds. Per-camera worker; heavy models are shared. Face recognition and attendance are NOT affected."
                >
                  <Toggle
                    value={poseSettings.enabled !== false}
                    onChange={v => savePoseSettings(v)}
                  />
                  {poseSaving && <span style={{ fontSize: '0.7rem', color: 'var(--warning)', fontWeight: 600, marginLeft: '8px' }}>Saving…</span>}
                  {poseSaved && !poseSaving && <span style={{ fontSize: '0.7rem', color: 'var(--success)', fontWeight: 600, marginLeft: '8px', animation: 'saved-in 0.3s ease both' }}>✓ Saved</span>}
                </Row>
                {poseSettings.enabled && poseEngines.length > 0 && (
                  <Row
                    label="Pose Model"
                    description="Which model runs the live body-detection overlay, for every user — this is the one place it's configured, not per-session on the Live Feed page."
                  >
                    <select
                      value={poseSettings.engine || ''} disabled={poseEngineSaving}
                      onChange={e => savePoseEngine(e.target.value)}
                      style={{
                        padding: '6px 10px', borderRadius: '8px', fontSize: '0.8rem',
                        border: '1px solid var(--glass-border)', background: 'var(--surface-2)', color: 'var(--text)',
                      }}
                    >
                      {poseEngines.map(en => (
                        <option key={en.id} value={en.id}>{en.label}</option>
                      ))}
                    </select>
                    {poseEngineSaving && <span style={{ fontSize: '0.7rem', color: 'var(--warning)', fontWeight: 600, marginLeft: '8px' }}>Saving…</span>}
                  </Row>
                )}
                <Row
                  label="Smoking-pose estimate"
                  description="Flags a sustained hand-to-mouth gesture as a 'smoking' state. NOT cigarette detection — drinking / phone / eating can trigger it. Counted as neither working nor idle; for human review only."
                  last
                >
                  <Toggle
                    value={poseSettings.smoking_estimate !== false}
                    onChange={v => postPoseSettings({ smoking_estimate: v })}
                  />
                </Row>
                {poseSettings.enabled && (
                  <div style={{ marginTop: '12px', padding: '12px 16px', background: 'var(--surface-2)', borderRadius: '8px', border: '1px solid var(--border)', fontSize: '0.75rem', color: 'var(--text-subtle)', lineHeight: 1.6 }}>
                    <div style={{ fontWeight: 700, color: 'var(--text)', marginBottom: '6px' }}>Model Details:</div>
                    <div>Detector: <code style={{ fontSize: '0.7rem', background: 'var(--surface-3)', padding: '1px 4px', borderRadius: '3px' }}>{poseSettings.det_model?.split('/').pop()}</code></div>
                    <div>Pose Model: <code style={{ fontSize: '0.7rem', background: 'var(--surface-3)', padding: '1px 4px', borderRadius: '3px' }}>{poseSettings.pose_model?.split('/').pop()}</code></div>
                    <div>Interval: {poseSettings.interval}s ({Math.round(1/poseSettings.interval)} Hz) · Keypoint Threshold: {poseSettings.kpt_threshold} · Idle Grace: {poseSettings.idle_grace_seconds}s</div>
                    <div style={{ marginTop: '4px' }}>Smoking estimate: <strong>{poseSettings.smoking_estimate === false ? 'off' : 'on'}</strong> · Per-camera opt-outs: {Object.keys(poseSettings.per_camera || {}).length || 'none'}</div>
                  </div>
                )}
              </div>
            )}
          </div>
        </Section>

        {/* ── Models (on-demand downloads) ─────────────────────────────────── */}
        <Section title="Models" delay={0.11}>
          <div style={{ padding: '16px 20px' }}>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', marginBottom: '14px', lineHeight: 1.5 }}>
              Face recognition and the default pose engine ship with the app. Everything below is optional —
              download only what your deployment actually uses, to keep the install small.
            </div>
            {['pose', 'object', 'mediapipe', 'vehicle', 'reid'].map(cat => {
              const items = models.filter(m => m.category === cat)
              if (!items.length) return null
              const catLabel = { pose: 'Pose Detection', object: 'Object Detection', mediapipe: 'Hand & Holistic Landmarks (MediaPipe)', vehicle: 'Vehicle Intelligence', reid: 'Cross-Camera Re-ID' }[cat]
              return (
                <div key={cat} style={{ marginBottom: '16px' }}>
                  <div style={{ fontSize: '0.68rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-subtle)', marginBottom: '6px' }}>
                    {catLabel}
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    {items.map(m => {
                      const busy = !!modelActionBusy[m.id]
                      const downloading = m.status === 'downloading'
                      return (
                        <div key={m.id} style={{
                          display: 'flex', alignItems: 'center', gap: '12px',
                          padding: '10px 14px', borderRadius: '10px',
                          background: 'var(--surface-2)', border: '1px solid var(--border)',
                        }}>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ fontSize: '0.84rem', fontWeight: 700, color: 'var(--text)' }}>{m.label}</div>
                            <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '2px' }}>{m.description}</div>
                            {downloading && (
                              <div style={{ marginTop: '6px', height: '5px', borderRadius: '3px', background: 'var(--surface-3)', overflow: 'hidden', maxWidth: '220px' }}>
                                <div style={{
                                  height: '100%', borderRadius: '3px', background: 'var(--accent)',
                                  width: m.progress_known ? `${m.progress}%` : '40%',
                                  animation: m.progress_known ? 'none' : 'models-indeterminate 1.2s ease-in-out infinite',
                                }} />
                              </div>
                            )}
                            {m.status === 'error' && (
                              <div style={{ fontSize: '0.7rem', color: 'var(--danger)', marginTop: '3px', fontWeight: 600 }}>
                                Download failed{m.error ? `: ${m.error}` : ''}
                              </div>
                            )}
                          </div>
                          <div style={{ fontSize: '0.7rem', color: 'var(--text-subtle)', fontWeight: 600, flexShrink: 0, minWidth: '54px', textAlign: 'right' }}>
                            {m.present ? `${m.size_mb} MB` : `~${m.approx_size_mb} MB`}
                          </div>
                          {m.present ? (
                            <>
                              <span style={{
                                fontSize: '0.66rem', fontWeight: 800, padding: '3px 9px', borderRadius: '999px',
                                background: 'var(--success-soft)', color: 'var(--success)', border: '1px solid var(--success)',
                                flexShrink: 0,
                              }}>✓ Downloaded</span>
                              <button onClick={() => deleteModelFile(m.id)} disabled={busy} style={{
                                fontSize: '0.7rem', fontWeight: 700, padding: '5px 10px', borderRadius: '7px', cursor: busy ? 'default' : 'pointer',
                                background: 'var(--danger-soft)', color: 'var(--danger)', border: '1px solid var(--danger)', flexShrink: 0,
                                opacity: busy ? 0.6 : 1,
                              }}>Remove</button>
                            </>
                          ) : (
                            <button onClick={() => startModelDownload(m.id)} disabled={busy || downloading} style={{
                              fontSize: '0.7rem', fontWeight: 800, padding: '6px 12px', borderRadius: '7px',
                              cursor: (busy || downloading) ? 'default' : 'pointer',
                              background: downloading ? 'var(--surface-3)' : 'var(--accent)',
                              color: downloading ? 'var(--text-subtle)' : '#fff', border: 'none', flexShrink: 0,
                            }}>
                              {downloading ? (m.progress_known ? `${m.progress}%` : 'Downloading…') : (m.status === 'error' ? 'Retry' : '⬇ Download')}
                            </button>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </div>
              )
            })}
          </div>
        </Section>

        {/* ── Runtime Configuration ──────────────────────────────────────── */}
        <Section title="Runtime Configuration" delay={0.15}>
          <div style={{ padding: '20px' }}>

            {/* Provider mode segmented control */}
            <div style={{ marginBottom: '20px' }}>
              <div style={{
                fontSize: '0.9rem', 
                fontWeight: 700, 
                color: 'var(--text)', 
                marginBottom: '6px',
                letterSpacing: '-0.01em',
              }}>
                ONNX Execution Provider
              </div>
              <div style={{ 
                fontSize: '0.78rem', 
                color: 'var(--text-subtle)', 
                marginBottom: '14px', 
                lineHeight: 1.5,
                fontWeight: 500,
              }}>
                Controls which hardware runs the AI models. Live switch — no restart needed.
              </div>

              <div style={{ 
                display: 'flex', 
                gap: '6px', 
                background: 'var(--surface-3)', 
                borderRadius: '10px', 
                padding: '4px', 
                width: 'fit-content',
                boxShadow: '0 2px 6px rgba(0,0,0,0.05)',
              }}>
                {[
                  { id: 'auto', label: 'AUTO',  desc: 'GPU if available, else CPU' },
                  { id: 'gpu',  label: 'GPU',   desc: 'Force GPU — uses the best available provider (CUDA, DirectML, CoreML, ROCm, OpenVINO)' },
                  { id: 'cpu',  label: 'CPU',   desc: 'Always use CPU only' },
                ].map(opt => {
                  const active = runtime?.mode === opt.id
                  const disabled = opt.id === 'gpu' && !runtime?.has_gpu
                  return (
                    <button
                      key={opt.id}
                      title={opt.desc}
                      disabled={rtSaving || disabled}
                      onClick={() => setConfirmMode(opt.id)}
                      onMouseDown={e => active && (e.currentTarget.style.animation = 'button-press 0.2s ease')}
                      style={{
                        padding: '9px 26px', 
                        borderRadius: '8px', 
                        border: 'none',
                        cursor: rtSaving || disabled ? 'not-allowed' : 'pointer',
                        fontSize: '0.85rem', 
                        fontWeight: 700,
                        letterSpacing: '0.05em',
                        background: active 
                          ? 'linear-gradient(135deg, var(--accent), var(--accent-strong))' 
                          : 'transparent',
                        color: active ? '#fff' : disabled ? 'var(--border-strong)' : 'var(--text-muted)',
                        boxShadow: active 
                          ? '0 4px 12px rgba(0,0,0,0.15)' 
                          : 'none',
                        transition: 'all 200ms cubic-bezier(0.34, 1.56, 0.64, 1)',
                        opacity: disabled ? 0.5 : 1,
                        transform: active ? 'none' : 'none',
                      }}
                    >
                      {opt.label}
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Active provider badge */}
            {runtime && (
              <div style={{ 
                display: 'flex', 
                alignItems: 'center', 
                gap: '12px', 
                flexWrap: 'wrap',
                marginBottom: '16px',
                paddingBottom: '16px',
                borderBottom: '1px solid var(--surface-3)',
              }}>
                <span style={{ 
                  fontSize: '0.77rem', 
                  color: 'var(--text-subtle)',
                  fontWeight: 700,
                  textTransform: 'uppercase',
                  letterSpacing: '0.08em',
                }}>
                  Active:
                </span>
                <span style={{
                  fontSize: '0.77rem', 
                  fontWeight: 700,
                  padding: '5px 14px', 
                  borderRadius: '999px',
                  background: runtime.active_provider?.includes('GPU') 
                    ? 'var(--success-soft)'
                    : 'linear-gradient(135deg, var(--accent-soft), var(--accent-soft))',
                  color: runtime.active_provider?.includes('GPU') ? 'var(--success)' : 'var(--accent-strong)',
                  border: `2px solid ${runtime.active_provider?.includes('GPU') ? 'var(--success)' : 'var(--accent)'}`,
                  animation: 'rt-badge-in 0.4s ease-out',
                  letterSpacing: '-0.01em',
                }}>
                  {runtime.active_provider?.includes('GPU') ? 'GPU ACTIVE' : 'CPU ACTIVE'}
                </span>
                {rtSaving && (
                  <span style={{ 
                    fontSize: '0.77rem', 
                    color: 'var(--warning)',
                    fontWeight: 700,
                    animation: 'live-pulse 1s ease-in-out infinite',
                  }}>
                    Switching…
                  </span>
                )}
                {rtSaved && !rtSaving && (
                  <span style={{ 
                    fontSize: '0.77rem', 
                    color: 'var(--success)', 
                    fontWeight: 700, 
                    animation: 'saved-in 0.3s ease both' 
                  }}>
                    ✓ Switched — models reloaded
                  </span>
                )}
              </div>
            )}

            {/* Available providers */}
            {runtime?.available_providers?.length > 0 && (
              <div>
                <div style={{ 
                  fontSize: '0.7rem', 
                  fontWeight: 800, 
                  color: 'var(--text-subtle)', 
                  textTransform: 'uppercase', 
                  letterSpacing: '0.08em', 
                  marginBottom: '8px' 
                }}>
                  Available Providers
                </div>
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                   {runtime.available_providers.map(p => {
                    const isGPU = ['CUDA','Tensorrt','Dml','CoreML','ROCM','MIGraphX','OpenVINO','Xnnpack','Acl'].some(k => p.includes(k))
                    return (
                    <span key={p} style={{
                      fontSize: '0.72rem', 
                      fontWeight: 700, 
                      padding: '4px 10px', 
                      borderRadius: '6px',
                      background: isGPU 
                        ? 'var(--success-soft)'
                        : 'linear-gradient(135deg, var(--surface-3), var(--border))',
                      color: isGPU ? 'var(--success)' : 'var(--text-muted)',
                      border: `2px solid ${isGPU ? 'var(--success)' : 'var(--border-strong)'}`,
                      transition: 'all 200ms ease',
                      letterSpacing: '-0.01em',
                    }}>
                      {p.replace('ExecutionProvider', '')}
                    </span>
                    )})}
                </div>
              </div>
            )}
          </div>
        </Section>

        {/* ── LEVEL 16: Pipeline ────────────────────────────────────────── */}
        <Section title="Pipeline" delay={0.16}>
          {pipelineSettings && (
            <>
              <Row label="Hand/Object Detection (100DOH)" description="Detects hand-to-object contact. Takes effect immediately.">
                <Toggle value={pipelineSettings.hand_object_enabled} onChange={v => postPipelineSettings({ hand_object_enabled: v })} />
              </Row>
              <Row label="Hand Landmarks (MediaPipe)" description={`21-point hand tracking with left/right labels, in Live Feed and Analyse Video. Runs offline.${pipelineSettings.mp_hand_available === false ? ' Download the model under Models above first.' : ''}`}>
                <Toggle value={!!pipelineSettings.mp_hand_enabled} onChange={v => postPipelineSettings({ mp_hand_enabled: v })} />
              </Row>
              <Row label="Holistic Landmarks (MediaPipe)" description={`Body pose, face mesh and both hands for one person, in Live Feed and Analyse Video. Runs offline.${pipelineSettings.mp_holistic_available === false ? ' Download the model under Models above first.' : ''}`}>
                <Toggle value={!!pipelineSettings.mp_holistic_enabled} onChange={v => postPipelineSettings({ mp_holistic_enabled: v })} />
              </Row>
              <Row label="Industrial Object Detection" description="Full-frame object detector (tools, workpieces, etc). Takes effect immediately.">
                <Toggle value={pipelineSettings.object_detector_enabled} onChange={v => postPipelineSettings({ object_detector_enabled: v })} />
              </Row>
              <Row label="Cross-Camera Re-ID" description="Appearance-based worker handoff between overlapping cameras. Takes effect immediately.">
                <Toggle value={pipelineSettings.reid_enabled} onChange={v => postPipelineSettings({ reid_enabled: v })} />
              </Row>
              <Row label="Named-Object Re-Identification" description="Match detected objects against objects you've named (generic appearance similarity — approximate for near-identical objects). Takes effect immediately." last>
                <Toggle value={pipelineSettings.object_naming_enabled} onChange={v => postPipelineSettings({ object_naming_enabled: v })} />
              </Row>
            </>
          )}
        </Section>

        {/* ── Phase B: Detection Models ─────────────────────────────────── */}
        <Section title="Detection Models" delay={0.162}>
          <div style={{ padding: '16px 20px' }}>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', marginBottom: '14px', lineHeight: 1.4 }}>
              Open-vocabulary tool detectors — any combination can be marked active, no restart
              needed. Faster models cost less per frame; slower ones can catch more unusual
              phrasing. Grounding DINO is far slower than the other two (see speed badges) — a good
              fit for offline video analysis, not necessarily for a live camera feed.
            </div>
            {pipelineSettings && (
              <div style={{
                display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '16px',
                padding: '10px 14px', marginBottom: '14px', borderRadius: '10px', background: 'var(--surface-2)',
              }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: '0.85rem', fontWeight: 600 }}>Also Detect Common Objects</div>
                  <div style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', lineHeight: 1.4, marginTop: '2px' }}>
                    Adds ~80 everyday objects (phone, chair, cup, laptop, bottle, etc) alongside your
                    tool list above, on every active model. Off by default — Grounding DINO re-encodes
                    prompts on every frame, so a longer list slows it down further; the faster models
                    barely notice. Takes effect immediately.
                  </div>
                </div>
                <Toggle value={pipelineSettings.general_objects_enabled} onChange={v => postPipelineSettings({ general_objects_enabled: v })} />
              </div>
            )}
            {detectorBackends ? (
              <div style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))',
                gap: '12px',
              }}>
                {detectorBackends.backends.map(b => (
                  <ModelCard key={b.key} backend={b} onToggle={toggleDetectorBackend} />
                ))}
              </div>
            ) : (
              <div style={{ fontSize: '0.85rem', color: 'var(--text-subtle)', textAlign: 'center', padding: '10px 0' }}>
                Loading…
              </div>
            )}
          </div>
        </Section>

        {/* ── Phase B: Custom Detection Prompts ─────────────────────────── */}
        <Section title="Custom Detection Prompts" delay={0.163}>
          <div style={{ padding: '16px 20px' }}>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', marginBottom: '14px', lineHeight: 1.4 }}>
              The shared vocabulary every active detection model looks for. Add any tool name —
              it doesn't need to have been detected before. <b>Removing a default tool (shown in a
              muted color below) means it stops being detected</b> — use Reset if you remove one by
              mistake. Changes take effect immediately.
            </div>
            <div style={{ display: 'flex', gap: '8px', marginBottom: '14px' }}>
              <NeuInput
                type="text" placeholder="Type a tool name (e.g. pipe wrench) and press Enter"
                value={newPromptInput} onChange={e => setNewPromptInput(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addCustomPrompt() } }}
                style={{ flex: 1 }}
              />
              <Button3D onClick={addCustomPrompt} disabled={!newPromptInput.trim()} blue>+ Add</Button3D>
              <Button3D onClick={resetPromptsToDefaults} title="Restore the built-in tool list">Reset</Button3D>
            </div>
            {pipelineSettings && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                {(pipelineSettings.custom_detection_prompts || []).map(p => {
                  const isDefault = (pipelineSettings.default_detection_prompts || []).includes(p)
                  return (
                    <NeuBadge
                      key={p} text={`${p}  ×`}
                      color={isDefault ? 'var(--text-subtle)' : 'var(--accent)'}
                      onClick={() => removeCustomPrompt(p)}
                    />
                  )
                })}
                {(pipelineSettings.custom_detection_prompts || []).length === 0 && (
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)' }}>No custom prompts yet.</div>
                )}
              </div>
            )}
          </div>
        </Section>

        {/* ── LEVEL 16: Sampling ────────────────────────────────────────── */}
        <Section title="Sampling" delay={0.165}>
          {samplingSettings && (
            <>
              <Row label="Hand/Object Interval (s)" description="Seconds between 100DOH calls per camera. Takes effect immediately.">
                <NeuInput type="number" min={0.1} step={0.1}
                  value={samplingSettings.hand_object_interval}
                  onChange={e => postSamplingSettings({ hand_object_interval: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label="Object Detector Interval (s)" description="Seconds between full-frame object-detector calls. Takes effect immediately.">
                <NeuInput type="number" min={0.1} step={0.1}
                  value={samplingSettings.object_detector_interval}
                  onChange={e => postSamplingSettings({ object_detector_interval: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label="Re-ID Interval (s)" description="Seconds between re-embedding the same worker in a handoff zone. Takes effect immediately.">
                <NeuInput type="number" min={0.1} step={0.1}
                  value={samplingSettings.reid_interval}
                  onChange={e => postSamplingSettings({ reid_interval: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label="Named-Object Interval (s)" description="Seconds between re-matching a detected object against named objects. Takes effect immediately.">
                <NeuInput type="number" min={0.1} step={0.1}
                  value={samplingSettings.object_naming_interval}
                  onChange={e => postSamplingSettings({ object_naming_interval: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label="Object Detection Confidence" description="Lower this if everyday objects (phone, bottle, tool) aren't showing up — they often score lower than a person with the lightweight default model. Takes effect immediately." last>
                <NeuInput type="number" min={0.05} max={0.95} step={0.05}
                  value={samplingSettings.object_detector_confidence}
                  onChange={e => postSamplingSettings({ object_detector_confidence: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
            </>
          )}
        </Section>

        {/* ── LEVEL 16: Intelligence ────────────────────────────────────── */}
        <Section title="Intelligence" delay={0.17}>
          {intelligenceSettings && (
            <>
              <Row label="Handoff Minimum Confidence" description="Below this combined-evidence score, a cross-camera handoff is rejected. Takes effect immediately.">
                <NeuInput type="number" min={0} max={1} step={0.05}
                  value={intelligenceSettings.handoff_min_confidence.value}
                  onChange={e => postIntelligenceSettings({ handoff_min_confidence: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label={<span>Contact Minimum Duration (s)<RestartBadge /></span>} description="Shorter hand/object contacts are discarded as noise.">
                <NeuInput type="number" min={0} step={0.1}
                  value={intelligenceSettings.contact_min_event_seconds.value}
                  onChange={e => postIntelligenceSettings({ contact_min_event_seconds: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label={<span>Contact Merge Gap (s)<RestartBadge /></span>} description="Contacts this close together are merged into one interval.">
                <NeuInput type="number" min={0} step={0.1}
                  value={intelligenceSettings.contact_merge_gap_seconds.value}
                  onChange={e => postIntelligenceSettings({ contact_merge_gap_seconds: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label={<span>Minimum Segment Duration (s)<RestartBadge /></span>} description="A candidate factory-state must persist this long before it's confirmed — avoids flicker.">
                <NeuInput type="number" min={0} step={0.5}
                  value={intelligenceSettings.factory_state_min_segment_seconds.value}
                  onChange={e => postIntelligenceSettings({ factory_state_min_segment_seconds: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label={<span>Unknown Grace Period (s)<RestartBadge /></span>} description="How long a missing signal is tolerated before a worker's state degrades to Unknown.">
                <NeuInput type="number" min={0} step={0.5}
                  value={intelligenceSettings.factory_state_unknown_grace_seconds.value}
                  onChange={e => postIntelligenceSettings({ factory_state_unknown_grace_seconds: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
              <Row label={<span>Factory-State Confidence Floor<RestartBadge /></span>} description="Readings below this confidence are ignored rather than acted on." last>
                <NeuInput type="number" min={0} max={1} step={0.05}
                  value={intelligenceSettings.factory_state_min_confidence.value}
                  onChange={e => postIntelligenceSettings({ factory_state_min_confidence: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
            </>
          )}
        </Section>

        {/* ── LEVEL 16: Compute — Resource Scheduler ──────────────────────── */}
        <Section title="Compute — Resource Scheduler" delay={0.175}>
          {schedulerSettings && (
            <>
              <Row label="CPU Elevated / Severe (%)" description="Above 'elevated', optional-tier work (object detector, Re-ID) pauses. Above 'severe', important-tier work (100DOH) pauses too. Takes effect immediately.">
                <div style={{ display: 'flex', gap: '8px' }}>
                  <NeuInput type="number" min={0} max={100}
                    value={schedulerSettings.cpu_elevated_threshold}
                    onChange={e => postSchedulerSettings({ cpu_elevated_threshold: Number(e.target.value) })}
                    style={{ width: '70px', textAlign: 'center' }} />
                  <NeuInput type="number" min={0} max={100}
                    value={schedulerSettings.cpu_severe_threshold}
                    onChange={e => postSchedulerSettings({ cpu_severe_threshold: Number(e.target.value) })}
                    style={{ width: '70px', textAlign: 'center' }} />
                </div>
              </Row>
              <Row label="RAM Elevated / Severe (%)" description="Same tiering, based on system memory usage. Takes effect immediately.">
                <div style={{ display: 'flex', gap: '8px' }}>
                  <NeuInput type="number" min={0} max={100}
                    value={schedulerSettings.ram_elevated_threshold}
                    onChange={e => postSchedulerSettings({ ram_elevated_threshold: Number(e.target.value) })}
                    style={{ width: '70px', textAlign: 'center' }} />
                  <NeuInput type="number" min={0} max={100}
                    value={schedulerSettings.ram_severe_threshold}
                    onChange={e => postSchedulerSettings({ ram_severe_threshold: Number(e.target.value) })}
                    style={{ width: '70px', textAlign: 'center' }} />
                </div>
              </Row>
              <Row label="GPU Elevated / Severe (0-1)" description="Same tiering, based on GPU memory usage ratio (MPS/CUDA). Takes effect immediately.">
                <div style={{ display: 'flex', gap: '8px' }}>
                  <NeuInput type="number" min={0} max={1} step={0.05}
                    value={schedulerSettings.gpu_elevated_threshold}
                    onChange={e => postSchedulerSettings({ gpu_elevated_threshold: Number(e.target.value) })}
                    style={{ width: '70px', textAlign: 'center' }} />
                  <NeuInput type="number" min={0} max={1} step={0.05}
                    value={schedulerSettings.gpu_severe_threshold}
                    onChange={e => postSchedulerSettings({ gpu_severe_threshold: Number(e.target.value) })}
                    style={{ width: '70px', textAlign: 'center' }} />
                </div>
              </Row>
              <Row label="Cooldown (s)" description="Once a tier is paused under pressure, it stays paused for at least this long — avoids rapid flapping. Takes effect immediately." last>
                <NeuInput type="number" min={0} step={0.5}
                  value={schedulerSettings.cooldown_seconds}
                  onChange={e => postSchedulerSettings({ cooldown_seconds: Number(e.target.value) })}
                  style={{ width: '80px', textAlign: 'center' }} />
              </Row>
            </>
          )}
        </Section>

        {/* ── Data Retention ────────────────────────────────────────────── */}
        <Section title="Data Retention" delay={0.18}>
          {retInfo?.warning_level && retInfo.warning_level !== 'none' && (
            <div style={{
              margin: '14px 20px 0',
              padding: '10px 14px',
              borderRadius: '8px',
              fontSize: '0.8rem',
              fontWeight: 600,
              lineHeight: 1.4,
              background: retInfo.warning_level === 'day' ? 'rgba(239,68,68,0.12)' : 'rgba(245,158,11,0.12)',
              border: `1px solid ${retInfo.warning_level === 'day' ? 'var(--danger)' : 'var(--warning)'}`,
              color: retInfo.warning_level === 'day' ? 'var(--danger)' : 'var(--warning)',
            }}>
              {retInfo.warning_level === 'day'
                ? `⚠ All ${retInfo.eligible_rows} detection log(s) will be archived & purged within 24 hours.`
                : `⚠ All ${retInfo.eligible_rows} detection log(s) are scheduled for archive & purge within 7 days.`}
            </div>
          )}

          <Row
            label="Purge cycle"
            description="How often all detection logs + snapshots are archived to a ZIP and cleared. Before deletion, attendance and personnel reports (CSV/Excel/PDF) are auto-generated and saved in the export folder. Face embeddings are never removed. Range 40 days – 6 months; changing this resets the next purge date."
          >
            <select
              value={retInfo?.retention_days ?? 90}
              onChange={e => saveRetention(Number(e.target.value), retPath)}
              style={{
                padding: '8px 12px', borderRadius: '8px',
                border: '2px solid var(--border)', background: 'var(--surface)',
                color: 'var(--text)', fontSize: '0.85rem', fontWeight: 600,
                cursor: 'pointer', outline: 'none',
              }}
            >
              {[40, 60, 90, 120, 180].map(d => (
                <option key={d} value={d}>{d} days{d === 180 ? ' (6 months)' : ''}</option>
              ))}
            </select>
          </Row>

          <Row
            label="Export folder"
            description="Where archive ZIPs are saved. Created automatically on any OS (recreated if deleted)."
          >
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
              <input
                type="text"
                value={retPath}
                onChange={e => setRetPath(e.target.value)}
                placeholder="Downloads/PEHCHAAN"
                style={{
                  width: '230px', padding: '8px 12px', borderRadius: '8px',
                  border: '2px solid var(--border)', background: 'var(--surface)',
                  color: 'var(--text)', fontSize: '0.82rem', outline: 'none',
                }}
              />
              <button
                onClick={() => saveRetention(retInfo?.retention_days ?? 90, retPath)}
                disabled={retSaving}
                style={{ ...btnConfirmSm, padding: '8px 14px', opacity: retSaving ? 0.6 : 1 }}
              >
                {retSaving ? 'Saving…' : retSaved ? 'Saved ✓' : 'Save'}
              </button>
            </div>
          </Row>

          <Row
            label="Next scheduled purge"
            description={retStatus?.last_run
              ? `Last run: ${new Date(retStatus.last_run).toLocaleString()} — ${retStatus.rows_deleted} row(s), ${((retStatus.size_bytes || 0) / 1024).toFixed(1)} KB${retStatus.archive_dir ? ` → ${retStatus.archive_dir}` : retStatus.archive_file ? ` → ${retStatus.archive_file}` : ''}${retStatus.reports?.length ? ` · reports: ${retStatus.reports.join(', ')}` : ''}`
              : 'No archive has run yet.'}
          >
            <span style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--text)' }}>
              {retInfo?.next_purge ? new Date(retInfo.next_purge).toLocaleDateString() : '—'}
              {retInfo?.days_until_purge != null && (
                <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>
                  {' '}({retInfo.days_until_purge <= 0 ? 'due' : `in ${retInfo.days_until_purge} day(s)`})
                </span>
              )}
            </span>
          </Row>

          <Row
            label="Archive & purge now"
            description={`Archives all ${retInfo?.eligible_rows ?? 0} detection log(s) to a ZIP, then deletes them — also verifies the round-trip works.`}
            last
          >
            <button
              onClick={() => setConfirmPurge(true)}
              disabled={purging}
              style={{ ...btnConfirmSm, padding: '10px 16px', opacity: purging ? 0.6 : 1 }}
            >
              {purging ? 'Archiving…' : 'Archive & Purge Now'}
            </button>
          </Row>

          {purgeReport && (
            <div style={{
              margin: '0 20px 18px',
              padding: '12px 16px',
              borderRadius: '8px',
              fontSize: '0.8rem',
              lineHeight: 1.6,
              background: purgeReport.ok ? 'rgba(34,197,94,0.10)' : 'rgba(239,68,68,0.10)',
              border: `1px solid ${purgeReport.ok ? 'var(--success)' : 'var(--danger)'}`,
              color: 'var(--text)',
            }}>
              <div style={{ fontWeight: 800, marginBottom: 6 }}>
                {purgeReport.ok ? '✓ Archive & purge verified' : '✕ Verification failed — check below'}
              </div>
              <div>Logs before: <strong>{purgeReport.rows_before}</strong> → after: <strong>{purgeReport.rows_after}</strong> (deleted {purgeReport.rows_deleted})</div>
              <div>ZIP created: <strong>{purgeReport.zip_exists ? 'yes' : 'no'}</strong>{purgeReport.zip_path ? ` → ${purgeReport.zip_path}` : ''}</div>
              <div>CSV in ZIP: <strong>{purgeReport.csv_present ? 'yes' : 'no'}</strong> · Snapshots in ZIP: <strong>{purgeReport.snapshot_count}</strong> · Size: <strong>{((purgeReport.size_bytes || 0) / 1024).toFixed(1)} KB</strong></div>
            </div>
          )}
        </Section>

        {/* ── Data Management (Super Export / Super Import) ──────────────── */}
        <Section title="Data Management" delay={0.19}>
          <div style={{ padding: '18px 20px', display: 'flex', flexDirection: 'column', gap: '16px' }}>

            {/* Super Export card */}
            <div className="glass-inset glass-lift" style={{ padding: '16px', display: 'flex', gap: '14px', alignItems: 'flex-start' }}>
              <span style={{
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                width: 42, height: 42, borderRadius: 12, flexShrink: 0,
                background: 'var(--accent-soft)', color: 'var(--accent)', fontSize: '1.2rem',
              }}>
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
              </span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 700, fontSize: '0.92rem', marginBottom: '3px' }}>Super Export</div>
                <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', lineHeight: 1.55 }}>
                  Download one .zip with everything restorable: workers, face embeddings,
                  attendance &amp; activity logs, camera configuration, system settings and
                  snapshots. Secrets (.env keys, passwords, tokens) are never included.
                  Importing it on another machine merges without deleting anything there.
                </div>
                {exportBusy && (
                  <div style={{ marginTop: '10px', fontSize: '0.78rem', fontWeight: 600, color: 'var(--accent)', display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span style={{ width: 12, height: 12, border: '2px solid var(--accent-ring)', borderTopColor: 'var(--accent)', borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} />
                    {exportStep}
                  </div>
                )}
              </div>
              <button onClick={handleSuperExport} disabled={exportBusy} style={{ ...btnConfirmSm, flexShrink: 0, opacity: exportBusy ? 0.6 : 1 }}>
                {exportBusy ? 'Exporting…' : 'Export Backup'}
              </button>
            </div>

            {/* Super Import card */}
            <div className="glass-inset glass-lift" style={{ padding: '16px', display: 'flex', gap: '14px', alignItems: 'flex-start' }}>
              <span style={{
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                width: 42, height: 42, borderRadius: 12, flexShrink: 0,
                background: 'var(--secondary-soft)', color: 'var(--secondary)', fontSize: '1.2rem',
              }}>
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
              </span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontWeight: 700, fontSize: '0.92rem', marginBottom: '3px' }}>Super Import</div>
                <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', lineHeight: 1.55 }}>
                  Restore a backup archive. Merge is non-destructive: existing workers are
                  kept and enriched with missing fields from the backup; new workers are
                  added; duplicates are detected by PEHCHAAN ID / ID numbers / phone.
                  You'll see a preview before anything is written.
                </div>
                <label style={{ ...btnGhostSm, display: 'inline-flex', marginTop: '12px', cursor: importBusy ? 'wait' : 'pointer', opacity: importBusy ? 0.6 : 1 }}>
                  {importBusy ? 'Importing…' : 'Choose Backup File…'}
                  <input type="file" accept=".zip" style={{ display: 'none' }} onChange={handleImportPick} disabled={importBusy} />
                </label>
                {!importBusy && previewData && (
                  <div style={{ fontSize: '0.75rem', color: 'var(--success)', fontWeight: 600, marginTop: '8px' }}>
                    Archive validated — review the preview to continue.
                  </div>
                )}
              </div>
            </div>

            {/* Import result summary */}
            {importResult && (
              <div style={{ padding: '12px 16px', borderRadius: '9px', fontSize: '0.8rem', lineHeight: 1.65, background: 'var(--success-soft)', border: '1px solid var(--success)' }}>
                <div style={{ fontWeight: 800, marginBottom: 4 }}>✓ Import complete — no existing data was deleted</div>
                <div>Workers: <strong>{importResult.workers_added ?? 0} added</strong>, <strong>{importResult.workers_updated ?? 0} merged</strong>, <strong>{importResult.workers_skipped ?? 0} unchanged</strong></div>
                <div>Embeddings: <strong>{importResult.embeddings_added ?? 0}</strong> · Attendance logs: <strong>{importResult.attendance_imported ?? 0}</strong> · Activity logs: <strong>{importResult.activity_imported ?? 0}</strong></div>
                <div>History entries: <strong>{importResult.history_imported ?? 0}</strong> · Roles: <strong>{importResult.worker_roles_imported ?? 0}</strong> · Images: <strong>{importResult.images_imported ?? 0}</strong></div>
                {(importResult.warnings?.length > 0) && (
                  <div style={{ marginTop: 6, color: 'var(--warning)' }}>{importResult.warnings.length} warning(s): {importResult.warnings.slice(0, 3).join(' · ')}{importResult.warnings.length > 3 ? ' …' : ''}</div>
                )}
              </div>
            )}

            {importError && (
              <div style={{ padding: '12px 16px', borderRadius: '9px', fontSize: '0.8rem', lineHeight: 1.6, background: 'var(--danger-soft)', border: '1px solid var(--danger)', color: 'var(--danger)', fontWeight: 600 }}>
                ✕ {importError}
              </div>
            )}
          </div>
        </Section>

        {/* ── System & Process Logs (PM2 & Auto-Download) ───────────────── */}
        <Section title="System & Process Logs (PM2 / Auto-Download)" delay={0.18}>
          <div style={{ padding: '18px 20px' }}>
            <SystemLogManager />
          </div>
        </Section>

        {/* ── Hardware Info ──────────────────────────────────────────────── */}
        <Section title="Hardware" delay={0.2}>
          <div style={{ padding: '18px 20px' }}>
            {!hwInfo ? (
              <div style={{ 
                display: 'flex', 
                flexDirection: 'column', 
                alignItems: 'center', 
                gap: '12px', 
                padding: '20px 0',
              }}>
                <div style={{ 
                  fontSize: '0.85rem', 
                  color: 'var(--text-subtle)', 
                  textAlign: 'center',
                  fontWeight: 500,
                }}>
                  {sysInfo
                    ? 'Hardware info endpoint not available — restart the backend to load new system APIs.'
                    : 'Backend is offline — start the FastAPI server to view hardware info.'}
                </div>
                {sysInfo && (
                  <button
                    onClick={loadHwInfo}
                    style={{
                      background: 'linear-gradient(135deg, var(--surface-3), var(--border))',
                      border: '2px solid var(--border)', 
                      color: 'var(--text-muted)',
                      padding: '8px 18px', 
                      borderRadius: '8px', 
                      cursor: 'pointer',
                      fontSize: '0.8rem', 
                      fontWeight: 700,
                      transition: 'all 200ms ease',
                      letterSpacing: '-0.01em',
                    }}
                    onMouseEnter={e => {
                      e.currentTarget.style.boxShadow = '0 4px 12px rgba(0,0,0,0.1)'
                      e.currentTarget.style.transform = 'translateY(-2px)'
                    }}
                    onMouseLeave={e => {
                      e.currentTarget.style.boxShadow = 'none'
                      e.currentTarget.style.transform = 'translateY(0)'
                    }}
                  >
                    Retry
                  </button>
                )}
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                <div style={{ 
                  display: 'grid', 
                  gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', 
                  gap: '12px' 
                }}>
                  <InfoCard label="CPU Cores" value={`${hwInfo.cpu_cores} threads`} accent="var(--secondary)" />
                  <InfoCard label="RAM Total" value={hwInfo.ram_total ?? '—'} />
                  <InfoCard label="RAM Used" 
                    value={hwInfo.ram_used ? `${hwInfo.ram_used} (${hwInfo.ram_pct}%)` : '—'}
                    accent={hwInfo.ram_pct > 85 ? 'var(--danger)' : hwInfo.ram_pct > 70 ? 'var(--warning)' : 'var(--success)'} 
                  />
                  <InfoCard label="OS" value={hwInfo.os ?? '—'} />
                  <InfoCard label="Python" value={hwInfo.python ?? '—'} />
                </div>

                {hwInfo.gpu ? (
                  <div style={{ paddingTop: '8px' }}>
                    <div style={{ 
                      display: 'flex', 
                      alignItems: 'center', 
                      gap: '10px', 
                      marginBottom: '12px', 
                      flexWrap: 'wrap' 
                    }}>
                      <span style={{ 
                        fontSize: '0.7rem', 
                        fontWeight: 800, 
                        color: 'var(--text-subtle)', 
                        textTransform: 'uppercase', 
                        letterSpacing: '0.08em' 
                      }}>
                        GPU
                      </span>

                      {/* Models-on-GPU indicator */}
                      {hwInfo.gpu.mem_used_mb != null && (
                        <span style={{
                          display: 'flex', 
                          alignItems: 'center', 
                          gap: '6px',
                          fontSize: '0.72rem', 
                          fontWeight: 700,
                          padding: '4px 12px', 
                          borderRadius: '999px',
                          background: hwInfo.gpu.mem_used_mb > 200 
                            ? 'var(--success-soft)'
                            : 'linear-gradient(135deg, var(--surface-3), var(--border))',
                          color: hwInfo.gpu.mem_used_mb > 200 ? 'var(--success)' : 'var(--text-subtle)',
                          border: `2px solid ${hwInfo.gpu.mem_used_mb > 200 ? 'var(--success)' : 'var(--border-strong)'}`,
                          animation: hwInfo.gpu.mem_used_mb > 200 ? 'rt-badge-in 0.4s ease-out' : 'none',
                          letterSpacing: '-0.01em',
                        }}>
                          <span style={{
                            width: '6px', 
                            height: '6px', 
                            borderRadius: '50%', 
                            display: 'inline-block',
                            background: hwInfo.gpu.mem_used_mb > 200 ? 'var(--success)' : 'var(--text-subtle)',
                            animation: hwInfo.gpu.mem_used_mb > 200 
                              ? 'live-pulse 2s ease-in-out infinite' 
                              : 'none',
                          }} />
                          {hwInfo.gpu.mem_used_mb > 200 
                            ? `✓ Models on GPU (${hwInfo.gpu.mem_used_mb} MB)` 
                            : 'Models not on GPU'}
                        </span>
                      )}

                      {/* Compute-activity indicator */}
                      {hwInfo.gpu.util_pct != null && (
                        <span style={{
                          display: 'flex', 
                          alignItems: 'center', 
                          gap: '6px',
                          fontSize: '0.72rem', 
                          fontWeight: 700,
                          padding: '4px 12px', 
                          borderRadius: '999px',
                          background: hwInfo.gpu.util_pct > 5
                            ? 'rgba(139, 92, 246, 0.15)'
                            : 'linear-gradient(135deg, var(--surface-3), var(--border))',
                          color: hwInfo.gpu.util_pct > 5 ? 'var(--secondary)' : 'var(--text-subtle)',
                          border: `2px solid ${hwInfo.gpu.util_pct > 5 ? 'var(--secondary)' : 'var(--border-strong)'}`,
                          animation: hwInfo.gpu.util_pct > 5 ? 'rt-badge-in 0.4s ease-out' : 'none',
                          letterSpacing: '-0.01em',
                        }}>
                          <span style={{
                            width: '6px', 
                            height: '6px', 
                            borderRadius: '50%', 
                            display: 'inline-block',
                            background: hwInfo.gpu.util_pct > 5 ? 'var(--secondary)' : 'var(--text-subtle)',
                            animation: hwInfo.gpu.util_pct > 5 
                              ? 'live-pulse 0.8s ease-in-out infinite' 
                              : 'none',
                          }} />
                          {hwInfo.gpu.util_pct > 5 
                            ? `Inferencing ${hwInfo.gpu.util_pct}%` 
                            : `Idle ${hwInfo.gpu.util_pct}%`}
                        </span>
                      )}
                      <span style={{ 
                        fontSize: '0.65rem', 
                        color: 'var(--border-strong)',
                        fontWeight: 600,
                      }}>
                        updates every 3s
                      </span>
                    </div>

                    <div style={{ 
                      display: 'grid', 
                      gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', 
                      gap: '12px',
                      marginBottom: '14px',
                    }}>
                      <InfoCard label="GPU Model" value={hwInfo.gpu.name} accent="var(--success)" />
                      {hwInfo.gpu.mem_total_mb != null && (
                        <InfoCard 
                          label="VRAM Total" 
                          value={`${Math.round(hwInfo.gpu.mem_total_mb / 1024)} GB`} 
                          accent="var(--accent)"
                        />
                      )}
                      {hwInfo.gpu.mem_used_mb != null && (
                        <InfoCard
                          label="VRAM Used"
                          value={`${hwInfo.gpu.mem_used_mb} MB`}
                          accent={
                            hwInfo.gpu.mem_used_mb > 1800 ? 'var(--warning)'
                            : hwInfo.gpu.mem_used_mb > 200 ? 'var(--success)'
                            : 'var(--text-subtle)'
                          }
                        />
                      )}
                      {hwInfo.gpu.temp_c != null && (
                        <InfoCard 
                          label="GPU Temp" 
                          value={`${hwInfo.gpu.temp_c}°C`}
                          accent={hwInfo.gpu.temp_c > 80 ? 'var(--danger)' : hwInfo.gpu.temp_c > 65 ? 'var(--warning)' : 'var(--success)'} 
                        />
                      )}
                      {hwInfo.gpu.util_pct != null && (
                        <InfoCard 
                          label="GPU Util"
                          value={`${hwInfo.gpu.util_pct}%`}
                          accent={hwInfo.gpu.util_pct > 5 ? 'var(--secondary)' : 'var(--text-subtle)'} 
                        />
                      )}
                    </div>

                    {/* Contextual hints */}
                    {runtime?.active_provider?.includes('CPU') && (
                      <div style={{
                        padding: '10px 14px', 
                        borderRadius: '9px',
                        background: 'linear-gradient(135deg, var(--warning-soft), var(--surface-2))',
                        border: '2px solid var(--warning)',
                        fontSize: '0.78rem', 
                        color: 'var(--warning)', 
                        lineHeight: 1.6,
                        fontWeight: 500,
                        animation: 'slide-in-up 0.5s ease-out',
                      }}>
                        You are in <strong>CPU mode</strong>. VRAM Used will stay near 0 MB and GPU Util will stay 0%. Switch to <strong>GPU</strong> or <strong>AUTO</strong> above.
                      </div>
                    )}
                    {runtime?.active_provider?.includes('GPU') && hwInfo.gpu?.mem_used_mb != null && hwInfo.gpu.mem_used_mb < 100 && (
                      <div style={{
                        padding: '10px 14px', 
                        borderRadius: '9px',
                        background: 'linear-gradient(135deg, var(--accent-soft), var(--accent-soft))',
                        border: '2px solid var(--info-soft)',
                        fontSize: '0.78rem', 
                        color: 'var(--info)', 
                        lineHeight: 1.6,
                        fontWeight: 500,
                        animation: 'slide-in-up 0.5s ease-out',
                      }}>
                        GPU mode is active but VRAM is low ({hwInfo.gpu.mem_used_mb} MB). Models are still loading — wait a few seconds.
                      </div>
                    )}
                    {runtime?.active_provider?.includes('GPU') && hwInfo.gpu?.mem_used_mb > 200 && hwInfo.gpu.util_pct === 0 && (
                      <div style={{
                        padding: '10px 14px', 
                        borderRadius: '9px',
                        background: 'var(--success-soft)',
                        border: '2px solid var(--success)',
                        fontSize: '0.78rem',
                        color: 'var(--success)',
                        lineHeight: 1.6,
                        fontWeight: 500,
                        animation: 'slide-in-up 0.5s ease-out',
                      }}>
                        ✓ <strong>GPU confirmed active:</strong> {hwInfo.gpu.mem_used_mb} MB VRAM in use — models are running on your GPU.
                      </div>
                    )}
                  </div>
                ) : (
                  <div style={{ 
                    fontSize: '0.82rem', 
                    color: 'var(--text-subtle)', 
                    background: 'linear-gradient(135deg, var(--surface-2), var(--surface-3))',
                    border: '2px solid var(--border)',
                    borderRadius: '9px',
                    padding: '12px 16px',
                    fontWeight: 500,
                    display: 'flex', 
                    alignItems: 'center', 
                    gap: '8px' 
                  }}>
                    <span>No GPU detected — CPU-only mode</span>
                  </div>
                )}
              </div>
            )}
          </div>
        </Section>

        {/* ── About ─────────────────────────────────────────────────────── */}
        <Section title="ℹAbout" delay={0.25}>
          <Row
            last
            label="PECHAAN 2.0 — Worker & Factory Intelligence"
            description="Fully offline AI platform for worker attendance, activity and productivity intelligence."
          >
            <span style={{
              fontSize: '0.8rem',
              color: 'var(--text-subtle)',
              fontWeight: 700,
              background: 'linear-gradient(135deg, var(--surface-3), var(--border))',
              border: '2px solid var(--border)',
              padding: '4px 12px',
              borderRadius: '6px',
              letterSpacing: '-0.01em',
            }}>
              v2.0
            </span>
          </Row>
        </Section>

      </div>

      {/* ── Confirm mode change dialog ─────────────────────────────────── */}
      {confirmMode && createPortal((
        <div
          onClick={e => e.target === e.currentTarget && setConfirmMode(null)}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 9999,
            background: 'rgba(0,0,0,0.55)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '16px',
          }}>
          <div style={{
            background: 'var(--surface)', 
            borderRadius: '14px', 
            padding: '32px',
            maxWidth: '400px', 
            width: '100%', 
            boxShadow: '0 12px 40px rgba(0,0,0,0.15)',
            animation: 'slide-in-up 0.3s cubic-bezier(0.34, 1.56, 0.64, 1)',
          }}>
            <div style={{ 
              fontSize: '1.1rem', 
              fontWeight: 800, 
              color: 'var(--text)', 
              marginBottom: '10px',
              letterSpacing: '-0.01em',
            }}>
              Switch to {confirmMode.toUpperCase()} mode?
            </div>
            <div style={{ 
              fontSize: '0.85rem', 
              color: 'var(--text-muted)', 
              marginBottom: '24px', 
              lineHeight: 1.6,
              fontWeight: 500,
            }}>
              The AI models will reload immediately with the new provider. Inference will pause for a few seconds during the switch.
            </div>
            <div style={{ display: 'flex', gap: '12px' }}>
              <button 
                onClick={() => setConfirmMode(null)} 
                style={{ ...btnGhostSm, flex: 1 }}
              >
                Cancel
              </button>
              <button
                onClick={() => handleRuntimeMode(confirmMode)}
                style={{ ...btnConfirmSm, flex: 1 }}
              >
                Switch Now
              </button>
            </div>
          </div>
        </div>
      ), document.body)}

      {/* ── Confirm archive & purge dialog ─────────────────────────────── */}
      {confirmPurge && createPortal((
        <div
          onClick={e => e.target === e.currentTarget && setConfirmPurge(false)}
          style={{
            position: 'fixed', inset: 0, zIndex: 9999,
            background: 'rgba(0,0,0,0.55)', display: 'flex',
            alignItems: 'center', justifyContent: 'center', padding: '16px',
          }}>
          <div style={{
            background: 'var(--surface)', borderRadius: '14px', padding: '32px',
            maxWidth: '420px', width: '100%', boxShadow: '0 12px 40px rgba(0,0,0,0.15)',
            animation: 'slide-in-up 0.3s cubic-bezier(0.34, 1.56, 0.64, 1)',
          }}>
            <div style={{
              fontSize: '1.1rem', fontWeight: 800, color: 'var(--text)',
              marginBottom: '10px', letterSpacing: '-0.01em',
            }}>
              Archive &amp; purge now?
            </div>
            <div style={{
              fontSize: '0.85rem', color: 'var(--text-muted)',
              marginBottom: '12px', lineHeight: 1.6, fontWeight: 500,
            }}>
              All {retInfo?.eligible_rows ?? 0} detection log(s) will be exported to a ZIP at{' '}
              <strong>{retPath || 'the export folder'}</strong>, then permanently deleted along with
              their face snapshots. Registered persons&apos; face embeddings are not affected.
            </div>
            <div style={{
              fontSize: '0.82rem', color: 'var(--text-muted)',
              marginBottom: '24px', lineHeight: 1.7, fontWeight: 500,
            }}>
              सभी {retInfo?.eligible_rows ?? 0} डिटेक्शन लॉग <strong>{retPath || 'एक्सपोर्ट फ़ोल्डर'}</strong> में
              एक ZIP फ़ाइल में सहेजे जाएँगे, फिर उनके चेहरे के स्नैपशॉट सहित सिस्टम से स्थायी रूप से हटा दिए
              जाएँगे। पंजीकृत व्यक्तियों की फेस एम्बेडिंग पर कोई असर नहीं पड़ेगा।
            </div>
            <div style={{ display: 'flex', gap: '12px' }}>
              <button onClick={() => setConfirmPurge(false)} style={{ ...btnGhostSm, flex: 1 }}>
                Cancel
              </button>
              <button onClick={handleArchiveNow} style={{ ...btnDangerSm, flex: 1 }}>
                Archive &amp; Purge
              </button>
            </div>
          </div>
        </div>
      ), document.body)}
      {/* ── Super Import preview dialog ─────────────────────────────────── */}
      {previewData && createPortal((
        <div
          onClick={e => e.target === e.currentTarget && setPreviewData(null)}
          style={{
            position: 'fixed', inset: 0, zIndex: 9999,
            background: 'var(--overlay)', backdropFilter: 'blur(6px)',
            display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '16px',
          }}>
          <div className="glass-panel" style={{
            maxWidth: '460px', width: '100%', padding: '28px',
            animation: 'slide-in-up 0.3s cubic-bezier(0.34, 1.56, 0.64, 1)',
          }}>
            <div style={{ fontSize: '1.05rem', fontWeight: 800, marginBottom: '6px' }}>
              Import this backup?
            </div>
            <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)', lineHeight: 1.55, marginBottom: '16px' }}>
              Created {previewData.backup_info?.created_at ? new Date(previewData.backup_info.created_at).toLocaleString() : 'unknown'}.
              Nothing existing will be deleted or overwritten — the backup is merged in.
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: '10px', marginBottom: '18px' }}>
              {[
                { label: 'New workers', value: previewData.workers?.new ?? 0, color: 'var(--success)' },
                { label: 'Existing workers', value: previewData.workers?.existing ?? 0, color: 'var(--info)' },
                { label: 'Conflicts', value: previewData.workers?.conflicts ?? 0, color: previewData.workers?.conflicts ? 'var(--warning)' : undefined },
                { label: 'Embeddings', value: previewData.embeddings ?? 0 },
                { label: 'Attendance logs', value: previewData.attendance_logs ?? 0 },
                { label: 'Activity logs', value: previewData.activity_logs ?? 0 },
              ].map(s => (
                <div key={s.label} style={{ padding: '10px 12px', borderRadius: '9px', background: 'var(--surface-3)', border: '1px solid var(--glass-border-soft)' }}>
                  <div style={{ fontSize: '0.62rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.07em', color: 'var(--text-subtle)', marginBottom: '3px' }}>{s.label}</div>
                  <div style={{ fontSize: '1.15rem', fontWeight: 800, color: s.color || 'var(--text)' }}>{s.value}</div>
                </div>
              ))}
            </div>

            <div style={{ display: 'flex', gap: '12px' }}>
              <button onClick={() => setPreviewData(null)} style={{ ...btnGhostSm, flex: 1 }}>Cancel</button>
              <button onClick={handleImportCommit} disabled={importBusy} style={{ ...btnConfirmSm, flex: 1, opacity: importBusy ? 0.6 : 1 }}>
                {importBusy ? 'Importing…' : 'Import & Merge'}
              </button>
            </div>
          </div>
        </div>
      ), document.body)}
    </div>
  )
}

const btnGhostSm = {
  background: 'linear-gradient(135deg, var(--surface-3), var(--border))',
  border: '1px solid var(--border)',
  color: 'var(--text-muted)',
  padding: '10px 18px',
  borderRadius: '8px',
  cursor: 'pointer',
  fontSize: '0.85rem',
  fontWeight: 700,
  transition: 'all 200ms cubic-bezier(0.34, 1.56, 0.64, 1)',
  letterSpacing: '-0.01em',
}

const btnConfirmSm = {
  background: 'linear-gradient(135deg, var(--accent), var(--accent-strong))',
  border: 'none',
  color: '#fff',
  padding: '10px 18px',
  borderRadius: '8px',
  cursor: 'pointer',
  fontSize: '0.85rem',
  fontWeight: 700,
  transition: 'all 200ms cubic-bezier(0.34, 1.56, 0.64, 1)',
  boxShadow: '0 4px 12px rgba(0,0,0,0.2)',
  letterSpacing: '-0.01em',
}

const btnDangerSm = {
  background: 'linear-gradient(135deg, var(--danger), var(--danger))',
  border: 'none',
  color: '#fff',
  padding: '10px 18px',
  borderRadius: '8px',
  cursor: 'pointer',
  fontSize: '0.85rem',
  fontWeight: 700,
  transition: 'all 200ms cubic-bezier(0.34, 1.56, 0.64, 1)',
  boxShadow: '0 4px 12px rgba(239,68,68,0.30)',
  letterSpacing: '-0.01em',
}


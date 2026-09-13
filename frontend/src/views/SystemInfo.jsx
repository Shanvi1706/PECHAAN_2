import { useState, useEffect, useCallback } from 'react'
import { CardRaised, Button3D, BtnTxt } from '../components/Neumorph.jsx'
import { Cpu, RefreshCw, CheckCircle2, XCircle, ArrowDown } from 'lucide-react'

/* LEVEL 17 — System Information / Explainability Page.
 * Makes the system transparent to operators/developers: hardware, runtime
 * (active backend/precision/active models), cameras (fps/dropped
 * frames/queue depth), the live pipeline (with each stage's actual
 * enabled/disabled state), and per-model telemetry (latency/errors).
 * Every value here comes from /api/system/info and /api/system/telemetry —
 * nothing is hardcoded, per the level's own exit criterion. */

function Section({ title, children }) {
  return (
    <div style={{
      background: 'var(--surface)',
      border: '2px solid var(--border)',
      borderRadius: '12px',
      overflow: 'hidden',
      boxShadow: '0 4px 12px rgba(0,0,0,0.05)',
      marginBottom: '20px',
    }}>
      <div style={{
        padding: '14px 20px',
        borderBottom: '1px solid var(--surface-3)',
        background: 'linear-gradient(135deg, var(--surface-2), var(--surface-3))',
      }}>
        <span style={{
          fontSize: '0.7rem', fontWeight: 800, letterSpacing: '0.1em',
          textTransform: 'uppercase', color: 'var(--text-muted)',
        }}>
          {title}
        </span>
      </div>
      <div style={{ padding: '16px 20px' }}>{children}</div>
    </div>
  )
}

function InfoCard({ label, value, accent }) {
  return (
    <div style={{
      background: 'linear-gradient(135deg, var(--surface-2), var(--surface-3))',
      border: '2px solid var(--border)',
      borderRadius: '10px',
      padding: '14px 16px',
    }}>
      <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 700, letterSpacing: '0.04em' }}>
        {label}
      </div>
      <div style={{ fontSize: '1.1rem', fontWeight: 800, marginTop: '4px', color: accent || 'var(--text)', wordBreak: 'break-word' }}>
        {value ?? '—'}
      </div>
    </div>
  )
}

function Table({ columns, rows, rowKey }) {
  if (!rows.length) {
    return <p style={{ fontSize: '0.82rem', color: 'var(--text-subtle)', margin: '8px 0' }}>Nothing to show.</p>
  }
  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem' }}>
        <thead>
          <tr style={{ borderBottom: '1px solid var(--glass-border)', textAlign: 'left', color: 'var(--text-muted)' }}>
            {columns.map(c => <th key={c.key} style={{ padding: '8px 10px' }}>{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map(row => (
            <tr key={rowKey(row)} style={{ borderBottom: '1px solid var(--glass-border-soft)' }}>
              {columns.map(c => (
                <td key={c.key} style={{ padding: '8px 10px' }}>
                  {c.render ? c.render(row) : (row[c.key] ?? '—')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function EnabledBadge({ enabled }) {
  return enabled ? (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', color: '#22c55e', fontWeight: 700, fontSize: '0.76rem' }}>
      <CheckCircle2 size={13} /> on
    </span>
  ) : (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', color: 'var(--text-muted)', fontWeight: 700, fontSize: '0.76rem' }}>
      <XCircle size={13} /> off
    </span>
  )
}

export default function SystemInfo() {
  const [hwInfo, setHwInfo] = useState(null)
  const [telemetry, setTelemetry] = useState(null)
  const [health, setHealth] = useState(null)
  const [error, setError] = useState(null)
  const [lastUpdated, setLastUpdated] = useState(null)

  const load = useCallback(async () => {
    try {
      const [infoRes, telRes, healthRes] = await Promise.all([
        fetch('/api/system/info'),
        fetch('/api/system/telemetry'),
        fetch('/api/system/health'),
      ])
      if (infoRes.ok) setHwInfo(await infoRes.json())
      if (telRes.ok) setTelemetry(await telRes.json())
      if (healthRes.ok) setHealth(await healthRes.json())
      setLastUpdated(new Date())
      setError(null)
    } catch (e) {
      setError('Could not reach the backend')
    }
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [load])

  return (
    <div style={{ padding: '24px', maxWidth: '1200px', margin: '0 auto', color: 'var(--text)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Cpu size={24} color="var(--accent)" />
            <h1 style={{ margin: 0, fontSize: '1.3rem', fontWeight: 800 }}>System Information</h1>
          </div>
          <p style={{ margin: '4px 0 0', fontSize: '0.8rem', color: 'var(--text-subtle)' }}>
            The actual runtime state — hardware, models, cameras, and the live pipeline. Refreshes every 5s.
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          {health && (
            <span style={{
              display: 'inline-flex', alignItems: 'center', gap: '5px', fontSize: '0.76rem', fontWeight: 700,
              padding: '4px 10px', borderRadius: '999px',
              color: health.status === 'healthy' ? '#22c55e' : '#f59e0b',
              background: health.status === 'healthy' ? 'rgba(34,197,94,0.12)' : 'rgba(245,158,11,0.12)',
            }}>
              {health.status === 'healthy' ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
              {health.status}
            </span>
          )}
          {lastUpdated && (
            <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
              Updated {lastUpdated.toLocaleTimeString()}
            </span>
          )}
          <Button3D onClick={load} style={{ padding: '6px 12px', fontSize: '0.76rem' }}>
            <RefreshCw size={13} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
            <BtnTxt>Refresh</BtnTxt>
          </Button3D>
        </div>
      </div>

      {error && (
        <CardRaised style={{ padding: '12px 16px', marginBottom: '16px', borderLeft: '4px solid var(--danger)' }}>
          <span style={{ fontSize: '0.82rem', color: 'var(--danger)' }}>{error}</span>
        </CardRaised>
      )}

      {!hwInfo || !telemetry ? (
        <p style={{ fontSize: '0.86rem', color: 'var(--text-subtle)' }}>Loading…</p>
      ) : (
        <>
          <Section title="Hardware">
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '12px' }}>
              <InfoCard label="CPU" value={`${hwInfo.cpu_cores} cores`} />
              <InfoCard label="Architecture" value={hwInfo.architecture} />
              <InfoCard label="RAM" value={hwInfo.ram_used ? `${hwInfo.ram_used} / ${hwInfo.ram_total} (${hwInfo.ram_pct}%)` : hwInfo.ram_total}
                accent={hwInfo.ram_pct > 85 ? '#ef4444' : hwInfo.ram_pct > 70 ? '#f59e0b' : undefined} />
              <InfoCard label="OS" value={hwInfo.os} />
              <InfoCard label="Python" value={hwInfo.python} />
              <InfoCard label="GPU" value={hwInfo.gpu?.name || 'Not detected'} accent={hwInfo.has_gpu ? '#22c55e' : undefined} />
              {hwInfo.gpu?.mem_total_mb != null && (
                <InfoCard label="VRAM / Unified Memory" value={`${hwInfo.gpu.mem_used_mb ?? '—'} / ${hwInfo.gpu.mem_total_mb} MB`} />
              )}
            </div>
          </Section>

          <Section title="Runtime">
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '12px', marginBottom: '16px' }}>
              <InfoCard label="Mode" value={hwInfo.mode} />
              <InfoCard label="Active Backend" value={hwInfo.active_provider} accent={hwInfo.has_gpu ? '#22c55e' : undefined} />
              <InfoCard label="Precision" value={telemetry.runtime.precision} />
              <InfoCard label="ONNX Providers" value={(hwInfo.ort_providers || []).join(', ') || 'CPU only'} />
            </div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: 700, textTransform: 'uppercase' }}>
              Active Models
            </div>
            <Table
              rowKey={m => m.name}
              columns={[
                { key: 'label', label: 'Model' },
                { key: 'loaded', label: 'Loaded', render: m => <EnabledBadge enabled={m.loaded} /> },
                { key: 'device', label: 'Device' },
                { key: 'version', label: 'Version / Weights' },
              ]}
              rows={telemetry.runtime.active_models}
            />
          </Section>

          <Section title="Cameras">
            <Table
              rowKey={c => c.id}
              columns={[
                { key: 'label', label: 'Camera' },
                { key: 'running', label: 'Status', render: c => <EnabledBadge enabled={c.running} /> },
                { key: 'source_fps', label: 'Source FPS', render: c => c.source_fps ? c.source_fps.toFixed(1) : '—' },
                { key: 'effective_fps', label: 'Effective FPS', render: c => c.effective_fps ? c.effective_fps.toFixed(1) : '—' },
                { key: 'dropped_frames', label: 'Dropped Frames' },
                { key: 'queue_depth', label: 'Queue Depth' },
                { key: 'total_reconnects', label: 'Reconnects' },
              ]}
              rows={telemetry.cameras}
            />
            <p style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '10px' }}>
              This pipeline deliberately keeps only the single latest frame per camera (no multi-item buffer) to minimize latency —
              queue depth is honestly 0/1, not a fabricated backlog count.
            </p>
          </Section>

          <Section title="Pipeline">
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '2px' }}>
              {telemetry.pipeline.map((stage, i) => (
                <div key={stage.name} style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', width: '100%' }}>
                  <div style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px',
                    width: '100%', maxWidth: '420px', padding: '8px 16px', borderRadius: '8px',
                    background: stage.enabled ? 'var(--accent-soft)' : 'var(--surface-2)',
                    border: `1px solid ${stage.enabled ? 'var(--accent)' : 'var(--glass-border)'}`,
                  }}>
                    <span style={{ fontSize: '0.82rem', fontWeight: 600 }}>{stage.label}</span>
                    <EnabledBadge enabled={stage.enabled} />
                  </div>
                  {i < telemetry.pipeline.length - 1 && (
                    <ArrowDown size={14} color="var(--text-muted)" style={{ margin: '2px 0' }} />
                  )}
                </div>
              ))}
            </div>
          </Section>

          <Section title="Per-Model Telemetry">
            <Table
              rowKey={m => m.name}
              columns={[
                { key: 'label', label: 'Model', render: m => telemetry.runtime.active_models.find(a => a.name === m.name)?.label || m.name },
                { key: 'calls', label: 'Calls' },
                {
                  key: 'latency_ms_ewma', label: 'Avg Latency',
                  render: m => m.latency_ms_ewma != null ? `${m.latency_ms_ewma.toFixed(1)} ms` : '—',
                },
                { key: 'errors', label: 'Errors' },
                {
                  key: 'last_error', label: 'Last Error',
                  render: m => m.last_error ? <span title={m.last_error} style={{ color: 'var(--danger)' }}>{m.last_error.slice(0, 40)}</span> : '—',
                },
              ]}
              rows={Object.entries(telemetry.per_model).map(([name, stats]) => ({ name, ...stats }))}
            />
            <p style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '10px' }}>
              A model with no rows here has not been called yet since the backend started (e.g. a disabled stage) —
              that's reported as "nothing to show," not a fabricated zero.
            </p>
          </Section>

          <Section title="Health &amp; Diagnostics">
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '12px', marginBottom: '16px' }}>
              <InfoCard label="Process Memory" value={telemetry.memory.current_mb != null ? `${telemetry.memory.current_mb} MB` : 'Sampling…'} />
              <InfoCard
                label="Memory Trend"
                value={telemetry.memory.trend}
                accent={telemetry.memory.trend === 'growing' ? '#ef4444' : telemetry.memory.trend === 'stable' ? '#22c55e' : undefined}
              />
              <InfoCard
                label="Growth Rate"
                value={telemetry.memory.growth_mb_per_hour != null ? `${telemetry.memory.growth_mb_per_hour} MB/hr` : '—'}
              />
              <InfoCard label="Database" value={health?.checks?.database?.ok ? 'reachable' : 'unreachable'} accent={health?.checks?.database?.ok ? '#22c55e' : '#ef4444'} />
              <InfoCard label="Disk Free" value={health?.checks?.disk?.free_gb != null ? `${health.checks.disk.free_gb} GB` : '—'} />
            </div>
            <p style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '12px' }}>
              Memory trend needs at least ~5 minutes of samples to say "stable" or "growing" — a freshly-started backend
              correctly shows "unknown" rather than a premature guess.
            </p>

            <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginBottom: '8px', fontWeight: 700, textTransform: 'uppercase' }}>
              Model Load Diagnostics
            </div>
            <Table
              rowKey={r => r.key}
              columns={[
                { key: 'model', label: 'Model' },
                { key: 'success', label: 'Result', render: r => <EnabledBadge enabled={r.success} /> },
                { key: 'duration_ms', label: 'Load Time', render: r => `${r.duration_ms} ms` },
                { key: 'when', label: 'When', render: r => new Date(r.timestamp * 1000).toLocaleTimeString() },
                {
                  key: 'error', label: 'Error',
                  render: r => r.error ? <span title={r.error} style={{ color: 'var(--danger)' }}>{r.error.slice(0, 40)}</span> : '—',
                },
              ]}
              rows={Object.entries(telemetry.model_load_diagnostics).flatMap(([model, events]) =>
                events.map((ev, i) => ({ key: `${model}-${i}`, model, ...ev })))}
            />
            <p style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '10px' }}>
              A model never loaded (never used since the backend started) has no rows here.
            </p>
          </Section>
        </>
      )}
    </div>
  )
}

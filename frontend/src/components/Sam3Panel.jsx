import { useState, useEffect, useRef } from 'react'
import { Sparkles, Search, X } from 'lucide-react'

const API = ''
const HUES = ['#22d3ee', '#a78bfa', '#34d399', '#fbbf24', '#f87171', '#38bdf8', '#f472b6']

/** Draw a SAM 3 result onto `canvasEl`, sized/scaled to the displayed `mediaEl`. */
export function drawSam3Overlay(canvasEl, mediaEl, result) {
  if (!canvasEl || !mediaEl) return
  const rect = mediaEl.getBoundingClientRect()
  canvasEl.width = rect.width
  canvasEl.height = rect.height
  canvasEl.style.width = rect.width + 'px'
  canvasEl.style.height = rect.height + 'px'
  const ctx = canvasEl.getContext('2d')
  ctx.clearRect(0, 0, canvasEl.width, canvasEl.height)
  if (!result || !result.detections?.length) return
  const sx = rect.width / result.image_w
  const sy = rect.height / result.image_h
  result.detections.forEach((d, i) => {
    const col = HUES[i % HUES.length]
    ctx.lineWidth = 2
    ctx.strokeStyle = col
    ctx.fillStyle = col + '22'
    if (d.polygons?.length) {
      d.polygons.forEach(poly => {
        ctx.beginPath()
        poly.forEach(([x, y], k) => (k ? ctx.lineTo(x * sx, y * sy) : ctx.moveTo(x * sx, y * sy)))
        ctx.closePath(); ctx.fill(); ctx.stroke()
      })
    } else {
      const [x1, y1, x2, y2] = d.box
      ctx.strokeRect(x1 * sx, y1 * sy, (x2 - x1) * sx, (y2 - y1) * sy)
    }
    const [bx, by] = d.box
    const label = `${i + 1} · ${(d.score * 100).toFixed(0)}%`
    ctx.font = '11px -apple-system, sans-serif'
    const tw = ctx.measureText(label).width
    ctx.fillStyle = col
    ctx.fillRect(bx * sx, Math.max(0, by * sy - 15), tw + 8, 15)
    ctx.fillStyle = '#04121a'
    ctx.fillText(label, bx * sx + 4, Math.max(11, by * sy - 4))
  })
}

/**
 * On-demand SAM 3 concept search. Captures `mediaRef` (a <video> or <img>) to a
 * canvas, uploads it, and hands the result back via `onResult` — the host draws
 * the overlay with drawSam3Overlay().
 */
export default function Sam3Panel({ mediaRef, onResult, compact = false, onClose }) {
  const [status, setStatus] = useState(null)
  const [prompt, setPrompt] = useState('')
  const [version, setVersion] = useState('sam3')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [err, setErr] = useState('')
  const firstChip = useRef(true)

  useEffect(() => {
    fetch(`${API}/api/sam3/status`).then(r => (r.ok ? r.json() : null)).then(s => {
      setStatus(s)
      if (s?.chips?.length && firstChip.current) { setPrompt(s.chips[0]); firstChip.current = false }
    }).catch(() => setStatus({ installed: false, note: 'Cannot reach backend' }))
  }, [])

  const run = async (p) => {
    const q = (p ?? prompt).trim()
    const el = mediaRef?.current
    if (!q || !el) { if (!el) setErr('Nothing to analyse yet'); return }
    setBusy(true); setErr(''); setResult(null); onResult?.(null)
    try {
      const w = el.videoWidth || el.naturalWidth || el.clientWidth
      const h = el.videoHeight || el.naturalHeight || el.clientHeight
      const c = document.createElement('canvas')
      c.width = w; c.height = h
      c.getContext('2d').drawImage(el, 0, 0, w, h)
      const blob = await new Promise(res => c.toBlob(res, 'image/jpeg', 0.9))
      const fd = new FormData()
      fd.append('file', blob, 'frame.jpg')
      fd.append('prompt', q)
      fd.append('version', version)
      const r = await fetch(`${API}/api/sam3/segment`, { method: 'POST', body: fd })
      const j = await r.json()
      if (!r.ok) { setErr(j.detail || 'SAM 3 failed'); return }
      setResult(j); onResult?.(j)
    } catch (e) { setErr(String(e)) }
    finally { setBusy(false) }
  }

  const notReady = status && (!status.installed || !status.authenticated || status.usable === false)

  return (
    <div className="glass-inset" style={{ padding: compact ? '12px 14px' : '16px 18px', position: 'relative' }}>
      {onClose && (
        <button onClick={onClose} title="Close" style={{ position: 'absolute', top: 8, right: 8, border: 'none', background: 'transparent', color: 'var(--text-subtle)', cursor: 'pointer' }}><X size={15} /></button>
      )}
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.8rem', fontWeight: 800 }}>
        <Sparkles size={14} color="var(--accent)" /> SAM 3 concept search
        <span style={{ fontWeight: 500, fontSize: '0.66rem', color: 'var(--text-subtle)' }}>
          {status ? `· ${status.device || '?'}${status.loaded ? ' · loaded' : ''}` : '· …'}
        </span>
      </div>

      {notReady ? (
        <div style={{ fontSize: '0.74rem', color: 'var(--text-subtle)', marginTop: 8, lineHeight: 1.6 }}>
          {status.note}
          {!status.installed && (
            <div style={{ marginTop: 6, fontFamily: "'JetBrains Mono', monospace", fontSize: '0.66rem', background: 'var(--surface-3)', padding: '8px 10px', borderRadius: 6, overflowX: 'auto', whiteSpace: 'pre' }}>
{`git clone https://github.com/facebookresearch/sam3 third_party/sam3
./venv/bin/pip install -r requirements-sam3.txt && ./venv/bin/pip install --no-deps -e third_party/sam3
./venv/bin/hf auth login   # accept license at hf.co/facebook/sam3 first`}
            </div>
          )}
        </div>
      ) : (
        <>
          <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap', margin: '10px 0 8px' }}>
            {(status?.chips || []).map(chip => (
              <button key={chip} onClick={() => { setPrompt(chip); run(chip) }} disabled={busy}
                className="badge-pill" style={{
                  cursor: busy ? 'wait' : 'pointer',
                  border: `1px solid ${prompt === chip ? 'var(--accent)' : 'var(--glass-border)'}`,
                  background: prompt === chip ? 'var(--accent-soft)' : 'var(--surface-3)',
                  color: prompt === chip ? 'var(--accent)' : 'var(--text-muted)', fontSize: '0.68rem',
                }}>
                {chip}
              </button>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
            <input value={prompt} onChange={e => setPrompt(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && run()}
              placeholder="a short phrase — e.g. person holding a tool"
              style={{ flex: 1, minWidth: 180, padding: '7px 10px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }} />
            <select value={version} onChange={e => setVersion(e.target.value)}
              style={{ padding: '7px 8px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.74rem' }}>
              <option value="sam3">SAM 3</option>
              <option value="sam3.1">SAM 3.1</option>
            </select>
            <button onClick={() => run()} disabled={busy}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '7px 14px', borderRadius: 8, border: 'none', background: 'var(--accent)', color: 'var(--accent-contrast)', fontWeight: 700, fontSize: '0.78rem', cursor: busy ? 'wait' : 'pointer' }}>
              <Search size={13} /> {busy ? 'Running…' : 'Run'}
            </button>
          </div>
          {err && <div style={{ marginTop: 8, fontSize: '0.74rem', color: 'var(--danger)' }}>{err}</div>}
          {result && (
            <div style={{ marginTop: 8, fontSize: '0.74rem', color: 'var(--text-muted)', lineHeight: 1.6 }}>
              <strong style={{ color: result.count ? 'var(--accent)' : 'var(--text-subtle)' }}>{result.count}</strong>
              {' '}match{result.count === 1 ? '' : 'es'} for “{result.prompt}” · {result.elapsed_ms} ms · {result.device}
              {result.low_confidence && (
                <div style={{ color: 'var(--warning, #fbbf24)', fontSize: '0.68rem' }}>
                  running off-GPU — scores are unreliable{typeof result.threshold === 'number' ? ` (cut-off ${result.threshold})` : ''}.
                  {result.count === 0 && ' Nothing cleared the cut-off — set SAM3_CONF=0.0 in .env and restart to force-draw the top guesses.'}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}

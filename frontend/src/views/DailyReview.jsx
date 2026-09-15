import { useState, useEffect, useMemo, useRef, useCallback } from 'react'
import { CardRaised, Button3D, BtnTxt, Text3D } from '../components/Neumorph.jsx'
import Sam3Panel, { drawSam3Overlay } from '../components/Sam3Panel.jsx'
import { CalendarDays, Download, Trash2, Check, X, Images, Sparkles } from 'lucide-react'

const API = ''
const today = () => new Date().toISOString().split('T')[0]

function fmt(sec) {
  sec = Math.max(0, Math.round(sec || 0))
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60
  return h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`
}
const clock = (iso) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
const segColor = (v) => v === 'working' ? 'var(--success)' : v === 'smoking' ? 'var(--warning)' : v === 'phone' ? '#c850dc' : 'var(--danger)'

/* one full-width day track; drag to select a span, returns [startFrac,endFrac] */
function Timeline({ dayStart, dayEnd, segments, overrides, onSelect }) {
  const ref = useRef(null)
  const [drag, setDrag] = useState(null)   // {a, b} in 0..1 — visual only, while a drag is live
  const span = Math.max(1, new Date(dayEnd) - new Date(dayStart))
  const frac = (iso) => Math.min(1, Math.max(0, (new Date(iso) - new Date(dayStart)) / span))
  const timeAt = (f) => new Date(new Date(dayStart).getTime() + f * span)

  const posFromClientX = (clientX) => {
    const r = ref.current.getBoundingClientRect()
    return Math.min(1, Math.max(0, (clientX - r.left) / r.width))
  }

  // Tracked on `window`, not just the (thin, 40px-tall) timeline div — a
  // real mouse/trackpad drag routinely wanders a few px outside a strip
  // that thin, and the previous onMouseLeave-ends-the-drag approach
  // silently aborted the instant that happened, often before the drag
  // had moved far enough to show any visual feedback at all. Listening on
  // `window` for the duration of the drag keeps tracking regardless of
  // where the cursor strays while the button is held.
  const down = (e) => {
    if (e.button !== 0) return
    const start = posFromClientX(e.clientX)
    let current = { a: start, b: start }
    setDrag(current)

    const onMove = (ev) => {
      current = { a: current.a, b: posFromClientX(ev.clientX) }
      setDrag(current)
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
      const a = Math.min(current.a, current.b), b = Math.max(current.a, current.b)
      setDrag(null)
      if (b - a > 0.002) {
        onSelect(timeAt(a).toISOString(), timeAt(b).toISOString())
      }
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const hours = []
  for (let h = 0; h <= 24; h += 3) hours.push(h)

  return (
    <div style={{ userSelect: 'none' }}>
      {/* Live "from this time to this time" readout while dragging —
          the decision panel below only appears after mouse-up, this
          gives immediate feedback the instant a drag starts. */}
      <div style={{ minHeight: 18, marginBottom: 4, fontSize: '0.74rem', fontWeight: 700, color: 'var(--accent)', fontFamily: "'JetBrains Mono', monospace" }}>
        {drag && `${clock(timeAt(Math.min(drag.a, drag.b)).toISOString())} – ${clock(timeAt(Math.max(drag.a, drag.b)).toISOString())}`}
      </div>
      <div
        ref={ref}
        onMouseDown={down}
        style={{ position: 'relative', height: 40, borderRadius: 8, background: 'var(--surface-3)', overflow: 'hidden', cursor: 'crosshair', border: '1px solid var(--glass-border)' }}
        title="Drag across a span to mark it working / not working"
      >
        {segments.map((s, i) => (
          <div key={`a${i}`} title={`${s.verdict} · ${clock(s.start)}–${clock(s.end)}`}
            style={{ position: 'absolute', top: s.source === 'manual' ? 20 : 0, bottom: 0, left: `${frac(s.start) * 100}%`, width: `${Math.max(0.3, (frac(s.end) - frac(s.start)) * 100)}%`, background: segColor(s.verdict), opacity: s.source === 'manual' ? 1 : 0.85 }} />
        ))}
        {overrides.map((o, i) => (
          <div key={`o${i}`} style={{ position: 'absolute', top: 0, height: 18, left: `${frac(o.start) * 100}%`, width: `${Math.max(0.3, (frac(o.end) - frac(o.start)) * 100)}%`, background: segColor(o.verdict), border: '1px solid rgba(255,255,255,0.6)' }} />
        ))}
        {drag && (
          <div style={{ position: 'absolute', top: 0, bottom: 0, left: `${Math.min(drag.a, drag.b) * 100}%`, width: `${Math.abs(drag.b - drag.a) * 100}%`, background: 'rgba(34,211,238,0.35)', border: '1px solid var(--accent)' }} />
        )}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.62rem', color: 'var(--text-subtle)', marginTop: 3 }}>
        {hours.map(h => <span key={h}>{String(h).padStart(2, '0')}:00</span>)}
      </div>
    </div>
  )
}

export default function DailyReview({ role = 'public', initialPersonId = null }) {
  const [persons, setPersons] = useState([])
  const [personId, setPersonId] = useState(initialPersonId ? String(initialPersonId) : '')
  const [date, setDate] = useState(today())
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [pending, setPending] = useState(null)   // {start,end}
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const [daySnaps, setDaySnaps] = useState([])   // all snapshots for the day
  const [spanSnaps, setSpanSnaps] = useState([]) // snapshots inside the selected span
  const [lightbox, setLightbox] = useState(null) // snap being viewed large
  const [sam3Open, setSam3Open] = useState(false)
  const [sam3Result, setSam3Result] = useState(null)
  const lbImgRef = useRef(null)
  const lbCanvasRef = useRef(null)

  useEffect(() => {
    if (!lightbox) { setSam3Open(false); setSam3Result(null) }
  }, [lightbox])
  useEffect(() => {
    const redraw = () => drawSam3Overlay(lbCanvasRef.current, lbImgRef.current, sam3Result)
    redraw()
    window.addEventListener('resize', redraw)
    const id = setInterval(redraw, 500)
    return () => { window.removeEventListener('resize', redraw); clearInterval(id) }
  }, [sam3Result, sam3Open])

  useEffect(() => {
    fetch(`${API}/persons?archived=false`).then(r => r.ok ? r.json() : []).then(p => {
      setPersons(p)
      if (!personId && p.length) setPersonId(String(p[0].id))
    }).catch(() => {})
  }, [])

  // "the flagged person should also come here" — who has any smoking/phone
  // time today, fetched independently of whichever person is currently
  // selected, so a flagged person is visible/reachable without going back
  // to the Overview tab. Refreshed alongside the same 10s "live" tick.
  const [flaggedToday, setFlaggedToday] = useState([])
  const loadFlagged = useCallback(async () => {
    try {
      const r = await fetch(`${API}/api/activity/summary?start=${today()}&end=${today()}`)
      if (r.ok) {
        const j = await r.json()
        setFlaggedToday(j.filter(s => (s.smoking_seconds || 0) > 0 || (s.phone_seconds || 0) > 0))
      }
    } catch {}
  }, [])
  useEffect(() => { loadFlagged() }, [loadFlagged])
  useEffect(() => {
    const t = setInterval(loadFlagged, 10000)
    return () => clearInterval(t)
  }, [loadFlagged])

  // A parent (e.g. the Activity Dashboard's "Live Overview" tab) can jump
  // straight to a specific person's today review by changing this prop.
  useEffect(() => {
    if (initialPersonId != null) {
      setPersonId(String(initialPersonId))
      setDate(today())
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialPersonId])

  const load = useCallback(async () => {
    if (!personId) return
    setLoading(true); setErr(''); setPending(null); setSpanSnaps([])
    try {
      const r = await fetch(`${API}/api/activity/daily/${personId}?date=${date}`)
      if (r.ok) setData(await r.json())
      else { setData(null); setErr('No data') }
    } catch { setErr('Network error') }
    try {
      const s = await fetch(`${API}/api/activity/daily/${personId}/snapshots?date=${date}&limit=140`)
      setDaySnaps(s.ok ? await s.json() : [])
    } catch { setDaySnaps([]) }
    setLoading(false)
  }, [personId, date])

  useEffect(() => { load() }, [load])

  // "Live" — while looking at today and not mid-decision on a dragged span,
  // poll for updates every 10s (tightened-polling convention already used
  // throughout this app, e.g. ActivityDashboard's own 3s tick) so a shift
  // in progress visibly updates without a manual refresh.
  useEffect(() => {
    if (date !== today() || pending) return
    const t = setInterval(load, 10000)
    return () => clearInterval(t)
  }, [date, pending, load])

  // fetch snapshots inside the span the reviewer just dragged
  useEffect(() => {
    if (!pending) { setSpanSnaps([]); return }
    let alive = true
    fetch(`${API}/api/activity/daily/${personId}/snapshots?date=${date}&start=${encodeURIComponent(pending.start)}&end=${encodeURIComponent(pending.end)}&limit=24`)
      .then(r => r.ok ? r.json() : [])
      .then(j => { if (alive) setSpanSnaps(j) })
      .catch(() => {})
    return () => { alive = false }
  }, [pending, personId, date])

  const saveOverride = async (verdict) => {
    if (!pending) return
    try {
      const r = await fetch(`${API}/api/activity/daily/${personId}/override`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ date, start: pending.start, end: pending.end, verdict, note, reviewed_by: role }),
      })
      if (r.ok) { setPending(null); setNote(''); load() }
      else setErr((await r.json()).detail || 'Failed to save')
    } catch { setErr('Network error') }
  }

  const delOverride = async (id) => {
    try {
      const r = await fetch(`${API}/api/activity/daily/override/${id}`, { method: 'DELETE' })
      if (r.ok) load()
    } catch {}
  }

  const dl = (fmtName) => {
    window.location = `${API}/api/activity/daily/${personId}/report?date=${date}&fmt=${fmtName}`
  }

  const t = data?.totals

  return (
    <div style={{ padding: '28px 24px 48px', maxWidth: 1240, margin: '0 auto', width: '100%', display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <CardRaised style={{ padding: '22px 24px', display: 'flex', flexDirection: 'column', gap: '12px', flexShrink: 0, overflow: 'visible' }}>
        <div>
          <Text3D as="h2" style={{ margin: 0, fontSize: '1.25rem', lineHeight: 1.35, display: 'block' }}>Daily Work Review</Text3D>
          <div style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', marginTop: '4px' }}>
            Pick a worker and a day. Drag across the timeline to mark a span <strong>Working</strong> or <strong>Not working</strong> — your call overrides the AI for that span in every total and the daily report.
          </div>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <select value={personId} onChange={e => setPersonId(e.target.value)}
            style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.82rem', minWidth: 180 }}>
            {persons.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <CalendarDays size={15} />
            <input type="date" value={date} onChange={e => setDate(e.target.value)}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.82rem' }} />
          </span>
          <div style={{ flex: 1 }} />
          <Button3D onClick={() => dl('csv')} disabled={!data}><Download size={13} /><BtnTxt>CSV</BtnTxt></Button3D>
          <Button3D onClick={() => dl('pdf')} disabled={!data}><Download size={13} /><BtnTxt>PDF report</BtnTxt></Button3D>
        </div>
        {flaggedToday.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', paddingTop: '4px', borderTop: '1px solid var(--glass-border-soft)' }}>
            <span style={{ fontSize: '0.66rem', fontWeight: 800, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>
              Flagged today:
            </span>
            {flaggedToday.map(s => (
              <button key={s.person_id} onClick={() => { setPersonId(String(s.person_id)); setDate(today()) }}
                className="badge-pill" style={{
                  cursor: 'pointer', border: '1px solid var(--warning)',
                  background: String(s.person_id) === personId && date === today() ? 'var(--warning-soft)' : 'var(--surface-solid)',
                  color: 'var(--warning)',
                }}>
                {s.person_name}
                {(s.smoking_seconds || 0) > 0 && ` · smoking ${fmt(s.smoking_seconds)}`}
                {(s.phone_seconds || 0) > 0 && ` · phone ${fmt(s.phone_seconds)}`}
              </button>
            ))}
          </div>
        )}
      </CardRaised>

      {loading && <div style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 30 }}>Loading…</div>}
      {err && !loading && <div style={{ color: 'var(--danger)', fontSize: '0.85rem' }}>{err}</div>}

      {data && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: '12px' }}>
            <Stat label="Working" value={fmt(t.working_seconds)} accent="var(--success)" sub={`${t.working_pct}%`} />
            <Stat label="Not working" value={fmt(t.not_working_seconds)} accent="var(--danger)" />
            <Stat label="Smoking (est.)" value={fmt(t.smoking_seconds)} accent="var(--warning)" />
            <Stat label="Phone (est.)" value={fmt(t.phone_seconds)} accent="#c850dc" />
            <Stat label="Manually reviewed" value={fmt(t.manual_override_seconds)} accent="var(--accent)" />
          </div>

          <CardRaised style={{ padding: '18px 20px' }}>
            <Text3D as="h3" style={{ margin: '0 0 12px', fontSize: '0.95rem' }}>Timeline — {data.person.name} · {date}</Text3D>
            <Timeline
              dayStart={data.day_start} dayEnd={data.day_end}
              segments={data.effective} overrides={data.overrides}
              onSelect={(s, e) => { setPending({ start: s, end: e }); setNote('') }}
            />
            {/* whole-day filmstrip so the reviewer can scan without picking a span —
                always shown (even empty) so the feature's presence is clear rather
                than silently disappearing when there's simply no data yet. */}
            <div style={{ marginTop: 12 }}>
              <div style={{ fontSize: '0.66rem', fontWeight: 800, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: 6, display: 'flex', alignItems: 'center', gap: 6 }}>
                <Images size={13} /> Snapshots ({daySnaps.length})
              </div>
              {daySnaps.length > 0 ? (
                <Filmstrip snaps={daySnaps} onOpen={setLightbox} />
              ) : (
                <div className="glass-inset" style={{ padding: '12px 14px', fontSize: '0.76rem', color: 'var(--text-subtle)' }}>
                  No snapshots captured for this day yet — they're taken periodically while a registered person is recognized on camera.
                </div>
              )}
            </div>

            {pending && (
              <div className="glass-inset" style={{ marginTop: 12, padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
                <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: '0.8rem', fontWeight: 700 }}>
                    {clock(pending.start)} – {clock(pending.end)}
                  </span>
                  <input value={note} onChange={e => setNote(e.target.value)} placeholder="note (optional)"
                    style={{ flex: 1, minWidth: 160, padding: '6px 10px', borderRadius: 7, border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.8rem' }} />
                  <Button3D green onClick={() => saveOverride('working')}><Check size={13} /><BtnTxt>Working</BtnTxt></Button3D>
                  <Button3D danger onClick={() => saveOverride('not_working')}><X size={13} /><BtnTxt>Not working</BtnTxt></Button3D>
                  <Button3D onClick={() => setPending(null)}><BtnTxt>Cancel</BtnTxt></Button3D>
                </div>
                <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)' }}>
                  {spanSnaps.length > 0
                    ? `${spanSnaps.length} snapshot(s) in this span — check before deciding:`
                    : 'No snapshots captured in this span.'}
                </div>
                {spanSnaps.length > 0 && <Filmstrip snaps={spanSnaps} big onOpen={setLightbox} />}
              </div>
            )}
          </CardRaised>

          <CardRaised style={{ padding: '18px 20px' }}>
            <Text3D as="h3" style={{ margin: '0 0 12px', fontSize: '0.95rem' }}>Manual Overrides ({data.overrides.length})</Text3D>
            {data.overrides.length === 0 && <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)' }}>None yet — drag on the timeline above to add one.</div>}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              {data.overrides.map(o => (
                <div key={o.id} className="glass-inset" style={{ display: 'flex', alignItems: 'center', gap: '10px', padding: '8px 12px', fontSize: '0.8rem' }}>
                  <span className="badge-pill" style={{ background: o.verdict === 'working' ? 'var(--success-soft)' : 'var(--danger-soft)', border: `1px solid ${segColor(o.verdict)}`, color: segColor(o.verdict) }}>
                    {o.verdict.replace('_', ' ')}
                  </span>
                  <span style={{ fontFamily: "'JetBrains Mono', monospace" }}>{clock(o.start)} – {clock(o.end)}</span>
                  <span style={{ color: 'var(--text-subtle)', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{o.note}</span>
                  <button onClick={() => delOverride(o.id)} title="Remove" style={{ border: 'none', background: 'transparent', color: 'var(--danger)', cursor: 'pointer' }}><Trash2 size={15} /></button>
                </div>
              ))}
            </div>
          </CardRaised>
        </>
      )}

      {lightbox && (
        <div onClick={() => setLightbox(null)} style={{
          position: 'fixed', inset: 0, zIndex: 1000, background: 'var(--overlay)',
          backdropFilter: 'blur(10px)', WebkitBackdropFilter: 'blur(10px)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24,
        }}>
          <div className="glass-panel" onClick={e => e.stopPropagation()} style={{ padding: 14, maxWidth: '92vw', maxHeight: '92vh', overflowY: 'auto' }}>
            <div style={{ position: 'relative', display: 'inline-block' }}>
              <img ref={lbImgRef} src={lightbox.url} alt=""
                style={{ maxWidth: '80vw', maxHeight: '64vh', borderRadius: 8, display: 'block' }} />
              <canvas ref={lbCanvasRef} style={{ position: 'absolute', left: 0, top: 0, pointerEvents: 'none' }} />
            </div>
            <div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)', textTransform: 'capitalize' }}>
                {clock(lightbox.ts)} · {(lightbox.verdict || '').replace('_', ' ')} · {(lightbox.posture || '').toLowerCase()} · {lightbox.camera}
              </span>
              <div style={{ flex: 1 }} />
              <Button3D onClick={() => setSam3Open(v => !v)}><Sparkles size={13} /><BtnTxt>{sam3Open ? 'Hide SAM 3' : 'Ask SAM 3'}</BtnTxt></Button3D>
              <Button3D onClick={() => setLightbox(null)}><BtnTxt>Close</BtnTxt></Button3D>
            </div>
            {sam3Open && (
              <div style={{ marginTop: 10 }}>
                <Sam3Panel mediaRef={lbImgRef} onResult={setSam3Result} compact />
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function Filmstrip({ snaps, big, onOpen }) {
  return (
    <div style={{ display: 'flex', gap: 6, overflowX: 'auto', paddingBottom: 4 }}>
      {snaps.map(s => (
        <button key={s.id} onClick={() => onOpen(s)} title={`${clock(s.ts)} · ${(s.verdict || '').replace('_', ' ')}`}
          style={{
            flexShrink: 0, padding: 0, border: `2px solid ${segColor(s.verdict)}`, borderRadius: 8,
            background: 'none', cursor: 'pointer', lineHeight: 0, overflow: 'hidden',
          }}>
          <img src={s.url} alt="" loading="lazy"
            style={{ height: big ? 96 : 62, width: 'auto', display: 'block' }} />
        </button>
      ))}
    </div>
  )
}

function Stat({ label, value, sub, accent }) {
  return (
    <div className="glass-inset" style={{ padding: '14px 16px' }}>
      <div style={{ fontSize: '0.62rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>{label}</div>
      <div style={{ fontSize: '1.3rem', fontWeight: 800, color: accent || 'var(--text)', marginTop: 4 }}>{value}</div>
      {sub && <div style={{ fontSize: '0.66rem', color: 'var(--text-subtle)' }}>{sub}</div>}
    </div>
  )
}

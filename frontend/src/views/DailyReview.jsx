import { useState, useEffect, useRef, useCallback } from 'react'
import { CardRaised, Button3D, BtnTxt, Text3D } from '../components/Neumorph.jsx'
import Sam3Panel, { drawSam3Overlay } from '../components/Sam3Panel.jsx'
import { CalendarDays, Download, Trash2, Check, X, Images, Sparkles, ChevronDown } from 'lucide-react'

const API = ''
const today = () => new Date().toISOString().split('T')[0]

function fmt(sec) {
  sec = Math.max(0, Math.round(sec || 0))
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60
  return h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`
}
const clock = (iso) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true })
const hourTick = (date) => date.getMinutes() === 0
  ? date.toLocaleTimeString([], { hour: 'numeric', hour12: true })
  : date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', hour12: true })
// "missing" (face not detected / no snapshot) is folded into the same red as
// not_working — the user wants a not-detected stretch to read as clearly bad/
// red on this bar, not a neutral gray; the hatch pattern applied where this
// is used (see `missingPattern` below) is what keeps it distinguishable from
// a solid not_working block, since totals already separate them numerically.
const segColor = (v) => v === 'working' ? 'var(--success)' : v === 'smoking' ? 'var(--warning)' : v === 'phone' ? '#c850dc' : 'var(--danger)'
const missingPattern = 'repeating-linear-gradient(135deg, var(--danger) 0px, var(--danger) 5px, #7a0f0f 5px, #7a0f0f 10px)'
const initialsColor = 'linear-gradient(135deg, var(--accent), var(--accent-strong))'

/* one track showing [dayStart,dayEnd) — may be the full day or a zoomed-in
   window; drag to select a span within whatever is currently shown */
function Timeline({ dayStart, dayEnd, segments, overrides, onSelect }) {
  const ref = useRef(null)
  const [drag, setDrag] = useState(null)   // {a, b} in 0..1 — visual only, while a drag is live
  const span = Math.max(1, new Date(dayEnd) - new Date(dayStart))
  const frac = (iso) => Math.min(1, Math.max(0, (new Date(iso) - new Date(dayStart)) / span))
  const timeAt = (f) => new Date(new Date(dayStart).getTime() + f * span)

  // "now" — only meaningful while the shown window actually straddles the
  // real current moment (a past day, or a view window entirely in the past,
  // has neither a now-marker nor a "hasn't happened yet" region).
  const now = new Date()
  const nowInRange = now > new Date(dayStart) && now < new Date(dayEnd)
  const nowFrac = frac(now.toISOString())

  // Tick spacing adapts to how much time is currently shown — fixed 3-hour
  // ticks make no sense once the view is zoomed down to e.g. a 20-minute
  // window, so pick a step that keeps roughly 6-10 labels on screen.
  const spanHours = span / 3600000
  const step = spanHours <= 1 ? (1 / 6) : spanHours <= 3 ? 0.5 : spanHours <= 8 ? 1 : spanHours <= 16 ? 2 : 3
  const ticks = []
  for (let h = 0; h <= spanHours + 1e-6; h += step) ticks.push(h / spanHours)
  // The regular step rarely divides the span evenly, so the last regular
  // tick can land well short of the actual end — e.g. a 10:00 am-9:39 pm
  // view stepping by 2h stops at 8 pm, silently hiding the real end of the
  // selected window. Always show the true boundary: snap the last tick to
  // it if they're already close, otherwise add it as its own label.
  if (!ticks.length) ticks.push(0)
  if (1 - ticks[ticks.length - 1] < 0.04) ticks[ticks.length - 1] = 1
  else ticks.push(1)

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
            style={{ position: 'absolute', top: s.source === 'manual' ? 20 : 0, bottom: 0, left: `${frac(s.start) * 100}%`, width: `${Math.max(0.3, (frac(s.end) - frac(s.start)) * 100)}%`, background: s.verdict === 'missing' ? missingPattern : segColor(s.verdict), opacity: s.source === 'manual' ? 1 : 0.85 }} />
        ))}
        {overrides.map((o, i) => (
          <div key={`o${i}`} style={{ position: 'absolute', top: 0, height: 18, left: `${frac(o.start) * 100}%`, width: `${Math.max(0.3, (frac(o.end) - frac(o.start)) * 100)}%`, background: segColor(o.verdict), border: '1px solid rgba(255,255,255,0.6)' }} />
        ))}
        {/* Time after "now" hasn't happened yet — never real data (the
            backend never reports segments past the current moment), so mark
            it distinctly rather than let it look like recorded activity. */}
        {nowInRange && nowFrac < 1 && (
          <div title="Hasn't happened yet" style={{
            position: 'absolute', top: 0, bottom: 0, left: `${nowFrac * 100}%`, right: 0,
            background: 'repeating-linear-gradient(135deg, var(--surface-3) 0px, var(--surface-3) 5px, var(--glass-border) 5px, var(--glass-border) 10px)',
          }} />
        )}
        {drag && (
          <div style={{ position: 'absolute', top: 0, bottom: 0, left: `${Math.min(drag.a, drag.b) * 100}%`, width: `${Math.abs(drag.b - drag.a) * 100}%`, background: 'rgba(34,211,238,0.35)', border: '1px solid var(--accent)' }} />
        )}
        {/* Current-time marker */}
        {nowInRange && (
          <div title={`Now · ${clock(now.toISOString())}`} style={{
            position: 'absolute', top: 0, bottom: 0, left: `${nowFrac * 100}%`, width: 2,
            background: 'var(--accent)', boxShadow: '0 0 4px var(--accent)', zIndex: 2,
          }} />
        )}
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.62rem', color: 'var(--text-subtle)', marginTop: 3 }}>
        {ticks.map(f => <span key={f}>{hourTick(timeAt(f))}</span>)}
      </div>
    </div>
  )
}

export default function DailyReview({ role = 'public', initialPersonId = null }) {
  const [date, setDate] = useState(today())
  const [entries, setEntries] = useState([])       // one daily_review()-shaped object per person
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [expanded, setExpanded] = useState(() => new Set(initialPersonId != null ? [String(initialPersonId)] : []))
  const [lightbox, setLightbox] = useState(null)   // { url, ts, verdict, posture, camera } — shared across cards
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

  // "the flagged person should also come here" — who has any smoking/phone
  // time today, fetched independently so a flagged person is visible without
  // going back to the Overview tab. Refreshed alongside the same 10s tick.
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

  const load = useCallback(async () => {
    setLoading(true); setErr('')
    try {
      const r = await fetch(`${API}/api/activity/daily-all?date=${date}`)
      if (r.ok) setEntries(await r.json())
      else { setEntries([]); setErr('No data') }
    } catch { setErr('Network error') }
    setLoading(false)
  }, [date])

  useEffect(() => { load() }, [load])

  // "Live" — while looking at today, poll for updates every 10s (tightened-
  // polling convention already used throughout this app) so a shift in
  // progress visibly updates without a manual refresh.
  useEffect(() => {
    if (date !== today()) return
    const t = setInterval(load, 10000)
    return () => clearInterval(t)
  }, [date, load])

  // A parent (e.g. the Activity Dashboard's "Live Overview" tab) can jump
  // straight to a specific person's today review by changing this prop.
  useEffect(() => {
    if (initialPersonId != null) {
      setExpanded(prev => new Set(prev).add(String(initialPersonId)))
      setDate(today())
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialPersonId])

  const toggle = (id) => setExpanded(prev => {
    const next = new Set(prev)
    if (next.has(id)) next.delete(id); else next.add(id)
    return next
  })
  const expand = (id) => setExpanded(prev => new Set(prev).add(id))

  return (
    <div style={{ padding: '28px 24px 48px', maxWidth: 1240, margin: '0 auto', width: '100%', display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <CardRaised style={{ padding: '22px 24px', display: 'flex', flexDirection: 'column', gap: '12px', flexShrink: 0, overflow: 'visible' }}>
        <div>
          <Text3D as="h2" style={{ margin: 0, fontSize: '1.25rem', lineHeight: 1.35, display: 'block' }}>Daily Work Review</Text3D>
          <div style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', marginTop: '4px' }}>
            Every worker's day, one card each. Drag across a card's timeline to mark a span <strong>Working</strong> or <strong>Not working</strong> — your call overrides the AI for that span in every total and the daily report.
          </div>
        </div>
        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <CalendarDays size={15} />
            <input type="date" value={date} onChange={e => setDate(e.target.value)}
              style={{ padding: '7px 12px', borderRadius: '8px', border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.82rem' }} />
          </span>
          <div style={{ flex: 1 }} />
          <span style={{ fontSize: '0.72rem', color: 'var(--text-subtle)' }}>{entries.length} personnel</span>
        </div>
        {flaggedToday.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', paddingTop: '4px', borderTop: '1px solid var(--glass-border-soft)' }}>
            <span style={{ fontSize: '0.66rem', fontWeight: 800, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-subtle)' }}>
              Flagged today:
            </span>
            {flaggedToday.map(s => (
              <button key={s.person_id} onClick={() => { setDate(today()); expand(String(s.person_id)) }}
                className="badge-pill" style={{
                  cursor: 'pointer', border: '1px solid var(--warning)',
                  background: 'var(--surface-solid)', color: 'var(--warning)',
                }}>
                {s.person_name}
                {(s.smoking_seconds || 0) > 0 && ` · smoking ${fmt(s.smoking_seconds)}`}
                {(s.phone_seconds || 0) > 0 && ` · phone ${fmt(s.phone_seconds)}`}
              </button>
            ))}
          </div>
        )}
      </CardRaised>

      {loading && entries.length === 0 && <div style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 30 }}>Loading…</div>}
      {err && !loading && entries.length === 0 && <div style={{ color: 'var(--danger)', fontSize: '0.85rem' }}>{err}</div>}

      {entries.map(entry => (
        <PersonDailyCard
          key={entry.person.id}
          entry={entry}
          date={date}
          role={role}
          expanded={expanded.has(String(entry.person.id))}
          onToggle={() => toggle(String(entry.person.id))}
          onExpand={() => expand(String(entry.person.id))}
          onOpenLightbox={setLightbox}
          onDataChanged={load}
        />
      ))}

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

/* One person's card — avatar/badge/summary + timeline always visible
   (mirrors Premises' DayBar, always shown); snapshots, manual overrides,
   the decision panel and CSV/PDF export live behind the expand chevron
   (mirrors Premises' click-to-expand row) so a personnel list of any size
   doesn't turn into a wall of filmstrips. */
function PersonDailyCard({ entry, date, role, expanded, onToggle, onExpand, onOpenLightbox, onDataChanged }) {
  const personId = entry.person.id
  const t = entry.totals
  const [pending, setPending] = useState(null)
  const [note, setNote] = useState('')
  const [daySnaps, setDaySnaps] = useState([])
  const [spanSnaps, setSpanSnaps] = useState([])
  const [snapsLoaded, setSnapsLoaded] = useState(false)
  const [viewFrom, setViewFrom] = useState('')
  const [viewTo, setViewTo] = useState('')
  const [busyErr, setBusyErr] = useState('')

  useEffect(() => { setViewFrom(''); setViewTo(''); setPending(null); setSnapsLoaded(false) }, [date, personId])

  // Snapshots are fetched lazily, only once a card is actually expanded —
  // avoids N snapshot requests firing for every collapsed card on load.
  useEffect(() => {
    if (!expanded || snapsLoaded) return
    let alive = true
    fetch(`${API}/api/activity/daily/${personId}/snapshots?date=${date}&limit=140`)
      .then(r => r.ok ? r.json() : [])
      .then(j => { if (alive) { setDaySnaps(j); setSnapsLoaded(true) } })
      .catch(() => { if (alive) setSnapsLoaded(true) })
    return () => { alive = false }
  }, [expanded, snapsLoaded, personId, date])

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
      if (r.ok) { setPending(null); setNote(''); onDataChanged() }
      else setBusyErr((await r.json()).detail || 'Failed to save')
    } catch { setBusyErr('Network error') }
  }

  const delOverride = async (id) => {
    try {
      const r = await fetch(`${API}/api/activity/daily/override/${id}`, { method: 'DELETE' })
      if (r.ok) onDataChanged()
    } catch {}
  }

  const dl = (fmtName) => {
    window.location = `${API}/api/activity/daily/${personId}/report?date=${date}&fmt=${fmtName}`
  }

  const hhmmToMs = (hhmm) => {
    const [h, m] = hhmm.split(':').map(Number)
    return (h * 60 + m) * 60000
  }
  const viewStart = viewFrom ? new Date(new Date(entry.day_start).getTime() + hhmmToMs(viewFrom)) : new Date(entry.day_start)
  const viewEnd = viewTo ? new Date(new Date(entry.day_start).getTime() + hhmmToMs(viewTo)) : new Date(entry.day_end)
  const isZoomed = !!(viewFrom || viewTo)
  const inView = (s) => !isZoomed || (new Date(s.end) > viewStart && new Date(s.start) < viewEnd)

  // Status badge — derived from the most recent effective segment. An
  // ongoing segment (its end is essentially "now") reads as a live state;
  // anything older just reflects the last known verdict for the day.
  const last = entry.effective.length ? entry.effective[entry.effective.length - 1] : null
  const isToday = date === today()
  const ongoing = isToday && last && (Date.now() - new Date(last.end).getTime()) < 15000
  const badgeVerdict = last ? last.verdict : 'missing'
  const badgeLabel = !last ? 'NO DATA'
    : badgeVerdict === 'missing' ? (ongoing ? 'NOT DETECTED' : 'MISSING')
    : badgeVerdict === 'working' ? (ongoing ? 'WORKING NOW' : 'WORKING')
    : badgeVerdict === 'not_working' ? 'NOT WORKING'
    : badgeVerdict.toUpperCase()

  return (
    <CardRaised style={{ padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, cursor: 'pointer' }} onClick={onToggle}>
        <span style={{
          width: 36, height: 36, borderRadius: '50%', flexShrink: 0,
          background: initialsColor, color: '#fff', fontWeight: 800, fontSize: '0.95rem',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}>
          {entry.person.name.slice(0, 1).toUpperCase()}
        </span>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <Text3D as="span" style={{ fontSize: '0.95rem', fontWeight: 800 }}>{entry.person.name}</Text3D>
            <span className="badge-pill" style={{
              fontSize: '0.62rem', border: `1px solid ${segColor(badgeVerdict)}`, color: segColor(badgeVerdict),
              background: 'var(--surface-solid)',
            }}>{badgeLabel}</span>
          </div>
          <div style={{ fontSize: '0.74rem', color: 'var(--text-subtle)' }}>
            Working {fmt(t.working_seconds)}
            {t.not_working_seconds > 0 && ` · Not working ${fmt(t.not_working_seconds)}`}
            {t.missing_seconds > 0 && ` · Missing ${fmt(t.missing_seconds)}`}
            {t.smoking_seconds > 0 && ` · Smoking ${fmt(t.smoking_seconds)}`}
            {t.phone_seconds > 0 && ` · Phone ${fmt(t.phone_seconds)}`}
          </div>
        </div>
        <ChevronDown size={18} style={{ transform: expanded ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s', color: 'var(--text-subtle)', flexShrink: 0 }} />
      </div>

      <Timeline
        dayStart={viewStart.toISOString()} dayEnd={viewEnd.toISOString()}
        segments={entry.effective.filter(inView)} overrides={entry.overrides.filter(inView)}
        onSelect={(s, e) => { onExpand(); setPending({ start: s, end: e }); setNote('') }}
      />

      {expanded && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(130px, 1fr))', gap: '10px' }}>
            <Stat label="Working" value={fmt(t.working_seconds)} accent="var(--success)" sub={`${t.working_pct}%`} />
            <Stat label="Not working" value={fmt(t.not_working_seconds)} accent="var(--danger)" />
            <Stat label="Smoking (est.)" value={fmt(t.smoking_seconds)} accent="var(--warning)" />
            <Stat label="Phone (est.)" value={fmt(t.phone_seconds)} accent="#c850dc" />
            <Stat label="Missing (not detected)" value={fmt(t.missing_seconds)} accent="var(--danger)" />
            <Stat label="Manually reviewed" value={fmt(t.manual_override_seconds)} accent="var(--accent)" />
          </div>

          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.72rem', color: 'var(--text-subtle)' }}>
              <span>View</span>
              <input type="time" value={viewFrom} onChange={e => setViewFrom(e.target.value)}
                style={{ padding: '4px 8px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.74rem' }} />
              <span>to</span>
              <input type="time" value={viewTo} onChange={e => setViewTo(e.target.value)}
                style={{ padding: '4px 8px', borderRadius: 6, border: '1px solid var(--border)', background: 'var(--surface-solid)', color: 'var(--text)', fontSize: '0.74rem' }} />
              {isZoomed && (
                <button onClick={() => { setViewFrom(''); setViewTo('') }}
                  className="badge-pill" style={{ cursor: 'pointer', border: '1px solid var(--accent)', color: 'var(--accent)', background: 'var(--surface-solid)' }}>
                  Full day
                </button>
              )}
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <Button3D onClick={() => dl('csv')}><Download size={13} /><BtnTxt>CSV</BtnTxt></Button3D>
              <Button3D onClick={() => dl('pdf')}><Download size={13} /><BtnTxt>PDF report</BtnTxt></Button3D>
            </div>
          </div>

          {busyErr && <div style={{ color: 'var(--danger)', fontSize: '0.8rem' }}>{busyErr}</div>}

          <div>
            <div style={{ fontSize: '0.66rem', fontWeight: 800, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: 6, display: 'flex', alignItems: 'center', gap: 6 }}>
              <Images size={13} /> Snapshots ({daySnaps.length})
            </div>
            {!snapsLoaded ? (
              <div style={{ fontSize: '0.76rem', color: 'var(--text-subtle)' }}>Loading…</div>
            ) : daySnaps.length > 0 ? (
              <Filmstrip snaps={daySnaps} onOpen={onOpenLightbox} />
            ) : (
              <div className="glass-inset" style={{ padding: '12px 14px', fontSize: '0.76rem', color: 'var(--text-subtle)' }}>
                No snapshots captured for this day yet — they're taken periodically while a registered person is recognized on camera.
              </div>
            )}
          </div>

          {pending && (
            <div className="glass-inset" style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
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
              {spanSnaps.length > 0 && <Filmstrip snaps={spanSnaps} big onOpen={onOpenLightbox} />}
            </div>
          )}

          <div>
            <Text3D as="h4" style={{ margin: '0 0 8px', fontSize: '0.85rem' }}>Manual Overrides ({entry.overrides.length})</Text3D>
            {entry.overrides.length === 0 && <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)' }}>None yet — drag on the timeline above to add one.</div>}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              {entry.overrides.map(o => (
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
          </div>
        </>
      )}
    </CardRaised>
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

import { useState, useEffect, useCallback, useRef } from 'react'
import {
  CardRaised, Button3D, BtnTxt, Text3D, NeuInput, NeuBadge, PulseDot,
} from '../components/Neumorph.jsx'
import {
  Fingerprint, LogIn, LogOut, CheckCircle2, XCircle, AlertTriangle,
  Settings, Wifi, WifiOff, Loader2, UserCheck, ScanLine, Users, MinusCircle,
} from 'lucide-react'

const API = ''

/* ── Abstracted scanner states — never expose raw biometric data, only
   these high-level states, per the feature's own explicit requirement. ── */
const IDLE_RESET_MS = 3200
const ROSTER_POLL_MS = 8000

function fmtClock(iso) {
  if (!iso) return '—'
  try { return new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', second: '2-digit', hour12: true }) }
  catch { return '—' }
}

/* 24-hour "HH:MM" (as stored/returned by the backend) → 12-hour "h:MM AM/PM". */
function fmt12(hhmm) {
  if (!hhmm) return '—'
  const [h, m] = hhmm.split(':').map(Number)
  if (Number.isNaN(h) || Number.isNaN(m)) return hhmm
  const period = h >= 12 ? 'PM' : 'AM'
  const h12 = h % 12 === 0 ? 12 : h % 12
  return `${h12}:${String(m).padStart(2, '0')} ${period}`
}

/* ── Central scanner visual ─────────────────────────────────────────────── */
function ScannerVisual({ phase }) {
  const cfg = {
    ready:       { color: 'var(--text-subtle)', label: 'READY — PLACE FINGER ANYTIME', pulse: true },
    scanning:    { color: 'var(--accent)', label: 'READING FINGERPRINT…', pulse: true },
    finger:      { color: 'var(--accent)', label: 'FINGER DETECTED', pulse: true },
    verifying:   { color: 'var(--warning)', label: 'VERIFYING…', pulse: true },
    identified:  { color: 'var(--success)', label: 'IDENTITY VERIFIED', pulse: false },
    success:     { color: 'var(--success)', label: 'SUCCESS', pulse: false },
    error:       { color: 'var(--danger)', label: 'NOT RECOGNIZED', pulse: false },
    disconnected:{ color: 'var(--danger)', label: 'DEVICE DISCONNECTED', pulse: false },
  }[phase] || { color: 'var(--text-subtle)', label: 'READY', pulse: false }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '18px' }}>
      <div style={{
        width: 140, height: 140, borderRadius: '50%',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: 'var(--surface-2)',
        boxShadow: cfg.pulse
          ? `0 0 0 8px ${cfg.color}18, 0 0 30px ${cfg.color}40`
          : `inset 4px 4px 10px var(--neu-dark), inset -4px -4px 10px var(--neu-light)`,
        border: `2px solid ${cfg.color}55`,
        transition: 'box-shadow 0.25s ease',
      }}>
        {phase === 'verifying'
          ? <Loader2 size={56} strokeWidth={1.4} color={cfg.color} className="spin" />
          : <Fingerprint size={56} strokeWidth={1.3} color={cfg.color} />}
      </div>
      <div style={{
        fontSize: '0.85rem', fontWeight: 800, letterSpacing: '0.1em', textTransform: 'uppercase',
        color: cfg.color, textAlign: 'center',
      }}>
        {cfg.label}
      </div>
      <style>{`
        .spin { animation: spin 1s linear infinite; }
        @keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
      `}</style>
    </div>
  )
}

/* ── Result banner (Section 25 states rendered as clear, distinct cards) ─── */
function ResultBanner({ outcome }) {
  if (!outcome) return null
  const { kind, title, detail } = outcome
  const cfg = {
    success: { icon: CheckCircle2, color: 'var(--success)', bg: 'rgba(22,163,74,0.08)' },
    warn:    { icon: AlertTriangle, color: 'var(--warning)', bg: 'rgba(217,119,6,0.08)' },
    error:   { icon: XCircle, color: 'var(--danger)', bg: 'rgba(220,38,38,0.08)' },
  }[kind] || { icon: AlertTriangle, color: 'var(--text-subtle)', bg: 'var(--surface-2)' }
  const Icon = cfg.icon
  return (
    <div style={{
      display: 'flex', alignItems: 'flex-start', gap: '12px',
      padding: '14px 18px', borderRadius: '12px',
      background: cfg.bg, border: `1px solid ${cfg.color}55`,
      width: '100%', maxWidth: 440,
    }}>
      <Icon size={20} color={cfg.color} style={{ flexShrink: 0, marginTop: 1 }} />
      <div>
        <div style={{ fontSize: '0.9rem', fontWeight: 700, color: cfg.color }}>{title}</div>
        {detail && <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '3px' }}>{detail}</div>}
      </div>
    </div>
  )
}

/* ── Window status card (Check In / Check Out) — server-computed only ────── */
function WindowCard({ icon: Icon, label, open, start, end, lastAction }) {
  return (
    <CardRaised style={{ padding: '16px 18px', flex: 1, minWidth: 200 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '10px' }}>
        <Icon size={18} color={open ? 'var(--success)' : 'var(--text-subtle)'} />
        <span style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>{label}</span>
        <span style={{ marginLeft: 'auto' }}>
          <NeuBadge text={open ? 'OPEN' : 'CLOSED'} color={open ? 'var(--success)' : 'var(--danger)'} />
        </span>
      </div>
      <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)' }}>
        Window: {fmt12(start)} – {fmt12(end)}
      </div>
      {lastAction && (
        <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '4px' }}>
          Last: {lastAction}
        </div>
      )}
    </CardRaised>
  )
}

/* ── Roster — who is checked in and who is not ────────────────────────────
   Every active person, refreshed on a timer and after every scan, so the
   kiosk (or anyone watching it) can see attendance status live without
   opening a separate report. */
const ROSTER_STATUS_CFG = {
  checked_in:     { label: 'Checked In', color: 'var(--success)' },
  checked_out:    { label: 'Checked Out', color: 'var(--info)' },
  not_checked_in: { label: 'Not Checked In', color: 'var(--text-subtle)' },
}

function RosterPanel({ roster, loading }) {
  const [filter, setFilter] = useState('all') // all | checked_in | not_checked_in | checked_out
  const counts = {
    checked_in: roster.filter(r => r.status === 'checked_in').length,
    checked_out: roster.filter(r => r.status === 'checked_out').length,
    not_checked_in: roster.filter(r => r.status === 'not_checked_in').length,
  }
  const visible = filter === 'all' ? roster : roster.filter(r => r.status === filter)

  return (
    <CardRaised style={{ padding: '20px 22px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '14px', flexWrap: 'wrap' }}>
        <Users size={18} color="var(--accent)" />
        <Text3D as="h3" style={{ fontSize: '0.95rem', margin: 0 }}>Today's Attendance</Text3D>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {['all', 'checked_in', 'not_checked_in', 'checked_out'].map(f => (
            <button key={f} onClick={() => setFilter(f)} style={{
              padding: '4px 12px', borderRadius: '999px', cursor: 'pointer',
              fontSize: '0.7rem', fontWeight: 700, border: '1px solid var(--border)',
              background: filter === f ? 'var(--accent)' : 'var(--surface-2)',
              color: filter === f ? '#fff' : 'var(--text-muted)',
              transition: 'all 150ms',
            }}>
              {f === 'all' ? `All (${roster.length})`
                : f === 'checked_in' ? `Checked In (${counts.checked_in})`
                : f === 'checked_out' ? `Checked Out (${counts.checked_out})`
                : `Not Checked In (${counts.not_checked_in})`}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)', padding: '12px 0' }}>Loading roster…</div>
      ) : visible.length === 0 ? (
        <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)', padding: '12px 0' }}>No one matches this filter.</div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', maxHeight: '360px', overflowY: 'auto' }}>
          {visible.map(p => {
            const sc = ROSTER_STATUS_CFG[p.status]
            return (
              <div key={p.person_id} style={{
                display: 'flex', alignItems: 'center', gap: '10px',
                padding: '9px 12px', borderRadius: '8px',
                background: 'var(--surface-2)', border: '1px solid var(--border)',
              }}>
                {p.status === 'not_checked_in'
                  ? <MinusCircle size={14} color={sc.color} style={{ flexShrink: 0 }} />
                  : <CheckCircle2 size={14} color={sc.color} style={{ flexShrink: 0 }} />}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: '0.82rem', fontWeight: 600, color: 'var(--text)' }}>
                    {p.name} {!p.enrolled && <span style={{ fontSize: '0.65rem', color: 'var(--text-subtle)', fontWeight: 500 }}>(not enrolled)</span>}
                  </div>
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)' }}>
                    {p.employee_id || '—'} · {p.department || '—'}
                  </div>
                </div>
                <div style={{ textAlign: 'right', flexShrink: 0 }}>
                  <NeuBadge text={sc.label} color={sc.color} />
                  {(p.check_in_time || p.check_out_time) && (
                    <div style={{ fontSize: '0.65rem', color: 'var(--text-subtle)', marginTop: '3px' }}>
                      {p.check_in_time && `In ${fmtClock(p.check_in_time)}`}
                      {p.check_in_time && p.check_out_time && ' · '}
                      {p.check_out_time && `Out ${fmtClock(p.check_out_time)}`}
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}
    </CardRaised>
  )
}

/* ── SuperAdmin-only window settings card ─────────────────────────────────
   Rendered only when role === 'superadmin' — and disappears immediately on
   logout because it reads `role` from the same prop every other page
   already threads through, not a locally-cached flag. The Save action
   sends the real bearer token; the backend independently re-verifies the
   session belongs to a superadmin (see auth_service.require_role) — a
   normal user calling this endpoint directly gets a real 401/403, not
   just a hidden button. */
function SuperAdminWindowSettings({ config, onSaved }) {
  const [form, setForm] = useState({
    checkin_start: config.checkin_start || '', checkin_end: config.checkin_end || '',
    checkout_start: config.checkout_start || '', checkout_end: config.checkout_end || '',
  })
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null) // {ok, text}

  useEffect(() => {
    setForm({
      checkin_start: config.checkin_start || '', checkin_end: config.checkin_end || '',
      checkout_start: config.checkout_start || '', checkout_end: config.checkout_end || '',
    })
  }, [config.checkin_start, config.checkin_end, config.checkout_start, config.checkout_end])

  const set = k => e => setForm(f => ({ ...f, [k]: e.target.value }))

  const save = async () => {
    setBusy(true); setMsg(null)
    const token = localStorage.getItem('pehchan_token')
    try {
      const r = await fetch(`${API}/api/attendance/fingerprint/config`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(form),
      })
      if (r.ok) {
        setMsg({ ok: true, text: 'Attendance windows updated.' })
        onSaved?.()
      } else {
        const data = await r.json().catch(() => ({}))
        setMsg({ ok: false, text: data.detail || `Save failed (${r.status})` })
      }
    } catch {
      setMsg({ ok: false, text: 'Network error.' })
    } finally { setBusy(false) }
  }

  return (
    <CardRaised style={{ padding: '20px 22px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px' }}>
        <Settings size={18} color="var(--accent)" />
        <Text3D as="h3" style={{ fontSize: '0.95rem', margin: 0 }}>SuperAdmin — Attendance Window Settings</Text3D>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '14px', marginBottom: '14px' }}>
        <div>
          <label style={fieldLabel}>Check-In Start</label>
          <NeuInput type="time" value={form.checkin_start} onChange={set('checkin_start')} style={fieldInput} />
        </div>
        <div>
          <label style={fieldLabel}>Check-In End</label>
          <NeuInput type="time" value={form.checkin_end} onChange={set('checkin_end')} style={fieldInput} />
        </div>
        <div>
          <label style={fieldLabel}>Check-Out Start</label>
          <NeuInput type="time" value={form.checkout_start} onChange={set('checkout_start')} style={fieldInput} />
        </div>
        <div>
          <label style={fieldLabel}>Check-Out End</label>
          <NeuInput type="time" value={form.checkout_end} onChange={set('checkout_end')} style={fieldInput} />
        </div>
      </div>
      {msg && (
        <div style={{
          fontSize: '0.78rem', padding: '9px 12px', borderRadius: '8px', marginBottom: '12px',
          color: msg.ok ? 'var(--success)' : 'var(--danger)',
          background: msg.ok ? 'rgba(22,163,74,0.08)' : 'rgba(220,38,38,0.08)',
          border: `1px solid ${msg.ok ? 'var(--success)' : 'var(--danger)'}40`,
        }}>
          {msg.text}
        </div>
      )}
      <Button3D onClick={save} disabled={busy} blue>
        <BtnTxt>{busy ? 'Saving…' : 'Save Windows'}</BtnTxt>
      </Button3D>
    </CardRaised>
  )
}

const fieldLabel = {
  display: 'block', fontSize: '0.68rem', fontWeight: 700, color: 'var(--text-subtle)',
  textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: '6px',
}
const fieldInput = { width: '100%', padding: '9px 12px', fontSize: '0.85rem' }

/* ════════════════════════════════════════════════════════════════════════
   Main page
   ════════════════════════════════════════════════════════════════════════ */
export default function CheckInOut({ role = 'public' }) {
  const [config, setConfig] = useState(null)
  const [scannerStatus, setScannerStatus] = useState(null)
  const [enrolledPersons, setEnrolledPersons] = useState([])
  const [simulatePersonId, setSimulatePersonId] = useState('')
  const [phase, setPhase] = useState('ready')   // ready|scanning|finger|verifying|identified|success|error|disconnected
  const [identified, setIdentified] = useState(null)
  const [outcome, setOutcome] = useState(null)
  const [busy, setBusy] = useState(false)
  const [lastCheckIn, setLastCheckIn] = useState(null)
  const [lastCheckOut, setLastCheckOut] = useState(null)
  const [roster, setRoster] = useState([])
  const [rosterLoading, setRosterLoading] = useState(true)
  const resetTimer = useRef(null)

  const loadConfig = useCallback(() => {
    fetch(`${API}/api/attendance/fingerprint/config`).then(r => r.ok ? r.json() : null).then(d => d && setConfig(d)).catch(() => {})
  }, [])
  const loadScannerStatus = useCallback(() => {
    fetch(`${API}/api/attendance/fingerprint/scanner/status`).then(r => r.ok ? r.json() : null).then(d => d && setScannerStatus(d)).catch(() => setScannerStatus(null))
  }, [])
  const loadEnrolled = useCallback(() => {
    fetch(`${API}/api/attendance/fingerprint/enrolled-persons`).then(r => r.ok ? r.json() : []).then(d => {
      setEnrolledPersons(Array.isArray(d) ? d : [])
      setSimulatePersonId(prev => prev || (d && d[0] ? String(d[0].person_id) : ''))
    }).catch(() => {})
  }, [])
  const loadRoster = useCallback(() => {
    fetch(`${API}/api/attendance/fingerprint/roster`).then(r => r.ok ? r.json() : null).then(d => {
      if (d) setRoster(Array.isArray(d.items) ? d.items : [])
    }).catch(() => {}).finally(() => setRosterLoading(false))
  }, [])

  useEffect(() => {
    loadConfig(); loadScannerStatus(); loadEnrolled(); loadRoster()
    const t1 = setInterval(loadConfig, 5000)
    const t2 = setInterval(loadScannerStatus, 5000)
    const t3 = setInterval(loadRoster, ROSTER_POLL_MS)
    return () => { clearInterval(t1); clearInterval(t2); clearInterval(t3) }
  }, [loadConfig, loadScannerStatus, loadEnrolled, loadRoster])

  useEffect(() => () => resetTimer.current && clearTimeout(resetTimer.current), [])

  const scheduleReset = () => {
    resetTimer.current && clearTimeout(resetTimer.current)
    resetTimer.current = setTimeout(() => {
      setPhase('ready'); setIdentified(null); setOutcome(null)
    }, IDLE_RESET_MS)
  }

  const isMock = scannerStatus?.adapter === 'mock' || config?.adapter_kind === 'mock'
  const connected = scannerStatus ? scannerStatus.connected : false

  /* The scanner stays "on" the whole time — there is no separate Check In
     / Check Out button to press. Placing a finger (or, in dev/mock mode,
     clicking the single scan trigger below) always runs the same flow:
     capture → identify → auto-mark. auto-mark itself decides whether that
     scan is a check-in or a check-out from the person's attendance state
     and the current, server-computed window — never from a frontend
     choice. On real MFS110 hardware this same call would be driven by a
     background listener for the device's own "finger placed" event
     instead of a click; see biometric_service.MFS110Adapter. */
  const runScan = async () => {
    if (busy) return
    if (!connected) {
      setPhase('disconnected')
      setOutcome({ kind: 'error', title: 'Device Disconnected', detail: 'The MFS110 scanner is not connected.' })
      scheduleReset()
      return
    }
    if (isMock && !simulatePersonId) {
      setOutcome({ kind: 'warn', title: 'No person selected', detail: 'Pick a person in "Simulate scan as…" first (dev/mock only).' })
      return
    }

    setBusy(true); setOutcome(null); setIdentified(null)
    setPhase('scanning')
    try {
      const capRes = await fetch(`${API}/api/attendance/fingerprint/scanner/capture`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(isMock ? { simulate_person_id: Number(simulatePersonId) } : {}),
      })
      if (!capRes.ok) {
        const d = await capRes.json().catch(() => ({}))
        setPhase('disconnected')
        setOutcome({ kind: 'error', title: 'Scanner Error', detail: d.detail || 'Could not capture a fingerprint.' })
        scheduleReset(); setBusy(false); return
      }
      const { scan_id } = await capRes.json()

      setPhase('finger')
      await new Promise(res => setTimeout(res, 350))
      setPhase('verifying')

      const idRes = await fetch(`${API}/api/attendance/fingerprint/identify`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scan_id }),
      })
      const idData = await idRes.json().catch(() => ({}))
      if (!idData.matched) {
        setPhase('error')
        setOutcome({ kind: 'error', title: 'Unknown Fingerprint', detail: 'This fingerprint is not enrolled for any active person.' })
        scheduleReset(); setBusy(false); return
      }
      setIdentified(idData)
      setPhase('identified')
      await new Promise(res => setTimeout(res, 400))

      const markRes = await fetch(`${API}/api/attendance/fingerprint/auto-mark`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ person_id: idData.person_id }),
      })
      const markData = await markRes.json().catch(() => ({}))

      const outcomeFor = () => {
        switch (markData.status) {
          case 'success':
            if (markData.action === 'check-in') setLastCheckIn({ name: idData.name, time: markData.check_in_time })
            else setLastCheckOut({ name: idData.name, time: markData.check_out_time })
            return {
              kind: 'success',
              title: markData.action === 'check-in' ? 'Check-In Success' : 'Check-Out Success',
              detail: `${idData.name} · ${fmtClock(markData.action === 'check-in' ? markData.check_in_time : markData.check_out_time)}`,
            }
          case 'already_checked_in':
            return { kind: 'warn', title: 'Already Checked In', detail: `${markData.name} already checked in at ${fmtClock(markData.check_in_time)}.` }
          case 'already_checked_out':
            return { kind: 'warn', title: 'Already Checked Out', detail: `${markData.name} already checked out at ${fmtClock(markData.check_out_time)}.` }
          case 'no_checkin':
            return { kind: 'error', title: 'Check-Out Without Check-In', detail: 'No check-in record found for today — cannot check out.' }
          case 'window_closed': {
            const s = markData.checkin_start || markData.checkout_start
            const e = markData.checkin_end || markData.checkout_end
            return { kind: 'error', title: 'Attendance Window Closed', detail: `Allowed window: ${fmt12(s)} – ${fmt12(e)}.` }
          }
          case 'not_found':
            return { kind: 'error', title: 'Person Not Eligible', detail: 'This person is not an active, registered person.' }
          default:
            return { kind: 'error', title: 'Unexpected Error', detail: 'Could not complete the request.' }
        }
      }

      setPhase(markData.status === 'success' ? 'success' : 'error')
      setOutcome(outcomeFor())
      loadRoster()
    } catch {
      setPhase('error')
      setOutcome({ kind: 'error', title: 'Network Error', detail: 'Could not reach the attendance service.' })
    } finally {
      setBusy(false)
      scheduleReset()
    }
  }

  return (
    <div style={{ padding: '32px', maxWidth: '1100px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '22px' }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <h1 style={{ fontSize: '1.2rem', fontWeight: 700, letterSpacing: '0.08em', color: 'var(--text)', margin: 0 }}>
            CHECK IN / CHECK OUT
          </h1>
          <p style={{ color: 'var(--text-subtle)', fontSize: '0.78rem', margin: '5px 0 0' }}>
            Fingerprint attendance kiosk · Mantra MFS110 · scanner always on
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <PulseDot color={connected ? 'var(--success)' : 'var(--danger)'} size={8} pulse={connected} />
          <span style={{ fontSize: '0.75rem', fontWeight: 700, color: connected ? 'var(--success)' : 'var(--danger)' }}>
            {connected ? 'Scanner Connected' : 'Scanner Disconnected'}
          </span>
          {connected ? <Wifi size={16} color="var(--success)" /> : <WifiOff size={16} color="var(--danger)" />}
          {isMock && <NeuBadge text="MOCK ADAPTER (DEV)" color="var(--warning)" />}
        </div>
      </div>

      {/* Window status cards */}
      {config && (
        <div style={{ display: 'flex', gap: '14px', flexWrap: 'wrap' }}>
          <WindowCard icon={LogIn} label="Check In" open={config.checkin_open} start={config.checkin_start} end={config.checkin_end}
            lastAction={lastCheckIn ? `${lastCheckIn.name} at ${fmtClock(lastCheckIn.time)}` : null} />
          <WindowCard icon={LogOut} label="Check Out" open={config.checkout_open} start={config.checkout_start} end={config.checkout_end}
            lastAction={lastCheckOut ? `${lastCheckOut.name} at ${fmtClock(lastCheckOut.time)}` : null} />
        </div>
      )}

      {/* Central scanner card — no Check In / Check Out choice; the
          scanner just stays on and the server decides the direction. */}
      <CardRaised style={{ padding: '36px 24px', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '24px' }}>
        <ScannerVisual phase={phase} />

        {identified && phase === 'identified' && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: '0.85rem', color: 'var(--text)' }}>
            <UserCheck size={18} color="var(--success)" />
            <b>{identified.name}</b>
            <span style={{ color: 'var(--text-subtle)' }}>· {identified.employee_id || '—'} · {identified.department || '—'}</span>
          </div>
        )}

        <ResultBanner outcome={outcome} />

        {isMock && (
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '0.75rem', color: 'var(--text-subtle)' }}>
              <ScanLine size={14} />
              <span>Simulate scan as (dev only):</span>
              <select value={simulatePersonId} onChange={e => setSimulatePersonId(e.target.value)}
                style={{ padding: '5px 10px', borderRadius: '6px', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)', fontSize: '0.75rem' }}>
                {enrolledPersons.length === 0 && <option value="">No enrolled persons</option>}
                {enrolledPersons.map(p => <option key={p.person_id} value={p.person_id}>{p.name} ({p.employee_id})</option>)}
              </select>
            </div>
            <Button3D blue onClick={runScan} disabled={busy} style={{ padding: '16px 32px', display: 'inline-flex', alignItems: 'center', gap: '10px' }}>
              <Fingerprint size={18} /> <BtnTxt style={{ fontSize: '0.95rem', fontWeight: 700 }}>SIMULATE FINGER PLACEMENT</BtnTxt>
            </Button3D>
            <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', textAlign: 'center', maxWidth: 420 }}>
              On the real MFS110 this happens automatically the instant a finger is placed —
              no button, no choosing Check In or Check Out. This trigger only stands in for
              that physical event while running on the mock adapter.
            </div>
          </>
        )}
      </CardRaised>

      {/* Today's roster — who is checked in and who is not */}
      <RosterPanel roster={roster} loading={rosterLoading} />

      {/* SuperAdmin-only settings — vanishes immediately if role isn't
          superadmin (e.g. right after logout, since `role` is re-read from
          the same prop App.jsx already threads to every page). */}
      {role === 'superadmin' && config && (
        <SuperAdminWindowSettings config={config} onSaved={loadConfig} />
      )}
    </div>
  )
}

import { useState, useEffect, useCallback, useMemo } from 'react'
import { createPortal } from 'react-dom'
import * as XLSX from 'xlsx'
import { to12h, fmtTimeIST } from '../utils/time.js'
import {
  rankAbbr, CATEGORIES, RANKS_BY_CATEGORY, ARMS_SERVICES,
  GROUPS, CLASSES, TRADES, DESIGNATION_GROUPS, DESIGNATIONS_BY_GROUP,
} from '../personnelData.js'
import Pager from '../components/Pager.jsx'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuInput, NeuSelect } from '../components/Neumorph.jsx'
import {
  FileDown, FileSpreadsheet, FileText, Search, Filter, XCircle,
  LogIn, LogOut, Clock, Coffee, Percent, AlertTriangle, List,
  BadgeCheck, HelpCircle, X, CalendarClock, Wallet,
} from 'lucide-react'

const ICON = { size: 18, stroke: 1.5 }

// Same convention as the Personnel Directory export: a field that doesn't
// apply to a row's type shows NA_MARKER; one that applies but was never
// filled in (pending_details) shows PENDING_MARKER.
const NA_MARKER      = '--- NA ---'
const PENDING_MARKER = 'Not entered yet'
const MIL_ONLY_FIELDS = new Set(['rank', 'arm_service', 'unit'])
const CIV_ONLY_FIELDS = new Set(['group_hq', 'personnel_class', 'trade'])
const DETAIL_FIELDS   = new Set([
  'number', 'category', 'rank', 'arm_service', 'unit', 'appointment',
  'group_hq', 'personnel_class', 'trade', 'section',
])

/* ── Personnel filter panel field styles ────────────────────────────────────── */
const filterLabelStyle = { fontSize: '0.72rem', fontWeight: 700, color: 'var(--warning)', display: 'block', marginBottom: '6px', textTransform: 'uppercase', letterSpacing: '0.08em' }
const filterSelectStyle = (minWidth) => ({ border: '1.5px solid var(--warning)', borderRadius: '7px', padding: '8px 10px', fontSize: '0.83rem', color: 'var(--text)', background: 'var(--surface)', outline: 'none', fontFamily: 'inherit', fontWeight: 600, cursor: 'pointer', minWidth: `${minWidth}px` })

/* ── Status config ──────────────────────────────────────────────────────────── */
const STATUS_CFG = {
  present:          { label: 'Present',                        bg: 'var(--success-soft)', color: 'var(--success)', border: 'var(--success)', icon: '✓' },
  late_arrival:     { label: 'Late Arrival',                    bg: 'var(--warning-soft)', color: 'var(--warning)', border: 'var(--warning)', icon: '' },
  late_cutoff:      { label: 'Present – Late (After 10 AM)',    bg: 'var(--danger-soft)',  color: 'var(--danger)',  border: 'var(--danger)',  icon: '⚠' },
  short_attendance: { label: 'Short Attendance',                bg: 'var(--danger-soft)',  color: 'var(--danger)',  border: 'var(--danger)',  icon: '↓' },
  absent:           { label: 'Absent',                          bg: 'var(--surface-3)',    color: 'var(--text-muted)', border: 'var(--border-strong)', icon: '✕' },
}

function StatusBadge({ status }) {
  const cfg = STATUS_CFG[status] || STATUS_CFG.absent
  return (
    <span style={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: '4px',
      padding: '5px 11px',
      borderRadius: '999px',
      fontSize: '0.75rem',
      fontWeight: 700,
      letterSpacing: '0.4px',
      background: cfg.bg,
      color: cfg.color,
      border: `1.5px solid ${cfg.border}`,
      whiteSpace: 'nowrap',
      boxShadow: `0 2px 8px ${cfg.bg}80`,
      animation: 'badge-fade-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
      willChange: 'opacity, transform'
    }}>
      {cfg.icon} {cfg.label}
    </span>
  )
}

function KpiCard({ label, value, sub, accent, icon }) {
  return (
    <div style={{
      background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
      border: '1.5px solid var(--border)',
      borderRadius: '12px',
      padding: '20px 22px',
      boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04), inset 0 0 1px rgba(255, 255, 255, 0.8)',
      display: 'flex',
      flexDirection: 'column',
      gap: '8px',
      flex: '1 1 140px',
      minWidth: '130px',
      transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
      animation: 'kpi-card-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) both',
      willChange: 'transform, box-shadow, border-color',
      cursor: 'default'
    }}
    onMouseOver={e => {
      e.currentTarget.style.boxShadow = '0 4px 16px rgba(0, 0, 0, 0.08), inset 0 0 1px rgba(255, 255, 255, 0.8)'
      e.currentTarget.style.borderColor = 'var(--border-strong)'
      e.currentTarget.style.transform = 'translateY(-2px)'
    }}
    onMouseOut={e => {
      e.currentTarget.style.boxShadow = '0 2px 8px rgba(0, 0, 0, 0.04), inset 0 0 1px rgba(255, 255, 255, 0.8)'
      e.currentTarget.style.borderColor = 'var(--border)'
      e.currentTarget.style.transform = 'translateY(0)'
    }}
    >
      <div style={{ fontSize: '1.6rem', lineHeight: 1, opacity: 0.9 }}>{icon}</div>
      <div style={{
        fontSize: '1.8rem',
        fontWeight: 800,
        color: accent || 'var(--text)',
        lineHeight: 1,
        marginTop: '4px',
        background: accent && accent.startsWith('#') && accent !== 'var(--text)' ? `linear-gradient(135deg, ${accent} 0%, ${accent}dd 100%)` : 'none',
        WebkitBackgroundClip: accent && accent.startsWith('#') && accent !== 'var(--text)' ? 'text' : 'unset',
        WebkitTextFillColor: accent && accent.startsWith('#') && accent !== 'var(--text)' ? 'transparent' : 'unset',
        backgroundClip: accent && accent.startsWith('#') && accent !== 'var(--text)' ? 'text' : 'unset',
        color: accent || 'var(--text)',
      }}>
        {value ?? '—'}
      </div>
      <div style={{
        fontSize: '0.73rem',
        fontWeight: 700,
        color: 'var(--text-muted)',
        textTransform: 'uppercase',
        letterSpacing: '0.08em'
      }}>
        {label}
      </div>
      {sub && (
        <div style={{
          fontSize: '0.7rem',
          color: 'var(--text-subtle)',
          marginTop: '2px',
          fontWeight: 500
        }}>
          {sub}
        </div>
      )}
    </div>
  )
}

/* ── Shift timeline bar ─────────────────────────────────────────────────────── */
function ShiftTimeline({ sessions, shiftStartH, shiftEndH }) {
  const shiftStartMins = shiftStartH * 60
  const shiftEndMins   = shiftEndH   * 60
  const totalMins      = shiftEndMins - shiftStartMins
  if (totalMins <= 0) return null

  function pct(mins) { return ((mins - shiftStartMins) / totalMins) * 100 }

  const tickHours = []
  for (let h = shiftStartH; h <= shiftEndH; h++) {
    tickHours.push(h)
  }

  return (
    <div style={{ marginTop: '6px' }}>
      {/* Bar */}
      <div style={{
        position: 'relative',
        height: '24px',
        borderRadius: '6px',
        background: 'linear-gradient(90deg, var(--surface-3) 0%, var(--surface-2) 100%)',
        overflow: 'hidden',
        border: '1.5px solid var(--border)',
        boxShadow: 'inset 0 1px 2px rgba(0, 0, 0, 0.04)',
      }}>
        {sessions.map((sess, i) => {
          const [sh, sm] = sess.in.split(':').map(Number)
          const [eh, em] = sess.out.split(':').map(Number)
          const startM = sh * 60 + sm
          const endM   = eh * 60 + em
          const left   = pct(startM)
          const width  = pct(endM) - pct(startM)
          return (
            <div key={i} style={{
              position: 'absolute',
              top: 0,
              height: '100%',
              left: `${left}%`,
              width: `${Math.max(width, 0.5)}%`,
              background: 'linear-gradient(90deg, var(--success) 0%, var(--success) 100%)',
              borderRadius: '4px',
              title: `${sess.in}–${sess.out} (${sess.duration_str})`,
              boxShadow: '0 2px 8px rgba(34, 197, 94, 0.3)',
              transition: 'all 0.3s ease',
              willChange: 'none'
            }} title={`Session ${i+1}: ${to12h(sess.in)}–${to12h(sess.out)} (${sess.duration_str})`}
            onMouseOver={e => {
              e.currentTarget.style.boxShadow = '0 4px 12px rgba(34, 197, 94, 0.5)'
              e.currentTarget.style.filter = 'brightness(1.1)'
            }}
            onMouseOut={e => {
              e.currentTarget.style.boxShadow = '0 2px 8px rgba(34, 197, 94, 0.3)'
              e.currentTarget.style.filter = 'brightness(1)'
            }}
            />
          )
        })}
      </div>
      {/* Hour ticks */}
      <div style={{ position: 'relative', height: '16px', marginTop: '4px' }}>
        {tickHours.map(h => (
          <span key={h} style={{
            position: 'absolute',
            left: `${pct(h * 60)}%`,
            transform: 'translateX(-50%)',
            fontSize: '0.6rem',
            color: 'var(--text-subtle)',
            fontWeight: 600,
            letterSpacing: '0.3px'
          }}>
            {to12h(`${String(h).padStart(2,'0')}:00`)}
          </span>
        ))}
      </div>
    </div>
  )
}

/* ── Per-person detail modal ────────────────────────────────────────────────── */
const LOGS_PAGE_SIZE = 50

function PersonDetailModal({ record, shift, onClose }) {
  const [logs, setLogs] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)

  // Server-side pagination: only one page of logs is fetched at a time so a
  // person with thousands of detections doesn't load everything at once.
  useEffect(() => {
    const params = new URLSearchParams({
      person_id: record.person_id,
      date_from: record.date,
      date_to:   record.date,
      page,
      page_size: LOGS_PAGE_SIZE,
    })
    fetch(`/detections?${params}`)
      .then(r => r.ok ? r.json() : { items: [], total: 0 })
      .then(d => { setLogs(d.items || []); setTotal(d.total || 0) })
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [record.person_id, record.date, page])

  const logsPageCount = Math.max(1, Math.ceil(total / LOGS_PAGE_SIZE))

  // Export pulls every row (not just the current page) on demand.
  async function fetchAllLogs() {
    const params = new URLSearchParams({
      person_id: record.person_id,
      date_from: record.date,
      date_to:   record.date,
      page_size: 10000,
    })
    try {
      const r = await fetch(`/detections?${params}`)
      const d = r.ok ? await r.json() : { items: [] }
      return d.items || []
    } catch { return [] }
  }

  async function exportModalExcel() {
    const allLogs = await fetchAllLogs()
    const wb = XLSX.utils.book_new()
    const sesData = record.sessions.map((s, i) => ({
      'Session #': i + 1,
      IN:  to12h(s.in),
      OUT: to12h(s.out),
      Duration: s.duration_str,
    }))
    XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(sesData), 'Sessions')
    const logData = allLogs.map(l => ({
      Time:      fmtTimeIST(l.detected_at, true),
      Camera:    l.camera_source,
      Status:    l.status,
      Confidence: l.similarity_score != null ? `${Math.round(l.similarity_score * 100)}%` : '—',
    }))
    XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(logData), 'Detection Logs')
    XLSX.writeFile(wb, `${record.person_name}_${record.date}.xlsx`)
  }

  async function exportModalPDF() {
    const params = new URLSearchParams({
      person_id:   record.person_id,
      date:        record.date,
      shift_start: parseInt(shift.start.split(':')[0]),
      shift_end:   parseInt(shift.end.split(':')[0]),
    })
    try {
      const r = await fetch(`/api/reports/attendance/person-detail/pdf?${params}`)
      if (!r.ok) return
      const blob = await r.blob()
      const url  = URL.createObjectURL(blob)
      const a    = document.createElement('a')
      a.href = url; a.download = `${record.person_name}_${record.date}_detail.pdf`
      a.click(); URL.revokeObjectURL(url)
    } catch {}
  }

  async function exportModalCSV() {
    const allLogs = await fetchAllLogs()
    const header = ['Time', 'Camera', 'Status', 'Confidence']
    const rows   = allLogs.map(l => [
      fmtTimeIST(l.detected_at, true),
      l.camera_source,
      l.status,
      l.similarity_score != null ? `${Math.round(l.similarity_score * 100)}%` : '—',
    ])
    const csv = [header, ...rows].map(r => r.map(c => `"${c}"`).join(',')).join('\n')
    const blob = new Blob([csv], { type: 'text/csv' })
    const url  = URL.createObjectURL(blob)
    const a    = document.createElement('a')
    a.href = url; a.download = `${record.person_name}_${record.date}_logs.csv`
    a.click(); URL.revokeObjectURL(url)
  }

  const net  = record.working_mins - record.non_working_mins
  const netStr = `${net >= 0 ? '+' : '−'}${Math.floor(Math.abs(net) / 60)}h ${Math.abs(net) % 60 < 10 ? '0' : ''}${Math.abs(net) % 60}m`

  return createPortal(
    <>
      <style>{`
        @keyframes modal-backdrop-in {
          from { opacity: 0; }
          to { opacity: 1; }
        }

        @keyframes modal-slide-up {
          from {
            opacity: 0;
            transform: translateY(40px) scale(0.95);
            filter: blur(4px);
          }
          to {
            opacity: 1;
            transform: translateY(0) scale(1);
            filter: blur(0);
          }
        }

        @keyframes modal-header-in {
          from {
            opacity: 0;
            transform: translateY(-12px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
          }
        }

        @keyframes table-row-in {
          from {
            opacity: 0;
            transform: translateX(-8px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }
      `}</style>
      <div onClick={onClose} style={{
          position: 'fixed',
          inset: 0,
          background: 'var(--overlay)',
          backdropFilter: 'blur(3px)',
          WebkitBackdropFilter: 'blur(3px)',
          zIndex: 9999,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          padding: '24px',
          animation: 'modal-backdrop-in 0.2s ease',
        }}>
        <div onClick={e => e.stopPropagation()} style={{
          maxWidth: '960px',
          width: '100%',
          maxHeight: '90vh',
          overflowY: 'auto',
          background: 'var(--surface)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius)',
          boxShadow: 'var(--shadow-lg)',
          padding: '0 0 24px',
          animation: 'modal-slide-up 0.32s cubic-bezier(0.16,1,0.3,1) both',
        }}>
          {/* Modal header */}
          <div style={{
            padding: '18px 28px 14px',
            borderBottom: '1px solid var(--border)',
            borderRadius: 'var(--radius) var(--radius) 0 0',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            position: 'sticky',
            top: 0,
            background: 'var(--surface)',
            zIndex: 10,
            boxShadow: '0 1px 0 var(--border)',
          }}>
            <div>
              <div style={{
                fontSize: '1.15rem',
                fontWeight: 800,
                color: 'var(--text)',
                letterSpacing: '0.3px'
              }}>
                {record.person_name}
              </div>
              <div style={{
                fontSize: '0.78rem',
                color: 'var(--text-subtle)',
                marginTop: '4px',
                fontWeight: 500
              }}>
                {new Date(record.date + 'T12:00').toLocaleDateString('en-IN', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })}
                {'  ·  '}Shift {shift.start}–{shift.end}
              </div>
            </div>
            <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
              <StatusBadge status={record.status} />
              <button onClick={exportModalCSV} style={{
                background: 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)',
                border: '1.5px solid var(--border)',
                color: 'var(--text-muted)',
                padding: '7px 14px',
                borderRadius: '8px',
                fontSize: '0.78rem',
                fontWeight: 700,
                cursor: 'pointer',
                transition: 'all 0.3s ease',
                textTransform: 'uppercase',
                letterSpacing: '0.5px',
                fontFamily: 'inherit',
                willChange: 'background, box-shadow, transform'
              }}
              onMouseOver={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border-strong) 100%)'
                e.currentTarget.style.boxShadow = '0 4px 12px rgba(0, 0, 0, 0.08)'
                e.currentTarget.style.transform = 'translateY(-2px)'
              }}
              onMouseOut={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)'
                e.currentTarget.style.boxShadow = 'none'
                e.currentTarget.style.transform = 'translateY(0)'
              }}
              >
                CSV
              </button>
              <button onClick={exportModalExcel} style={{
                background: 'linear-gradient(135deg, var(--success-soft) 0%, var(--success-soft) 100%)',
                border: '1.5px solid var(--success)',
                color: 'var(--success)',
                padding: '7px 14px',
                borderRadius: '8px',
                fontSize: '0.78rem',
                fontWeight: 700,
                cursor: 'pointer',
                transition: 'all 0.3s ease',
                textTransform: 'uppercase',
                letterSpacing: '0.5px',
                fontFamily: 'inherit',
                willChange: 'background, box-shadow, transform'
              }}
              onMouseOver={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--success-soft) 0%, var(--success) 100%)'
                e.currentTarget.style.boxShadow = '0 4px 12px rgba(34, 197, 94, 0.15)'
                e.currentTarget.style.transform = 'translateY(-2px)'
              }}
              onMouseOut={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--success-soft) 0%, var(--success-soft) 100%)'
                e.currentTarget.style.boxShadow = 'none'
                e.currentTarget.style.transform = 'translateY(0)'
              }}
              >
                Excel
              </button>
              <button onClick={exportModalPDF} style={{
                background: 'linear-gradient(135deg, var(--info-soft) 0%, var(--info-soft) 100%)',
                border: '1.5px solid var(--info)',
                color: 'var(--info)',
                padding: '7px 14px',
                borderRadius: '8px',
                fontSize: '0.78rem',
                fontWeight: 700,
                cursor: 'pointer',
                transition: 'all 0.3s ease',
                textTransform: 'uppercase',
                letterSpacing: '0.5px',
                fontFamily: 'inherit',
                willChange: 'background, box-shadow, transform'
              }}
              onMouseOver={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--info-soft) 0%, var(--info-soft) 100%)'
                e.currentTarget.style.boxShadow = '0 4px 12px rgba(59, 130, 246, 0.15)'
                e.currentTarget.style.transform = 'translateY(-2px)'
              }}
              onMouseOut={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--info-soft) 0%, var(--info-soft) 100%)'
                e.currentTarget.style.boxShadow = 'none'
                e.currentTarget.style.transform = 'translateY(0)'
              }}
              >
                PDF
              </button>
              <button onClick={onClose} style={{
                background: 'none',
                border: 'none',
                cursor: 'pointer',
                fontSize: '1.4rem',
                color: 'var(--text-subtle)',
                lineHeight: 1,
                padding: '2px 6px',
                transition: 'color 0.2s ease',
                fontFamily: 'inherit'
              }}
              onMouseOver={e => e.currentTarget.style.color = 'var(--text-muted)'}
              onMouseOut={e => e.currentTarget.style.color = 'var(--text-subtle)'}
              >
                ×
              </button>
            </div>
          </div>

          <div style={{ padding: '24px 28px' }}>
            {/* KPI row */}
            <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', marginBottom: '24px' }}>
              {[
                { icon: <LogIn size={18} strokeWidth={1.5} />, label: 'Entry', val: record.entry_time ? to12h(record.entry_time) : '—', accent: record.on_time ? 'var(--success)' : 'var(--warning)' },
                { icon: <LogOut size={18} strokeWidth={1.5} />, label: 'Exit',  val: record.exit_time  ? to12h(record.exit_time)  : '—', accent: 'var(--text-muted)' },
                { icon: <Clock size={18} strokeWidth={1.5} />, label: 'Working',    val: record.working_str, accent: 'var(--success)' },
                { icon: <Coffee size={18} strokeWidth={1.5} />, label: 'Breaks',     val: record.break_str ?? '0h 00m', accent: 'var(--warning)' },
                { icon: <Percent size={18} strokeWidth={1.5} />, label: 'Attendance', val: `${record.attendance_pct ?? 0}%`, accent: 'var(--accent-strong)' },
                { icon: <AlertTriangle size={18} strokeWidth={1.5} />, label: 'Late', val: record.is_late ? record.late_str : '—', accent: record.is_late ? 'var(--danger)' : 'var(--text-subtle)' },
                { icon: <X size={18} strokeWidth={1.5} />, label: 'Left Early', val: record.is_early_departure ? record.early_departure_str : '—', accent: record.is_early_departure ? 'var(--danger)' : 'var(--text-subtle)' },
                { icon: <List size={18} strokeWidth={1.5} />, label: 'Sessions',   val: record.session_count, accent: 'var(--accent-strong)' },
                { icon: <Wallet size={18} strokeWidth={1.5} />, label: 'Fine', val: record.late_fee?.late_amount ? `₹${record.late_fee.late_amount}` : '—', accent: record.late_fee?.after_cutoff ? 'var(--danger)' : (record.late_fee?.late_amount ? 'var(--warning)' : 'var(--text-subtle)') },
              ].map((c, idx) => (
                <div key={c.label} style={{
                  flex: '1 1 100px',
                  minWidth: '90px',
                  background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                  border: '1.5px solid var(--border)',
                  borderRadius: '10px',
                  padding: '14px 16px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '6px',
                  animation: `kpi-card-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) ${idx * 0.04}s both`,
                  willChange: 'transform, opacity'
                }}>
                  <div style={{ fontSize: '1.3rem' }}>{c.icon}</div>
                  <div style={{ fontSize: '1.2rem', fontWeight: 800, color: c.accent }}>{c.val}</div>
                  <div style={{ fontSize: '0.68rem', fontWeight: 700, color: 'var(--text-subtle)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>{c.label}</div>
                </div>
              ))}
            </div>

            {/* Shift timeline */}
            <div style={{
              background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
              border: '1.5px solid var(--border)',
              borderRadius: '12px',
              padding: '16px 20px',
              marginBottom: '24px',
              boxShadow: 'inset 0 1px 2px rgba(0, 0, 0, 0.02)'
            }}>
              <div style={{
                fontSize: '0.75rem',
                fontWeight: 800,
                color: 'var(--text-muted)',
                textTransform: 'uppercase',
                letterSpacing: '0.08em',
                marginBottom: '12px',
                display: 'flex',
                alignItems: 'center',
                gap: '12px'
              }}>
                <span>Shift Timeline</span>
                <span style={{ color: 'var(--success)', fontWeight: 700 }}>■ Working</span>
                <span style={{ color: 'var(--border-strong)', fontWeight: 700 }}>■ Non-Working</span>
              </div>
              <ShiftTimeline
                sessions={record.sessions}
                shiftStartH={parseInt(shift.start.split(':')[0])}
                shiftEndH={parseInt(shift.end.split(':')[0])}
              />
              {record.notes !== '—' && (
                <div style={{
                  marginTop: '12px',
                  fontSize: '0.78rem',
                  color: 'var(--warning)',
                  fontWeight: 700,
                  backgroundColor: 'var(--warning-soft)',
                  padding: '8px 12px',
                  borderRadius: '6px',
                  borderLeft: '3px solid var(--warning)'
                }}>
                  {record.notes}
                </div>
              )}
            </div>

            {/* Sessions table */}
            {record.sessions.length > 0 && (
              <div style={{ marginBottom: '24px' }}>
                <div style={{
                  fontSize: '0.75rem',
                  fontWeight: 800,
                  color: 'var(--text-muted)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.08em',
                  marginBottom: '12px'
                }}>
                  Sessions ({record.sessions.length})
                </div>
                <div style={{
                  border: '1.5px solid var(--border)',
                  borderRadius: '10px',
                  overflow: 'hidden',
                  boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04)'
                }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
                    <thead>
                      <tr style={{ background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)' }}>
                        {['#', 'IN', 'OUT', 'Duration', 'Action'].map((h, idx) => (
                          <th key={h} style={{
                            padding: '10px 14px',
                            textAlign: 'left',
                            fontWeight: 800,
                            fontSize: '0.68rem',
                            color: 'var(--text-subtle)',
                            textTransform: 'uppercase',
                            letterSpacing: '0.08em',
                            borderBottom: '1.5px solid var(--border)',
                            animation: `table-row-in 0.3s ease ${idx * 0.05}s both`,
                            willChange: 'opacity'
                          }}>
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {record.sessions.map((sess, i) => (
                        <tr key={i} style={{
                          borderBottom: '1px solid var(--surface-3)',
                          transition: 'background 0.2s ease',
                          animation: `table-row-in 0.3s ease ${0.2 + i * 0.05}s both`,
                          willChange: 'background'
                        }}
                        onMouseOver={e => e.currentTarget.style.background = 'var(--surface-2)'}
                        onMouseOut={e => e.currentTarget.style.background = 'transparent'}
                        >
                          <td style={{ padding: '10px 14px', color: 'var(--text-subtle)', fontWeight: 700 }}>
                            {i + 1}
                          </td>
                          <td style={{ padding: '10px 14px', fontWeight: 800, color: 'var(--success)' }}>
                            ↙ {to12h(sess.in)}
                          </td>
                          <td style={{ padding: '10px 14px', fontWeight: 800, color: 'var(--danger)' }}>
                            ↗ {to12h(sess.out)}
                          </td>
                          <td style={{ padding: '10px 14px', fontWeight: 700, color: 'var(--text-muted)' }}>
                            {sess.duration_str}
                          </td>
                          <td style={{ padding: '10px 14px', fontSize: '0.75rem', color: 'var(--text-subtle)' }}>
                            {i === 0 ? 'Arrived' : i === record.sessions.length - 1 ? 'Left for day' : `Returned`}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Detection logs */}
            <div>
              <div style={{
                fontSize: '0.75rem',
                fontWeight: 800,
                color: 'var(--text-muted)',
                textTransform: 'uppercase',
                letterSpacing: '0.08em',
                marginBottom: '12px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
              }}>
                <span>Detection Logs ({total})</span>
                {loading && (
                  <span style={{
                    fontWeight: 500,
                    color: 'var(--text-subtle)',
                    fontSize: '0.75rem',
                    animation: 'pulse 1.5s ease-in-out infinite',
                    willChange: 'opacity'
                  }}>
                    ⟳ Loading…
                  </span>
                )}
              </div>
              {logs.length > 0 ? (
                <div style={{
                  border: '1.5px solid var(--border)',
                  borderRadius: '10px',
                  boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04)',
                  overflow: 'hidden',
                }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                    <thead style={{ background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)' }}>
                      <tr>
                        {['Time', 'Camera', 'Status', 'Confidence'].map((h, idx) => (
                          <th key={h} style={{
                            padding: '10px 14px',
                            textAlign: 'left',
                            fontWeight: 800,
                            fontSize: '0.68rem',
                            color: 'var(--text-subtle)',
                            textTransform: 'uppercase',
                            letterSpacing: '0.08em',
                            borderBottom: '1.5px solid var(--border)',
                            animation: `table-row-in 0.3s ease ${idx * 0.05}s both`,
                            willChange: 'opacity'
                          }}>
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {logs.map((l, i) => (
                        <tr key={i} style={{
                          borderBottom: '1px solid var(--surface-2)',
                          transition: 'background 0.2s ease',
                          animation: `table-row-in 0.3s ease ${0.3 + i * 0.03}s both`,
                          willChange: 'background'
                        }}
                        onMouseOver={e => e.currentTarget.style.background = 'var(--surface-2)'}
                        onMouseOut={e => e.currentTarget.style.background = 'transparent'}
                        >
                          <td style={{ padding: '8px 14px', fontWeight: 700, color: 'var(--text)', whiteSpace: 'nowrap', fontSize: '0.8rem' }}>
                            {fmtTimeIST(l.detected_at, true)}
                          </td>
                          <td style={{ padding: '8px 14px', color: 'var(--text-muted)', fontWeight: 600 }}>
                            {l.camera_source}
                          </td>
                          <td style={{ padding: '8px 14px' }}>
                            <span style={{
                              padding: '4px 9px',
                              borderRadius: '999px',
                              fontSize: '0.7rem',
                              fontWeight: 800,
                              background: l.status === 'known' ? 'var(--success-soft)' : 'var(--warning-soft)',
                              color: l.status === 'known' ? 'var(--success)' : 'var(--warning)',
                              border: `1px solid ${l.status === 'known' ? 'var(--success)' : 'var(--warning)'}`
                            }}>
                              {l.status === 'known' ? '✓ Known' : 'Unknown'}
                            </span>
                          </td>
                          <td style={{ padding: '8px 14px', color: 'var(--text-muted)', fontWeight: 700 }}>
                            {l.similarity_score != null ? `${Math.round(l.similarity_score * 100)}%` : '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : !loading ? (
                <div style={{
                  color: 'var(--text-subtle)',
                  fontSize: '0.85rem',
                  padding: '20px 0',
                  textAlign: 'center',
                  fontWeight: 500
                }}>
                  No detection logs for this date.
                </div>
              ) : null}
              <Pager
                page={page}
                pageCount={logsPageCount}
                onPrev={() => setPage(p => Math.max(1, p - 1))}
                onNext={() => setPage(p => Math.min(logsPageCount, p + 1))}
              />
            </div>
          </div>
        </div>
      </div>
    </>,
    document.body
  )
}


function fmt12(h) {
  const ap = h >= 12 ? 'PM' : 'AM'
  const h12 = h % 12 || 12
  return `${h12} ${ap}`
}

/* ── Main view ──────────────────────────────────────────────────────────────── */
/* Admin panel: pending late-permission requests → Approve / Reject.
   Approving a request causes that (person, date)'s late fine to be waived. */
function PendingPermissionsPanel({ role, onChanged }) {
  const [pending, setPending] = useState([])
  const [busyId,  setBusyId]  = useState(null)

  const load = useCallback(async () => {
    try {
      const r = await fetch('/api/late-permissions?status=pending')
      setPending(r.ok ? await r.json() : [])
    } catch { setPending([]) }
  }, [])
  useEffect(() => { load() }, [load])

  const act = async (id, status) => {
    setBusyId(id)
    try {
      const fd = new FormData()
      fd.append('status', status)
      if (role) fd.append('verified_by', role)
      const r = await fetch(`/api/late-permissions/${id}/verify`, { method: 'POST', body: fd })
      if (r.ok) { await load(); onChanged?.() }
    } catch {}
    setBusyId(null)
  }

  if (!pending.length) return null

  return (
    <CardRaised style={{ marginBottom: '24px', padding: '18px 20px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '14px' }}>
        <CalendarClock size={18} strokeWidth={2} color="var(--warning)" />
        <span style={{ fontWeight: 800, fontSize: '0.95rem', color: 'var(--text)' }}>Late Permission Requests</span>
        <span style={{ background: 'var(--warning-soft)', color: 'var(--warning)', borderRadius: '999px', padding: '2px 10px', fontSize: '0.72rem', fontWeight: 800 }}>
          {pending.length} pending
        </span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        {pending.map(p => (
          <div key={p.id} style={{
            display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap',
            padding: '10px 14px', border: '1.5px solid var(--border)', borderRadius: '10px', background: 'var(--surface)',
          }}>
            <div style={{ flex: 1, minWidth: '180px' }}>
              <div style={{ fontWeight: 700, color: 'var(--text)' }}>{p.person_name}</div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)' }}>
                {p.date}{p.reason ? ` · ${p.reason}` : ''}{p.submitted_by ? ` · by ${p.submitted_by}` : ''}
              </div>
            </div>
            {p.proof_url && (
              <a href={p.proof_url} target="_blank" rel="noreferrer"
                style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--accent)', textDecoration: 'underline' }}>
                View proof
              </a>
            )}
            <button disabled={busyId === p.id} onClick={() => act(p.id, 'approved')} style={{
              background: 'linear-gradient(135deg,var(--success),var(--success))', color: '#fff', border: 'none',
              padding: '7px 14px', borderRadius: '8px', cursor: 'pointer', fontWeight: 800, fontSize: '0.78rem',
              opacity: busyId === p.id ? 0.6 : 1,
            }}>Approve</button>
            <button disabled={busyId === p.id} onClick={() => act(p.id, 'rejected')} style={{
              background: 'var(--surface-3)', color: 'var(--danger)', border: '1.5px solid var(--danger)',
              padding: '7px 14px', borderRadius: '8px', cursor: 'pointer', fontWeight: 800, fontSize: '0.78rem',
              opacity: busyId === p.id ? 0.6 : 1,
            }}>Reject</button>
          </div>
        ))}
      </div>
    </CardRaised>
  )
}

export default function AttendanceReport({ role } = {}) {
  const todayStr = new Date().toISOString().split('T')[0]

  const [startDate,    setStartDate]    = useState(todayStr)
  const [endDate,      setEndDate]      = useState(todayStr)
  const [shiftStart,   setShiftStart]   = useState(() => {
    const v = localStorage.getItem('pch_shift_start')
    return v !== null ? Number(v) : 9
  })
  const [shiftEnd,     setShiftEnd]     = useState(() => {
    const v = localStorage.getItem('pch_shift_end')
    return v !== null ? Number(v) : 17
  })
  const [skipWeekends, setSkipWeekends] = useState(true)
  const [personId,     setPersonId]     = useState('')
  const [employees,    setEmployees]    = useState([])
  const [report,       setReport]       = useState(null)
  const [loading,      setLoading]      = useState(false)
  const [error,        setError]        = useState(null)
  const [filterStatus, setFilterStatus] = useState('all')
  const [downloading,  setDownloading]  = useState(false)
  const [pdfLoading,   setPdfLoading]   = useState(false)
  const [showConfig,   setShowConfig]   = useState(false)
  const [showPersonnelFilters, setShowPersonnelFilters] = useState(false)
  const [selectedRec,  setSelectedRec]  = useState(null)
  const [recPage,      setRecPage]      = useState(1)
  const REC_PAGE_SIZE = 25

  // Personnel filters — mirrors Register.jsx's Type→Details branching exactly:
  // The Employee track captures Grade → Designation, Department, Unit.
  // The Worker track captures Group, Class (NIP/IP) → Trade (IP) or Designation (NIP).
  const [filterPersonType, setFilterPersonType] = useState('')
  // Military
  const [filterCategory,   setFilterCategory]   = useState('')
  const [filterRank,       setFilterRank]       = useState('')
  const [filterArmSvc,     setFilterArmSvc]     = useState('')
  const [filterUnit,       setFilterUnit]       = useState('')
  const [filterMilAppointment, setFilterMilAppointment] = useState('')
  // Civilian
  const [filterGroupHq,    setFilterGroupHq]    = useState('')
  const [filterPersonnelClass, setFilterPersonnelClass] = useState('')
  const [filterTrade,      setFilterTrade]      = useState('')
  const [filterDesignationGroup, setFilterDesignationGroup] = useState('')
  const [filterAppointment, setFilterAppointment] = useState('')
  // Shared (Section is captured for both tracks in Register.jsx)
  const [filterSection,    setFilterSection]    = useState('')

  useEffect(() => { localStorage.setItem('pch_shift_start', shiftStart) }, [shiftStart])
  useEffect(() => { localStorage.setItem('pch_shift_end',   shiftEnd)   }, [shiftEnd])

  const fmtDate = iso => iso ? iso.split('-').reverse().join('-') : iso

  useEffect(() => {
    fetch('/persons')
      .then(r => r.ok ? r.json() : [])
      .then(list => setEmployees(list))
      .catch(() => {})
  }, [])

  // Derive unique dropdown values from the persons list. Unit/Arm-Service/Trade
  // are free-text in Register (with a suggested list), so the fixed catalog is
  // unioned with whatever custom values are actually on record.
  const uniqueUnits      = useMemo(() => [...new Set(employees.filter(p => p.person_type !== 'civilian').map(p => p.unit).filter(Boolean))].sort(), [employees])
  const uniqueSections   = useMemo(() => [...new Set(employees.map(p => p.section).filter(Boolean))].sort(), [employees])
  const uniqueGroupHqs   = useMemo(() => [...new Set([...GROUPS, ...employees.map(p => p.group_hq).filter(Boolean)])], [employees])
  const uniqueArmSvcs    = useMemo(() => [...new Set([...ARMS_SERVICES, ...employees.filter(p => p.person_type !== 'civilian').map(p => p.arm_service).filter(Boolean)])], [employees])
  const uniqueTrades     = useMemo(() => [...new Set([...TRADES, ...employees.filter(p => p.personnel_class === 'IP').map(p => p.trade).filter(Boolean)])], [employees])
  const uniqueMilAppointments = useMemo(() => [...new Set(employees.filter(p => p.person_type !== 'civilian').map(p => p.appointment).filter(Boolean))].sort(), [employees])
  const uniqueDesignations    = useMemo(() =>
    [...new Set(employees
      .filter(p => p.person_type === 'civilian' && p.personnel_class === 'NIP' && (!filterDesignationGroup || p.category === filterDesignationGroup))
      .map(p => p.appointment).filter(Boolean))].sort(),
    [employees, filterDesignationGroup])

  const hasPersonnelFilters = filterPersonType || filterCategory || filterRank || filterArmSvc || filterUnit || filterMilAppointment ||
    filterGroupHq || filterPersonnelClass || filterTrade || filterDesignationGroup || filterAppointment || filterSection

  function clearPersonnelFilters() {
    setFilterPersonType('')
    setFilterCategory(''); setFilterRank(''); setFilterArmSvc(''); setFilterUnit(''); setFilterMilAppointment('')
    setFilterGroupHq(''); setFilterPersonnelClass(''); setFilterTrade(''); setFilterDesignationGroup(''); setFilterAppointment('')
    setFilterSection('')
  }

  const fetchReport = useCallback(async (sd, ed, ss, se, sw, pid) => {
    const s   = sd  ?? startDate
    const e   = ed  ?? endDate
    const shS = ss  ?? shiftStart
    const shE = se  ?? shiftEnd
    const skW = sw  ?? skipWeekends
    const pId = pid !== undefined ? pid : personId
    setLoading(true); setError(null)
    try {
      const params = new URLSearchParams({
        start: s, end: e,
        shift_start: shS, shift_end: shE,
        skip_weekends: skW,
      })
      if (pId) params.set('person_id', pId)
      if (filterPersonType)     params.set('person_type', filterPersonType)
      if (filterUnit)           params.set('unit', filterUnit)
      if (filterSection)        params.set('section', filterSection)
      if (filterGroupHq)        params.set('group_hq', filterGroupHq)
      if (filterRank)           params.set('rank', filterRank)
      if (filterArmSvc)         params.set('arm_service', filterArmSvc)
      if (filterCategory || filterDesignationGroup) params.set('category', filterCategory || filterDesignationGroup)
      if (filterPersonnelClass) params.set('personnel_class', filterPersonnelClass)
      if (filterTrade)          params.set('trade', filterTrade)
      if (filterMilAppointment || filterAppointment) params.set('appointment', filterMilAppointment || filterAppointment)
      const r = await fetch(`/api/reports/attendance?${params}`)
      if (!r.ok) throw new Error((await r.text()) || `HTTP ${r.status}`)
      setReport(await r.json())
    } catch (ex) {
      setError(ex.message)
    } finally {
      setLoading(false)
    }
  }, [startDate, endDate, shiftStart, shiftEnd, skipWeekends, personId,
      filterPersonType, filterUnit, filterSection, filterGroupHq, filterRank, filterArmSvc, filterCategory,
      filterPersonnelClass, filterTrade, filterDesignationGroup, filterMilAppointment, filterAppointment])

  useEffect(() => { fetchReport() }, []) // eslint-disable-line

  /* ── Quick presets ─────────────────────────────────────────────────────────── */
  function applyPreset(preset) {
    const today = new Date()
    let s, e
    if (preset === 'today') {
      s = e = todayStr
    } else if (preset === 'yesterday') {
      const d = new Date(today); d.setDate(d.getDate() - 1)
      s = e = d.toISOString().split('T')[0]
    } else if (preset === 'week') {
      const mon = new Date(today)
      mon.setDate(today.getDate() - ((today.getDay() + 6) % 7))
      s = mon.toISOString().split('T')[0]; e = todayStr
    } else if (preset === 'lastweek') {
      const sun = new Date(today); sun.setDate(today.getDate() - today.getDay())
      const mon = new Date(sun);   mon.setDate(sun.getDate() - 6)
      s = mon.toISOString().split('T')[0]; e = sun.toISOString().split('T')[0]
    } else if (preset === 'month') {
      s = `${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}-01`; e = todayStr
    } else if (preset === 'lastmonth') {
      const first = new Date(today.getFullYear(), today.getMonth()-1, 1)
      const last  = new Date(today.getFullYear(), today.getMonth(), 0)
      s = first.toISOString().split('T')[0]; e = last.toISOString().split('T')[0]
    }
    setStartDate(s); setEndDate(e)
    fetchReport(s, e)
  }

  function _buildDownloadParams() {
    const params = new URLSearchParams({
      start: startDate, end: endDate,
      shift_start: shiftStart, shift_end: shiftEnd, skip_weekends: skipWeekends,
    })
    if (personId)             params.set('person_id', personId)
    if (filterPersonType)     params.set('person_type', filterPersonType)
    if (filterUnit)           params.set('unit', filterUnit)
    if (filterSection)        params.set('section', filterSection)
    if (filterGroupHq)        params.set('group_hq', filterGroupHq)
    if (filterRank)           params.set('rank', filterRank)
    if (filterArmSvc)         params.set('arm_service', filterArmSvc)
    if (filterCategory || filterDesignationGroup) params.set('category', filterCategory || filterDesignationGroup)
    if (filterPersonnelClass) params.set('personnel_class', filterPersonnelClass)
    if (filterTrade)          params.set('trade', filterTrade)
    if (filterMilAppointment || filterAppointment) params.set('appointment', filterMilAppointment || filterAppointment)
    return params
  }

  /* ── Download CSV (backend) ────────────────────────────────────────────────── */
  async function downloadCSV() {
    setDownloading(true)
    try {
      const r    = await fetch(`/api/reports/attendance/download?${_buildDownloadParams()}`)
      const blob = await r.blob()
      const url  = URL.createObjectURL(blob)
      const a    = document.createElement('a')
      a.href = url; a.download = `attendance_${startDate}_${endDate}.csv`
      document.body.appendChild(a); a.click()
      document.body.removeChild(a); URL.revokeObjectURL(url)
    } catch {}
    setDownloading(false)
  }

  /* ── Download PDF (backend) ────────────────────────────────────────────────── */
  async function downloadPDF() {
    setPdfLoading(true)
    try {
      const r    = await fetch(`/api/reports/attendance/download/pdf?${_buildDownloadParams()}`)
      const blob = await r.blob()
      const url  = URL.createObjectURL(blob)
      const a    = document.createElement('a')
      a.href = url; a.download = `attendance_${startDate}_${endDate}.pdf`
      document.body.appendChild(a); a.click()
      document.body.removeChild(a); URL.revokeObjectURL(url)
    } catch {}
    setPdfLoading(false)
  }

  /* ── Export Excel (client-side) ────────────────────────────────────────────── */
  function downloadExcel() {
    if (!report) return
    const wb = XLSX.utils.book_new()

    const activeFilters = [
      ['Period', `${fmtDate(startDate)} to ${fmtDate(endDate)}`],
      ['Shift', `${to12h(String(shiftStart).padStart(2,'0') + ':00')} – ${to12h(String(shiftEnd).padStart(2,'0') + ':00')}`],
      filterPersonType   && ['Type', filterPersonType === 'military' ? 'Employee' : 'Worker'],
      filterCategory     && ['Category', filterCategory],
      filterRank         && ['Rank', filterRank],
      filterArmSvc       && ['Arm/Service', filterArmSvc],
      filterUnit         && ['Unit', filterUnit],
      filterMilAppointment && ['Appointment', filterMilAppointment],
      filterSection      && ['Section', filterSection],
      filterGroupHq      && ['Group/HQ', filterGroupHq],
      filterPersonnelClass && ['Category (NIP/IP)', filterPersonnelClass],
      filterTrade        && ['Trade', filterTrade],
      filterDesignationGroup && ['Designation Group', filterDesignationGroup],
      filterAppointment  && ['Designation', filterAppointment],
      filterStatus !== 'all' && ['Status', filterStatus],
    ].filter(Boolean)
    const wsInfo = XLSX.utils.aoa_to_sheet([['CyberJoar PEHCHAAN — Attendance Report'], [], ...activeFilters])
    XLSX.utils.book_append_sheet(wb, wsInfo, 'Filters Applied')

    // A Worker-only report has no Grade/Department/Unit, and an Employee-only
    // report has no Group/Class/Trade — drop whichever would just be blank on
    // every row, mirroring the Register.jsx Type branching. Same NA / pending
    // convention as the Personnel Directory export: a field that doesn't
    // apply to this row's type shows '--- NA ---'; one that applies but was
    // never filled in (person is still pending_details) shows 'Not entered
    // yet' — plain text here since the free xlsx library can't color cells.
    const hasMil = filteredRecords.some(r => (r.person_type || 'military') !== 'civilian')
    const hasCiv = filteredRecords.some(r => (r.person_type || '') === 'civilian')
    const mixed  = hasMil && hasCiv
    const val = (r, key) => {
      const isCiv = (r.person_type || '') === 'civilian'
      if (mixed && ((MIL_ONLY_FIELDS.has(key) && isCiv) || (CIV_ONLY_FIELDS.has(key) && !isCiv))) return NA_MARKER
      const v = r[key] || ''
      if (!v && DETAIL_FIELDS.has(key) && r._needs_details) return PENDING_MARKER
      return v
    }
    const rankVal = r => {
      const v = val(r, 'rank')
      return v === NA_MARKER || v === PENDING_MARKER ? v : rankAbbr(v)
    }

    const summaryRows = filteredRecords.map(r => {
      const row = {
        Date: fmtDate(r.date),
        Day:  r.day_name,
        Type: r.person_type ? r.person_type.charAt(0).toUpperCase() + r.person_type.slice(1) : '',
      }
      if (hasMil) row.Rank = rankVal(r)
      row.Employee = r.person_name
      row['No.']   = val(r, 'number')
      row.Category = val(r, 'category')
      if (hasMil) { row['Arm/Svc'] = val(r, 'arm_service'); row.Unit = val(r, 'unit') }
      row['Appointment/Designation'] = val(r, 'appointment')
      if (hasCiv) { row['Group/HQ'] = val(r, 'group_hq'); row.Class = val(r, 'personnel_class'); row.Trade = val(r, 'trade') }
      row.Section = val(r, 'section')
      row.Entry = r.entry_time ? to12h(r.entry_time) : '—'
      row.Exit  = r.exit_time  ? to12h(r.exit_time)  : '—'
      row['Working Time']     = r.working_str
      row['Non-Working Time'] = r.non_working_str
      row['Total Shift']      = `${Math.floor(r.total_shift_mins / 60)}h 00m`
      row.Sessions       = r.session_count
      row['Fine (₹)']    = r.late_fee?.late_amount ?? 0
      row['After Cutoff'] = r.late_fee?.after_cutoff ? 'Yes' : 'No'
      row.Status = STATUS_CFG[r.status]?.label || r.status
      row['On Time'] = r.on_time ? 'Yes' : 'No'
      row.Deficit = r.deficit_str
      row.Notes   = r.notes
      return row
    })
    const ws1 = XLSX.utils.json_to_sheet(summaryRows)
    XLSX.utils.book_append_sheet(wb, ws1, 'Attendance Summary')

    const sessRows = []
    filteredRecords.forEach(r => {
      r.sessions.forEach((s, idx) => {
        const row = {
          Date: fmtDate(r.date),
          Day:  r.day_name,
          Type: r.person_type ? r.person_type.charAt(0).toUpperCase() + r.person_type.slice(1) : '',
        }
        if (hasMil) row.Rank = rankVal(r)
        row.Employee = r.person_name
        row.Unit     = r.unit || r.section || r.group_hq || (r._needs_details ? PENDING_MARKER : '')
        row['Session #'] = idx + 1
        row.IN       = to12h(s.in)
        row.OUT      = to12h(s.out)
        row.Duration = s.duration_str
        sessRows.push(row)
      })
    })
    if (sessRows.length) {
      const ws2 = XLSX.utils.json_to_sheet(sessRows)
      XLSX.utils.book_append_sheet(wb, ws2, 'Session Details')
    }

    XLSX.writeFile(wb, `attendance_${startDate}_${endDate}.xlsx`)
  }

  /* ── Filters ──────────────────────────────────────────────────────────── */
  const allRecords = report?.records ?? []
  const filteredRecords = allRecords.filter(r => {
    if (filterStatus === 'all')        return true
    if (filterStatus === 'present')    return r.status === 'present'
    if (filterStatus === 'defaulters') return r.is_defaulter
    if (filterStatus === 'absent')     return r.status === 'absent'
    return true
  })

  // Client-side pagination of the records table so a large date range doesn't
  // render thousands of rows at once. `safeRecPage` clamps if the filter shrinks
  // the result set below the current page.
  const recPageCount = Math.max(1, Math.ceil(filteredRecords.length / REC_PAGE_SIZE))
  const safeRecPage  = Math.min(recPage, recPageCount)
  const pagedRecords = filteredRecords.slice((safeRecPage - 1) * REC_PAGE_SIZE, safeRecPage * REC_PAGE_SIZE)

  const s = report?.summary

  function rowBg(status) {
    if (status === 'absent') return 'var(--surface-3)'
    if (status === 'present') return 'transparent'
    if (status === 'late_cutoff') return 'var(--danger-soft)'
    return 'var(--warning-soft)'
  }

  /* ── Totals for footer ────────────────────────────────────────────────── */
  const totalWorking    = filteredRecords.reduce((a, r) => a + r.working_mins, 0)
  const totalNonWorking = filteredRecords.reduce((a, r) => a + r.non_working_mins, 0)
  const fmtMins = m => `${Math.floor(m/60)}h ${String(m%60).padStart(2,'0')}m`

  return (
    <>
      <style>{`
        @keyframes spin {
          to { transform: rotate(360deg); }
        }

        @keyframes pulse {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.6; }
        }

        @keyframes fade-in {
          from {
            opacity: 0;
            transform: translateY(8px);
            filter: blur(3px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes slide-in-down {
          from {
            opacity: 0;
            transform: translateY(-12px);
            filter: blur(3px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes row-in {
          from {
            opacity: 0;
            transform: translateX(-8px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }

        @keyframes badge-fade-in {
          from {
            opacity: 0;
            transform: scale(0.9);
            filter: blur(2px);
          }
          to {
            opacity: 1;
            transform: scale(1);
            filter: blur(0);
          }
        }

        @keyframes kpi-card-in {
          from {
            opacity: 0;
            transform: translateY(12px) scale(0.95);
            filter: blur(4px);
          }
          to {
            opacity: 1;
            transform: translateY(0) scale(1);
            filter: blur(0);
          }
        }

        @keyframes config-expand {
          from {
            opacity: 0;
            transform: translateY(-8px);
            max-height: 0;
            filter: blur(2px);
          }
          to {
            opacity: 1;
            transform: translateY(0);
            max-height: 200px;
            filter: blur(0);
          }
        }

        @keyframes preset-button-hover {
          from {
            background: var(--surface-3);
          }
          to {
            background: var(--border);
          }
        }

        .att-row {
          cursor: pointer;
          transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1) !important;
          will-change: background;
        }

        .att-row:hover {
          background: var(--accent-soft) !important;
          transform: translateX(2px);
        }

        @media print {
          .no-print { display: none !important; }
          body { background: #fff !important; }
          .att-table-wrap { box-shadow: none !important; border: 1px solid #ddd !important; }
        }
      `}</style>

      <div style={{
        padding: '32px 40px',
        maxWidth: '1400px',
        margin: '0 auto',
        width: '100%',
        animation: 'fade-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) both',
        willChange: 'opacity'
      }}>

        {/* ── Header ── */}
        <div style={{
          marginBottom: '28px',
          animation: 'slide-in-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
          willChange: 'transform, opacity'
        }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', flexWrap: 'wrap', gap: '16px' }}>
            <div>
              <h1 style={{
                fontSize: '1.4rem',
                fontWeight: 800,
                letterSpacing: '0.1em',
                color: 'var(--text)',
                margin: 0,
                textTransform: 'uppercase',
                background: 'linear-gradient(135deg, var(--text) 0%, var(--text-muted) 100%)',
                WebkitBackgroundClip: 'text',
                WebkitTextFillColor: 'transparent',
                backgroundClip: 'text'
              }}>
                Attendance Report
              </h1>
              <p style={{
                color: 'var(--text-muted)',
                fontSize: '0.85rem',
                margin: '8px 0 0',
                lineHeight: '1.5',
                fontWeight: 500,
                maxWidth: '700px'
              }}>
                Presence reconstructed from face detections, timezone-correct. Brief gaps stay one session; long gaps count as breaks. Late arrivals, early departures, breaks and attendance % are computed per day.
              </p>
            </div>
            {report && (
              <div className="no-print" style={{
                display: 'flex',
                gap: '10px',
                flexWrap: 'wrap',
                animation: 'fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
                willChange: 'opacity'
              }}>
                <button onClick={downloadCSV} disabled={downloading} style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '8px',
                  background: 'linear-gradient(135deg, var(--accent), var(--accent-strong))',
                  color: 'var(--accent-contrast)',
                  border: 'none',
                  padding: '10px 20px',
                  borderRadius: '9px',
                  fontSize: '0.85rem',
                  fontWeight: 700,
                  cursor: downloading ? 'not-allowed' : 'pointer',
                  opacity: downloading ? 0.7 : 1,
                  transition: 'all 0.3s ease',
                  boxShadow: '0 2px 8px var(--neu-dark)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.5px',
                  fontFamily: 'inherit',
                  willChange: 'opacity, transform, box-shadow'
                }}
                onMouseOver={e => {
                  if (!downloading) {
                    e.currentTarget.style.boxShadow = '0 4px 16px var(--neu-dark)'
                    e.currentTarget.style.transform = 'translateY(-2px)'
                  }
                }}
                onMouseOut={e => {
                  e.currentTarget.style.boxShadow = '0 2px 8px var(--neu-dark)'
                  e.currentTarget.style.transform = 'translateY(0)'
                }}
                >
                  {downloading ? (
                    <>
                      <span style={{ display: 'inline-block', width: '14px', height: '14px', border: '2px solid rgba(255,255,255,0.3)', borderTopColor: 'var(--accent-contrast)', borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} />
                      Preparing…
                    </>
                  ) : <><FileDown size={16} strokeWidth={1.5} /> CSV</>}
                </button>
                <button onClick={downloadExcel} style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '8px',
                  background: 'var(--success-soft)',
                  color: 'var(--success)',
                  border: '1.5px solid var(--success)',
                  padding: '10px 20px',
                  borderRadius: '9px',
                  fontSize: '0.85rem',
                  fontWeight: 700,
                  cursor: 'pointer',
                  transition: 'all 0.3s ease',
                  boxShadow: '0 2px 8px var(--neu-dark)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.5px',
                  fontFamily: 'inherit',
                  willChange: 'box-shadow, transform'
                }}
                onMouseOver={e => {
                  e.currentTarget.style.boxShadow = '0 4px 16px var(--neu-dark)'
                  e.currentTarget.style.transform = 'translateY(-2px)'
                }}
                onMouseOut={e => {
                  e.currentTarget.style.boxShadow = '0 2px 8px var(--neu-dark)'
                  e.currentTarget.style.transform = 'translateY(0)'
                }}
                >
                  <FileSpreadsheet size={16} strokeWidth={1.5} /> Excel
                </button>
                <button onClick={downloadPDF} disabled={pdfLoading} style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '8px',
                  background: 'var(--info-soft)',
                  color: 'var(--info)',
                  border: '1.5px solid var(--info)',
                  padding: '10px 20px',
                  borderRadius: '9px',
                  fontSize: '0.85rem',
                  fontWeight: 700,
                  cursor: pdfLoading ? 'not-allowed' : 'pointer',
                  opacity: pdfLoading ? 0.7 : 1,
                  transition: 'all 0.3s ease',
                  boxShadow: '0 2px 8px var(--neu-dark)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.5px',
                  fontFamily: 'inherit',
                  willChange: 'box-shadow, transform'
                }}
                onMouseOver={e => {
                  if (!pdfLoading) {
                    e.currentTarget.style.boxShadow = '0 4px 16px var(--neu-dark)'
                    e.currentTarget.style.transform = 'translateY(-2px)'
                  }
                }}
                onMouseOut={e => {
                  e.currentTarget.style.boxShadow = '0 2px 8px var(--neu-dark)'
                  e.currentTarget.style.transform = 'translateY(0)'
                }}
                >
                  {pdfLoading ? (
                    <>
                      <span style={{ display: 'inline-block', width: '14px', height: '14px', border: '2px solid rgba(59,130,246,0.3)', borderTopColor: 'var(--info)', borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} />
                      Preparing…
                    </>
                  ) : <><FileText size={16} strokeWidth={1.5} /> PDF</>}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* ── Filter controls ── */}
        <div className="no-print" style={{
          background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
          border: '1.5px solid var(--border)',
          borderRadius: '12px',
          padding: '20px 24px',
          marginBottom: '24px',
          boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04), inset 0 0 1px rgba(255, 255, 255, 0.8)',
          animation: 'fade-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.05s both',
          willChange: 'transform, opacity'
        }}>
          {/* Presets */}
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '18px' }}>
            {[
              ['today', 'Today'],
              ['yesterday', 'Yesterday'],
              ['week', 'This Week'],
              ['lastweek', 'Last Week'],
              ['month', 'This Month'],
              ['lastmonth', 'Last Month'],
            ].map(([preset, label], idx) => (
              <button key={preset} onClick={() => applyPreset(preset)} style={{
                background: 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)',
                border: '1px solid var(--border)',
                color: 'var(--text-muted)',
                padding: '7px 14px',
                borderRadius: '7px',
                fontSize: '0.78rem',
                fontWeight: 700,
                cursor: 'pointer',
                transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                textTransform: 'uppercase',
                letterSpacing: '0.5px',
                fontFamily: 'inherit',
                willChange: 'background, transform, box-shadow',
                animation: `fade-in 0.3s ease ${idx * 0.03}s both`
              }}
              onMouseOver={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border-strong) 100%)'
                e.currentTarget.style.boxShadow = '0 2px 8px rgba(0, 0, 0, 0.08)'
                e.currentTarget.style.transform = 'translateY(-1px)'
              }}
              onMouseOut={e => {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)'
                e.currentTarget.style.boxShadow = 'none'
                e.currentTarget.style.transform = 'translateY(0)'
              }}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Main filters */}
          <div style={{ display: 'flex', gap: '14px', alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <div style={{ animation: 'fade-in 0.3s ease 0.08s both', willChange: 'opacity' }}>
              <label style={{
                fontSize: '0.72rem',
                fontWeight: 700,
                color: 'var(--text-subtle)',
                display: 'block',
                marginBottom: '6px',
                textTransform: 'uppercase',
                letterSpacing: '0.08em'
              }}>
                From
              </label>
              <input type="date" value={startDate} onChange={e => setStartDate(e.target.value)} style={{
                border: '1.5px solid var(--border)',
                borderRadius: '8px',
                padding: '9px 12px',
                fontSize: '0.85rem',
                color: 'var(--text)',
                background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                outline: 'none',
                fontFamily: 'inherit',
                fontWeight: 600,
                transition: 'all 0.3s ease',
                cursor: 'pointer'
              }}
              onFocus={e => {
                e.target.style.borderColor = 'var(--accent)'
                e.target.style.boxShadow = '0 0 0 3px var(--accent-soft)'
              }}
              onBlur={e => {
                e.target.style.borderColor = 'var(--border)'
                e.target.style.boxShadow = 'none'
              }}
              />
            </div>
            <div style={{ animation: 'fade-in 0.3s ease 0.1s both', willChange: 'opacity' }}>
              <label style={{
                fontSize: '0.72rem',
                fontWeight: 700,
                color: 'var(--text-subtle)',
                display: 'block',
                marginBottom: '6px',
                textTransform: 'uppercase',
                letterSpacing: '0.08em'
              }}>
                To
              </label>
              <input type="date" value={endDate} onChange={e => setEndDate(e.target.value)} style={{
                border: '1.5px solid var(--border)',
                borderRadius: '8px',
                padding: '9px 12px',
                fontSize: '0.85rem',
                color: 'var(--text)',
                background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                outline: 'none',
                fontFamily: 'inherit',
                fontWeight: 600,
                transition: 'all 0.3s ease',
                cursor: 'pointer'
              }}
              onFocus={e => {
                e.target.style.borderColor = 'var(--accent)'
                e.target.style.boxShadow = '0 0 0 3px var(--accent-soft)'
              }}
              onBlur={e => {
                e.target.style.borderColor = 'var(--border)'
                e.target.style.boxShadow = 'none'
              }}
              />
            </div>
            <div style={{ animation: 'fade-in 0.3s ease 0.12s both', willChange: 'opacity' }}>
              <label style={{
                fontSize: '0.72rem',
                fontWeight: 700,
                color: 'var(--text-subtle)',
                display: 'block',
                marginBottom: '6px',
                textTransform: 'uppercase',
                letterSpacing: '0.08em'
              }}>
                Employee
              </label>
              <select value={personId} onChange={e => setPersonId(e.target.value)} style={{
                border: '1.5px solid var(--border)',
                borderRadius: '8px',
                padding: '9px 12px',
                fontSize: '0.85rem',
                color: 'var(--text)',
                background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                outline: 'none',
                minWidth: '180px',
                fontFamily: 'inherit',
                fontWeight: 600,
                cursor: 'pointer',
                transition: 'all 0.3s ease'
              }}
              onFocus={e => {
                e.target.style.borderColor = 'var(--accent)'
                e.target.style.boxShadow = '0 0 0 3px var(--accent-soft)'
              }}
              onBlur={e => {
                e.target.style.borderColor = 'var(--border)'
                e.target.style.boxShadow = 'none'
              }}
              >
                <option value=''>All personnel</option>
                {employees.map(emp => (
                  <option key={emp.id} value={emp.id}>
                    {emp.rank ? `${emp.rank} ` : ''}{emp.name}{emp.unit ? ` — ${emp.unit}` : ''}
                  </option>
                ))}
              </select>
            </div>
            <button onClick={() => setShowConfig(v => !v)} style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              background: showConfig
                ? 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)'
                : 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
              border: `1.5px solid ${showConfig ? 'var(--accent-ring)' : 'var(--border)'}`,
              color: showConfig ? 'var(--accent-strong)' : 'var(--text-muted)',
              padding: '9px 16px',
              borderRadius: '8px',
              fontSize: '0.83rem',
              fontWeight: 700,
              cursor: 'pointer',
              transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
              textTransform: 'uppercase',
              letterSpacing: '0.5px',
              fontFamily: 'inherit',
              boxShadow: showConfig ? '0 2px 8px var(--accent-ring)' : '0 2px 8px rgba(0, 0, 0, 0.04)',
              willChange: 'background, border-color, box-shadow'
            }}
            onMouseOver={e => {
              if (!showConfig) {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)'
                e.currentTarget.style.boxShadow = '0 4px 12px rgba(0, 0, 0, 0.08)'
              }
            }}
            onMouseOut={e => {
              if (!showConfig) {
                e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)'
                e.currentTarget.style.boxShadow = '0 2px 8px rgba(0, 0, 0, 0.04)'
              }
            }}
            >
              <Clock size={14} strokeWidth={1.5} />
              Shift {fmt12(shiftStart)} – {fmt12(shiftEnd)}
            </button>
            <button onClick={() => setShowPersonnelFilters(v => !v)} style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              background: (showPersonnelFilters || hasPersonnelFilters)
                ? 'var(--warning-soft)'
                : 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
              border: `1.5px solid ${(showPersonnelFilters || hasPersonnelFilters) ? 'var(--warning)' : 'var(--border)'}`,
              color: (showPersonnelFilters || hasPersonnelFilters) ? 'var(--warning)' : 'var(--text-muted)',
              padding: '9px 16px',
              borderRadius: '8px',
              fontSize: '0.83rem',
              fontWeight: 700,
              cursor: 'pointer',
              transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
              textTransform: 'uppercase',
              letterSpacing: '0.5px',
              fontFamily: 'inherit',
              boxShadow: hasPersonnelFilters ? '0 2px 8px var(--warning-soft)' : '0 2px 8px rgba(0,0,0,0.04)',
              position: 'relative',
            }}>
              <Filter size={14} strokeWidth={1.5} />
              Filters{hasPersonnelFilters ? ' ●' : ''}
            </button>
            <button onClick={() => fetchReport()} disabled={loading} style={{
              background: 'linear-gradient(135deg, var(--accent), var(--accent-strong))',
              border: 'none',
              color: 'var(--accent-contrast)',
              padding: '10px 24px',
              borderRadius: '8px',
              fontSize: '0.85rem',
              fontWeight: 700,
              cursor: loading ? 'not-allowed' : 'pointer',
              opacity: loading ? 0.7 : 1,
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
              boxShadow: '0 2px 8px var(--neu-dark)',
              textTransform: 'uppercase',
              letterSpacing: '0.5px',
              fontFamily: 'inherit',
              willChange: 'opacity, transform, box-shadow'
            }}
            onMouseOver={e => {
              if (!loading) {
                e.currentTarget.style.boxShadow = '0 4px 16px var(--neu-dark)'
                e.currentTarget.style.transform = 'translateY(-2px)'
              }
            }}
            onMouseOut={e => {
              e.currentTarget.style.boxShadow = '0 2px 8px var(--neu-dark)'
              e.currentTarget.style.transform = 'translateY(0)'
            }}
            >
              {loading ? (
                <>
                  <span style={{
                    display: 'inline-block',
                    width: '14px',
                    height: '14px',
                    border: '2px solid rgba(255,255,255,0.3)',
                    borderTopColor: 'var(--accent-contrast)',
                    borderRadius: '50%',
                    animation: 'spin 0.7s linear infinite',
                    willChange: 'transform'
                  }} />
                  Generating…
                </>
              ) : <><Search size={16} strokeWidth={1.5} /> Generate</>}
            </button>
          </div>

          {/* Shift config panel */}
          {showConfig && (
            <div style={{
              marginTop: '16px',
              padding: '16px 18px',
              background: 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)',
              borderRadius: '9px',
              border: '1.5px solid var(--accent-ring)',
              display: 'flex',
              gap: '24px',
              flexWrap: 'wrap',
              alignItems: 'center',
              animation: 'config-expand 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
              boxShadow: 'inset 0 1px 2px rgba(0, 0, 0, 0.02)',
              willChange: 'transform, opacity'
            }}>
              <div style={{ animation: 'fade-in 0.3s ease 0.1s both', willChange: 'opacity' }}>
                <label style={{
                  fontSize: '0.72rem',
                  fontWeight: 700,
                  color: 'var(--accent-strong)',
                  display: 'block',
                  marginBottom: '6px',
                  textTransform: 'uppercase',
                  letterSpacing: '0.08em'
                }}>
                  Shift Start ({fmt12(shiftStart)})
                </label>
                <input type="number" min={0} max={23} value={shiftStart}
                  onChange={e => setShiftStart(parseInt(e.target.value) || 9)}
                  style={{
                    border: '1.5px solid var(--accent-ring)',
                    borderRadius: '7px',
                    padding: '8px 10px',
                    width: '75px',
                    fontSize: '0.95rem',
                    fontWeight: 800,
                    color: 'var(--accent-strong)',
                    background: 'var(--surface)',
                    outline: 'none',
                    fontFamily: 'inherit',
                    cursor: 'pointer',
                    transition: 'all 0.3s ease',
                    boxShadow: '0 2px 8px var(--accent-ring)'
                  }}
                  onFocus={e => {
                    e.target.style.boxShadow = '0 0 0 3px rgba(2, 132, 199, 0.2)'
                    e.target.style.borderColor = 'var(--accent-strong)'
                  }}
                  onBlur={e => {
                    e.target.style.boxShadow = '0 2px 8px var(--accent-ring)'
                    e.target.style.borderColor = 'var(--accent-ring)'
                  }}
                />
              </div>
              <div style={{ animation: 'fade-in 0.3s ease 0.15s both', willChange: 'opacity' }}>
                <label style={{
                  fontSize: '0.72rem',
                  fontWeight: 700,
                  color: 'var(--accent-strong)',
                  display: 'block',
                  marginBottom: '6px',
                  textTransform: 'uppercase',
                  letterSpacing: '0.08em'
                }}>
                  Shift End ({fmt12(shiftEnd)})
                </label>
                <input type="number" min={1} max={24} value={shiftEnd}
                  onChange={e => setShiftEnd(parseInt(e.target.value) || 17)}
                  style={{
                    border: '1.5px solid var(--accent-ring)',
                    borderRadius: '7px',
                    padding: '8px 10px',
                    width: '75px',
                    fontSize: '0.95rem',
                    fontWeight: 800,
                    color: 'var(--accent-strong)',
                    background: 'var(--surface)',
                    outline: 'none',
                    fontFamily: 'inherit',
                    cursor: 'pointer',
                    transition: 'all 0.3s ease',
                    boxShadow: '0 2px 8px var(--accent-ring)'
                  }}
                  onFocus={e => {
                    e.target.style.boxShadow = '0 0 0 3px rgba(2, 132, 199, 0.2)'
                    e.target.style.borderColor = 'var(--accent-strong)'
                  }}
                  onBlur={e => {
                    e.target.style.boxShadow = '0 2px 8px var(--accent-ring)'
                    e.target.style.borderColor = 'var(--accent-ring)'
                  }}
                />
              </div>
              <label style={{
                fontSize: '0.8rem',
                fontWeight: 700,
                color: 'var(--text-muted)',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                animation: 'fade-in 0.3s ease 0.2s both',
                willChange: 'opacity'
              }}>
                <input type="checkbox" checked={skipWeekends} onChange={e => setSkipWeekends(e.target.checked)}
                  style={{
                    width: '16px',
                    height: '16px',
                    cursor: 'pointer',
                    accentColor: 'var(--accent-strong)'
                  }}
                />
                Skip weekends
              </label>
              <div style={{
                fontSize: '0.75rem',
                color: 'var(--accent-strong)',
                background: 'var(--accent-soft)',
                padding: '6px 12px',
                borderRadius: '6px',
                border: '1px solid var(--accent-ring)',
                fontWeight: 700,
                animation: 'fade-in 0.3s ease 0.25s both',
                willChange: 'opacity'
              }}>
                Required: {shiftEnd - shiftStart}h/day
              </div>
            </div>
          )}

          {/* ── Personnel Filters panel ── */}
          {showPersonnelFilters && (
            <div style={{
              marginTop: '16px',
              padding: '16px 18px',
              background: 'linear-gradient(135deg, var(--warning-soft) 0%, var(--surface-2) 100%)',
              borderRadius: '9px',
              border: '1.5px solid var(--warning)',
              animation: 'config-expand 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
              willChange: 'transform, opacity'
            }}>
              <div style={{ display: 'flex', gap: '14px', flexWrap: 'wrap', alignItems: 'flex-end' }}>
                {/* Person Type */}
                <div>
                  <label style={filterLabelStyle}>Type</label>
                  <select value={filterPersonType} onChange={e => {
                      const v = e.target.value
                      setFilterPersonType(v)
                      setFilterCategory(''); setFilterRank(''); setFilterArmSvc(''); setFilterUnit(''); setFilterMilAppointment('')
                      setFilterGroupHq(''); setFilterPersonnelClass(''); setFilterTrade(''); setFilterDesignationGroup(''); setFilterAppointment('')
                    }} style={filterSelectStyle(120)}>
                    <option value=''>All Types</option>
                    <option value='military'>Employee</option>
                    <option value='civilian'>Worker</option>
                  </select>
                </div>

                {/* ── Military: Category → Rank, Arm/Service, Unit, Appointment ── */}
                {filterPersonType !== 'civilian' && (
                  <>
                    <div>
                      <label style={filterLabelStyle}>Category</label>
                      <select value={filterCategory} onChange={e => { setFilterCategory(e.target.value); setFilterRank('') }} style={filterSelectStyle(120)}>
                        <option value=''>All Categories</option>
                        {CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                      </select>
                    </div>
                    <div>
                      <label style={filterLabelStyle}>Rank</label>
                      <select value={filterRank} onChange={e => setFilterRank(e.target.value)} style={filterSelectStyle(120)}>
                        <option value=''>{filterCategory ? 'All Ranks' : 'Pick category first'}</option>
                        {(RANKS_BY_CATEGORY[filterCategory] || []).map(r => <option key={r} value={r}>{rankAbbr(r)}</option>)}
                      </select>
                    </div>
                    <div>
                      <label style={filterLabelStyle}>Arm / Service</label>
                      <select value={filterArmSvc} onChange={e => setFilterArmSvc(e.target.value)} style={filterSelectStyle(130)}>
                        <option value=''>All Arms</option>
                        {uniqueArmSvcs.map(a => <option key={a} value={a}>{a}</option>)}
                      </select>
                    </div>
                    {uniqueUnits.length > 0 && (
                      <div>
                        <label style={filterLabelStyle}>Unit</label>
                        <select value={filterUnit} onChange={e => setFilterUnit(e.target.value)} style={filterSelectStyle(150)}>
                          <option value=''>All Units</option>
                          {uniqueUnits.map(u => <option key={u} value={u}>{u}</option>)}
                        </select>
                      </div>
                    )}
                    {uniqueMilAppointments.length > 0 && (
                      <div>
                        <label style={filterLabelStyle}>Appointment</label>
                        <select value={filterMilAppointment} onChange={e => setFilterMilAppointment(e.target.value)} style={filterSelectStyle(150)}>
                          <option value=''>All Appointments</option>
                          {uniqueMilAppointments.map(a => <option key={a} value={a}>{a}</option>)}
                        </select>
                      </div>
                    )}
                  </>
                )}

                {/* ── Civilian: Group, Category (NIP/IP) → Trade or Designation Group → Designation ── */}
                {filterPersonType !== 'military' && (
                  <>
                    <div>
                      <label style={filterLabelStyle}>Group / HQ</label>
                      <select value={filterGroupHq} onChange={e => setFilterGroupHq(e.target.value)} style={filterSelectStyle(120)}>
                        <option value=''>All Groups</option>
                        {uniqueGroupHqs.map(g => <option key={g} value={g}>{g}</option>)}
                      </select>
                    </div>
                    <div>
                      <label style={filterLabelStyle}>Category</label>
                      <select value={filterPersonnelClass} onChange={e => {
                          setFilterPersonnelClass(e.target.value); setFilterTrade(''); setFilterDesignationGroup(''); setFilterAppointment('')
                        }} style={filterSelectStyle(120)}>
                        <option value=''>All Categories</option>
                        {CLASSES.map(c => <option key={c} value={c}>{c}</option>)}
                      </select>
                    </div>
                    {filterPersonnelClass === 'IP' && (
                      <div>
                        <label style={filterLabelStyle}>Trade</label>
                        <select value={filterTrade} onChange={e => setFilterTrade(e.target.value)} style={filterSelectStyle(130)}>
                          <option value=''>All Trades</option>
                          {uniqueTrades.map(t => <option key={t} value={t}>{t}</option>)}
                        </select>
                      </div>
                    )}
                    {filterPersonnelClass === 'NIP' && (
                      <>
                        <div>
                          <label style={filterLabelStyle}>Designation Group</label>
                          <select value={filterDesignationGroup} onChange={e => { setFilterDesignationGroup(e.target.value); setFilterAppointment('') }} style={filterSelectStyle(150)}>
                            <option value=''>All Designation Groups</option>
                            {DESIGNATION_GROUPS.map(g => <option key={g} value={g}>{g}</option>)}
                          </select>
                        </div>
                        <div>
                          <label style={filterLabelStyle}>Designation</label>
                          <select value={filterAppointment} onChange={e => setFilterAppointment(e.target.value)} style={filterSelectStyle(150)}>
                            <option value=''>{filterDesignationGroup ? 'All Designations' : 'Pick group first'}</option>
                            {(filterDesignationGroup ? (DESIGNATIONS_BY_GROUP[filterDesignationGroup] || []) : uniqueDesignations).map(d => <option key={d} value={d}>{d}</option>)}
                          </select>
                        </div>
                      </>
                    )}
                  </>
                )}

                {/* Section — captured for both tracks in Register */}
                {uniqueSections.length > 0 && (
                  <div>
                    <label style={filterLabelStyle}>Section</label>
                    <select value={filterSection} onChange={e => setFilterSection(e.target.value)} style={filterSelectStyle(130)}>
                      <option value=''>All Sections</option>
                      {uniqueSections.map(s => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </div>
                )}

                {hasPersonnelFilters && (
                  <button onClick={clearPersonnelFilters} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, background: 'var(--danger-soft)', border: '1.5px solid var(--danger)', color: 'var(--danger)', padding: '8px 14px', borderRadius: '7px', fontSize: '0.78rem', fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                    <XCircle size={14} strokeWidth={1.5} /> Clear
                  </button>
                )}
              </div>
            </div>
          )}
        </div>

        {/* ── Error ── */}
        {error && (
          <div style={{
            background: 'var(--danger-soft)',
            border: '1.5px solid var(--danger)',
            borderRadius: '12px',
            padding: '16px 20px',
            marginBottom: '24px',
            color: 'var(--danger)',
            fontSize: '0.9rem',
            fontWeight: 700,
            animation: 'fade-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
            boxShadow: '0 4px 12px rgba(239, 68, 68, 0.1)',
            willChange: 'opacity'
          }}>
            {error}
          </div>
        )}

        {report && report.employees === 0 && (
          <div style={{
            background: 'var(--warning-soft)',
            border: '1.5px solid var(--warning)',
            borderRadius: '12px',
            padding: '18px 20px',
            marginBottom: '24px',
            fontSize: '0.9rem',
            color: 'var(--warning)',
            animation: 'fade-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
            boxShadow: '0 4px 12px rgba(245, 158, 11, 0.1)',
            willChange: 'opacity'
          }}>
            <strong style={{ color: 'var(--warning)' }}>No personnel found.</strong> <span style={{ color: 'var(--text-muted)' }}>No records match the current filters, or no personnel have been registered yet.</span>
          </div>
        )}

        {/* ── Report ── */}
        {report && report.employees > 0 && (
          <div style={{ animation: 'fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both', willChange: 'opacity' }}>
            {/* Period header */}
            <div style={{ marginBottom: '20px' }}>
              <div style={{
                fontSize: '0.8rem',
                color: 'var(--text-subtle)',
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                flexWrap: 'wrap',
                fontWeight: 500,
                animation: 'slide-in-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
                willChange: 'transform'
              }}>
                <span>
                  {report.date_range.start === report.date_range.end
                    ? `${new Date(report.date_range.start + 'T12:00').toLocaleDateString('en-IN', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })}`
                    : `${report.date_range.start}  →  ${report.date_range.end}`}
                  {' · '}Shift {to12h(report.shift.start)}–{to12h(report.shift.end)} ({report.shift.expected_hours}h)
                </span>
                {personId && employees.find(e => String(e.id) === String(personId)) && (
                  <span style={{
                    background: 'linear-gradient(135deg, var(--accent-soft) 0%, var(--surface-2) 100%)',
                    color: 'var(--accent-strong)',
                    border: '1px solid var(--accent)',
                    padding: '4px 12px',
                    borderRadius: '999px',
                    fontSize: '0.75rem',
                    fontWeight: 700,
                    textTransform: 'uppercase',
                    letterSpacing: '0.5px'
                  }}>
                    {employees.find(e => String(e.id) === String(personId))?.name}
                  </span>
                )}
                {[
                  filterPersonType && (filterPersonType === 'military' ? 'Employee' : 'Worker'),
                  filterRank && `Rank: ${rankAbbr(filterRank)}`,
                  filterUnit && `Unit: ${filterUnit}`,
                  filterSection && `Section: ${filterSection}`,
                  filterGroupHq && `Group: ${filterGroupHq}`,
                  filterArmSvc && `Arm: ${filterArmSvc}`,
                  filterCategory && `Cat: ${filterCategory}`,
                  filterTrade && `Trade: ${filterTrade}`,
                  filterAppointment && `Desig./Appt: ${filterAppointment}`,
                ].filter(Boolean).map((tag, i) => (
                  <span key={i} style={{
                    background: 'var(--warning-soft)', color: 'var(--warning)',
                    border: '1px solid var(--warning)', padding: '3px 10px',
                    borderRadius: '999px', fontSize: '0.72rem', fontWeight: 700,
                  }}>
                    {tag}
                  </span>
                ))}
              </div>
            </div>

            {/* KPI cards */}
            <div style={{
              display: 'flex',
              gap: '14px',
              flexWrap: 'wrap',
              marginBottom: '28px',
              animation: 'fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.1s both',
              willChange: 'opacity'
            }}>
              <KpiCard icon="" label="Workers"      value={report.employees}              accent="var(--text)" />
              <KpiCard icon="" label="Present"       value={s.total_present}               accent="var(--success)"
                sub={allRecords.length ? `${Math.round(s.total_present / allRecords.length * 100)}% of records` : ''} />
              <KpiCard icon="" label="Defaulters"    value={s.total_defaulters}            accent="var(--warning)" sub="Late / Short / Absent" />
              <KpiCard icon="" label="Absent"        value={s.total_absent}                accent="var(--danger)" />
              <KpiCard icon="" label="Avg Working"   value={s.avg_working_hours ? `${s.avg_working_hours}h` : '—'} accent="var(--accent-strong)" sub="(days with presence)" />
              <KpiCard icon="" label="Total Non-Work" value={fmtMins(totalNonWorking)}     accent="var(--danger)" sub="all filtered rows" />
            </div>

            {/* Pending late-permission requests (admin verify) */}
            <PendingPermissionsPanel role={role} onChanged={() => fetchReport()} />

            {/* Defaulters section */}
            {s.total_defaulters > 0 && (
              <div style={{
                background: 'linear-gradient(135deg, var(--warning-soft) 0%, var(--surface-2) 100%)',
                border: '1.5px solid var(--warning)',
                borderRadius: '12px',
                padding: '20px 24px',
                marginBottom: '24px',
                boxShadow: '0 2px 8px rgba(245, 158, 11, 0.08)',
                animation: 'fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.15s both',
                willChange: 'opacity'
              }}>
                <div style={{
                  fontSize: '0.82rem',
                  fontWeight: 800,
                  color: 'var(--warning)',
                  textTransform: 'uppercase',
                  letterSpacing: '0.08em',
                  marginBottom: '14px',
                }}>
                  Defaulters — {s.total_defaulters} record{s.total_defaulters !== 1 ? 's' : ''}
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  {allRecords.filter(r => r.is_defaulter).slice(0, 20).map((r, i) => (
                    <div key={i}
                      onClick={() => setSelectedRec(r)}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '12px',
                        flexWrap: 'wrap',
                        padding: '10px 14px',
                        background: 'var(--surface)',
                        borderRadius: '8px',
                        border: '1.5px solid var(--warning)',
                        fontSize: '0.82rem',
                        cursor: 'pointer',
                        transition: 'all 0.2s cubic-bezier(0.16, 1, 0.3, 1)',
                        animation: `row-in 0.3s ease ${i * 0.04}s both`,
                        willChange: 'transform, box-shadow'
                      }}
                      onMouseOver={e => {
                        e.currentTarget.style.boxShadow = '0 4px 12px rgba(245, 158, 11, 0.15)'
                        e.currentTarget.style.transform = 'translateY(-2px)'
                      }}
                      onMouseOut={e => {
                        e.currentTarget.style.boxShadow = 'none'
                        e.currentTarget.style.transform = 'translateY(0)'
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', minWidth: '160px' }}>
                        {r.person_type && (
                          <span style={{ fontSize: '0.58rem', fontWeight: 800, padding: '1px 4px', borderRadius: '3px', background: r.person_type === 'military' ? 'var(--accent-strong)' : 'var(--text-muted)', color: '#fff', textTransform: 'uppercase', flexShrink: 0 }}>
                            {r.person_type === 'military' ? 'EMP' : 'WRK'}
                          </span>
                        )}
                        <div>
                          <div style={{ fontWeight: 800, color: 'var(--text)', fontSize: '0.82rem' }}>
                            {r.rank ? <span style={{ color: 'var(--text-muted)' }}>{rankAbbr(r.rank)} </span> : null}{r.person_name}
                          </div>
                          {(r.unit || r.section || r.group_hq) && (
                            <div style={{ fontSize: '0.66rem', color: 'var(--text-subtle)', fontWeight: 500 }}>
                              {r.unit || r.section || r.group_hq}
                            </div>
                          )}
                        </div>
                      </div>
                      <span style={{ color: 'var(--text-subtle)', minWidth: '80px', fontWeight: 600, fontSize: '0.8rem' }}>
                        {new Date(r.date + 'T12:00').toLocaleDateString('en-IN', { day: '2-digit', month: 'short' })} {r.day_name.slice(0, 3)}
                      </span>
                      <StatusBadge status={r.status} />
                      <span style={{ color: 'var(--success)', fontWeight: 700, minWidth: '80px' }}>
                        ✓ {r.working_str}
                      </span>
                      <span style={{ color: 'var(--text-subtle)', fontWeight: 600 }}>·</span>
                      <span style={{ color: 'var(--danger)', fontWeight: 700 }}>✕ {r.non_working_str}</span>
                      {r.notes !== '—' && (
                        <span style={{
                          color: 'var(--warning)',
                          fontSize: '0.75rem',
                          marginLeft: 'auto',
                          fontWeight: 700,
                          backgroundColor: 'var(--warning-soft)',
                          padding: '3px 9px',
                          borderRadius: '5px'
                        }}>
                          {r.notes}
                        </span>
                      )}
                    </div>
                  ))}
                  {allRecords.filter(r => r.is_defaulter).length > 20 && (
                    <div style={{
                      fontSize: '0.75rem',
                      color: 'var(--warning)',
                      textAlign: 'center',
                      paddingTop: '8px',
                      fontWeight: 700
                    }}>
                      … and {allRecords.filter(r => r.is_defaulter).length - 20} more (see full table below)
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Full table */}
            <div className="att-table-wrap" style={{
              background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
              border: '1.5px solid var(--border)',
              borderRadius: '12px',
              overflow: 'hidden',
              boxShadow: '0 4px 16px rgba(0, 0, 0, 0.06), inset 0 0 1px rgba(255, 255, 255, 0.8)',
              animation: 'fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.2s both',
              willChange: 'opacity'
            }}>
              {/* Toolbar */}
              <div className="no-print" style={{
                padding: '16px 20px',
                borderBottom: '1.5px solid var(--surface-3)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                flexWrap: 'wrap',
                gap: '12px',
                background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                animation: 'slide-in-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.25s both',
                willChange: 'transform'
              }}>
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                  {[
                    ['all',        `All (${allRecords.length})`],
                    ['present',    `Present (${allRecords.filter(r => r.status === 'present').length})`],
                    ['defaulters', `Defaulters (${s.total_defaulters})`],
                    ['absent',     `Absent (${s.total_absent})`],
                  ].map(([key, label], idx) => (
                    <button key={key} onClick={() => setFilterStatus(key)} style={{
                      padding: '6px 14px',
                      borderRadius: '7px',
                      border: 'none',
                      fontSize: '0.77rem',
                      fontWeight: 700,
                      cursor: 'pointer',
                      background: filterStatus === key
                        ? 'linear-gradient(135deg, var(--accent), var(--accent-strong))'
                        : 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)',
                      color: filterStatus === key ? '#fff' : 'var(--text-muted)',
                      transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                      textTransform: 'uppercase',
                      letterSpacing: '0.5px',
                      fontFamily: 'inherit',
                      boxShadow: filterStatus === key ? '0 2px 8px rgba(15, 23, 42, 0.2)' : 'none',
                      willChange: 'background, box-shadow, transform',
                      animation: `fade-in 0.3s ease ${idx * 0.05}s both`
                    }}
                    onMouseOver={e => {
                      if (filterStatus !== key) {
                        e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border-strong) 100%)'
                        e.currentTarget.style.transform = 'translateY(-1px)'
                      }
                    }}
                    onMouseOut={e => {
                      if (filterStatus !== key) {
                        e.currentTarget.style.background = 'linear-gradient(135deg, var(--surface-3) 0%, var(--border) 100%)'
                        e.currentTarget.style.transform = 'translateY(0)'
                      }
                    }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <div style={{
                  fontSize: '0.74rem',
                  color: 'var(--text-subtle)',
                  fontWeight: 600,
                  animation: 'fade-in 0.4s ease 0.3s both',
                  willChange: 'opacity'
                }}>
                  Click any row for detailed analysis
                </div>
              </div>

              {/* Table */}
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
                  <thead>
                    <tr style={{ background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)' }}>
                      {['Date', 'Workers', 'Entry', 'Exit', 'Working', 'Non-Work', 'Shift', 'Ses.', 'Fine (₹)', 'Status', 'Notes'].map((h, idx) => (
                        <th key={h} style={{
                          padding: '12px 14px',
                          textAlign: 'left',
                          fontWeight: 800,
                          fontSize: '0.68rem',
                          color: 'var(--text-subtle)',
                          textTransform: 'uppercase',
                          letterSpacing: '0.08em',
                          borderBottom: '1.5px solid var(--border)',
                          whiteSpace: 'nowrap',
                          animation: `fade-in 0.3s ease ${idx * 0.04}s both`,
                          willChange: 'opacity'
                        }}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {filteredRecords.length === 0 ? (
                      <tr>
                        <td colSpan={11} style={{
                          padding: '40px 20px',
                          textAlign: 'center',
                          color: 'var(--text-subtle)',
                          fontSize: '0.88rem',
                          fontWeight: 600
                        }}>
                          No records match this filter.
                        </td>
                      </tr>
                    ) : pagedRecords.map((r, i) => (
                      <tr key={i} className="att-row"
                        onClick={() => setSelectedRec(r)}
                        style={{
                          background: rowBg(r.status),
                          borderBottom: '1px solid var(--surface-3)',
                          animation: `row-in 0.3s ease ${Math.min(i, 20) * 0.03}s both`,
                          willChange: 'background, transform'
                        }}
                      >
                        <td style={{ padding: '11px 14px', whiteSpace: 'nowrap' }}>
                          <div style={{ fontWeight: 700, color: 'var(--text)', fontSize: '0.85rem' }}>
                            {new Date(r.date + 'T12:00').toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: '2-digit' })}
                          </div>
                          <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '2px', fontWeight: 600 }}>
                            {r.day_name.slice(0, 3)}
                          </div>
                        </td>
                        <td style={{ padding: '11px 14px' }}>
                          <div style={{ display: 'flex', alignItems: 'flex-start', gap: '7px' }}>
                            {r.person_type && (
                              <span style={{
                                fontSize: '0.58rem', fontWeight: 800, padding: '2px 5px',
                                borderRadius: '4px', flexShrink: 0, marginTop: '2px',
                                background: r.person_type === 'military' ? 'var(--accent-strong)' : 'var(--text-muted)',
                                color: '#fff', textTransform: 'uppercase', letterSpacing: '0.3px',
                              }}>
                                {r.person_type === 'military' ? 'EMP' : 'WRK'}
                              </span>
                            )}
                            <div>
                              <div style={{ fontWeight: 800, color: 'var(--text)', fontSize: '0.85rem' }}>
                                {r.rank ? <span style={{ color: 'var(--text-muted)', fontWeight: 700 }}>{rankAbbr(r.rank)} </span> : null}{r.person_name}
                              </div>
                              {(r.unit || r.section || r.group_hq || r.arm_service) && (
                                <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '2px', fontWeight: 500 }}>
                                  {[r.unit || r.section || r.group_hq, r.arm_service].filter(Boolean).join(' · ')}
                                </div>
                              )}
                            </div>
                          </div>
                        </td>
                        <td style={{ padding: '11px 14px', whiteSpace: 'nowrap' }}>
                          {r.entry_time
                            ? <span style={{
                              fontWeight: 800,
                              color: r.on_time ? 'var(--success)' : 'var(--warning)',
                              display: 'flex',
                              alignItems: 'center',
                              gap: '4px'
                            }}>
                              {r.on_time ? '✓' : ''} {to12h(r.entry_time)}
                            </span>
                            : <span style={{ color: 'var(--border-strong)', fontWeight: 600 }}>—</span>}
                        </td>
                        <td style={{ padding: '11px 14px', whiteSpace: 'nowrap' }}>
                          {r.exit_time
                            ? <span style={{ fontWeight: 800, color: 'var(--text-muted)' }}>{to12h(r.exit_time)}</span>
                            : <span style={{ color: 'var(--border-strong)', fontWeight: 600 }}>—</span>}
                        </td>
                        <td style={{ padding: '11px 14px', whiteSpace: 'nowrap' }}>
                          <span style={{
                            fontWeight: 800,
                            color: r.working_mins >= r.total_shift_mins * 0.9375 ? 'var(--success)'
                                 : r.working_mins > 0 ? 'var(--warning)' : 'var(--border-strong)',
                          }}>
                            {r.working_str}
                          </span>
                        </td>
                        <td style={{ padding: '11px 14px', whiteSpace: 'nowrap' }}>
                          <span style={{
                            fontWeight: 700,
                            color: r.non_working_mins > r.total_shift_mins * 0.5 ? 'var(--danger)' : 'var(--text-subtle)',
                          }}>
                            {r.non_working_str}
                          </span>
                        </td>
                        <td style={{ padding: '11px 14px', color: 'var(--text-subtle)', whiteSpace: 'nowrap', fontSize: '0.82rem', fontWeight: 600 }}>
                          {Math.floor(r.total_shift_mins / 60)}h
                        </td>
                        <td style={{ padding: '11px 14px', color: 'var(--text-muted)', fontWeight: 800, textAlign: 'center', fontSize: '0.9rem' }}>
                          {r.session_count || '—'}
                        </td>
                        <td style={{ padding: '11px 14px', whiteSpace: 'nowrap', textAlign: 'right' }}>
                          {r.late_fee?.late_amount
                            ? <span style={{ fontWeight: 800, color: r.late_fee.after_cutoff ? 'var(--danger)' : 'var(--warning)' }}>
                                ₹{r.late_fee.late_amount}
                              </span>
                            : <span style={{ color: 'var(--border-strong)', fontWeight: 600 }}>—</span>}
                        </td>
                        <td style={{ padding: '11px 14px' }}>
                          <StatusBadge status={r.status} />
                        </td>
                        <td style={{
                          padding: '11px 14px',
                          fontSize: '0.75rem',
                          color: r.notes === '—' ? 'var(--border)' : 'var(--warning)',
                          maxWidth: '200px',
                          fontWeight: r.notes === '—' ? 400 : 700
                        }}>
                          {r.notes}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <Pager
                page={safeRecPage}
                pageCount={recPageCount}
                onPrev={() => setRecPage(Math.max(1, safeRecPage - 1))}
                onNext={() => setRecPage(Math.min(recPageCount, safeRecPage + 1))}
                style={{ paddingBottom: '8px' }}
              />

              {/* Footer totals */}
              {filteredRecords.length > 0 && (
                <div style={{
                  padding: '14px 20px',
                  borderTop: '1.5px solid var(--surface-3)',
                  background: 'linear-gradient(135deg, var(--surface-2) 0%, var(--surface-3) 100%)',
                  fontSize: '0.75rem',
                  color: 'var(--text-subtle)',
                  display: 'flex',
                  gap: '24px',
                  flexWrap: 'wrap',
                  alignItems: 'center',
                  fontWeight: 600,
                  animation: 'slide-in-down 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.35s both',
                  willChange: 'transform'
                }}>
                  <span>Rows: <strong style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>{filteredRecords.length}</strong></span>
                  <span>Working: <strong style={{ color: 'var(--success)', fontSize: '0.85rem' }}>{fmtMins(totalWorking)}</strong></span>
                  <span>Non-Working: <strong style={{ color: 'var(--danger)', fontSize: '0.85rem' }}>{fmtMins(totalNonWorking)}</strong></span>
                  <span>Balance: <strong style={{
                    color: totalWorking >= totalNonWorking ? 'var(--success)' : 'var(--danger)',
                    fontSize: '0.85rem'
                  }}>
                    {totalWorking >= totalNonWorking ? '+' : '−'}{fmtMins(Math.abs(totalWorking - totalNonWorking))}
                  </strong></span>
                  <span style={{ marginLeft: 'auto', fontSize: '0.7rem', color: 'var(--border-strong)' }}>
                    Click row for details
                  </span>
                </div>
              )}
            </div>

            {/* Legend */}
            <div className="no-print" style={{
              marginTop: '18px',
              display: 'flex',
              gap: '12px',
              flexWrap: 'wrap',
              fontSize: '0.74rem',
              color: 'var(--text-subtle)',
              animation: 'fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) 0.4s both',
              willChange: 'opacity'
            }}>
              <span style={{ fontWeight: 800, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Legend:</span>
              {Object.entries(STATUS_CFG).map(([k, v], idx) => (
                <span key={k} style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '5px',
                  padding: '4px 10px',
                  borderRadius: '999px',
                  background: v.bg,
                  color: v.color,
                  border: `1px solid ${v.border}`,
                  fontSize: '0.7rem',
                  fontWeight: 700,
                  animation: `badge-fade-in 0.3s ease ${idx * 0.06}s both`,
                  willChange: 'opacity, transform'
                }}>
                  {v.icon} {v.label}
                </span>
              ))}
              <span style={{
                marginLeft: 'auto',
                fontSize: '0.71rem',
                color: 'var(--border-strong)',
                fontWeight: 600
              }}>
                • Full Day ≥90% • Grace 15 min • Break gap 12 min
              </span>
            </div>
          </div>
        )}

        {/* ── Empty state ── */}
        {!report && !loading && !error && (
          <div style={{
            textAlign: 'center',
            padding: '80px 20px',
            color: 'var(--text-subtle)',
            animation: 'fade-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both',
            willChange: 'opacity'
          }}>
            <div style={{ fontSize: '3rem', marginBottom: '16px', color: 'var(--text-subtle)', opacity: 0.4, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <CalendarClock size={40} strokeWidth={1.5} />
            </div>
            <div style={{
              fontSize: '0.95rem',
              fontWeight: 700,
              marginBottom: '6px',
              color: 'var(--text-muted)',
              letterSpacing: '0.3px'
            }}>
              Select a date range and click Generate
            </div>
            <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)', lineHeight: '1.5' }}>
              Attendance is reconstructed from face-recognition presence sessions.<br />
              All records are analyzed based on your shift configuration.
            </div>
          </div>
        )}

        {/* ── Loading ── */}
        {loading && (
          <div style={{
            textAlign: 'center',
            padding: '80px 20px',
            color: 'var(--text-subtle)',
            animation: 'fade-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
            willChange: 'opacity'
          }}>
            <div style={{
              display: 'inline-block',
              width: '40px',
              height: '40px',
              border: '3px solid var(--border)',
              borderTopColor: 'var(--accent)',
              borderRadius: '50%',
              animation: 'spin 0.8s linear infinite',
              marginBottom: '16px',
              willChange: 'transform'
            }} />
            <div style={{ fontSize: '0.9rem', fontWeight: 700, letterSpacing: '0.3px' }}>
              Building report…
            </div>
            <div style={{ fontSize: '0.75rem', marginTop: '6px', color: 'var(--border-strong)' }}>
              Analyzing attendance records
            </div>
          </div>
        )}

        {/* ── Detail modal ── */}
        {selectedRec && (
          <PersonDetailModal
            record={selectedRec}
            shift={report.shift}
            onClose={() => setSelectedRec(null)}
          />
        )}
      </div>
    </>
  )
}


import { useState, useEffect, useCallback, useMemo } from 'react'
import * as XLSX from 'xlsx'
import { to12h } from '../utils/time.js'
import {
  rankAbbr, CATEGORIES, RANKS_BY_CATEGORY, ARMS_SERVICES,
  GROUPS, CLASSES, TRADES, DESIGNATION_GROUPS, DESIGNATIONS_BY_GROUP,
  PERSONNEL_TYPES,
} from '../personnelData.js'
import Pager from '../components/Pager.jsx'

// Same NA / pending convention as the Personnel Directory and Attendance
// Report exports (backend/services/export_service.py).
const NA_MARKER      = '--- NA ---'
const PENDING_MARKER = 'Not entered yet'
const MIL_ONLY_FIELDS = new Set(['rank', 'arm_service', 'unit'])
const CIV_ONLY_FIELDS = new Set(['group_hq', 'personnel_class', 'trade'])
const DETAIL_FIELDS   = new Set([
  'category', 'rank', 'arm_service', 'unit', 'appointment',
  'group_hq', 'personnel_class', 'trade', 'section',
])

const todayStr = () => new Date().toISOString().split('T')[0]

function to24(h, m, ap) {
  let hh = h
  if (ap === 'PM' && h !== 12) hh += 12
  if (ap === 'AM' && h === 12) hh = 0
  return hh + m / 60
}

function from24(v) {
  const total = Math.round(v * 60)
  const hh = Math.floor(total / 60) % 24
  const mm = total % 60
  const ap = hh >= 12 ? 'PM' : 'AM'
  const h12 = hh % 12 || 12
  return { h: h12, m: mm, ap }
}

/* ── Day bar: green = inside (sessions), red = breaks ───────────────────────── */
function DayBar({ emp, shift }) {
  const total = shift.end_min - shift.start_min
  if (total <= 0) return null
  const clamp = m => Math.max(shift.start_min, Math.min(shift.end_min, m))
  const pct   = m => ((clamp(m) - shift.start_min) / total) * 100

  return (
    <div style={{
      position: 'relative', height: '26px', borderRadius: '7px',
      background: 'linear-gradient(90deg, var(--surface-3) 0%, var(--surface-2) 100%)',
      border: '1.5px solid var(--border)', overflow: 'hidden',
      boxShadow: 'inset 0 1px 2px rgba(0,0,0,0.05)',
    }}>
      {emp.breaks.map((b, i) => {
        const left = pct(b.start_min), width = pct(b.end_min) - pct(b.start_min)
        if (width <= 0) return null
        return (
          <div key={`b${i}`} title={`Break · ${to12h(b.start)}–${to12h(b.end)} (${b.duration_str})`}
            style={{
              position: 'absolute', top: 0, height: '100%',
              left: `${left}%`, width: `${Math.max(width, 0.5)}%`,
              background: 'repeating-linear-gradient(45deg, #ef4444, #ef4444 6px, #dc2626 6px, #dc2626 12px)',
            }} />
        )
      })}
      {emp.sessions.map((s, i) => {
        const left = pct(s.in_min), width = pct(s.out_min) - pct(s.in_min)
        if (width <= 0) return null
        return (
          <div key={`s${i}`} title={`Inside · ${to12h(s.in)}–${to12h(s.out)} (${s.duration_str})`}
            style={{
              position: 'absolute', top: 0, height: '100%',
              left: `${left}%`, width: `${Math.max(width, 0.6)}%`,
              background: 'linear-gradient(90deg, #22c55e 0%, #16a34a 100%)',
              borderRadius: '4px', boxShadow: '0 1px 6px rgba(34,197,94,0.35)',
            }} />
        )
      })}
    </div>
  )
}

function HourTicks({ shift }) {
  const startH = Math.round(shift.start_min / 60)
  const endH   = Math.round(shift.end_min / 60)
  const total  = shift.end_min - shift.start_min
  const ticks  = []
  for (let h = startH; h <= endH; h++) ticks.push(h)
  return (
    <div style={{ position: 'relative', height: '14px', marginTop: '3px' }}>
      {ticks.map(h => (
        <span key={h} style={{
          position: 'absolute', left: `${((h * 60 - shift.start_min) / total) * 100}%`,
          transform: 'translateX(-50%)', fontSize: '0.58rem',
          color: 'var(--text-subtle)', fontWeight: 600, whiteSpace: 'nowrap',
        }}>{to12h(`${String(h % 24).padStart(2, '0')}:00`)}</span>
      ))}
    </div>
  )
}

const HOURS = Array.from({ length: 12 }, (_, i) => i + 1)
const MINS  = Array.from({ length: 60 }, (_, i) => i)

export default function Premises() {
  const [date,        setDate]        = useState(todayStr())
  const [shiftStart,  setShiftStart]  = useState(() => {
    const v = localStorage.getItem('pch_shift_start'); return v !== null ? Number(v) : 9
  })
  const [shiftEnd,    setShiftEnd]    = useState(() => {
    const v = localStorage.getItem('pch_shift_end'); return v !== null ? Number(v) : 17
  })
  const [data,        setData]        = useState(null)
  const [loading,     setLoading]     = useState(false)
  const [error,       setError]       = useState(null)
  const [expanded,    setExpanded]    = useState(null)
  const [customSt,    setCustomSt]    = useState(() => {
    const v = localStorage.getItem('pch_shift_start'); return from24(v !== null ? Number(v) : 9)
  })
  const [customEn,    setCustomEn]    = useState(() => {
    const v = localStorage.getItem('pch_shift_end'); return from24(v !== null ? Number(v) : 17)
  })
  const [search,      setSearch]      = useState('')
  const [page,        setPage]        = useState(1)
  const [persons,     setPersons]     = useState([])
  const [showFilters, setShowFilters] = useState(false)
  const [showShiftConfig, setShowShiftConfig] = useState(false)
  const [pdfLoading,  setPdfLoading]  = useState(false)

  // Personnel filters — mirrors Register.jsx's Type branching exactly, same
  // as AttendanceReport.jsx: the Employee track captures Grade → Designation,
  // Department, Unit; the Worker track captures Group, Class (NIP/IP) → Trade
  // (IP) or Designation Group → Designation (NIP).
  const [filterPersonType, setFilterPersonType] = useState('')
  const [filterUnit,       setFilterUnit]       = useState('')
  const [filterSection,    setFilterSection]    = useState('')
  const [filterGroupHq,    setFilterGroupHq]    = useState('')
  const [filterCategory,   setFilterCategory]   = useState('')
  const [filterRank,       setFilterRank]       = useState('')
  const [filterArmSvc,     setFilterArmSvc]     = useState('')
  const [filterMilAppointment, setFilterMilAppointment] = useState('')
  const [filterPersonnelClass, setFilterPersonnelClass] = useState('')
  const [filterTrade,      setFilterTrade]      = useState('')
  const [filterDesignationGroup, setFilterDesignationGroup] = useState('')
  const [filterAppointment, setFilterAppointment] = useState('')

  const PAGE_SIZE = 20

  const uniqueUnits      = useMemo(() => [...new Set(persons.filter(p => p.person_type !== 'civilian').map(p => p.unit).filter(Boolean))].sort(), [persons])
  const uniqueSections   = useMemo(() => [...new Set(persons.map(p => p.section).filter(Boolean))].sort(), [persons])
  const uniqueGroupHqs   = useMemo(() => [...new Set([...GROUPS, ...persons.map(p => p.group_hq).filter(Boolean)])], [persons])
  const uniqueArmSvcs    = useMemo(() => [...new Set([...ARMS_SERVICES, ...persons.filter(p => p.person_type !== 'civilian').map(p => p.arm_service).filter(Boolean)])], [persons])
  const uniqueTrades     = useMemo(() => [...new Set([...TRADES, ...persons.filter(p => p.personnel_class === 'IP').map(p => p.trade).filter(Boolean)])], [persons])
  const uniqueMilAppointments = useMemo(() => [...new Set(persons.filter(p => p.person_type !== 'civilian').map(p => p.appointment).filter(Boolean))].sort(), [persons])
  const uniqueDesignations   = useMemo(() =>
    [...new Set(persons
      .filter(p => p.person_type === 'civilian' && p.personnel_class === 'NIP' && (!filterDesignationGroup || p.category === filterDesignationGroup))
      .map(p => p.appointment).filter(Boolean))].sort(),
    [persons, filterDesignationGroup])

  const hasFilters = !!(filterPersonType || filterCategory || filterRank || filterArmSvc || filterUnit || filterMilAppointment ||
    filterGroupHq || filterPersonnelClass || filterTrade || filterDesignationGroup || filterAppointment || filterSection)

  useEffect(() => { localStorage.setItem('pch_shift_start', shiftStart) }, [shiftStart])
  useEffect(() => { localStorage.setItem('pch_shift_end',   shiftEnd)   }, [shiftEnd])

  function clearFilters() {
    setFilterPersonType('')
    setFilterCategory(''); setFilterRank(''); setFilterArmSvc(''); setFilterUnit(''); setFilterMilAppointment('')
    setFilterGroupHq(''); setFilterPersonnelClass(''); setFilterTrade(''); setFilterDesignationGroup(''); setFilterAppointment('')
    setFilterSection('')
  }

  useEffect(() => {
    fetch('/persons').then(r => r.ok ? r.json() : []).then(list => setPersons(list)).catch(() => {})
  }, [])

  const load = useCallback(async (d, ss, se) => {
    setLoading(true); setError(null)
    try {
      const params = new URLSearchParams({ date: d, shift_start: ss.toFixed(2), shift_end: se.toFixed(2) })
      if (filterPersonType)     params.set('person_type', filterPersonType)
      if (filterUnit)           params.set('unit', filterUnit)
      if (filterSection)        params.set('section', filterSection)
      if (filterGroupHq)        params.set('group_hq', filterGroupHq)
      if (filterCategory || filterDesignationGroup) params.set('category', filterCategory || filterDesignationGroup)
      if (filterRank)           params.set('rank', filterRank)
      if (filterArmSvc)         params.set('arm_service', filterArmSvc)
      if (filterPersonnelClass) params.set('personnel_class', filterPersonnelClass)
      if (filterTrade)          params.set('trade', filterTrade)
      if (filterMilAppointment || filterAppointment) params.set('appointment', filterMilAppointment || filterAppointment)
      const r = await fetch(`/api/reports/premises?${params}`)
      if (!r.ok) {
        const text = await r.text()
        let msg = text || `HTTP ${r.status}`
        try { const j = JSON.parse(text); msg = j.detail || j.message || j.error || msg } catch {}
        throw new Error(msg)
      }
      setData(await r.json())
    } catch (ex) {
      setError(ex.message); setData(null)
    } finally {
      setLoading(false)
    }
  }, [filterPersonType, filterUnit, filterSection, filterGroupHq, filterCategory, filterDesignationGroup,
      filterRank, filterArmSvc, filterPersonnelClass, filterTrade, filterMilAppointment, filterAppointment])

  useEffect(() => {
    load(date, shiftStart, shiftEnd)
  }, [date, shiftStart, shiftEnd, load])

  useEffect(() => {
    if (date !== todayStr()) return
    const id = setInterval(() => load(date, shiftStart, shiftEnd), 20000)
    return () => clearInterval(id)
  }, [date, shiftStart, shiftEnd, load])

  const employees = data?.employees || []
  const insideCount = data?.count_inside ?? 0
  const filteredEmployees = employees.filter(e =>
    e.person_name.toLowerCase().includes(search.trim().toLowerCase()))
  const pageCount = Math.max(1, Math.ceil(filteredEmployees.length / PAGE_SIZE))
  const safePage  = Math.min(page, pageCount)
  const pageEmployees = filteredEmployees.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE)

  const inputStyle = {
    background: 'var(--surface)', border: '1.5px solid var(--border)',
    color: 'var(--text)', padding: '8px 12px', borderRadius: '8px',
    fontSize: '0.85rem', fontWeight: 600, fontFamily: 'inherit', outline: 'none',
  }
  const selStyle = { ...inputStyle, cursor: 'pointer', minWidth: '64px', padding: '8px 8px' }

  const validate = (ss, se) => {
    if (se <= ss) {
      const fmt = (v) => { const o = from24(v); return `${String(o.h).padStart(2,'0')}:${String(o.m).padStart(2,'0')} ${o.ap}` }
      return `Shift end (${fmt(se)}) must be after shift start (${fmt(ss)})`
    }
    return null
  }

  const handleRefresh = () => {
    const ss = to24(customSt.h, customSt.m, customSt.ap)
    const se = to24(customEn.h, customEn.m, customEn.ap)
    const err = validate(ss, se)
    if (err) { setError(err); return }
    setShiftStart(ss); setShiftEnd(se)
    load(date, ss, se)
  }

  function _buildParams() {
    const p = new URLSearchParams({ date, shift_start: shiftStart.toFixed(2), shift_end: shiftEnd.toFixed(2) })
    if (filterPersonType)     p.set('person_type', filterPersonType)
    if (filterUnit)           p.set('unit', filterUnit)
    if (filterSection)        p.set('section', filterSection)
    if (filterGroupHq)        p.set('group_hq', filterGroupHq)
    if (filterCategory || filterDesignationGroup) p.set('category', filterCategory || filterDesignationGroup)
    if (filterRank)           p.set('rank', filterRank)
    if (filterArmSvc)         p.set('arm_service', filterArmSvc)
    if (filterPersonnelClass) p.set('personnel_class', filterPersonnelClass)
    if (filterTrade)          p.set('trade', filterTrade)
    if (filterMilAppointment || filterAppointment) p.set('appointment', filterMilAppointment || filterAppointment)
    return p
  }

  function _activeFilterPairs() {
    return [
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
    ].filter(Boolean)
  }

  // A Worker-only report has no Grade/Department/Unit, and an Employee-only
  // report has no Group/Class/Trade — drop whichever would just be blank on
  // every row. A field that doesn't apply to a row's type shows NA_MARKER;
  // one that applies but was never filled in (pending_details) shows
  // PENDING_MARKER — same convention as the other exports.
  const hasMilEmp = employees.some(e => (e.person_type || 'military') !== 'civilian')
  const hasCivEmp = employees.some(e => (e.person_type || '') === 'civilian')
  const mixedEmp  = hasMilEmp && hasCivEmp
  const empVal = (e, key) => {
    const isCiv = (e.person_type || '') === 'civilian'
    if (mixedEmp && ((MIL_ONLY_FIELDS.has(key) && isCiv) || (CIV_ONLY_FIELDS.has(key) && !isCiv))) return NA_MARKER
    const v = e[key] || ''
    if (!v && DETAIL_FIELDS.has(key) && e._needs_details) return PENDING_MARKER
    return v
  }
  const empRank = e => {
    const v = empVal(e, 'rank')
    return v === NA_MARKER || v === PENDING_MARKER ? v : rankAbbr(v)
  }

  function exportCSV() {
    if (!data) return
    const dmyDate = date ? date.split('-').reverse().join('-') : date
    const filterPairs = _activeFilterPairs()
    const rows = []
    if (filterPairs.length) {
      rows.push(['Filters: ' + filterPairs.map(([k, v]) => `${k}: ${v}`).join('  |  ')])
      rows.push([])
    }
    const headers = ['Date', 'Type']
    if (hasMilEmp) headers.push('Rank')
    headers.push('Workers')
    if (hasMilEmp) headers.push('Arm/Svc', 'Unit')
    headers.push('Category', 'Appointment/Designation')
    if (hasCivEmp) headers.push('Group/HQ', 'Class', 'Trade')
    headers.push('Section', 'First In', 'Last Out', 'Inside Time', 'Break Time', 'Sessions', 'Status')
    rows.push(headers)
    for (const e of employees) {
      const status = e.inside ? 'Inside' : (e.first_in ? 'Present' : 'Absent')
      const row = [dmyDate, (e.person_type || '').charAt(0).toUpperCase() + (e.person_type || '').slice(1)]
      if (hasMilEmp) row.push(empRank(e))
      row.push(e.person_name)
      if (hasMilEmp) row.push(empVal(e, 'arm_service'), empVal(e, 'unit'))
      row.push(empVal(e, 'category'), empVal(e, 'appointment'))
      if (hasCivEmp) row.push(empVal(e, 'group_hq'), empVal(e, 'personnel_class'), empVal(e, 'trade'))
      row.push(empVal(e, 'section'),
        e.first_in ? to12h(e.first_in) : '—', e.last_out ? to12h(e.last_out) : '—',
        e.inside_str, e.total_break_str, e.session_count, status)
      rows.push(row)
    }
    const csv = rows.map(r => r.map(v => `"${String(v).replace(/"/g,'""')}"`).join(',')).join('\n')
    const blob = new Blob(['﻿' + csv], { type: 'text/csv' })
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
    a.download = `premises_${date}.csv`; document.body.appendChild(a); a.click()
    document.body.removeChild(a); URL.revokeObjectURL(a.href)
  }

  function exportExcel() {
    if (!data) return
    const dmyDate = date ? date.split('-').reverse().join('-') : date
    const wb = XLSX.utils.book_new()
    const filterPairs = _activeFilterPairs()
    const wsInfo = XLSX.utils.aoa_to_sheet([
      ['CyberJoar PEHCHAAN — Premises Report'], ['Date', dmyDate], [], ...filterPairs,
    ])
    XLSX.utils.book_append_sheet(wb, wsInfo, 'Filters Applied')
    const summaryRows = employees.map(e => {
      const row = {
        Date: dmyDate,
        Type: (e.person_type || '').charAt(0).toUpperCase() + (e.person_type || '').slice(1),
      }
      if (hasMilEmp) row.Rank = empRank(e)
      row.Personnel = e.person_name
      if (hasMilEmp) { row['Arm/Svc'] = empVal(e, 'arm_service'); row.Unit = empVal(e, 'unit') }
      row.Category = empVal(e, 'category')
      row['Appointment/Designation'] = empVal(e, 'appointment')
      if (hasCivEmp) { row['Group/HQ'] = empVal(e, 'group_hq'); row.Class = empVal(e, 'personnel_class'); row.Trade = empVal(e, 'trade') }
      row.Section = empVal(e, 'section')
      row['First In'] = e.first_in ? to12h(e.first_in) : '—'
      row['Last Out'] = e.last_out ? to12h(e.last_out) : '—'
      row['Inside Time'] = e.inside_str
      row['Break Time'] = e.total_break_str
      row.Sessions = e.session_count
      row.Status = e.inside ? 'Inside' : (e.first_in ? 'Present' : 'Absent')
      return row
    })
    XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(summaryRows), 'Premises')
    const sessRows = []
    employees.forEach(e => {
      e.sessions.forEach((s, i) => {
        const row = { Date: dmyDate }
        if (hasMilEmp) row.Rank = empRank(e)
        row.Personnel = e.person_name
        row['Session #'] = i + 1
        row.IN = to12h(s.in); row.OUT = to12h(s.out); row.Duration = s.duration_str
        sessRows.push(row)
      })
    })
    if (sessRows.length) XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(sessRows), 'Sessions')
    XLSX.writeFile(wb, `premises_${date}.xlsx`)
  }

  async function exportPDF() {
    setPdfLoading(true)
    try {
      const r = await fetch(`/api/reports/premises/download/pdf?${_buildParams()}`)
      const blob = await r.blob()
      const url  = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url; a.download = `premises_${date}.pdf`
      document.body.appendChild(a); a.click()
      document.body.removeChild(a); URL.revokeObjectURL(url)
    } catch {}
    setPdfLoading(false)
  }

  const btnBase = {
    ...inputStyle, cursor: 'pointer', fontWeight: 800, border: 'none',
    display: 'flex', alignItems: 'center', gap: '5px', padding: '8px 14px',
  }
  const selFilterStyle = {
    background: 'var(--surface)', border: '1.5px solid var(--border)',
    color: 'var(--text)', padding: '7px 10px', borderRadius: '8px',
    fontSize: '0.8rem', fontWeight: 600, fontFamily: 'inherit', outline: 'none', cursor: 'pointer',
  }

  return (
    <div style={{ padding: '28px 36px', width: '100%', minHeight: '100%', background: 'var(--mainBg, var(--bg))' }}>
      <style>{`@keyframes prem-spin { to { transform: rotate(360deg); } }
        @keyframes prem-in { from { opacity:0; transform:translateY(8px);} to {opacity:1; transform:translateY(0);} }
        @keyframes prem-alert-in { from { opacity:0; transform:translateY(-6px) scale(0.97); } to { opacity:1; transform:translateY(0) scale(1); } }`}</style>

      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '8px', flexWrap: 'wrap' }}>
        <div style={{ width: '34px', height: '34px', borderRadius: '9px', flexShrink: 0,
          background: 'linear-gradient(135deg, var(--accent-strong), var(--accent))', display: 'flex',
          alignItems: 'center', justifyContent: 'center' }}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M3 21h18M5 21V7l8-4v18M19 21V11l-6-3"/><path d="M9 9v.01M9 12v.01M9 15v.01"/></svg>
        </div>
        <div style={{ flex: 1 }}>
          <h1 style={{ fontSize: '1.3rem', fontWeight: 800, color: 'var(--text)', margin: 0, letterSpacing: '-0.01em' }}>Premises</h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.82rem', margin: '3px 0 0', fontWeight: 500 }}>
            Entry / exit sessions and breaks per personnel — green is inside, red is a break.
          </p>
        </div>
        <div style={{
          display: 'flex', alignItems: 'center', gap: '8px', padding: '8px 14px', borderRadius: '999px',
          background: insideCount ? 'var(--success-soft)' : 'var(--surface-2)',
          border: `1.5px solid ${insideCount ? 'var(--success)' : 'var(--border)'}`,
        }}>
          <span style={{ width: '9px', height: '9px', borderRadius: '50%',
            background: insideCount ? 'var(--success)' : 'var(--text-subtle)',
            animation: insideCount ? 'pulse 2s ease-in-out infinite' : 'none' }} />
          <span style={{ fontSize: '0.78rem', fontWeight: 800, color: insideCount ? 'var(--success)' : 'var(--text-muted)' }}>
            {insideCount} inside now
          </span>
        </div>
      </div>

      {/* Controls row */}
      <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', alignItems: 'flex-end', margin: '18px 0 0' }}>
        <label style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
          <span style={{ fontSize: '0.68rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--text-subtle)' }}>Date</span>
          <input type="date" value={date} max={todayStr()} onChange={e => setDate(e.target.value)} style={inputStyle} />
        </label>

        {/* Single shift toggle — replaces the old duplicate chip + always-visible pickers */}
        <button onClick={() => setShowShiftConfig(v => !v)}
          style={{ ...btnBase,
            background: showShiftConfig ? '#fef3c7' : 'var(--surface)',
            color: showShiftConfig ? '#92400e' : 'var(--text-muted)',
            border: `1.5px solid ${showShiftConfig ? '#fcd34d' : 'var(--border)'}` }}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
          Shift {String(customSt.h).padStart(2,'0')}:{String(customSt.m).padStart(2,'0')} {customSt.ap} – {String(customEn.h).padStart(2,'0')}:{String(customEn.m).padStart(2,'0')} {customEn.ap}
        </button>

        <button onClick={handleRefresh} disabled={loading}
          style={{ ...btnBase, background: 'linear-gradient(135deg, var(--accent-strong), var(--accent-strong))', color: '#fff' }}>
          {loading ? 'Loading…' : '↻ Refresh'}
        </button>

        {/* Filters toggle */}
        <button onClick={() => setShowFilters(v => !v)}
          style={{ ...btnBase,
            background: showFilters ? '#fef3c7' : 'var(--surface)',
            color: showFilters ? '#92400e' : 'var(--text-muted)',
            border: `1.5px solid ${showFilters || hasFilters ? '#fcd34d' : 'var(--border)'}` }}>
          ⚙ Filters{hasFilters ? ' ●' : ''}
        </button>

        {/* Export buttons */}
        {data && employees.length > 0 && (
          <>
            <button onClick={exportCSV}
              style={{ ...btnBase, background: 'var(--surface)', color: 'var(--text-muted)', border: '1.5px solid var(--border)' }}>
              ⬇ CSV
            </button>
            <button onClick={exportExcel}
              style={{ ...btnBase, background: 'var(--surface)', color: '#15803d', border: '1.5px solid #bbf7d0' }}>
              ⬇ Excel
            </button>
            <button onClick={exportPDF} disabled={pdfLoading}
              style={{ ...btnBase, background: '#eff6ff', color: '#1d4ed8', border: '1.5px solid #bfdbfe' }}>
              {pdfLoading
                ? <><span style={{ display:'inline-block', width:'12px', height:'12px', border:'2px solid #1d4ed8', borderTopColor:'transparent', borderRadius:'50%', animation:'prem-spin 0.7s linear infinite' }} /> PDF…</>
                : '⬇ PDF'}
            </button>
          </>
        )}
      </div>

      {/* Shift config panel */}
      {showShiftConfig && (
        <div style={{
          margin: '12px 0 0', padding: '14px 18px', borderRadius: '10px',
          background: 'var(--accent-soft)', border: '1.5px solid var(--accent-ring)',
          display: 'flex', flexWrap: 'wrap', gap: '18px', alignItems: 'flex-end',
          animation: 'prem-in 0.2s ease both',
        }}>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
            <span style={{ fontSize: '0.68rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--accent-strong)' }}>Shift Start</span>
            <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
              <select value={customSt.h} onChange={e => setCustomSt(s => ({ ...s, h: Number(e.target.value) }))} style={selStyle}>
                {HOURS.map(h => <option key={h} value={h}>{String(h).padStart(2, '0')}</option>)}
              </select>
              <span style={{ color: 'var(--text-muted)', fontWeight: 700 }}>:</span>
              <select value={customSt.m} onChange={e => setCustomSt(s => ({ ...s, m: Number(e.target.value) }))} style={{ ...selStyle, minWidth: '58px' }}>
                {MINS.map(m => <option key={m} value={m}>{String(m).padStart(2, '0')}</option>)}
              </select>
              <select value={customSt.ap} onChange={e => setCustomSt(s => ({ ...s, ap: e.target.value }))} style={{ ...selStyle, minWidth: '56px' }}>
                <option value="AM">AM</option><option value="PM">PM</option>
              </select>
            </div>
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
            <span style={{ fontSize: '0.68rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--accent-strong)' }}>Shift End</span>
            <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
              <select value={customEn.h} onChange={e => setCustomEn(s => ({ ...s, h: Number(e.target.value) }))} style={selStyle}>
                {HOURS.map(h => <option key={h} value={h}>{String(h).padStart(2, '0')}</option>)}
              </select>
              <span style={{ color: 'var(--text-muted)', fontWeight: 700 }}>:</span>
              <select value={customEn.m} onChange={e => setCustomEn(s => ({ ...s, m: Number(e.target.value) }))} style={{ ...selStyle, minWidth: '58px' }}>
                {MINS.map(m => <option key={m} value={m}>{String(m).padStart(2, '0')}</option>)}
              </select>
              <select value={customEn.ap} onChange={e => setCustomEn(s => ({ ...s, ap: e.target.value }))} style={{ ...selStyle, minWidth: '56px' }}>
                <option value="AM">AM</option><option value="PM">PM</option>
              </select>
            </div>
          </label>
          <button onClick={handleRefresh} disabled={loading}
            style={{ ...btnBase, background: 'linear-gradient(135deg, var(--accent-strong), var(--accent-strong))', color: '#fff' }}>
            {loading ? 'Applying…' : 'Apply'}
          </button>
        </div>
      )}

      {/* Personnel filters panel */}
      {showFilters && (
        <div style={{
          margin: '12px 0 0', padding: '14px 18px', borderRadius: '10px',
          background: '#fffbeb', border: '1.5px solid #fcd34d',
          display: 'flex', flexWrap: 'wrap', gap: '10px', alignItems: 'flex-end',
          animation: 'prem-in 0.2s ease both',
        }}>
          <span style={{ fontSize: '0.68rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: '#92400e', width: '100%', marginBottom: '-2px' }}>Worker Filters</span>
          <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Type</span>
            <select value={filterPersonType} onChange={e => {
                const v = e.target.value
                setFilterPersonType(v)
                setFilterCategory(''); setFilterRank(''); setFilterArmSvc(''); setFilterUnit(''); setFilterMilAppointment('')
                setFilterGroupHq(''); setFilterPersonnelClass(''); setFilterTrade(''); setFilterDesignationGroup(''); setFilterAppointment('')
              }} style={selFilterStyle}>
              <option value="">All Types</option>
              <option value="military">Employee</option>
              <option value="civilian">Worker</option>
            </select>
          </label>

          {/* Military: Category → Rank, Arm/Service, Unit, Appointment */}
          {filterPersonType !== 'civilian' && (
            <>
              <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Category</span>
                <select value={filterCategory} onChange={e => { setFilterCategory(e.target.value); setFilterRank('') }} style={selFilterStyle}>
                  <option value="">All Categories</option>
                  {CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
              <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Rank</span>
                <select value={filterRank} onChange={e => setFilterRank(e.target.value)} style={selFilterStyle}>
                  <option value="">{filterCategory ? 'All Ranks' : 'Pick category first'}</option>
                  {(RANKS_BY_CATEGORY[filterCategory] || []).map(r => <option key={r} value={r}>{rankAbbr(r)}</option>)}
                </select>
              </label>
              <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Arm / Service</span>
                <select value={filterArmSvc} onChange={e => setFilterArmSvc(e.target.value)} style={selFilterStyle}>
                  <option value="">All Arms</option>
                  {uniqueArmSvcs.map(a => <option key={a} value={a}>{a}</option>)}
                </select>
              </label>
              {uniqueUnits.length > 0 && (
                <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Unit</span>
                  <select value={filterUnit} onChange={e => setFilterUnit(e.target.value)} style={selFilterStyle}>
                    <option value="">All Units</option>
                    {uniqueUnits.map(u => <option key={u} value={u}>{u}</option>)}
                  </select>
                </label>
              )}
              {uniqueMilAppointments.length > 0 && (
                <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Appointment</span>
                  <select value={filterMilAppointment} onChange={e => setFilterMilAppointment(e.target.value)} style={selFilterStyle}>
                    <option value="">All Appointments</option>
                    {uniqueMilAppointments.map(a => <option key={a} value={a}>{a}</option>)}
                  </select>
                </label>
              )}
            </>
          )}

          {/* Civilian: Group, Category (NIP/IP) → Trade or Designation Group → Designation */}
          {filterPersonType !== 'military' && (
            <>
              <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Group / HQ</span>
                <select value={filterGroupHq} onChange={e => setFilterGroupHq(e.target.value)} style={selFilterStyle}>
                  <option value="">All Groups</option>
                  {uniqueGroupHqs.map(g => <option key={g} value={g}>{g}</option>)}
                </select>
              </label>
              <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Category</span>
                <select value={filterPersonnelClass} onChange={e => {
                    setFilterPersonnelClass(e.target.value); setFilterTrade(''); setFilterDesignationGroup(''); setFilterAppointment('')
                  }} style={selFilterStyle}>
                  <option value="">All Categories</option>
                  {CLASSES.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
              {filterPersonnelClass === 'IP' && (
                <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                  <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Trade</span>
                  <select value={filterTrade} onChange={e => setFilterTrade(e.target.value)} style={selFilterStyle}>
                    <option value="">All Trades</option>
                    {uniqueTrades.map(t => <option key={t} value={t}>{t}</option>)}
                  </select>
                </label>
              )}
              {filterPersonnelClass === 'NIP' && (
                <>
                  <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                    <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Designation Group</span>
                    <select value={filterDesignationGroup} onChange={e => { setFilterDesignationGroup(e.target.value); setFilterAppointment('') }} style={selFilterStyle}>
                      <option value="">All Designation Groups</option>
                      {DESIGNATION_GROUPS.map(g => <option key={g} value={g}>{g}</option>)}
                    </select>
                  </label>
                  <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                    <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Designation</span>
                    <select value={filterAppointment} onChange={e => setFilterAppointment(e.target.value)} style={selFilterStyle}>
                      <option value="">{filterDesignationGroup ? 'All Designations' : 'Pick group first'}</option>
                      {(filterDesignationGroup ? (DESIGNATIONS_BY_GROUP[filterDesignationGroup] || []) : uniqueDesignations).map(d => <option key={d} value={d}>{d}</option>)}
                    </select>
                  </label>
                </>
              )}
            </>
          )}

          {/* Section — captured for both tracks in Register */}
          {uniqueSections.length > 0 && (
            <label style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
              <span style={{ fontSize: '0.66rem', fontWeight: 700, color: '#92400e', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Section</span>
              <select value={filterSection} onChange={e => setFilterSection(e.target.value)} style={selFilterStyle}>
                <option value="">All Sections</option>
                {uniqueSections.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
          )}

          {hasFilters && (
            <button onClick={clearFilters} style={{ ...btnBase, background: '#fee2e2', color: '#b91c1c', border: '1.5px solid #fca5a5', padding: '8px 12px', alignSelf: 'flex-end' }}>
              ✕ Clear
            </button>
          )}
        </div>
      )}

      {/* Search + active filter tags */}
      {!error && (
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', margin: '14px 0 16px', flexWrap: 'wrap' }}>
          <div style={{ position: 'relative', flex: '1 1 260px', maxWidth: '340px' }}>
            <span style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)',
              color: 'var(--border-strong)', fontSize: '0.85rem', pointerEvents: 'none' }}>&#9906;</span>
            <input
              value={search}
              onChange={e => { setSearch(e.target.value); setPage(1) }}
              placeholder="Search by name…"
              style={{
                width: '100%', background: 'var(--surface)', border: '1.5px solid var(--border)',
                borderRadius: '9px', padding: '10px 14px 10px 34px', color: 'var(--text)',
                fontSize: '0.85rem', fontWeight: 600, outline: 'none', fontFamily: 'inherit',
                transition: 'border-color 200ms',
              }}
              onFocus={e => e.target.style.borderColor = 'var(--accent)'}
              onBlur={e => e.target.style.borderColor = 'var(--border)'}
            />
          </div>
          {!loading && employees.length > 0 && (
            <span style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', fontWeight: 600 }}>
              {filteredEmployees.length} of {employees.length} personnel
            </span>
          )}
          {hasFilters && (
            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
              {[
                filterPersonType && (filterPersonType === 'military' ? 'Employee' : 'Worker'),
                filterCategory   && `Cat: ${filterCategory}`,
                filterRank       && `Rank: ${rankAbbr(filterRank)}`,
                filterArmSvc     && `Arm: ${filterArmSvc}`,
                filterUnit       && `Unit: ${filterUnit}`,
                filterMilAppointment && `Appt: ${filterMilAppointment}`,
                filterSection    && `Section: ${filterSection}`,
                filterGroupHq    && `Group: ${filterGroupHq}`,
                filterPersonnelClass && `Class: ${filterPersonnelClass}`,
                filterTrade      && `Trade: ${filterTrade}`,
                filterDesignationGroup && `Desig. Grp: ${filterDesignationGroup}`,
                filterAppointment && `Desig.: ${filterAppointment}`,
              ].filter(Boolean).map((tag, i) => (
                <span key={i} style={{ background: '#fef3c7', color: '#92400e', border: '1px solid #fcd34d', padding: '2px 8px', borderRadius: '999px', fontSize: '0.7rem', fontWeight: 700 }}>
                  {tag}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Body */}
      {error ? (
        <div style={{
          animation: 'prem-alert-in 0.35s ease both', background: 'var(--surface)',
          border: '1.5px solid var(--danger)', borderLeft: '5px solid var(--danger)',
          borderRadius: '10px', overflow: 'hidden',
        }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: '12px', padding: '14px 16px' }}>
            <div style={{ flexShrink: 0, width: '28px', height: '28px', borderRadius: '50%',
              background: 'var(--danger-soft)', display: 'flex', alignItems: 'center', justifyContent: 'center', marginTop: '1px' }}>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--danger)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>
              </svg>
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontWeight: 800, fontSize: '0.85rem', color: 'var(--danger)', marginBottom: '3px' }}>Error</div>
              <div style={{ fontWeight: 500, fontSize: '0.82rem', color: 'var(--text-muted)', lineHeight: 1.5 }}>{error}</div>
            </div>
            <button onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-subtle)', padding: '2px', lineHeight: 1 }}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
              </svg>
            </button>
          </div>
        </div>
      ) : loading && !data ? (
        <div style={{ textAlign: 'center', padding: '60px 0', color: 'var(--text-subtle)' }}>
          <div style={{ width: '38px', height: '38px', margin: '0 auto 14px', borderRadius: '50%',
            border: '3px solid var(--border)', borderTopColor: 'var(--accent)', animation: 'prem-spin 0.8s linear infinite' }} />
          Loading premises…
        </div>
      ) : employees.length === 0 ? (
        <div style={{ background: 'var(--warning-soft)', border: '1.5px solid var(--warning)', color: 'var(--text-muted)',
          borderRadius: '10px', padding: '20px 24px', fontSize: '0.9rem', fontWeight: 500, lineHeight: 1.6 }}>
          {hasFilters
            ? 'No personnel match the current filters for this date.'
            : 'No personnel found. Register people to see premises activity.'}
        </div>
      ) : filteredEmployees.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '48px 24px', color: 'var(--text-subtle)', fontSize: '0.9rem', fontWeight: 600 }}>
          No personnel matches "{search}".
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          {pageEmployees.map((emp, idx) => (
            <div key={emp.person_id} style={{
              background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
              border: '1.5px solid var(--border)', borderRadius: '12px', padding: '14px 18px',
              boxShadow: 'var(--shadow-sm)', animation: `prem-in 0.3s ease ${idx * 0.03}s both`,
            }}>
              <div onClick={() => setExpanded(expanded === emp.person_id ? null : emp.person_id)}
                style={{ display: 'flex', alignItems: 'center', gap: '12px', cursor: 'pointer' }}>
                <span style={{
                  width: '34px', height: '34px', borderRadius: '50%', flexShrink: 0,
                  background: 'linear-gradient(135deg, var(--accent), var(--accent-strong))',
                  color: 'var(--accent-contrast)', fontWeight: 800, fontSize: '0.85rem',
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                }}>{emp.person_name.slice(0, 1).toUpperCase()}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    {emp.person_type && (() => {
                      const ti = PERSONNEL_TYPES.find(t => t.id === emp.person_type) || PERSONNEL_TYPES[0]
                      return (
                        <span style={{
                          fontSize: '0.58rem', fontWeight: 800, padding: '2px 5px', borderRadius: '4px', flexShrink: 0,
                          background: ti.color, color: '#fff', textTransform: 'uppercase',
                        }}>{ti.abbr}</span>
                      )
                    })()}
                    <span style={{ fontWeight: 700, color: 'var(--text)', fontSize: '0.92rem' }}>
                      {emp.rank ? <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>{rankAbbr(emp.rank)} </span> : null}{emp.person_name}
                    </span>
                    {emp.inside && (
                      <span style={{ fontSize: '0.6rem', fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.05em',
                        padding: '2px 8px', borderRadius: '999px', background: 'var(--success-soft)',
                        color: 'var(--success)', border: '1px solid var(--success)' }}>● Inside</span>
                    )}
                  </div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '2px', fontWeight: 600, display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                    {(emp.unit || emp.section || emp.group_hq) && <span>{emp.unit || emp.section || emp.group_hq}</span>}
                    {emp.first_in
                      ? <span>In {to12h(emp.first_in)} · Out {to12h(emp.last_out)} · Inside {emp.inside_str} · Break {emp.total_break_str}</span>
                      : <span>No activity</span>}
                  </div>
                </div>
                <span style={{ color: 'var(--text-subtle)', fontSize: '0.8rem', flexShrink: 0 }}>
                  {expanded === emp.person_id ? '▲' : '▼'}
                </span>
              </div>

              <div style={{ marginTop: '12px' }}>
                <DayBar emp={emp} shift={data.shift} />
                <HourTicks shift={data.shift} />
              </div>

              {expanded === emp.person_id && (
                <div style={{ marginTop: '14px', borderTop: '1px solid var(--surface-3)', paddingTop: '12px',
                  display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {emp.sessions.length === 0 && (
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)', fontWeight: 500 }}>No sessions on this day.</div>
                  )}
                  {emp.sessions.map((s, i) => (
                    <div key={`s${i}`} style={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: '0.8rem' }}>
                      <span style={{ width: '10px', height: '10px', borderRadius: '3px', background: '#16a34a', flexShrink: 0 }} />
                      <span style={{ fontWeight: 700, color: 'var(--text)' }}>Session {i + 1}</span>
                      <span style={{ color: '#15803d', fontWeight: 700 }}>↙ {to12h(s.in)}</span>
                      <span style={{ color: '#b91c1c', fontWeight: 700 }}>↗ {to12h(s.out)}</span>
                      <span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontWeight: 600 }}>{s.duration_str}</span>
                    </div>
                  ))}
                  {emp.breaks.map((b, i) => (
                    <div key={`b${i}`} style={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: '0.8rem' }}>
                      <span style={{ width: '10px', height: '10px', borderRadius: '3px', background: '#ef4444', flexShrink: 0 }} />
                      <span style={{ fontWeight: 700, color: 'var(--text)' }}>Break</span>
                      <span style={{ color: 'var(--text-muted)', fontWeight: 700 }}>{to12h(b.start)} – {to12h(b.end)}</span>
                      <span style={{ marginLeft: 'auto', color: 'var(--danger)', fontWeight: 700 }}>{b.duration_str}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
          <Pager
            page={safePage}
            pageCount={pageCount}
            onPrev={() => setPage(Math.max(1, safePage - 1))}
            onNext={() => setPage(Math.min(pageCount, safePage + 1))}
          />
        </div>
      )}
    </div>
  )
}

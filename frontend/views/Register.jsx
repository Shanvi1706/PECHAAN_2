import { useState, useRef, useCallback, useEffect, useMemo } from 'react'
import WebcamCapture from '../components/WebcamCapture.jsx'
import {
  PERSONNEL_TYPES, CATEGORIES, RANKS_BY_CATEGORY, ARMS_SERVICES,
  GROUPS, CLASSES, TRADES, APPRENTICE_TRADES, CONTRACT_TYPES,
  BRANCH_SEED, COLLEGE_SEED,
  DESIGNATION_GROUPS, DESIGNATIONS_BY_GROUP,
  rankAbbr, previewPehchaanId, VIP_CATEGORIES, THREAT_LEVELS,
} from '../personnelData.js'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuInput, PulseDot } from '../components/Neumorph.jsx'
import militaryImg from '../assets/Military.png'
import civilianImg from '../assets/civilian.png'
import vipImg from '../assets/vip.png'
import suspectImg from '../assets/suspect.png'

const TYPE_IMAGES = { military: militaryImg, civilian: civilianImg, vip: vipImg, suspect: suspectImg }

let _uid = 0
const uid = () => ++_uid

const typeInfoOf = (id) => PERSONNEL_TYPES.find(t => t.id === id)

export default function Register({ onPersonCreated }) {
  const [step,          setStep]          = useState(0)
  const [personType,    setPersonType]    = useState(null)
  const [previewType,   setPreviewType]   = useState(null)
  const [personData,    setPersonData]    = useState(null)
  const [createdPerson, setCreatedPerson] = useState(null)
  const [acceptedCount, setAcceptedCount] = useState(0)

  const handleStep0Done = (type) => { setPersonType(type); setStep(1) }
  const handleStep1Done = (data) => { setPersonData({ ...data, person_type: personType }); setStep(2) }
  const handleSaved     = (person, count) => {
    setCreatedPerson(person); setAcceptedCount(count); setTimeout(() => setStep('success'), 900)
  }
  const handleReset = () => {
    setStep(0); setPersonType(null); setPreviewType(null); setPersonData(null); setCreatedPerson(null); setAcceptedCount(0)
  }

  const showcaseType = step === 0 ? previewType : personType
  const showShowcase = step === 0 || step === 1

  return (
    <>
      <style>{REGISTER_CSS}</style>

      <div style={{ maxWidth: '960px', margin: '0 auto', padding: '40px 24px 60px' }}>
        {step !== 'success' && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '0', marginBottom: '40px',
            animation: 'slide-in-up 0.6s ease-out' }}>
            <StepDot n={1} active={step >= 0} label="Type" />
            <Connector on={step >= 1} />
            <StepDot n={2} active={step >= 1} label="Details" />
            <Connector on={step >= 2} />
            <StepDot n={3} active={step >= 2} label="Face Photos" />
          </div>
        )}

        {step === 0 && <Step0 onNext={handleStep0Done} onPreview={setPreviewType} />}
        {step === 1 && <Step1 personType={personType} onNext={handleStep1Done} onBack={() => setStep(0)} />}
        {step === 2 && (
          <Step2 personData={personData} onSaved={handleSaved} onBack={() => setStep(1)} />
        )}
        {step === 'success' && (
          <SuccessState
            person={createdPerson}
            personType={personType}
            acceptedCount={acceptedCount}
            onRegisterAnother={handleReset}
            onViewPersons={onPersonCreated}
          />
        )}
      </div>

      {showShowcase && <TypeShowcase typeId={showcaseType} />}
    </>
  )
}

function Connector({ on }) {
  return (
    <div style={{ flex: 1, height: '3px', maxWidth: '80px',
      background: on ? 'linear-gradient(90deg, #3d7a2e, #7eb85a)' : 'var(--border)',
      transition: 'background 0.6s cubic-bezier(0.34, 1.56, 0.64, 1)', borderRadius: '2px' }} />
  )
}

function StepDot({ n, active, label }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '8px',
      animation: 'slide-in-up 0.5s ease-out' }}>
      <div style={{
        width: '40px', height: '40px', borderRadius: '50%',
        background: active ? 'linear-gradient(135deg, #3d7a2e, #7eb85a)' : 'var(--surface-3)',
        border: `2px solid ${active ? 'var(--accent)' : 'var(--border)'}`,
        color: active ? '#fff' : 'var(--text-subtle)',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontWeight: 700, fontSize: '0.9rem',
        transition: 'all 0.4s cubic-bezier(0.34, 1.56, 0.64, 1)',
        boxShadow: active ? '0 0 0 6px rgba(61, 122, 46, 0.15), 0 4px 12px rgba(61, 122, 46, 0.25)'
                          : '0 2px 6px rgba(0, 0, 0, 0.05)',
      }}>{n}</div>
      <span style={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.08em',
        color: active ? 'var(--accent)' : 'var(--text-subtle)', textTransform: 'uppercase',
        whiteSpace: 'nowrap' }}>{label}</span>
    </div>
  )
}

/* ══════════════════════════════════════════════════════════════════════════
   Step 0 — Personnel type (Civilian / Military)
   ══════════════════════════════════════════════════════════════════════════ */
function Step0({ onNext, onPreview }) {
  const [selected, setSelected] = useState(null)
  const [hoveredId, setHoveredId] = useState(null)

  const pick = (id) => { setSelected(id); onPreview?.(id) }

  return (
    <div style={{ maxWidth: '620px', animation: 'slide-in-up 0.6s ease-out' }}>
      <Text3D as="h2" style={{ fontSize: '1.5rem', letterSpacing: '-0.02em', marginBottom: '8px', display: 'block' }}>
        Select Personnel Type
      </Text3D>
      <p style={sub}>Choose the registration track. Military captures Rank, Arm/Service and Unit;
        Civilian captures Group, Category (NIP/IP) and Trade or Designation; VIP and Suspect
        capture their own reference number, category/threat level, and notes.</p>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', marginBottom: '36px' }}>
        {PERSONNEL_TYPES.map((t, i) => {
          const active = selected === t.id
          const hovered = hoveredId === t.id
          return (
            <div key={t.id} className="type-card ph-btn"
              onMouseEnter={() => setHoveredId(t.id)} onMouseLeave={() => setHoveredId(null)}
              onClick={() => pick(t.id)}
              style={{
                display: 'flex', alignItems: 'center', gap: '18px', padding: '20px 22px',
                borderRadius: '16px',
                border: 'none',
                background: 'var(--surface)',
                boxShadow: active
                  ? `inset 3px 3px 8px var(--neu-dark), inset -3px -3px 8px var(--neu-light), 0 0 0 2px ${t.color}40`
                  : hovered
                  ? `8px 8px 20px var(--neu-dark), -8px -8px 20px var(--neu-light)`
                  : `5px 5px 14px var(--neu-dark), -5px -5px 14px var(--neu-light)`,
                animation: `type-card-in 0.4s ease-out ${i * 0.08}s both`, cursor: 'pointer',
                transition: 'all 220ms cubic-bezier(0.34, 1.56, 0.64, 1)',
              }}>
              <div style={{ width: '52px', height: '52px', borderRadius: '14px', flexShrink: 0,
                background: active ? t.gradient : 'var(--surface-2)',
                boxShadow: active ? `3px 3px 8px ${t.color}40` : '2px 2px 6px var(--neu-dark-soft), -2px -2px 6px var(--neu-light-soft)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                color: active ? '#fff' : 'var(--text-muted)', fontWeight: 800, fontSize: '0.9rem',
                transition: 'all 220ms ease' }}>
                {t.abbr}
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: '1rem', fontWeight: 800,
                  color: active ? t.color : 'var(--text)',
                  textShadow: active ? `0 1px 3px ${t.color}30` : 'none',
                  transition: 'color 200ms' }}>
                  {t.label}
                </div>
                <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '4px', lineHeight: 1.5 }}>
                  {t.desc}
                </div>
              </div>
              <Radio active={active} color={t.color} />
            </div>
          )
        })}
      </div>

      <div className="btn-wrapper" style={{ width: '100%' }}>
        <button onClick={() => selected && onNext(selected)} disabled={!selected} className="ph-btn btn"
          style={{
            width: '100%', fontSize: '0.95rem', padding: '14px 24px', borderRadius: '14px',
            opacity: !selected ? 0.45 : 1, pointerEvents: !selected ? 'none' : 'auto',
            background: selected ? 'linear-gradient(135deg, #3d7a2e, #7eb85a)' : 'var(--surface)',
            boxShadow: selected
              ? '5px 5px 14px var(--neu-dark), -5px -5px 14px var(--neu-light)'
              : '3px 3px 8px var(--neu-dark-soft), -3px -3px 8px var(--neu-light-soft)',
            color: selected ? '#fff' : 'var(--btn-label)',
          }}>
          Continue →
        </button>
      </div>
    </div>
  )
}

/* Persistent right-hand showcase — tracks the selected personnel type across
   steps 0–2. Switching type slides the old image out to its home side while
   the new one slides in from the opposite side. */
const SHOWCASE_OFFSET = { military: -90, civilian: 90, vip: -90, suspect: 90 }

/* VIP/Suspect have no custom illustration yet — a large icon in the type's
   color stands in for one. Drop a PNG into src/assets and add it to
   TYPE_IMAGES above to replace this with real artwork; no other changes needed. */
function TypeIcon({ t }) {
  const path = t.icon === 'crown'
    ? 'M3 8l4 4 5-7 5 7 4-4-2 11H5L3 8z'   // crown
    : 'M12 3l9 16H3L12 3zM12 10v4M12 17h.01'   // warning triangle
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke={t.color} strokeWidth="1.4"
      strokeLinecap="round" strokeLinejoin="round" style={{ width: '55%', height: '55%' }}>
      <path d={path} />
    </svg>
  )
}

function TypeShowcase({ typeId }) {
  return (
    <div style={{
      position: 'fixed', right: '98px', top: '60%', transform: 'translateY(-30%)',
      // Same ceiling as the original fixed size (480×~500) at normal zoom,
      // but shrinks with viewport width/height so it can't overlap the form
      // buttons once zooming shrinks the effective viewport.
      width: 'clamp(180px, 36vw, 480px)', height: 'clamp(220px, 55vh, 500px)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      pointerEvents: 'none', zIndex: 5,
    }}>
      {PERSONNEL_TYPES.map(t => {
        const active = typeId === t.id
        const wrapStyle = {
          position: 'absolute',
          opacity: active ? 1 : 0,
          transform: active ? 'translateX(0) scale(1)' : `translateX(${SHOWCASE_OFFSET[t.id]}px) scale(0.88)`,
          transition: 'opacity 480ms cubic-bezier(0.34, 1.56, 0.64, 1), transform 480ms cubic-bezier(0.34, 1.56, 0.64, 1)',
        }
        if (TYPE_IMAGES[t.id]) {
          return (
            <img key={t.id} src={TYPE_IMAGES[t.id]} alt={t.label}
              style={{ ...wrapStyle, maxWidth: '100%', maxHeight: '100%', objectFit: 'contain' }} />
          )
        }
        return (
          <div key={t.id} style={{
            ...wrapStyle, width: '70%', height: '70%', borderRadius: '32px',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            background: t.bg, border: `2px solid ${t.border}`,
          }}>
            <TypeIcon t={t} />
          </div>
        )
      })}
    </div>
  )
}

function Radio({ active, color }) {
  return (
    <div style={{ width: '22px', height: '22px', borderRadius: '50%', flexShrink: 0,
      border: `2px solid ${active ? color : 'var(--border)'}`, background: active ? color : 'var(--surface)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      transition: 'all 200ms cubic-bezier(0.34, 1.56, 0.64, 1)', transform: active ? 'scale(1)' : 'scale(0.8)',
      boxShadow: active ? `0 0 0 4px ${color}20` : 'none' }}>
      {active && <div style={{ width: '8px', height: '8px', borderRadius: '50%', background: '#fff',
        animation: 'bounce-in 0.4s ease-out' }} />}
    </div>
  )
}

/* ══════════════════════════════════════════════════════════════════════════
   Step 1 — Details (branched: military vs civilian)
   ══════════════════════════════════════════════════════════════════════════ */
function Step1({ personType, onNext, onBack }) {
  const isMil     = personType === 'military'
  const isCiv     = personType === 'civilian'
  const isVip     = personType === 'vip'
  const isSuspect = personType === 'suspect'
  const ti = typeInfoOf(personType)

  const [f, setF] = useState({
    name: '', regimental_number: '', category: '', rank: '', arm_service: '', unit: '', appointment: '', section: '',
    personal_number: '', group_hq: '', personnel_class: '', trade: '', designation_group: '', designation: '',
    contract_end_date: '', contractor_name: '', branch: '', college: '', phone: '',
    service_number: '', date_of_commission: '', date_of_retirement: '',
    vip_number: '', vip_category: '', vip_notes: '',
    suspect_number: '', threat_level: '', suspect_reason: '', case_reference: '',
  })
  const [error,    setError]    = useState('')
  const [dupError, setDupError] = useState('')
  const [showOptional, setShowOptional] = useState(false)

  const set = (k) => (e) => setF(prev => ({ ...prev, [k]: e.target.value }))
  const setVal = (k, v) => setF(prev => ({ ...prev, [k]: v }))
  // Regimental numbers end in a mandatory check-letter (e.g. "14827634L") — the
  // letter must be capital, so any lowercase keystroke is upper-cased live.
  const setRegimentalNumber = (e) => setF(prev => ({ ...prev, regimental_number: e.target.value.toUpperCase() }))

  const PROPER_KEYS = new Set(['name', 'appointment', 'section'])
  const toProper = s => s.replace(/\b\w/g, c => c.toUpperCase()).replace(/\B\w/g, c => c.toLowerCase())
  const proper = (k) => () => {
    if (!PROPER_KEYS.has(k)) return
    setF(prev => ({ ...prev, [k]: prev[k] ? toProper(prev[k]) : prev[k] }))
  }

  // Each personnel type has its own unique-number field and human label.
  const NUMBER_KEY   = isMil ? 'regimental_number' : isCiv ? 'personal_number' : isVip ? 'vip_number' : 'suspect_number'
  const NUMBER_LABEL = isMil ? 'Regimental Number' : isCiv ? 'Personal Number' : isVip ? 'VIP Reference Number' : 'Suspect / Case Number'
  const number    = f[NUMBER_KEY]
  const ranks     = RANKS_BY_CATEGORY[f.category] || []
  const isIP           = f.personnel_class === 'IP'
  const isNIP          = f.personnel_class === 'NIP'
  const isApprentice   = f.personnel_class === 'Apprentice'
  const isOutsourcing  = f.personnel_class === 'Outsourcing'
  const isIntern       = f.personnel_class === 'Intern'
  const designations = DESIGNATIONS_BY_GROUP[f.designation_group] || []

  const idPreview = previewPehchaanId({
    person_type: personType, arm_service: f.arm_service, unit: f.unit, category: f.category,
    group_hq: f.group_hq, personnel_class: f.personnel_class,
    // Industrial Personnel are slugged by Trade; Non-Industrial by Designation;
    // Interns by Branch (see previewPehchaanId's civilian branch).
    trade: f.trade, appointment: isMil ? f.appointment : f.designation, branch: f.branch,
    vip_category: f.vip_category, threat_level: f.threat_level,
  })

  // Instant duplicate check on the unique number (PRD §6.3).
  const checkDuplicate = useCallback(async () => {
    const n = (number || '').trim()
    if (!n) { setDupError(''); return }
    try {
      const r = await fetch(`/persons?q=${encodeURIComponent(n)}`)
      const list = await r.json()
      if (Array.isArray(list) && list.some(p => (p[NUMBER_KEY] || '') === n)) {
        setDupError(`This ${NUMBER_LABEL} is already registered.`)
      } else setDupError('')
    } catch { /* network — let the submit-time check handle it */ }
  }, [number, NUMBER_KEY, NUMBER_LABEL])

  const validate = () => {
    const name = f.name.trim()
    if (name.length < 3) return 'Name must be at least 3 characters'
    if (!/^[A-Za-z .'-]+$/.test(name)) return 'Name has invalid characters'
    // Interns have no unique-number field — their PEHCHAAN ID comes from
    // Group/Branch instead (see the civilian block below).
    if (!isIntern && !number.trim()) return `${NUMBER_LABEL} is required`
    if (isMil) {
      if (!/[A-Za-z]$/.test(number.trim())) return "Regimental Number must end with a letter (e.g. 14827634L)"
      if (!f.category) return 'Please select a category'
      if (!f.rank) return 'Please select a rank'
      if (!f.arm_service) return 'Please select an arm or service'
      if (f.unit.trim().length < 3) return 'Please enter the unit'
      if (f.appointment.trim().length < 2) return 'Please enter the appointment'
    } else if (isCiv) {
      // Group (HQ/WM/PM) is only a meaningful, required concept for NIP/IP —
      // Apprentice/Outsourcing/Intern source rosters never carry it.
      if ((isIP || isNIP) && !f.group_hq) return 'Please select a group'
      if (!f.personnel_class) return 'Please select a category'
      if (isIP && !f.trade) return 'Please select a trade'
      if (isNIP) {
        if (!f.designation_group) return 'Please select a designation group'
        if (!f.designation) return 'Please select a designation'
      }
      if (isApprentice && !f.trade) return 'Please select a trade'
      if (isOutsourcing && !f.trade) return 'Please select a contract type'
      if (isIntern) {
        if (!f.branch.trim()) return 'Please enter the branch'
        if (!f.college.trim()) return 'Please enter the college'
      }
    } else if (isVip) {
      if (!f.vip_category) return 'Please select a VIP category'
    } else if (isSuspect) {
      if (!f.threat_level) return 'Please select a threat level'
      if (!f.suspect_reason.trim()) return 'Please describe the reason'
    }
    return ''
  }

  const handleSubmit = (e) => {
    e?.preventDefault()
    const v = validate()
    if (v) { setError(v); return }
    if (dupError) { setError(dupError); return }

    const payload = { name: f.name.trim() }
    let fields = []
    if (isMil) {
      fields = ['regimental_number', 'category', 'rank', 'arm_service', 'unit', 'appointment', 'section',
                 'service_number', 'date_of_commission', 'date_of_retirement']
    } else if (isCiv) {
      // Interns have no unique-number field — skip 'personal_number' even if
      // something lingers in state from before the Category was switched.
      fields = [...(isIntern ? [] : ['personal_number']),
                'group_hq', 'personnel_class', 'section',
                'contract_end_date', 'contractor_name', 'branch', 'college']
    } else if (isVip) {
      fields = ['vip_number', 'vip_category', 'vip_notes']
    } else if (isSuspect) {
      fields = ['suspect_number', 'threat_level', 'suspect_reason', 'case_reference']
    }
    fields.forEach(k => { const val = (f[k] || '').trim(); if (val) payload[k] = val })
    // Optional phone — same field for every person type.
    if (f.phone.trim()) payload.phone = f.phone.trim()
    // Industrial Personnel: Trade. Non-Industrial Personnel: Designation Group
    // (stored on `category`) + Designation (stored on `appointment`) — the
    // same columns military uses for Category/Rank-adjacent data. Apprentice
    // Trade and Outsourcing Contract Type also reuse `trade`. Intern uses its
    // own `branch`/`college` columns (already copied via `fields` above).
    if (isCiv) {
      if ((isIP || isApprentice || isOutsourcing) && f.trade) payload.trade = f.trade
      if (isNIP) {
        if (f.designation_group) payload.category = f.designation_group
        if (f.designation) payload.appointment = f.designation
      }
    }
    onNext(payload)
  }

  return (
    <div style={{ maxWidth: '560px', animation: 'slide-in-up 0.6s ease-out' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '10px' }}>
        <Text3D as="h2" style={{ fontSize: '1.4rem', letterSpacing: '-0.02em', display: 'inline-block' }}>
          Register {isMil ? 'Military Personnel' : ti?.label || ''}
        </Text3D>
        {ti && <TypeBadge ti={ti} />}
      </div>
      <p style={sub}>Enter the details. Face photos are added next (optional — can be done later).</p>

      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
        <Field label="Full Name *">
          <input value={f.name} onChange={set('name')} onBlur={proper('name')} placeholder="e.g. Rajesh Kumar" autoFocus style={inputStyle} />
        </Field>
        <Field label="Phone">
          <input value={f.phone} onChange={set('phone')} placeholder="optional" style={inputStyle} />
        </Field>

        {isMil ? (
          <>
            <Field label="Regimental Number *">
              <input value={f.regimental_number} onChange={setRegimentalNumber} onBlur={checkDuplicate}
                placeholder="e.g. 14827634L" style={dupStyle(dupError)} />
              <span style={{ color: 'var(--text-subtle)', fontSize: '0.72rem', marginTop: '2px' }}>
                Must end with a check letter — auto-capitalised as you type.
              </span>
              {dupError && <InlineErr msg={dupError} />}
            </Field>
            <Row>
              <Field label="Category *">
                <Select value={f.category} onChange={(v) => { setVal('category', v); setVal('rank', '') }}
                  options={CATEGORIES} placeholder="Select category" />
              </Field>
              <Field label="Rank *">
                <Select value={f.rank} onChange={(v) => setVal('rank', v)} options={ranks}
                  placeholder={f.category ? 'Select rank' : 'Pick category first'} disabled={!f.category}
                  labelFor={r => `${r} (${rankAbbr(r)})`} />
              </Field>
            </Row>
            <Field label="Arm / Service *">
              <Select value={f.arm_service} onChange={(v) => setVal('arm_service', v)} options={ARMS_SERVICES}
                placeholder="Select or type arm/service" allowCustom />
            </Field>
            <Row>
              <Field label="Unit *">
                <input value={f.unit} onChange={set('unit')} list="unit-list"
                  placeholder="e.g. 509 Army Base Wksp EME" style={inputStyle} />
              </Field>
              <Field label="Appointment *">
                <input value={f.appointment} onChange={set('appointment')} onBlur={proper('appointment')} list="appt-list"
                  placeholder="e.g. OC, 2IC, MTO" style={inputStyle} />
              </Field>
            </Row>
            <Field label="Section">
              <input value={f.section} onChange={set('section')} onBlur={proper('section')} placeholder="optional" style={inputStyle} />
            </Field>
          </>
        ) : isCiv ? (
          <>
            {!isIntern && (
              <Field label="Personal Number *">
                <input value={f.personal_number} onChange={set('personal_number')} onBlur={checkDuplicate}
                  placeholder="e.g. C-204517" style={dupStyle(dupError)} />
                {dupError && <InlineErr msg={dupError} />}
              </Field>
            )}
            <Row>
              <Field label={isIP || isNIP ? 'Group *' : 'Group'}>
                <Select value={f.group_hq} onChange={(v) => setVal('group_hq', v)} options={GROUPS} allowCustom
                  placeholder={isIP || isNIP ? 'HQ / WM / PM / ADM' : 'HQ / WM / PM / ADM (optional)'} />
              </Field>
              <Field label="Category *">
                <Select value={f.personnel_class}
                  onChange={(v) => setF(prev => ({ ...prev, personnel_class: v, trade: '', designation_group: '', designation: '' }))}
                  options={CLASSES} placeholder="NIP / IP / Apprentice / Outsourcing / Intern" />
              </Field>
            </Row>

            {isIP && (
              <Field label="Trade *">
                <Select value={f.trade} onChange={(v) => setVal('trade', v)} options={TRADES}
                  placeholder="Select trade" allowCustom />
              </Field>
            )}
            {isNIP && (
              <Row>
                <Field label="Designation Group *">
                  <Select value={f.designation_group}
                    onChange={(v) => setF(prev => ({ ...prev, designation_group: v, designation: '' }))}
                    options={DESIGNATION_GROUPS} placeholder="Select group" />
                </Field>
                <Field label="Designation *">
                  <Select value={f.designation} onChange={(v) => setVal('designation', v)} options={designations}
                    placeholder={f.designation_group ? 'Select designation' : 'Pick group first'} disabled={!f.designation_group} />
                </Field>
              </Row>
            )}
            {isApprentice && (
              <>
                <Field label="Trade *">
                  <Select value={f.trade} onChange={(v) => setVal('trade', v)} options={APPRENTICE_TRADES}
                    placeholder="Select trade" allowCustom />
                </Field>
                <Field label="Contract End Date">
                  <input type="date" value={f.contract_end_date} onChange={set('contract_end_date')} style={inputStyle} />
                </Field>
              </>
            )}
            {isOutsourcing && (
              <>
                <Field label="Contract Type *">
                  <Select value={f.trade} onChange={(v) => setVal('trade', v)} options={CONTRACT_TYPES}
                    placeholder="Select contract type" allowCustom />
                </Field>
                <Field label="Contractor / Firm Name">
                  <input value={f.contractor_name} onChange={set('contractor_name')} list="contractor-list"
                    placeholder="e.g. Unborn Security LLP (optional)" style={inputStyle} />
                </Field>
              </>
            )}
            {isIntern && (
              <Row>
                <Field label="Branch *">
                  <input value={f.branch} onChange={set('branch')} list="branch-list"
                    placeholder="e.g. CSE, ECE, ME" style={inputStyle} />
                </Field>
                <Field label="College *">
                  <input value={f.college} onChange={set('college')} list="college-list"
                    placeholder="e.g. MIET" style={inputStyle} />
                </Field>
              </Row>
            )}
            {!isIP && !isNIP && !isApprentice && !isOutsourcing && !isIntern && (
              <p style={{ color: 'var(--text-subtle)', fontSize: '0.78rem', margin: 0 }}>
                Select a Category above to choose its details.
              </p>
            )}

            {!isIntern && (
              <Field label={isOutsourcing ? 'Location' : 'Section'}>
                <input value={f.section} onChange={set('section')} onBlur={proper('section')}
                  list={isOutsourcing ? 'location-list' : undefined}
                  placeholder={isOutsourcing ? 'Where they work, e.g. Offr Mess (optional)' : 'Workshop / Department / Section (optional)'}
                  style={inputStyle} />
              </Field>
            )}
          </>
        ) : isVip ? (
          <>
            <Field label="VIP Reference Number *">
              <input value={f.vip_number} onChange={set('vip_number')} onBlur={checkDuplicate}
                placeholder="e.g. VIP-2026-014" style={dupStyle(dupError)} />
              {dupError && <InlineErr msg={dupError} />}
            </Field>
            <Field label="VIP Category *">
              <Select value={f.vip_category} onChange={(v) => setVal('vip_category', v)}
                options={VIP_CATEGORIES} placeholder="Select category" />
            </Field>
            <Field label="Notes">
              <input value={f.vip_notes} onChange={set('vip_notes')}
                placeholder="e.g. requires escort, notify CO on arrival" style={inputStyle} />
            </Field>
          </>
        ) : (
          <>
            <Field label="Suspect / Case Number *">
              <input value={f.suspect_number} onChange={set('suspect_number')} onBlur={checkDuplicate}
                placeholder="e.g. SUS-2026-009" style={dupStyle(dupError)} />
              {dupError && <InlineErr msg={dupError} />}
            </Field>
            <Field label="Threat Level *">
              <Select value={f.threat_level} onChange={(v) => setVal('threat_level', v)}
                options={THREAT_LEVELS} placeholder="Select threat level" />
            </Field>
            <Field label="Reason *">
              <input value={f.suspect_reason} onChange={set('suspect_reason')}
                placeholder="Why this person is flagged" style={inputStyle} />
            </Field>
            <Field label="Case / FIR Reference">
              <input value={f.case_reference} onChange={set('case_reference')}
                placeholder="optional" style={inputStyle} />
            </Field>
          </>
        )}

        {/* Optional fields (military) */}
        {isMil && (
          <div>
            <button type="button" onClick={() => setShowOptional(s => !s)}
              style={{ ...btnGhost, padding: '8px 14px', fontSize: '0.8rem' }}>
              {showOptional ? '− Hide optional fields' : '+ Optional fields (service no., dates)'}
            </button>
            {showOptional && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '14px', marginTop: '14px' }}>
                <Field label="Service Number">
                  <input value={f.service_number} onChange={set('service_number')} placeholder="optional" style={inputStyle} />
                </Field>
                <Row>
                  <Field label="Date of Commission">
                    <input type="date" value={f.date_of_commission} onChange={set('date_of_commission')} style={inputStyle} />
                  </Field>
                  <Field label="Date of Retirement">
                    <input type="date" value={f.date_of_retirement} onChange={set('date_of_retirement')} style={inputStyle} />
                  </Field>
                </Row>
              </div>
            )}
          </div>
        )}

        {/* PEHCHAAN ID preview */}
        <div style={{
          background: 'var(--surface)',
          borderRadius: '14px',
          padding: '14px 16px',
          boxShadow: 'inset 4px 4px 10px var(--neu-dark-soft), inset -4px -4px 10px var(--neu-light-soft)',
        }}>
          <div style={{ fontSize: '0.66rem', fontWeight: 800, letterSpacing: '0.08em',
            textTransform: 'uppercase', color: 'var(--text-subtle)', marginBottom: '6px' }}>
            PEHCHAAN ID (preview)
          </div>
          <div style={{ fontFamily: 'monospace', fontSize: '0.92rem', fontWeight: 700, color: 'var(--accent-strong)',
            wordBreak: 'break-all', textShadow: '0 1px 4px var(--accent-ring)' }}>
            {idPreview}
          </div>
          <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)', marginTop: '5px' }}>
            The final 4-digit sequence is assigned on save. Searchable by any segment.
          </div>
        </div>

        {error && <ErrorBox msg={error} />}

        <div style={{ display: 'flex', gap: '14px', marginTop: '8px' }}>
          <button type="button" onClick={onBack} className="ph-btn" style={{ ...btnGhost, minWidth: '110px' }}>← Back</button>
          <button type="submit" className="ph-btn" style={{ ...btnPrimary, flex: 1 }}>Continue →</button>
        </div>
      </form>

      {/* autocomplete datalists */}
      <Datalists />
    </div>
  )
}

function Row({ children }) {
  return <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '14px' }}>{children}</div>
}

function TypeBadge({ ti }) {
  return (
    <span style={{ fontSize: '0.72rem', fontWeight: 700, padding: '4px 12px', borderRadius: '999px',
      background: ti.bg, color: ti.color, border: `1px solid ${ti.border}`, textTransform: 'uppercase',
      letterSpacing: '0.05em' }}>{ti.label}</span>
  )
}

function Datalists() {
  const [units,       setUnits]       = useState([])
  const [appts,       setAppts]       = useState([])
  const [branches,    setBranches]    = useState(BRANCH_SEED)
  const [colleges,    setColleges]    = useState(COLLEGE_SEED)
  const [contractors, setContractors] = useState([])
  const [locations,   setLocations]   = useState([])
  useEffect(() => {
    fetch('/persons').then(r => r.json()).then(list => {
      if (!Array.isArray(list)) return
      setUnits([...new Set(list.map(p => p.unit).filter(Boolean))])
      setAppts([...new Set(list.map(p => p.appointment).filter(Boolean))])
      setBranches([...new Set([...BRANCH_SEED, ...list.map(p => p.branch).filter(Boolean)])])
      setColleges([...new Set([...COLLEGE_SEED, ...list.map(p => p.college).filter(Boolean)])])
      setContractors([...new Set(list.map(p => p.contractor_name).filter(Boolean))])
      setLocations([...new Set(list.map(p => p.section).filter(Boolean))])
    }).catch(() => {})
  }, [])
  return (
    <>
      <datalist id="unit-list">{units.map(u => <option key={u} value={u} />)}</datalist>
      <datalist id="appt-list">{appts.map(a => <option key={a} value={a} />)}</datalist>
      <datalist id="branch-list">{branches.map(b => <option key={b} value={b} />)}</datalist>
      <datalist id="college-list">{colleges.map(c => <option key={c} value={c} />)}</datalist>
      <datalist id="contractor-list">{contractors.map(c => <option key={c} value={c} />)}</datalist>
      <datalist id="location-list">{locations.map(l => <option key={l} value={l} />)}</datalist>
    </>
  )
}

/* ══════════════════════════════════════════════════════════════════════════
   Step 2 — Face photos (optional). Create person, then attach embeddings.
   ══════════════════════════════════════════════════════════════════════════ */
function Step2({ personData, onSaved, onBack }) {
  const inputRef      = useRef(null)
  const videoInputRef = useRef(null)

  const [tab,           setTab]           = useState('upload')
  const [files,         setFiles]         = useState([])
  const [isDragging,    setIsDragging]    = useState(false)
  const [busy,          setBusy]          = useState(false)
  const [progress,      setProgress]      = useState(0)
  const [uploadResult,  setUploadResult]  = useState(null)
  const [error,         setError]         = useState('')

  const [videoFile,       setVideoFile]       = useState(null)
  const [videoDragging,   setVideoDragging]   = useState(false)
  const [videoProgress,   setVideoProgress]   = useState(0)
  const [videoResult,     setVideoResult]     = useState(null)

  // The person is created once (lazily), then reused across photo attempts so a
  // failed upload never leaves a duplicate or forces re-entry of details.
  const createdRef = useRef(null)

  const videoPreviewUrl = useMemo(() => (videoFile ? URL.createObjectURL(videoFile) : null), [videoFile])
  useEffect(() => () => { if (videoPreviewUrl) URL.revokeObjectURL(videoPreviewUrl) }, [videoPreviewUrl])
  useEffect(() => () => files.forEach(f => URL.revokeObjectURL(f.preview)), [])

  const addFiles = useCallback(raw => {
    const valid = Array.from(raw).filter(f => f.type.startsWith('image/'))
    setFiles(prev => [...prev, ...valid.map(f => ({ id: uid(), file: f, preview: URL.createObjectURL(f), status: null, reason: null }))])
  }, [])
  const addCaptured = useCallback(file => {
    setFiles(prev => [...prev, { id: uid(), file, preview: URL.createObjectURL(file), status: null, reason: null }])
  }, [])
  const removeFile = id => setFiles(prev => {
    const rem = prev.find(f => f.id === id); if (rem) URL.revokeObjectURL(rem.preview)
    return prev.filter(f => f.id !== id)
  })
  const pickVideoFile = f => { if (f && f.type.startsWith('video/')) { setVideoFile(f); setVideoResult(null); setError('') } }

  // Create the person record once; return it (or throw with a message).
  const ensurePerson = async () => {
    if (createdRef.current) return createdRef.current
    const r = await fetch('/persons', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(personData),
    })
    if (!r.ok) {
      const msg = await r.json().catch(() => ({}))
      throw new Error(msg.detail || `Failed to create record (${r.status})`)
    }
    const person = await r.json()
    createdRef.current = person
    return person
  }

  const handleSaveWithoutPhoto = async () => {
    setBusy(true); setError('')
    try {
      const person = await ensurePerson()
      const count = createdRef.current?.embedding_count || 0
      onSaved(person, count)
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const handleUpload = async () => {
    if (!files.length) return
    setBusy(true); setProgress(0); setError('')
    let prog = 0
    const iv = setInterval(() => { prog = Math.min(prog + 3, 88); setProgress(prog) }, 60)
    try {
      const person = await ensurePerson()
      const fd = new FormData()
      files.forEach(({ file }) => fd.append('files', file, file.name))
      const r = await fetch(`/persons/${person.id}/embeddings`, { method: 'POST', body: fd })
      clearInterval(iv); setProgress(100)
      if (!r.ok) throw new Error(`Upload failed (${r.status})`)
      const result = await r.json()
      setUploadResult(result)
      const rejMap = {}
      result.reasons.forEach(({ filename, reason }) => { rejMap[filename] = reason })
      setFiles(prev => prev.map(f => ({ ...f, status: rejMap[f.file.name] ? 'rejected' : 'accepted', reason: rejMap[f.file.name] || null })))
      if (result.accepted >= 1) onSaved(person, result.accepted)
      // else: keep the record; user can add more or Save without photo.
    } catch (e) { clearInterval(iv); setProgress(0); setError(e.message) } finally { setBusy(false) }
  }

  const handleVideoProcess = async () => {
    if (!videoFile) return
    setBusy(true); setVideoProgress(0); setError('')
    let prog = 0
    const iv = setInterval(() => { prog = Math.min(prog + 1.2, 88); setVideoProgress(prog) }, 300)
    try {
      const person = await ensurePerson()
      const fd = new FormData(); fd.append('file', videoFile, videoFile.name)
      const r = await fetch(`/persons/${person.id}/embeddings/video`, { method: 'POST', body: fd })
      clearInterval(iv); setVideoProgress(100)
      if (!r.ok) throw new Error(`Processing failed (${r.status})`)
      const result = await r.json(); setVideoResult(result)
      if (result.embeddings_stored >= 1) onSaved(person, result.embeddings_stored)
    } catch (e) { clearInterval(iv); setVideoProgress(0); setError(e.message) } finally { setBusy(false) }
  }

  const canUpload   = files.length > 0 && !busy
  const webcamCount = files.filter(f => f.file.name.startsWith('webcam_')).length

  return (
    <div style={{ display: 'flex', gap: '28px', alignItems: 'flex-start', animation: 'slide-in-up 0.6s ease-out' }}>
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <div>
          <h2 style={{ ...hdr, marginBottom: '6px' }}>
            Face Registration — <span style={gradText}>{personData?.name}</span>
          </h2>
          <p style={{ ...sub, marginBottom: 0 }}>
            Add photos / webcam / a short video, or <strong>skip and save</strong> — the face can be
            added later from the directory or captured live at the gate.
          </p>
        </div>

        <div style={tabBar}>
          {[{ id: 'upload', label: 'Upload' }, { id: 'webcam', label: 'Webcam' }, { id: 'video', label: 'Video' }].map(t => (
            <button key={t.id} className="tab-btn" onClick={() => setTab(t.id)}
              style={{ ...tabBtn, ...(tab === t.id ? tabBtnActive : {}) }}>{t.label}</button>
          ))}
        </div>

        {tab === 'upload' && (
          <div className={isDragging ? 'drop-zone-active' : ''}
            onDrop={e => { e.preventDefault(); setIsDragging(false); addFiles(e.dataTransfer.files) }}
            onDragOver={e => { e.preventDefault(); setIsDragging(true) }}
            onDragLeave={() => setIsDragging(false)} onClick={() => inputRef.current?.click()}
            style={dropZone(isDragging)}>
            <input ref={inputRef} type="file" accept="image/*" multiple style={{ display: 'none' }}
              onChange={e => { addFiles(e.target.files); e.target.value = '' }} />
            <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', margin: '0 0 6px', fontWeight: 600 }}>
              <span style={{ color: 'var(--accent)', fontWeight: 700, display: 'block' }}>Drop photos here</span>
              or click to browse
            </p>
            <p style={{ color: 'var(--border-strong)', fontSize: '0.75rem', margin: 0 }}>PNG, JPG, JPEG · multiple allowed</p>
          </div>
        )}

        {tab === 'webcam' && (
          <div style={{ animation: 'webcam-appear 0.5s ease-out' }}>
            <WebcamCapture onCapture={addCaptured} captureCount={webcamCount} />
          </div>
        )}

        {tab === 'video' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {!videoFile ? (
              <div className={videoDragging ? 'drop-zone-active' : ''}
                onDrop={e => { e.preventDefault(); setVideoDragging(false); pickVideoFile(e.dataTransfer.files[0]) }}
                onDragOver={e => { e.preventDefault(); setVideoDragging(true) }}
                onDragLeave={() => setVideoDragging(false)} onClick={() => videoInputRef.current?.click()}
                style={dropZone(videoDragging)}>
                <input ref={videoInputRef} type="file" accept="video/*,.mp4,.webm,.mov,.avi,.mkv" style={{ display: 'none' }}
                  onChange={e => { pickVideoFile(e.target.files?.[0]); e.target.value = '' }} />
                <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', margin: '0 0 6px', fontWeight: 600 }}>
                  <span style={{ color: 'var(--accent)', fontWeight: 700, display: 'block' }}>Drop a video here</span>
                  or click to browse
                </p>
                <p style={{ color: 'var(--border-strong)', fontSize: '0.75rem', margin: 0 }}>20–30s, slow 360° rotation</p>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div style={{ borderRadius: '12px', overflow: 'hidden', border: '2px solid var(--border)', background: '#0f172a' }}>
                  <video src={videoPreviewUrl} controls style={{ width: '100%', maxHeight: '300px', display: 'block' }} />
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ color: 'var(--text-muted)', fontSize: '0.78rem', fontWeight: 600 }}>{videoFile.name}</span>
                  {!busy && !videoResult && (
                    <button onClick={() => setVideoFile(null)} style={{ ...btnGhost, padding: '6px 14px', fontSize: '0.78rem' }}>Change</button>
                  )}
                </div>
              </div>
            )}
            {busy && tab === 'video' && <ProgressBar pct={videoProgress} label="Analyzing video…" />}
            {videoResult && (
              <ResultBox ok={videoResult.embeddings_stored >= 1}
                text={`${videoResult.embeddings_stored} embedding(s) extracted from ${videoResult.duration_secs}s`} />
            )}
          </div>
        )}

        {/* Thumbnails */}
        {tab !== 'video' && files.length > 0 && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(70px, 1fr))', gap: '8px' }}>
            {files.map(f => (
              <div key={f.id} className="thumb-wrap" style={thumb(f.status)}>
                <img src={f.preview} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                {f.status === 'accepted' && <Overlay color="rgba(34,197,94,0.2)" mark="✓" />}
                {f.status === 'rejected' && <Overlay color="rgba(239,68,68,0.35)" mark="✕" sub={f.reason} />}
                {!uploadResult && (
                  <button className="thumb-remove" onClick={e => { e.stopPropagation(); removeFile(f.id) }} style={thumbRemove}>✕</button>
                )}
              </div>
            ))}
          </div>
        )}

        {tab !== 'video' && busy && progress > 0 && <ProgressBar pct={progress} label={`Uploading… ${progress}%`} />}
        {tab !== 'video' && uploadResult && (
          <ResultBox ok={uploadResult.accepted >= 1}
            text={`${uploadResult.accepted} accepted${uploadResult.rejected ? `, ${uploadResult.rejected} rejected` : ''}`}
            note={uploadResult.accepted < 1 ? 'No usable photos — add better ones or Save without photo.' : ''} />
        )}

        {error && <ErrorBox msg={error} />}

        <div style={{ display: 'flex', gap: '12px', marginTop: '8px', flexWrap: 'wrap' }}>
          <button onClick={onBack} className="ph-btn" style={{ ...btnGhost, minWidth: '90px' }}>← Back</button>
          <button onClick={handleSaveWithoutPhoto} disabled={busy} className="ph-btn"
            style={{ ...btnGhost, opacity: busy ? 0.6 : 1 }}>
            Skip &amp; Save
          </button>
          {tab !== 'video' && canUpload && (
            <button onClick={handleUpload} className="ph-btn" style={{ ...btnPrimary, flex: 1, minWidth: '140px' }}>
              Upload {files.length} Photo{files.length !== 1 ? 's' : ''}
            </button>
          )}
          {tab === 'video' && videoFile && !videoResult && (
            <button onClick={handleVideoProcess} disabled={busy} className="ph-btn" style={{ ...btnPrimary, flex: 1, minWidth: '140px' }}>
              Analyze Video
            </button>
          )}
        </div>
      </div>

      {/* Tips */}
      <div style={tipsPanel}>
        <h3 style={tipsHdr}>Best Results</h3>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '9px' }}>
          {[['✓', 'Front-facing, good lighting', '#22c55e'], ['✓', 'In uniform (military)', '#22c55e'],
            ['✓', 'Slight left/right angles', '#22c55e'], ['✗', 'No cap shadow on face', '#ef4444'],
            ['✗', 'No sunglasses / mask', '#ef4444']].map(([ic, t, c]) => (
            <div key={t} style={{ display: 'flex', gap: '8px', alignItems: 'flex-start' }}>
              <span style={{ color: c, fontWeight: 800, fontSize: '0.82rem' }}>{ic}</span>
              <span style={{ color: 'var(--text-muted)', fontSize: '0.75rem', lineHeight: 1.5 }}>{t}</span>
            </div>
          ))}
        </div>
        <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '10px', padding: '12px' }}>
          <p style={{ color: '#3d7a2e', fontSize: '0.72rem', fontWeight: 800, margin: '0 0 5px', textTransform: 'uppercase' }}>Photo optional</p>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.73rem', lineHeight: 1.5, margin: 0 }}>
            Save the record now and capture the face later — from the directory, or live at the gate by Regimental/Personal No.
          </p>
        </div>
      </div>
    </div>
  )
}

/* ══════════════════════════════════════════════════════════════════════════
   Success
   ══════════════════════════════════════════════════════════════════════════ */
function SuccessState({ person, personType, acceptedCount, onRegisterAnother, onViewPersons }) {
  const ti = typeInfoOf(personType)
  const pending = acceptedCount < 1
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '22px', padding: '52px 24px',
      textAlign: 'center', animation: 'success-fade-in 0.6s cubic-bezier(0.34, 1.56, 0.64, 1) both' }}>
      <svg viewBox="0 0 52 52" style={{ width: '92px', height: '92px', filter: 'drop-shadow(0 8px 24px rgba(61,122,46,0.25))' }}>
        <circle cx="26" cy="26" r="24" fill="none" stroke="url(#sg)" strokeWidth="2.5"
          style={{ strokeDasharray: 160, animation: 'check-circle-in 0.6s cubic-bezier(0.34,1.56,0.64,1) 0.15s both' }} />
        <polyline points="14,27 22,35 38,19" fill="none" stroke="url(#sg)" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round"
          style={{ strokeDasharray: 50, strokeDashoffset: 50, animation: 'check-path-in 0.5s cubic-bezier(0.34,1.56,0.64,1) 0.6s forwards' }} />
        <defs><linearGradient id="sg" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stopColor="#3d7a2e" /><stop offset="100%" stopColor="#7eb85a" /></linearGradient></defs>
      </svg>

      <div style={{ animation: 'slide-in-up 0.6s ease-out 0.2s both' }}>
        <h2 style={{ ...hdr, fontSize: '1.7rem', marginBottom: '8px' }}>Personnel Registered</h2>
        <p style={{ ...sub, marginBottom: '6px' }}>
          <span style={{ ...gradText, fontWeight: 800, fontSize: '1.05rem' }}>{person?.name}</span>
          {ti && <span style={{ marginLeft: '10px' }}><TypeBadge ti={ti} /></span>}
        </p>
        {person?.pehchaan_id && (
          <div style={{ display: 'inline-block', marginTop: '8px', fontFamily: 'monospace', fontWeight: 700,
            fontSize: '0.95rem', color: 'var(--accent-strong)', background: 'var(--surface-2)',
            border: '1px solid var(--border)', borderRadius: '8px', padding: '6px 14px' }}>
            {person.pehchaan_id}
          </div>
        )}
        <p style={{ ...sub, margin: '14px 0 0' }}>
          {pending
            ? <>Saved <strong style={{ color: '#d97706' }}>without a photo</strong> — add a face later to enable recognition.</>
            : <>Registered with <strong style={{ color: '#22c55e' }}>{acceptedCount} face embedding{acceptedCount !== 1 ? 's' : ''}</strong> — recognition is active.</>}
        </p>
      </div>

      <div style={{ display: 'flex', gap: '12px', marginTop: '8px', animation: 'slide-in-up 0.6s ease-out 0.4s both' }}>
        <button onClick={onRegisterAnother} className="ph-btn" style={{ ...btnGhost }}>+ Register Another</button>
        <button onClick={() => onViewPersons?.()} className="ph-btn" style={{ ...btnPrimary }}>View Directory →</button>
      </div>
    </div>
  )
}

/* ── Shared small components ─────────────────────────────────────────────── */
function Field({ label, children }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '7px' }}>
      <label style={{ color: 'var(--text-muted)', fontSize: '0.72rem', fontWeight: 800,
        textTransform: 'uppercase', letterSpacing: '0.07em' }}>{label}</label>
      {children}
    </div>
  )
}

function Select({ value, onChange, options, placeholder, disabled, allowCustom, labelFor }) {
  const known = options.includes(value)
  const [custom, setCustom] = useState(allowCustom && value && !known)
  if (custom) {
    return (
      <div style={{ display: 'flex', gap: '6px' }}>
        <input value={value} onChange={e => onChange(e.target.value)} placeholder="Type value" style={inputStyle} autoFocus />
        <button type="button" onClick={() => { setCustom(false); onChange('') }} style={{ ...btnGhost, padding: '0 12px' }}>↩</button>
      </div>
    )
  }
  return (
    <select value={known ? value : ''} disabled={disabled}
      onChange={e => { if (e.target.value === '__custom__') { setCustom(true); onChange('') } else onChange(e.target.value) }}
      style={{ ...inputStyle, opacity: disabled ? 0.55 : 1, cursor: disabled ? 'not-allowed' : 'pointer' }}>
      <option value="">{placeholder}</option>
      {options.map(o => <option key={o} value={o}>{labelFor ? labelFor(o) : o}</option>)}
      {allowCustom && <option value="__custom__">+ Other…</option>}
    </select>
  )
}

function ProgressBar({ pct, label }) {
  return (
    <div>
      <div style={{ height: '5px', background: 'var(--border)', borderRadius: '3px', overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${pct}%`, background: 'linear-gradient(90deg, #3d7a2e, #7eb85a)',
          borderRadius: '3px', transition: 'width 0.2s linear' }} />
      </div>
      <p style={{ color: 'var(--text-subtle)', fontSize: '0.78rem', marginTop: '8px', fontWeight: 600 }}>{label}</p>
    </div>
  )
}

function ResultBox({ ok, text, note }) {
  return (
    <div style={{ background: ok ? 'rgba(34,197,94,0.08)' : 'rgba(251,191,36,0.1)',
      border: `2px solid ${ok ? '#86efac' : '#fcd34d'}`, borderRadius: '10px', padding: '12px 16px' }}>
      <p style={{ color: ok ? '#16a34a' : '#d97706', fontWeight: 700, fontSize: '0.85rem', margin: 0 }}>✓ {text}</p>
      {note && <p style={{ color: '#d97706', fontSize: '0.76rem', margin: '5px 0 0' }}>{note}</p>}
    </div>
  )
}

function ErrorBox({ msg }) {
  return (
    <div style={{ background: 'rgba(239,68,68,0.08)', border: '1px solid #fecaca', borderRadius: '8px', padding: '10px 14px' }}>
      <p style={{ color: '#dc2626', fontSize: '0.82rem', margin: 0, fontWeight: 600 }}>{msg}</p>
    </div>
  )
}
function InlineErr({ msg }) {
  return <span style={{ color: '#dc2626', fontSize: '0.74rem', fontWeight: 600, marginTop: '2px' }}>{msg}</span>
}
function Overlay({ color, mark, sub }) {
  return (
    <div title={sub || ''} style={{ position: 'absolute', inset: 0, background: color, display: 'flex',
      flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: '2px', cursor: sub ? 'help' : 'default' }}>
      <span style={{ fontSize: '1.4rem', fontWeight: 800, color: '#fff' }}>{mark}</span>
      {sub && <span style={{ fontSize: '0.5rem', color: '#fff', textAlign: 'center', lineHeight: 1.2, padding: '0 3px' }}>{sub}</span>}
    </div>
  )
}

/* ── Styles ──────────────────────────────────────────────────────────────── */
const hdr = { color: 'var(--text)', fontSize: '1.4rem', fontWeight: 800, marginBottom: '8px', letterSpacing: '-0.02em' }
const sub = { color: 'var(--text-muted)', fontSize: '0.9rem', marginBottom: '28px', lineHeight: 1.6, fontWeight: 500 }
const gradText = { background: 'linear-gradient(135deg, #3d7a2e, #7eb85a)', WebkitBackgroundClip: 'text',
  WebkitTextFillColor: 'transparent', backgroundClip: 'text' }
const inputStyle = {
  background: 'var(--surface)',
  border: 'none',
  color: 'var(--text)',
  padding: '12px 15px',
  borderRadius: '12px',
  fontSize: '0.9rem',
  outline: 'none',
  width: '100%',
  transition: 'box-shadow 200ms ease',
  fontWeight: 500,
  fontFamily: 'inherit',
  boxShadow: 'inset 3px 3px 7px var(--neu-dark-soft), inset -3px -3px 7px var(--neu-light-soft)',
}
const dupStyle = (err) => ({
  ...inputStyle,
  boxShadow: err
    ? 'inset 3px 3px 7px rgba(220,38,38,0.15), inset -3px -3px 7px rgba(255,255,255,0.4), 0 0 0 2px #fca5a5'
    : inputStyle.boxShadow,
})
const btnPrimary = {
  background: 'linear-gradient(135deg, #3d7a2e, #7eb85a)',
  border: 'none',
  color: '#fff',
  padding: '12px 28px',
  borderRadius: '14px',
  cursor: 'pointer',
  fontSize: '0.9rem',
  fontWeight: 700,
  transition: 'all 160ms cubic-bezier(0.34, 1.56, 0.64, 1)',
  boxShadow: '5px 5px 14px var(--neu-dark), -5px -5px 14px var(--neu-light)',
  fontFamily: 'inherit',
}
const btnGhost = {
  background: 'var(--surface)',
  border: 'none',
  color: 'var(--btn-label)',
  padding: '12px 22px',
  borderRadius: '14px',
  cursor: 'pointer',
  fontSize: '0.9rem',
  fontWeight: 700,
  transition: 'all 160ms cubic-bezier(0.34, 1.56, 0.64, 1)',
  boxShadow: '5px 5px 12px var(--neu-dark), -5px -5px 12px var(--neu-light)',
  fontFamily: 'inherit',
}
const tabBar = { display: 'flex', gap: '4px', background: 'var(--surface-3)', borderRadius: '10px', padding: '4px' }
const tabBtn = { flex: 1, padding: '9px 16px', borderRadius: '8px', border: 'none', cursor: 'pointer',
  fontSize: '0.82rem', fontWeight: 700, background: 'transparent', color: 'var(--text-muted)', transition: 'all 200ms' }
const tabBtnActive = { background: 'linear-gradient(135deg, var(--surface), var(--surface-2))', color: 'var(--text)',
  boxShadow: '0 2px 6px rgba(0,0,0,0.1)' }
const dropZone = (active) => ({ border: `2px dashed ${active ? 'var(--accent)' : 'var(--border)'}`, borderRadius: '12px',
  padding: '44px 32px', textAlign: 'center', cursor: 'pointer', transition: 'all 200ms',
  background: active ? 'rgba(61,122,46,0.08)' : 'var(--surface-2)' })
const thumb = (status) => ({ position: 'relative', aspectRatio: '1', borderRadius: '10px', overflow: 'hidden',
  border: `2px solid ${status === 'accepted' ? '#22c55e' : status === 'rejected' ? '#ef4444' : 'var(--border)'}` })
const thumbRemove = { position: 'absolute', top: '4px', right: '4px', width: '22px', height: '22px', borderRadius: '50%',
  background: 'rgba(0,0,0,0.6)', border: '2px solid rgba(255,255,255,0.8)', color: '#fff', cursor: 'pointer',
  fontSize: '0.7rem', display: 'flex', alignItems: 'center', justifyContent: 'center', opacity: 0, transition: 'opacity 150ms' }
const tipsPanel = { width: '230px', flexShrink: 0, background: 'linear-gradient(135deg, var(--surface-2), var(--surface-3))',
  border: '2px solid var(--border)', borderRadius: '12px', padding: '18px', display: 'flex', flexDirection: 'column', gap: '16px' }
const tipsHdr = { color: 'var(--text-subtle)', fontSize: '0.7rem', fontWeight: 800, textTransform: 'uppercase',
  letterSpacing: '0.1em', margin: 0 }

const REGISTER_CSS = `
  * { box-sizing: border-box; }
  @keyframes check-circle-in { from { stroke-dashoffset: 160; opacity: 0; } to { stroke-dashoffset: 0; opacity: 1; } }
  @keyframes check-path-in { from { stroke-dashoffset: 50; opacity: 0; } to { stroke-dashoffset: 0; opacity: 1; } }
  @keyframes success-fade-in { from { opacity: 0; transform: translateY(20px) scale(0.95); } to { opacity: 1; transform: translateY(0) scale(1); } }
  @keyframes slide-in-up { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: translateY(0); } }
  @keyframes type-card-in { from { opacity: 0; transform: translateY(12px) scale(0.96); } to { opacity: 1; transform: translateY(0) scale(1); } }
  @keyframes bounce-in { 0% { transform: scale(0.3); opacity: 0; } 50% { opacity: 1; } 70% { transform: scale(1.05); } 100% { transform: scale(1); } }
  @keyframes webcam-appear { from { opacity: 0; transform: scale(0.95); } to { opacity: 1; transform: scale(1); } }
  .drop-zone-active { border-color: #3d7a2e !important; background: rgba(61,122,46,0.08) !important; }
  .thumb-wrap:hover .thumb-remove { opacity: 1 !important; }
  .tab-btn:active { transform: scale(0.97) !important; }
  .type-card:hover { transform: translateY(-2px); }
  .ph-btn { transition: all 180ms cubic-bezier(0.34, 1.56, 0.64, 1) !important; }
  .ph-btn:hover:not(:disabled) { transform: translateY(-2px) scale(1.01) !important; }
  .ph-btn:active:not(:disabled) { transform: translateY(1px) scale(0.97) !important; }
  input:focus, select:focus, textarea:focus {
    outline: none !important;
    box-shadow: inset 4px 4px 10px var(--neu-dark), inset -4px -4px 10px var(--neu-light), 0 0 0 3px var(--accent-ring) !important;
  }
  [data-theme='dark'] select, .dark select { color-scheme: dark; background-color: var(--surface) !important; }
  [data-theme='dark'] input[type="date"], .dark input[type="date"] { color-scheme: dark; }
`


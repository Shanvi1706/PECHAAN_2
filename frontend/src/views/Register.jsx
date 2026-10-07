import { useState, useRef, useCallback, useEffect, useMemo } from 'react'
import WebcamCapture from '../components/WebcamCapture.jsx'
import { CardRaised, Button3D, BtnTxt, Text3D, NeuInput } from '../components/Neumorph.jsx'

let _uid = 0
const uid = () => ++_uid

// Factory roles offered at registration — mirrored exactly in PersonsList.jsx's
// edit modal and DataLog.jsx's Role filter, so the three stay in sync.
export const FACTORY_ROLES = [
  'Worker', 'Laborer', 'Supervisor', 'Manager', 'Technician',
  'Operator', 'Security Guard', 'Visitor', 'Other',
]

const EMPTY_PERSON = { name: '', phone: '', email: '', notes: '', role: '' }

export default function Register({ onPersonCreated }) {
  const [step, setStep] = useState(0) // 0: details, 1: photos, 2: success
  const [personData, setPersonData] = useState(EMPTY_PERSON)
  const [createdPerson, setCreatedPerson] = useState(null)
  const [acceptedCount, setAcceptedCount] = useState(0)
  const [error, setError] = useState('')

  const handleStep0Done = (data) => { setPersonData(data); setStep(1) }
  const handleSaved = (person, count) => { setCreatedPerson(person); setAcceptedCount(count); setStep(2) }
  const handleReset = () => { setStep(0); setPersonData(EMPTY_PERSON); setCreatedPerson(null); setAcceptedCount(0); setError('') }

  return (
    <>
      <style>{REGISTER_CSS}</style>
      <div style={{ maxWidth: '600px', margin: '0 auto', padding: '40px 24px 60px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0', marginBottom: '40px' }}>
          <StepDot n={1} active={step >= 0} label="Details" />
          <Connector on={step >= 1} />
          <StepDot n={2} active={step >= 1} label="Face Photos" />
        </div>

        {step === 0 && <Step0 onNext={handleStep0Done} />}
        {step === 1 && <Step1 personData={personData} onSaved={handleSaved} onBack={() => setStep(0)} />}
        {step === 2 && <SuccessState person={createdPerson} acceptedCount={acceptedCount} onRegisterAnother={handleReset} onViewPersons={onPersonCreated} />}
      </div>
    </>
  )
}

function Connector({ on }) {
  return <div style={{ flex: 1, height: '3px', maxWidth: '80px', background: on ? 'linear-gradient(90deg, var(--accent-strong), var(--accent))' : 'var(--border)', transition: 'background 0.4s', borderRadius: '2px' }} />
}

function StepDot({ n, active, label }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '8px' }}>
      <div style={{ width: '40px', height: '40px', borderRadius: '50%', background: active ? 'linear-gradient(135deg, var(--accent-strong), var(--accent))' : 'var(--surface-3)', border: `2px solid ${active ? 'var(--accent)' : 'var(--border)'}`, color: active ? '#fff' : 'var(--text-subtle)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '0.9rem', boxShadow: active ? '0 0 0 6px var(--accent-soft)' : 'none' }}>{n}</div>
      <span style={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.08em', color: active ? 'var(--accent)' : 'var(--text-subtle)', textTransform: 'uppercase' }}>{label}</span>
    </div>
  )
}

/* Step 0 — Basic Details */
function Step0({ onNext }) {
  const [f, setF] = useState(EMPTY_PERSON)
  // 'Other' needs its own text box, shown only when selected — the select
  // itself stores that typed value once chosen, not the literal word 'Other'.
  const [roleIsOther, setRoleIsOther] = useState(false)
  const [err, setErr] = useState('')

  const set = (k) => (e) => setF(prev => ({ ...prev, [k]: e.target.value }))

  const handleRoleSelect = (e) => {
    const v = e.target.value
    if (v === 'Other') {
      setRoleIsOther(true)
      setF(prev => ({ ...prev, role: '' }))
    } else {
      setRoleIsOther(false)
      setF(prev => ({ ...prev, role: v }))
    }
  }

  const validate = () => {
    if (!f.name.trim() || f.name.trim().length < 2) return 'Name must be at least 2 characters'
    if (!/^[A-Za-z .'-]+$/.test(f.name.trim())) return 'Name contains invalid characters'
    if (f.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email)) return 'Invalid email format'
    return ''
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    const v = validate()
    if (v) { setErr(v); return }
    setErr('')
    onNext(f)
  }

  return (
    <div style={{ animation: 'slide-in-up 0.5s ease-out' }}>
      <Text3D as="h2" style={{ fontSize: '1.5rem', marginBottom: '8px' }}>Register Person</Text3D>
      <p style={{ color: 'var(--text-muted)', marginBottom: '24px' }}>Enter basic details. Face photos are optional — can be added later.</p>

      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        <Field label="Full Name *">
          <input value={f.name} onChange={set('name')} placeholder="e.g. John Doe" autoFocus style={inputStyle} />
        </Field>

        <Field label="Role">
          <select value={roleIsOther ? 'Other' : f.role} onChange={handleRoleSelect} style={inputStyle}>
            <option value="">Select a role (optional)</option>
            {FACTORY_ROLES.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          {roleIsOther && (
            <input value={f.role} onChange={set('role')} placeholder="Type the role"
              autoFocus style={{ ...inputStyle, marginTop: '8px' }} />
          )}
        </Field>

        <Field label="Phone">
          <input value={f.phone} onChange={set('phone')} placeholder="optional" style={inputStyle} />
        </Field>

        <Field label="Email">
          <input value={f.email} onChange={set('email')} placeholder="optional" type="email" style={inputStyle} />
        </Field>

        <Field label="Notes">
          <textarea value={f.notes} onChange={set('notes')} placeholder="optional" style={{ ...inputStyle, minHeight: '80px', resize: 'vertical', fontFamily: 'inherit' }} />
        </Field>

        {err && <ErrorBox msg={err} />}

        <div style={{ display: 'flex', gap: '12px', marginTop: '8px' }}>
          <Button3D onClick={handleSubmit} style={{ flex: 1 }}><BtnTxt>Continue →</BtnTxt></Button3D>
        </div>
      </form>
    </div>
  )
}

/* Step 1 — Face Photos */
function Step1({ personData, onSaved, onBack }) {
  const inputRef = useRef(null)
  const [tab, setTab] = useState('upload')
  const [files, setFiles] = useState([])
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState(0)
  const [uploadResult, setUploadResult] = useState(null)
  const [error, setError] = useState('')
  const createdRef = useRef(null)

  const addFiles = raw => {
    const valid = Array.from(raw).filter(f => f.type.startsWith('image/'))
    setFiles(prev => [...prev, ...valid.map(f => ({ id: uid(), file: f, preview: URL.createObjectURL(f), status: null, reason: null }))])
  }
  const addCaptured = file => setFiles(prev => [...prev, { id: uid(), file, preview: URL.createObjectURL(file), status: null, reason: null }])
  const removeFile = id => setFiles(prev => { const rem = prev.find(f => f.id === id); if (rem) URL.revokeObjectURL(rem.preview); return prev.filter(f => f.id !== id) })

  const ensurePerson = async () => {
    if (createdRef.current) return createdRef.current
    const r = await fetch('/persons', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(personData) })
    if (!r.ok) { const msg = await r.json().catch(() => ({})); throw new Error(msg.detail || `Failed (${r.status})`) }
    const person = await r.json()
    createdRef.current = person
    return person
  }

  const handleSaveWithoutPhoto = async () => {
    setBusy(true); setError('')
    try {
      const person = await ensurePerson()
      onSaved(person, 0)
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
      const rejMap = {}; result.reasons.forEach(({ filename, reason }) => { rejMap[filename] = reason })
      setFiles(prev => prev.map(f => ({ ...f, status: rejMap[f.file.name] ? 'rejected' : 'accepted', reason: rejMap[f.file.name] || null })))
      if (result.accepted >= 1) onSaved(person, result.accepted)
    } catch (e) { clearInterval(iv); setProgress(0); setError(e.message) } finally { setBusy(false) }
  }

  const canUpload = files.length > 0 && !busy
  const webcamCount = files.filter(f => f.file.name.startsWith('webcam_')).length

  return (
    <div style={{ display: 'flex', gap: '28px', alignItems: 'flex-start', animation: 'slide-in-up 0.5s ease-out' }}>
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '20px' }}>
        <div>
          <h2 style={{ fontSize: '1.3rem', fontWeight: 700, marginBottom: '6px' }}>Face Registration — <span style={{ background: 'linear-gradient(135deg,var(--accent-strong),var(--accent))', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent', backgroundClip: 'text' }}>{personData?.name}</span></h2>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>Add photos, webcam captures, or skip — face can be added later.</p>
        </div>

        <div style={{ display: 'flex', gap: '4px', background: 'var(--surface-2)', borderRadius: '8px', padding: '4px' }}>
          {['upload', 'webcam'].map(t => <button key={t} onClick={() => setTab(t)} style={{ flex: 1, padding: '8px', borderRadius: '6px', border: 'none', cursor: 'pointer', fontSize: '0.8rem', fontWeight: 600, background: tab === t ? 'var(--surface)' : 'transparent', color: tab === t ? 'var(--text)' : 'var(--text-muted)', boxShadow: tab === t ? '0 1px 4px rgba(0,0,0,0.08)' : 'none' }}>{t.charAt(0).toUpperCase() + t.slice(1)}</button>)}
        </div>

        {tab === 'upload' && (
          <div onDrop={e => { e.preventDefault(); addFiles(e.dataTransfer.files) }} onDragOver={e => e.preventDefault()} onClick={() => inputRef.current?.click()} style={{ border: '2px dashed var(--border)', borderRadius: '10px', padding: '30px', textAlign: 'center', cursor: 'pointer', background: 'var(--surface-2)' }}>
            <input ref={inputRef} type="file" accept="image/*" multiple style={{ display: 'none' }} onChange={e => { addFiles(e.target.files); e.target.value = '' }} />
            <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', fontWeight: 600 }}>Drop photos here or click to browse</p>
            <p style={{ color: 'var(--border-strong)', fontSize: '0.75rem', marginTop: '4px' }}>JPG / PNG · Multiple files allowed</p>
          </div>
        )}

        {tab === 'webcam' && <WebcamCapture onCapture={addCaptured} captureCount={webcamCount} />}

        {files.length > 0 && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(80px, 1fr))', gap: '8px' }}>
            {files.map(f => (
              <div key={f.id} style={{ position: 'relative', aspectRatio: '1', borderRadius: '8px', overflow: 'hidden', border: `1px solid ${f.status === 'accepted' ? 'var(--success)' : f.status === 'rejected' ? 'var(--danger)' : 'var(--border)'}` }}>
                <img src={f.preview} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                {f.status === 'accepted' && <div style={{ position: 'absolute', inset: 0, background: 'rgba(34,197,94,0.15)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><span style={{ fontSize: '1.2rem', color: 'var(--success)', fontWeight: 700 }}>✓</span></div>}
                {f.status === 'rejected' && <div style={{ position: 'absolute', inset: 0, background: 'rgba(239,68,68,0.25)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}><span style={{ fontSize: '1.2rem', color: 'var(--danger)', fontWeight: 700 }}>✕</span></div>}
                {!f.status && <button onClick={e => { e.stopPropagation(); removeFile(f.id) }} style={{ position: 'absolute', top: '3px', right: '3px', width: '20px', height: '20px', borderRadius: '50%', background: 'rgba(0,0,0,0.5)', border: 'none', color: '#fff', fontSize: '0.7rem', cursor: 'pointer' }}>✕</button>}
              </div>
            ))}
          </div>
        )}

        {busy && progress > 0 && <div style={{ height: '4px', background: 'var(--border)', borderRadius: '2px', overflow: 'hidden' }}><div style={{ height: '100%', background: 'var(--accent)', borderRadius: '2px', width: `${progress}%`, transition: 'width 0.18s ease' }} /></div>}
        {uploadResult && <div style={{ padding: '10px', borderRadius: '8px', background: uploadResult.accepted > 0 ? 'var(--info-soft)' : 'var(--danger-soft)', border: `1px solid ${uploadResult.accepted > 0 ? 'var(--accent)' : 'var(--danger)'}`, color: uploadResult.accepted > 0 ? 'var(--accent-strong)' : 'var(--danger)', fontSize: '0.8rem', fontWeight: 600 }}>{uploadResult.accepted} accepted{uploadResult.rejected ? `, ${uploadResult.rejected} rejected` : ''}</div>}
        {error && <ErrorBox msg={error} />}

        <div style={{ display: 'flex', gap: '12px', marginTop: '8px', flexWrap: 'wrap' }}>
          <Button3D onClick={onBack} style={{ ...btnGhost, minWidth: '90px' }}><BtnTxt>← Back</BtnTxt></Button3D>
          <Button3D onClick={handleSaveWithoutPhoto} disabled={busy} style={{ ...btnGhost, opacity: busy ? 0.6 : 1 }}><BtnTxt>Skip & Save</BtnTxt></Button3D>
          {canUpload && <Button3D onClick={handleUpload} style={{ ...btnPrimary, flex: 1 }}><BtnTxt>Upload {files.length} Photo{files.length !== 1 ? 's' : ''}</BtnTxt></Button3D>}
        </div>

        <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: '10px', padding: '12px', marginTop: '16px' }}>
          <p style={{ color: 'var(--accent-strong)', fontSize: '0.72rem', fontWeight: 800, margin: '0 0 5px', textTransform: 'uppercase' }}>Photo optional</p>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.73rem', lineHeight: 1.5, margin: 0 }}>Save now and capture the face later from the directory or live at the gate.</p>
        </div>
      </div>
    </div>
  )
}

function SuccessState({ person, acceptedCount, onRegisterAnother, onViewPersons }) {
  const pending = acceptedCount < 1
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '22px', padding: '52px 24px', textAlign: 'center' }}>
      <svg viewBox="0 0 52 52" style={{ width: '92px', height: '92px' }}>
        <circle cx="26" cy="26" r="24" fill="none" stroke="url(#sg)" strokeWidth="2.5" style={{ strokeDasharray: 160 }} />
        <polyline points="14,27 22,35 38,19" fill="none" stroke="url(#sg)" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
        <defs><linearGradient id="sg" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stopColor="var(--accent-strong)" /><stop offset="100%" stopColor="var(--accent)" /></linearGradient></defs>
      </svg>
      <div>
        <h2 style={{ fontSize: '1.7rem', fontWeight: 700, marginBottom: '8px' }}>Person Registered</h2>
        <p style={{ color: 'var(--text-muted)', marginBottom: '6px' }}><strong>{person?.name}</strong></p>
        {person?.id && <div style={{ display: 'inline-block', marginTop: '8px', fontFamily: 'monospace', fontWeight: 700, fontSize: '0.95rem', color: 'var(--accent-strong)', background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: '8px', padding: '6px 14px' }}>{person.id}</div>}
        <p style={{ color: 'var(--text-muted)', margin: '14px 0 0' }}>
          {pending ? <>Saved <strong style={{ color: 'var(--warning)' }}>without a photo</strong> — add a face later to enable recognition.</> : <>Registered with <strong style={{ color: 'var(--success)' }}>{acceptedCount} face embedding{acceptedCount !== 1 ? 's' : ''}</strong> — recognition is active.</>}
        </p>
      </div>
      <div style={{ display: 'flex', gap: '12px', marginTop: '8px' }}>
        <Button3D onClick={onRegisterAnother}><BtnTxt>Register Another</BtnTxt></Button3D>
        <Button3D onClick={onViewPersons} style={{ ...btnPrimary }}><BtnTxt>View Directory</BtnTxt></Button3D>
      </div>
    </div>
  )
}

/* Shared UI */
function Field({ label, children }) {
  return <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}><label style={{ fontSize: '0.66rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--text-subtle)' }}>{label}</label>{children}</div>
}
function ErrorBox({ msg }) { return <div style={{ padding: '10px 14px', background: 'var(--danger-soft)', border: '1.5px solid var(--danger)', borderRadius: '8px', color: 'var(--danger)', fontSize: '0.82rem', fontWeight: 600 }}>{msg}</div> }

const inputStyle = { width: '100%', padding: '10px 12px', borderRadius: '8px', border: '1.5px solid var(--border)', background: 'var(--surface)', color: 'var(--text)', fontSize: '0.88rem', fontWeight: 600, fontFamily: 'inherit', outline: 'none', transition: 'border-color 0.2s, box-shadow 0.2s' }
const btnPrimary = { background: 'linear-gradient(135deg, var(--accent-strong), var(--accent))', color: '#fff', border: 'none' }
const btnGhost = { background: 'var(--surface-2)', color: 'var(--text-muted)', border: '1px solid var(--border)' }

const REGISTER_CSS = `
@keyframes slide-in-up { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: translateY(0); } }
@keyframes check-circle-in { from { stroke-dashoffset: 160; } to { stroke-dashoffset: 0; } }
`
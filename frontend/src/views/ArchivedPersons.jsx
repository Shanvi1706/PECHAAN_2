import { useState, useEffect } from 'react'
import { createPortal } from 'react-dom'
import LoadingSplash from '../components/LoadingSplash.jsx'
import { Text3D, ErrorState, CardRaised } from '../components/Neumorph.jsx'
import { Undo2, Trash2, X, Archive, Search } from 'lucide-react'

function nameColor(n) {
  let h = 0
  for (let i = 0; i < n.length; i++) h = (h * 31 + n.charCodeAt(i)) & 0xffff
  return `hsl(${h % 360},45%,48%)`
}
function initials(n) {
  return n.trim().split(/\s+/).map(w => w[0] || '').join('').slice(0, 2).toUpperCase()
}
function deptOf(p) {
  // Industrial Personnel show their Trade; Non-Industrial Personnel have no
  // Trade, so fall back to Designation (stored on `appointment`).
  if (p.person_type === 'civilian') return [p.group_hq, p.personnel_class, p.trade || p.appointment].filter(Boolean).join(' \u00b7 ')
  if (p.person_type === 'vip') return p.vip_category || ''
  if (p.person_type === 'suspect') return [p.threat_level, p.suspect_reason].filter(Boolean).join(' \u00b7 ')
  return [p.arm_service, p.unit].filter(Boolean).join(' \u00b7 ')
}
function numberOf(p) {
  if (p.person_type === 'civilian') return p.personal_number || ''
  if (p.person_type === 'vip') return p.vip_number || ''
  if (p.person_type === 'suspect') return p.suspect_number || ''
  return p.regimental_number || ''
}

function Overlay({ children, onClose }) {
  return createPortal(
    <div onClick={e => e.target === e.currentTarget && onClose?.()}
      style={{ position: 'fixed', inset: 0, zIndex: 200, background: 'var(--overlay)', backdropFilter: 'blur(12px) saturate(140%)', WebkitBackdropFilter: 'blur(12px) saturate(140%)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '24px', animation: 'modal-bg-in 0.22s ease both' }}>
      <div className="glass-panel" style={{
        padding: '32px 28px',
        width: '100%',
        maxWidth: '420px',
        animation: 'modal-content-in 0.28s cubic-bezier(0.34, 1.56, 0.64, 1) both',
        borderTop: '2px solid var(--danger)',
      }}>
        {children}
      </div>
    </div>, document.body)
}

function ArchivedCard({ person, onRestore, onDelete }) {
  return (
    <CardRaised className="glass-lift" style={{ padding: '20px',
      display: 'flex', flexDirection: 'column', gap: '14px' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: '14px' }}>
        <div style={{ width: '48px', height: '48px', borderRadius: '50%', background: nameColor(person.name), flexShrink: 0,
          display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '0.85rem', fontWeight: 700, color: '#fff',
          boxShadow: '0 2px 8px rgba(0,0,0,0.25)', filter: 'grayscale(0.2)' }}>{initials(person.name)}</div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '7px', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '0.95rem', fontWeight: 700, color: 'var(--text)' }}>{person.name}</span>
            <span className="badge-pill" style={{ fontSize: '0.58rem',
              display: 'inline-flex', alignItems: 'center', gap: 3,
              background: 'var(--warning-soft)', color: 'var(--warning)',
              border: '1px solid color-mix(in srgb, var(--warning) 40%, transparent)',
              textTransform: 'uppercase' }}>
              <Archive size={10} strokeWidth={2.5} /> Archived
            </span>
          </div>
          {person.pehchaan_id && (
            <div style={{ fontFamily: 'monospace', fontSize: '0.68rem', fontWeight: 700, color: 'var(--warning)', marginTop: '3px',
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{person.pehchaan_id}</div>
          )}
          {deptOf(person) && <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '2px' }}>{deptOf(person)}</div>}
        </div>
      </div>
      <div style={{ display: 'flex', gap: '5px', flexWrap: 'wrap' }}>
        {numberOf(person) && <span style={chip}>{numberOf(person)}</span>}
        <span style={chip}>{person.embedding_count} photo{person.embedding_count !== 1 ? 's' : ''}</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <button className="arch-action-btn" onClick={() => onRestore(person)} style={actionBtn('var(--success)')}>
          <Undo2 size={14} strokeWidth={2} /> Restore
        </button>
        <button className="arch-action-btn" onClick={() => onDelete(person)} style={actionBtn('var(--danger)')}>
          <Trash2 size={14} strokeWidth={2} /> Delete Recording
        </button>
      </div>
    </CardRaised>
  )
}

export default function ArchivedPersons() {
  const [persons, setPersons] = useState([])
  const [loading, setLoading] = useState(true)
  const [error,   setError]   = useState(null)
  const [search,  setSearch]  = useState('')
  const [delFor,  setDelFor]  = useState(null)
  const [busy,    setBusy]    = useState(false)

  const load = () => {
    setLoading(true)
    setError(null)
    fetch('/persons?archived=true')
      .then(r => { if (!r.ok) throw new Error('Failed to load archived personnel'); return r.json() })
      .then(d => { setPersons(Array.isArray(d) ? d : []); setLoading(false) })
      .catch(e => { setError(e.message); setLoading(false) })
  }
  useEffect(() => { load() }, [])

  const restore = async (p) => {
    await fetch(`/persons/${p.id}/unarchive`, { method: 'POST' })
    setPersons(prev => prev.filter(x => x.id !== p.id))
  }
  const confirmDelete = async () => {
    if (!delFor) return
    setBusy(true)
    try {
      await fetch(`/persons/${delFor.id}`, { method: 'DELETE' })
      setPersons(prev => prev.filter(x => x.id !== delFor.id))
      setDelFor(null)
    } finally { setBusy(false) }
  }

  const s = search.toLowerCase()
  const filtered = persons.filter(p => !s ||
    [p.name, p.pehchaan_id, p.regimental_number, p.personal_number].filter(Boolean)
      .some(v => String(v).toLowerCase().includes(s)))

  return (
    <div style={{ padding: '32px', maxWidth: '1280px', margin: '0 auto' }}>
      <style>{`
        @keyframes modal-bg-in { from { opacity: 0; } to { opacity: 1; } }
        @keyframes modal-content-in { from { opacity: 0; transform: scale(0.88) translateY(16px); } to { opacity: 1; transform: scale(1) translateY(0); } }
        .arch-action-btn {
          display: inline-flex !important;
          align-items: center !important;
          gap: 6px !important;
          justify-content: center !important;
        }
        .arch-action-btn:hover { transform: translateY(-2px); border-color: color-mix(in srgb, var(--accent) 40%, transparent) !important; }
        .arch-action-btn:active { transform: translateY(0) scale(0.99); }
      `}</style>

      <div style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'space-between', marginBottom: '14px', flexWrap: 'wrap', gap: '12px' }}>
        <div>
          <Text3D as="h1" style={{ fontSize: '1.2rem', letterSpacing: '0.08em', margin: 0, display: 'block' }}>ARCHIVED PERSONNEL</Text3D>
          {!loading && !error && <p style={{ color: 'var(--text-subtle)', fontSize: '0.78rem', margin: '5px 0 0' }}>{persons.length} archived</p>}
        </div>
        <div style={{ position: 'relative', flex: '1 1 200px', maxWidth: '230px' }}>
          <Search size={14} strokeWidth={1.5} style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-subtle)' }} />
          <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search archived…"
            className="neu-input" style={{ width: '100%', fontSize: '0.83rem', paddingLeft: '32px' }} />
        </div>
      </div>

      <div className="glass-inset" style={{ background: 'var(--warning-soft)', border: '1px solid color-mix(in srgb, var(--warning) 45%, transparent)', padding: '12px 16px',
        marginBottom: '24px', fontSize: '0.8rem', color: 'var(--warning)', lineHeight: 1.5 }}>
        <Archive size={14} strokeWidth={1.5} style={{ marginRight: 6, verticalAlign: 'middle' }} />
        Archived personnel are <b>still recognised</b> on camera and shown with an <b>orange box</b>. Their face data is
        retained. Restore returns them to the active directory; Delete permanently removes the record and embeddings.
      </div>

      {loading ? (
        <LoadingSplash text="Loading Archived..." />
      ) : error ? (
        <ErrorState message={error} onRetry={load} retryLabel="Retry" />
      ) : filtered.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '80px 24px', color: 'var(--text-subtle)', fontSize: '0.9rem' }}>
          {search ? 'No archived personnel match the search' : 'No archived personnel'}
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))', gap: '16px' }}>
          {filtered.map(p => <ArchivedCard key={p.id} person={p} onRestore={restore} onDelete={setDelFor} />)}
        </div>
      )}

      {delFor && (
        <Overlay onClose={() => !busy && setDelFor(null)}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', alignItems: 'center', textAlign: 'center' }}>
            <div style={{ width: '52px', height: '52px', borderRadius: '50%',
              background: 'var(--danger-soft)',
              display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--danger)',
            }}>
              <Trash2 size={22} strokeWidth={1.5} />
            </div>
            <div>
              <div style={{ fontSize: '0.72rem', fontWeight: 800, letterSpacing: '0.1em',
                textTransform: 'uppercase', color: 'var(--danger)', marginBottom: '8px' }}>
                Delete this recording permanently?
              </div>
              <div style={{ fontSize: '0.85rem', color: 'var(--text-muted)', lineHeight: 1.5 }}>
                Permanently delete <b style={{ color: 'var(--text)' }}>{delFor.name}</b>?
                <br />All face embeddings and detection logs will be removed. This cannot be undone.
              </div>
            </div>
            <div style={{ display: 'flex', gap: '10px', width: '100%' }}>
              <button className="arch-action-btn" onClick={() => setDelFor(null)} disabled={busy}
                style={{ ...actionBtn('var(--text-muted)'), flex: 1, color: 'var(--btn-label)' }}>
                <X size={14} strokeWidth={2} /> Cancel
              </button>
              <button className="arch-action-btn" onClick={confirmDelete} disabled={busy}
                style={{ ...actionBtn('var(--danger)'), flex: 2 }}>
                {busy ? <><span style={{ display: 'inline-block', width: 12, height: 12, border: '2px solid rgba(255,255,255,0.3)', borderTopColor: '#fff', borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} /> Deleting…</> : <><Trash2 size={14} strokeWidth={2} /> Yes, Delete</>}
              </button>
            </div>
          </div>
        </Overlay>
      )}
    </div>
  )
}

const chip = { fontSize: '0.65rem', fontWeight: 600, padding: '3px 10px', borderRadius: '9999px',
  background: 'var(--surface-2)',
  color: 'var(--text-subtle)',
  border: '1px solid var(--glass-border)' }

const actionBtn = (accentColor) => ({
  width: '100%',
  padding: '11px 18px',
  borderRadius: '999px',
  cursor: 'pointer',
  fontSize: '0.85rem',
  fontWeight: 700,
  fontFamily: 'inherit',
  border: `1px solid color-mix(in srgb, ${accentColor} 35%, transparent)`,
  background: 'var(--surface-2)',
  color: accentColor,
  textAlign: 'center',
  transition: 'all 180ms cubic-bezier(0.34, 1.56, 0.64, 1)',
})

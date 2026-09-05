import { useState, useMemo } from 'react'
import { GUIDE_SECTIONS } from '../data/guideContent.js'
import { CardRaised, Button3D, BtnTxt, Text3D } from '../components/Neumorph.jsx'

function highlight(text, query) {
  if (!query) return text
  const escaped = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const parts = text.split(new RegExp(`(${escaped})`, 'gi'))
  return parts.map((part, i) =>
    part.toLowerCase() === query.toLowerCase()
      ? <mark key={i} style={{ background: 'rgba(61,122,46,0.25)', color: 'inherit', borderRadius: '2px', padding: '0 1px' }}>{part}</mark>
      : part
  )
}

function GuideSection({ section, lang, query, defaultOpen }) {
  const [open, setOpen] = useState(defaultOpen)
  const text = section.content[lang] || section.content.en
  const titleText = (section.title[lang] || section.title.en)

  return (
    <div className="card-raised" style={{ overflow: 'hidden', padding: 0 }}>
      {/* Section header */}
      <button
        onClick={() => setOpen(o => !o)}
        style={{
          width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '14px 18px', cursor: 'pointer',
          background: open ? 'linear-gradient(135deg, var(--accent-soft), transparent)' : 'transparent',
          border: 'none', borderBottom: open ? '1px solid var(--border)' : 'none',
          color: 'var(--text)', fontFamily: 'inherit', textAlign: 'left',
          transition: 'background 0.2s',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <span style={{ fontSize: '1.2rem' }}>{section.icon}</span>
          <span style={{ fontSize: '0.92rem', fontWeight: 700 }}>
            {query ? highlight(titleText, query) : titleText}
          </span>
        </div>
        <span style={{
          fontSize: '0.8rem', color: 'var(--text-subtle)',
          transform: open ? 'rotate(90deg)' : 'none',
          transition: 'transform 0.2s ease', display: 'inline-block',
        }}>▶</span>
      </button>

      {/* Section body */}
      {open && (
        <div style={{ padding: '16px 20px' }}>
          <pre style={{
            fontFamily: 'inherit', fontSize: '0.83rem', lineHeight: 1.75,
            color: 'var(--text-subtle)', whiteSpace: 'pre-wrap', wordBreak: 'break-word', margin: 0,
          }}>
            {query ? highlight(text, query) : text}
          </pre>
        </div>
      )}
    </div>
  )
}

export default function UserGuide() {
  const [lang, setLang] = useState('en')
  const [query, setQuery] = useState('')

  const filtered = useMemo(() => {
    if (!query.trim()) return GUIDE_SECTIONS
    const q = query.toLowerCase()
    return GUIDE_SECTIONS.filter(s => {
      const title = (s.title.en + ' ' + s.title.hi).toLowerCase()
      const body = ((s.content.en || '') + ' ' + (s.content.hi || '')).toLowerCase()
      return title.includes(q) || body.includes(q)
    })
  }, [query])

  const hasQuery = query.trim().length > 0

  return (
    <div style={{
      padding: '32px', maxWidth: '900px', margin: '0 auto',
      minHeight: '100%',
    }}>
      <style>{`
        @keyframes guide-in { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }
        .guide-chip { transition: background 0.18s, border-color 0.18s, color 0.18s; cursor: pointer; font-family: inherit; }
        .guide-chip:hover { border-color: var(--accent-ring) !important; background: var(--accent-soft) !important; color: var(--sidebar-text-active) !important; }
      `}</style>

      {/* Page header */}
      <div style={{ marginBottom: '28px', animation: 'guide-in 0.4s ease both' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
          <div style={{
            width: '36px', height: '36px', borderRadius: '10px',
            background: 'linear-gradient(135deg, var(--accent-strong), var(--accent))',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: '1.1rem', flexShrink: 0,
          }}>📖</div>
          <div>
            <h1 style={{ fontSize: '1.3rem', fontWeight: 800, letterSpacing: '0.06em', color: 'var(--text)', margin: 0, textTransform: 'uppercase' }}>
              User Guide
            </h1>
            <p style={{ color: 'var(--text-subtle)', fontSize: '0.78rem', margin: '3px 0 0', fontWeight: 500 }}>
              Complete reference for all features, exports, data retention, and troubleshooting
            </p>
          </div>
          {/* Language toggle */}
          <div style={{ marginLeft: 'auto', display: 'flex', border: '1px solid var(--border)', borderRadius: '8px', overflow: 'hidden' }}>
            {['en', 'hi'].map(l => (
              <button key={l} className="guide-chip"
                onClick={() => setLang(l)}
                style={{
                  padding: '6px 14px', fontSize: '0.75rem', fontWeight: 700,
                  border: 'none', outline: 'none',
                  background: lang === l ? 'var(--accent-soft)' : 'transparent',
                  color: lang === l ? 'var(--sidebar-text-active)' : 'var(--text-subtle)',
                  borderRight: l === 'en' ? '1px solid var(--border)' : 'none',
                }}>
                {l === 'en' ? 'English' : 'हिंदी'}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Search bar */}
      <div style={{
        position: 'relative', marginBottom: '24px',
        animation: 'guide-in 0.4s ease 0.05s both',
      }}>
        <span style={{
          position: 'absolute', left: '14px', top: '50%', transform: 'translateY(-50%)',
          fontSize: '1rem', color: 'var(--text-subtle)', pointerEvents: 'none',
        }}>🔍</span>
        <input
          type="text"
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder={lang === 'hi' ? 'खोजें... जैसे "attendance", "export", "camera"' : 'Search anything… e.g. "attendance", "export", "delete data"'}
          style={{
            width: '100%', padding: '12px 40px 12px 42px',
            borderRadius: '10px', border: '1.5px solid var(--border)',
            background: 'var(--surface)', color: 'var(--text)',
            fontSize: '0.9rem', fontFamily: 'inherit', outline: 'none',
            transition: 'border-color 0.2s, box-shadow 0.2s',
          }}
          onFocus={e => { e.target.style.borderColor = 'var(--accent-ring)'; e.target.style.boxShadow = '0 0 0 3px rgba(61,122,46,0.12)' }}
          onBlur={e => { e.target.style.borderColor = 'var(--border)'; e.target.style.boxShadow = 'none' }}
        />
        {query && (
          <button
            onClick={() => setQuery('')}
            style={{
              position: 'absolute', right: '12px', top: '50%', transform: 'translateY(-50%)',
              background: 'none', border: 'none', color: 'var(--text-subtle)',
              cursor: 'pointer', fontSize: '1rem', lineHeight: 1,
            }}>✕</button>
        )}
      </div>

      {/* Quick jump chips */}
      {!hasQuery && (
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '20px', animation: 'guide-in 0.4s ease 0.1s both' }}>
          {GUIDE_SECTIONS.map(s => (
            <button key={s.id} className="guide-chip"
              onClick={() => { document.getElementById(`guide-${s.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}
              style={{
                padding: '5px 12px', fontSize: '0.75rem', fontWeight: 600,
                borderRadius: '999px', border: '1px solid var(--border)',
                background: 'var(--surface-2)', color: 'var(--text-subtle)',
              }}>
              {s.icon} {s.title[lang] || s.title.en}
            </button>
          ))}
        </div>
      )}

      {/* Search results count */}
      {hasQuery && (
        <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', marginBottom: '12px' }}>
          {filtered.length === 0
            ? (lang === 'hi' ? 'कोई परिणाम नहीं मिला' : 'No results found')
            : (lang === 'hi' ? `${filtered.length} अनुभाग मिले` : `${filtered.length} section${filtered.length !== 1 ? 's' : ''} found`)}
        </div>
      )}

      {/* Sections */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', animation: 'guide-in 0.4s ease 0.15s both' }}>
        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '60px 24px', color: 'var(--text-subtle)', fontSize: '0.88rem' }}>
            {lang === 'hi' ? `"${query}" के लिए कोई परिणाम नहीं` : `No results for "${query}"`}
          </div>
        ) : (
          filtered.map((section, i) => (
            <div key={section.id} id={`guide-${section.id}`} style={{ scrollMarginTop: '16px' }}>
              <GuideSection
                section={section}
                lang={lang}
                query={hasQuery ? query : ''}
                defaultOpen={hasQuery || i === 0}
              />
            </div>
          ))
        )}
      </div>

      {/* Footer */}
      {!hasQuery && (
        <div style={{
          marginTop: '32px', padding: '16px 20px', borderRadius: '10px',
          background: 'var(--surface-2)', border: '1px solid var(--border)',
          fontSize: '0.78rem', color: 'var(--text-subtle)', lineHeight: 1.6,
          animation: 'guide-in 0.4s ease 0.2s both',
        }}>
          {lang === 'hi'
            ? '💡 सुझाव: किसी भी समस्या के लिए पहले समस्या निवारण अनुभाग देखें। अगर समस्या बनी रहती है, तो सिस्टम प्रशासक से संपर्क करें।'
            : '💡 Tip: For any issue, check the Troubleshooting section first. If the problem persists, contact your system administrator.'}
        </div>
      )}
    </div>
  )
}


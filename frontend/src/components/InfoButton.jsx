import { useState, useEffect } from 'react'
import { Info } from 'lucide-react'
import { NeuModal } from './Neumorph.jsx'
import { INFO_CONTENT } from '../data/infoContent.js'

/* Floating (i) button, fixed top-right of the page content. One per page,
   wired once from App.jsx's <main> wrapper rather than duplicated into
   every view. Renders nothing if `pageKey` has no registered content —
   never shows a button that would open an empty panel. */
export default function InfoButton({ pageKey, top = 16, side = 'right' }) {
  const [open, setOpen] = useState(false)
  const [lang, setLang] = useState('en')
  const entry = INFO_CONTENT[pageKey]

  // ESC closes — NeuModal itself has no key handling, only backdrop-click.
  useEffect(() => {
    if (!open) return
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  // Reset to English each time the panel opens, matching UserGuide's own
  // per-visit default rather than persisting a global language choice.
  useEffect(() => { if (open) setLang('en') }, [open])

  if (!entry) return null

  const title = entry.title[lang] || entry.title.en
  const body = entry.content[lang] || entry.content.en

  return (
    <>
      <button
        onClick={() => setOpen(true)}
        title="About this page"
        aria-label="About this page"
        className="glass-panel info-btn-float"
        style={{
          // Absolute against <main> (the nearest `position: relative`
          // ancestor, see App.jsx) rather than fixed against the
          // viewport — <main> itself never scrolls (only its inner
          // content div does), so this still stays put while scrolling,
          // but a `left` placement then naturally starts right at the
          // sidebar's edge regardless of whether it's expanded or
          // collapsed, instead of needing to hardcode its width.
          position: 'absolute', top, zIndex: 30,
          ...(side === 'left' ? { left: 16 } : { right: 16 }),
          width: 34, height: 34, borderRadius: '50%',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          border: 'none', cursor: 'pointer', color: 'var(--accent)',
          padding: 0,
        }}
      >
        <Info size={17} />
      </button>

      {open && (
        <NeuModal onClose={() => setOpen(false)} maxWidth="640px" height="min(80vh, 720px)">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 14, flexWrap: 'wrap', flexShrink: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
              <span style={{
                width: 30, height: 30, borderRadius: 9, flexShrink: 0,
                background: 'linear-gradient(135deg, var(--accent-strong), var(--accent))',
                display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#fff',
              }}>
                <Info size={16} />
              </span>
              <span style={{ fontSize: '1rem', fontWeight: 800, color: 'var(--text)' }}>{title}</span>
            </div>
            <div style={{ display: 'flex', border: '1px solid var(--border)', borderRadius: '8px', overflow: 'hidden', flexShrink: 0 }}>
              {['en', 'hi'].map(l => (
                <button key={l} className="guide-chip"
                  onClick={() => setLang(l)}
                  style={{
                    padding: '5px 12px', fontSize: '0.72rem', fontWeight: 700,
                    border: 'none', outline: 'none', fontFamily: 'inherit',
                    background: lang === l ? 'var(--accent-soft)' : 'transparent',
                    color: lang === l ? 'var(--sidebar-text-active)' : 'var(--text-subtle)',
                    borderRight: l === 'en' ? '1px solid var(--border)' : 'none',
                    cursor: 'pointer',
                  }}>
                  {l === 'en' ? 'English' : 'हिंदी'}
                </button>
              ))}
            </div>
          </div>
          <div style={{ flex: 1, minHeight: 0, overflowY: 'auto' }}>
            <pre style={{
              fontFamily: 'inherit', fontSize: '0.85rem', lineHeight: 1.75,
              color: 'var(--text-subtle)', whiteSpace: 'pre-wrap', wordBreak: 'break-word', margin: 0,
            }}>
              {body}
            </pre>
          </div>
        </NeuModal>
      )}
    </>
  )
}

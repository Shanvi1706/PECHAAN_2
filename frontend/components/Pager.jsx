import { Button3D, BtnTxt } from './Neumorph.jsx'

export default function Pager({ page, pageCount, onPrev, onNext, style }) {
  if (!pageCount || pageCount <= 1) return null

  return (
    <div style={{
      padding: '14px 8px 2px',
      display: 'flex',
      alignItems: 'center',
      gap: '12px',
      justifyContent: 'center',
      ...style,
    }}>
      <Button3D disabled={page <= 1} onClick={onPrev}>
        <BtnTxt>‹ Prev</BtnTxt>
      </Button3D>
      <span style={{
        color: 'var(--text-muted)',
        fontSize: '0.82rem',
        minWidth: '110px',
        textAlign: 'center',
        fontWeight: 700,
        letterSpacing: '0.3px',
      }}>
        Page {page} / {pageCount}
      </span>
      <Button3D disabled={page >= pageCount} onClick={onNext}>
        <BtnTxt>Next ›</BtnTxt>
      </Button3D>
    </div>
  )
}

export default function LoadingSplash({ text = "Loading..." }) {
  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      padding: '48px',
      gap: '24px',
      width: '100%',
      height: '100%',
      minHeight: '300px',
      animation: 'fadeIn 0.4s ease both',
    }}>
      {/* PCH Emblem */}
      <div style={{
        width: '50px',
        height: '48px',
        borderRadius: '12px',
        background: 'linear-gradient(135deg, var(--accent-strong), var(--accent-strong))',
        boxShadow: '0 4px 16px rgba(0,0,0,0.4), inset 0 1px 0 rgba(255,255,255,0.12)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontFamily: "'Rajdhani', sans-serif",
        fontWeight: 700,
        fontSize: '0.9rem',
        letterSpacing: '0.06em',
        color: '#cfe0c4',
        textShadow: '0 1px 2px rgba(0,0,0,0.5)',
        animation: 'bounce 2s ease-in-out infinite',
      }}>
        PCH
      </div>

      {/* Loading bar */}
      <div style={{
        width: '160px',
        height: '3px',
        borderRadius: '2px',
        background: 'var(--border)',
        overflow: 'hidden',
      }}>
        <div style={{
          height: '100%',
          width: '40%',
          borderRadius: '2px',
          background: 'linear-gradient(90deg, var(--accent-strong), var(--accent))',
          animation: 'spin 1.2s ease-in-out infinite',
          transformOrigin: 'left',
        }} />
      </div>

      <div style={{
        fontFamily: "'Rajdhani', sans-serif",
        fontSize: '0.75rem',
        fontWeight: 600,
        color: 'var(--text-muted)',
        letterSpacing: '0.2em',
        textTransform: 'uppercase',
      }}>
        {text}
      </div>
    </div>
  )
}

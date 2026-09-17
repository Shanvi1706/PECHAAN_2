import logoMark from '../assets/logo-mark.png'
import pachaan from '../assets/pachaan.svg'

/* PECHAAN 2.0 boot splash — Liquid Glass. A frosted card floats over the
   ambient gradient the app already paints, with a macOS-style squircle mark. */
export default function SplashScreen() {
  return (
    <>
      <style>{`
        @keyframes splash-out {
          0% { opacity: 1; visibility: visible; }
          95% { opacity: 0.04; }
          100% { opacity: 0; visibility: hidden; pointer-events: none; }
        }
        @keyframes splash-ring { to { transform: rotate(360deg); } }
        @keyframes splash-rise { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: translateY(0); } }
        @keyframes splash-float { 0%,100% { transform: translateY(0); } 50% { transform: translateY(-6px); } }
        @keyframes splash-orb { 0%,100% { transform: translate(0,0) scale(1); } 50% { transform: translate(24px,-18px) scale(1.12); } }
        .splash-pachaan { filter: brightness(0) saturate(100%); opacity: 0.55; }
        :root:not([data-theme='light']) .splash-pachaan { filter: brightness(0) invert(1); opacity: 0.72; }
      `}</style>

      <div
        aria-hidden="true"
        style={{
          position: 'fixed', inset: 0, zIndex: 9999,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          background:
            'radial-gradient(900px 600px at 82% -8%, rgba(34,211,238,0.20), transparent 60%),' +
            'radial-gradient(760px 520px at -8% 108%, rgba(139,92,246,0.18), transparent 60%),' +
            'linear-gradient(180deg, var(--bg) 0%, var(--bg-deep) 100%)',
          animation: 'splash-out 0.6s cubic-bezier(0.87,0,0.13,1) 3.0s both',
          willChange: 'opacity, visibility', overflow: 'hidden',
        }}
      >
        {/* soft drifting vibrancy orbs */}
        <div style={{ position: 'absolute', width: 340, height: 340, borderRadius: '50%', top: '12%', left: '14%', background: 'radial-gradient(circle, rgba(34,211,238,0.35), transparent 70%)', filter: 'blur(40px)', animation: 'splash-orb 9s ease-in-out infinite' }} />
        <div style={{ position: 'absolute', width: 300, height: 300, borderRadius: '50%', bottom: '10%', right: '12%', background: 'radial-gradient(circle, rgba(139,92,246,0.30), transparent 70%)', filter: 'blur(44px)', animation: 'splash-orb 11s ease-in-out infinite reverse' }} />

        {/* frosted glass card */}
        <div className="glass-panel" style={{
          position: 'relative',
          padding: '44px 52px 40px',
          display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '18px',
          borderRadius: 'var(--radius-xl)',
          animation: 'splash-rise 0.55s cubic-bezier(0.16,1,0.3,1) both',
          maxWidth: '90vw',
        }}>
          <div className="app-icon-squircle" style={{
            width: 88, height: 88,
            animation: 'splash-float 3s ease-in-out infinite',
          }}>
            <img src={logoMark} alt="" draggable="false" style={{ width: 66, height: 66, objectFit: 'contain', filter: 'drop-shadow(0 2px 6px rgba(0,0,0,0.25))' }} />
          </div>

          <img src={pachaan} alt="PECHAAN 2.0" className="splash-pachaan" draggable="false"
            style={{ maxWidth: '260px', width: '70%', animation: 'splash-rise 0.55s ease 0.15s both' }} />

          <div style={{
            fontSize: '0.62rem', fontWeight: 700, letterSpacing: '0.28em',
            textTransform: 'uppercase', color: 'var(--text-subtle)',
            display: 'flex', alignItems: 'center', gap: '10px',
            animation: 'splash-rise 0.5s ease 0.3s both',
          }}>
            <span style={{
              width: 16, height: 16, borderRadius: '50%',
              border: '2px solid var(--accent-ring)', borderTopColor: 'var(--accent)',
              animation: 'splash-ring 0.9s linear infinite',
            }} />
            Initializing secure system
          </div>

          <p style={{
            margin: 0, fontSize: '0.8rem', color: 'var(--text-muted)', textAlign: 'center',
            maxWidth: 320, lineHeight: 1.5, fontWeight: 500,
            animation: 'splash-rise 0.5s ease 0.45s both',
          }}>
            Offline worker attendance, activity &amp; productivity intelligence — powered by CyberJoar AI
          </p>
        </div>
      </div>
    </>
  )
}

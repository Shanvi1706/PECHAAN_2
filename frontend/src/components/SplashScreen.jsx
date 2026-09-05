import logo from '../assets/logo.png'
import pachaan from '../assets/pachaan.svg'

export default function SplashScreen() {
  return (
    <>
      <style>{`
        @keyframes splash-out {
          0% { opacity: 1; visibility: visible; }
          95% { opacity: 0.05; }
          100% { opacity: 0; visibility: hidden; pointer-events: none; }
        }
        @keyframes ring-rotate {
          to { transform: rotate(360deg); }
        }
        @keyframes fade-in-up {
          from { opacity: 0; transform: translateY(16px); }
          to { opacity: 1; transform: translateY(0); }
        }
        @keyframes float {
          0%, 100% { transform: translateY(0); }
          50% { transform: translateY(-6px); }
        }
        @keyframes glow-pulse {
          0%, 100% { filter: drop-shadow(0 0 8px rgba(126,184,90,0.3)); }
          50% { filter: drop-shadow(0 0 16px rgba(126,184,90,0.6)); }
        }
        .splash-pachaan {
          filter: brightness(0) invert(0.88);
          opacity: 0.9;
        }
      `}</style>

      <div
        aria-hidden="true"
        style={{
          position: 'fixed',
          inset: 0,
          zIndex: 9999,
          background: '#4a4e46',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          gap: '0',
          animation: 'splash-out 0.6s cubic-bezier(0.87, 0, 0.13, 1) 4.0s both',
          willChange: 'opacity, visibility',
          overflow: 'hidden',
        }}
      >
        {/* Grid background */}
        <div style={{
          position: 'absolute',
          inset: 0,
          backgroundImage: `
            linear-gradient(rgba(126,184,90,0.06) 1px, transparent 1px),
            linear-gradient(90deg, rgba(126,184,90,0.06) 1px, transparent 1px)
          `,
          backgroundSize: '40px 40px',
          pointerEvents: 'none',
        }} />

        {/* Company Logo — big, at top */}
        <div style={{
          animation: 'float 3s ease-in-out infinite, glow-pulse 2s ease-in-out infinite',
          marginBottom: '28px',
          zIndex: 1,
        }}>
          <img
            src={logo}
            alt="CyberJoar AI"
            draggable="false"
            style={{
              maxWidth: '320px',
              width: '100%',
              userSelect: 'none',
              WebkitUserDrag: 'none',
              animation: 'fade-in-up 0.6s ease both',
            }}
          />
        </div>

        {/* Rotating spinner ring */}
        <div style={{
          width: '64px',
          height: '64px',
          borderRadius: '50%',
          border: '3px dashed rgba(212,170,80,0.35)',
          animation: 'ring-rotate 2.5s linear infinite',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          marginBottom: '24px',
          zIndex: 1,
        }}>
          <div style={{
            width: '10px',
            height: '10px',
            borderRadius: '50%',
            background: 'var(--accent)',
            boxShadow: '0 0 16px rgba(126,184,90,0.6)',
          }} />
        </div>

        {/* PEHCHAAN SVG */}
        <div style={{
          marginBottom: '16px',
          zIndex: 1,
        }}>
          <img
            src={pachaan}
            alt="PEHCHAAN"
            className="splash-pachaan"
            draggable="false"
            style={{
              maxWidth: '360px',
              width: '100%',
              userSelect: 'none',
              WebkitUserDrag: 'none',
              animation: 'fade-in-up 0.6s ease 0.3s both',
            }}
          />
        </div>

        {/* Subtitle */}
        <div style={{
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: '0.6rem',
          fontWeight: 500,
          color: 'rgba(212,170,80,0.8)',
          letterSpacing: '0.3em',
          textTransform: 'uppercase',
          animation: 'fade-in-up 0.5s ease 0.6s both',
          zIndex: 1,
        }}>
          SECURE SYSTEM INITIALIZING...
        </div>

        {/* Tagline */}
        <p style={{
          fontSize: '0.8rem',
          color: 'rgba(220,232,212,0.55)',
          textAlign: 'center',
          maxWidth: '400px',
          padding: '0 20px',
          lineHeight: 1.5,
          fontWeight: 500,
          letterSpacing: '0.02em',
          fontFamily: "'Rajdhani', sans-serif",
          animation: 'fade-in-up 0.5s ease 0.8s both',
          margin: '12px 0 0',
          zIndex: 1,
        }}>
          Intelligent Face Recognition — Powered by CyberJoar AI
        </p>

        {/* Bottom accent */}
        <div style={{
          position: 'absolute',
          bottom: '24px',
          width: '120px',
          height: '2px',
          background: 'linear-gradient(90deg, transparent, rgba(212,170,80,0.4), transparent)',
          animation: 'fade-in-up 0.5s ease 1.0s both',
        }} />
      </div>
    </>
  )
}

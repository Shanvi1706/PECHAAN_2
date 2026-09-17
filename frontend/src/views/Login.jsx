import { useState, useEffect } from 'react'
import { Button3D, BtnTxt, NeuInput } from '../components/Neumorph.jsx'
import { Lock, User, LogIn, ScanFace, Cpu, ShieldAlert, Network, Terminal } from 'lucide-react'
import { useTheme } from '../theme.jsx'
import NeuralNetworkBg from '../components/NeuralNetworkBg.jsx'
import logo from '../assets/logo.png'
import pachaan from '../assets/pachaan.svg'

export default function Login({ onLogin }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const { isDark } = useTheme()
  // Same JS-driven responsive convention App.jsx already uses (this
  // codebase has no CSS media queries) — the two-column tactical layout
  // otherwise squeezes both sides unreadably narrow below ~768px.
  const [stacked, setStacked] = useState(() => window.innerWidth < 768)
  useEffect(() => {
    const onResize = () => setStacked(window.innerWidth < 768)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // Cyan/teal "AI console" glow — brighter neon in dark mode, a deeper
  // readable teal in light mode so the HUD accents don't wash out on ivory.
  const glowRgb = isDark ? '0,240,255' : '0,135,160'
  const glow2Rgb = isDark ? '0,255,170' : '13,148,136'

  // Background gradient, card glass tuning, and HUD-tag borders stay
  // bespoke here (deliberately distinct "tactical console" art direction
  // from the rest of the app's chrome, already branching on `isDark`) —
  // but text/muted-text/error colors already have theme tokens, so those
  // reuse `var(--text)`/`var(--text-muted)`/`var(--danger)` instead of a
  // second, independently-drifting copy of the same values.
  const palette = isDark ? {
    pageBg: 'radial-gradient(circle at 50% 40%, #0c1524 0%, #04080e 100%)',
    cardBg: 'rgba(10, 18, 30, 0.7)',
    cardShadow: '0 25px 50px -12px rgba(0, 0, 0, 0.7), inset 0 1px 1px rgba(255,255,255,0.05)',
    text: 'var(--text)',
    textMuted: 'var(--text-muted)',
    hudTagBorder: 'rgba(255,255,255,0.1)',
    inputBg: 'rgba(4, 8, 14, 0.6)',
    inputText: '#fff',
    errBorder: 'var(--danger)',
    errBg: 'var(--danger-soft)',
    errText: 'var(--danger)',
  } : {
    pageBg: 'radial-gradient(circle at 50% 40%, #ffffff 0%, #e4edf0 100%)',
    cardBg: 'rgba(255, 255, 255, 0.7)',
    cardShadow: '0 25px 50px -12px rgba(15, 40, 50, 0.18), inset 0 1px 1px rgba(255,255,255,0.6)',
    text: 'var(--text)',
    textMuted: 'var(--text-muted)',
    hudTagBorder: 'rgba(11,22,32,0.12)',
    inputBg: 'rgba(255,255,255,0.9)',
    inputText: '#0b1620',
    errBorder: 'var(--danger)',
    errBg: 'var(--danger-soft)',
    errText: 'var(--danger)',
  }

  const handleLogin = async (e) => {
    e.preventDefault()
    let role = null
    if (username === 'cyberjoar' && password === 'cyberjoar') role = 'superadmin'
    else if (username === 'admin' && password === 'admin') role = 'admin'

    if (!role) {
      setError('SECURITY VIOLATION: INVALID OPERATOR CREDENTIALS')
      return
    }

    try {
      const r = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      })
      if (r.ok) {
        const { token } = await r.json()
        localStorage.setItem('pehchan_token', token)
      }
    } catch { /* backend token is only needed for the SuperAdmin config action */ }

    onLogin(role)
  }

  return (
    <div style={{
      minHeight: '100vh',
      overflow: 'hidden',
      background: palette.pageBg,
      fontFamily: "'Rajdhani', sans-serif",
      position: 'relative',
      '--login-glow-rgb': glowRgb,
      '--login-glow2-rgb': glow2Rgb,
    }}>
      {/* Shared full-screen AI backdrop — one continuous scene behind everything */}
      <NeuralNetworkBg colorRgb={glowRgb} style={{ position: 'fixed' }} />
      <div className="ai-matrix-grid" style={{ position: 'fixed' }} />

      {/* Single-page content row — no divider, no per-side background.
          Stacks vertically below ~768px so neither side gets squeezed. */}
      <div style={{
        display: 'flex',
        flexDirection: stacked ? 'column' : 'row',
        minHeight: '100vh',
        position: 'relative',
        zIndex: 1,
        overflowY: stacked ? 'auto' : 'visible',
      }}>

      {/* LEFT: Tactical AI Analytics Interface */}
      <div style={{
        flex: stacked ? 'none' : 1.3,
        position: 'relative',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '40px',
        padding: stacked ? '64px 20px 32px' : '40px',
      }}>
        {/* Floating abstract target nodes — purely decorative corner
            flourishes; hidden when stacked so they can't overlap the
            centered logo/tagline on a narrow, short viewport. */}
        {!stacked && <div className="login-enter terminal-mono" style={{
          position: 'absolute', top: '15%', left: '10%',
          border: `1px dashed rgba(var(--login-glow-rgb), 0.2)`, padding: '8px',
          color: `rgba(var(--login-glow-rgb), 0.5)`, fontSize: '0.7rem',
          animationDelay: '0.5s',
        }}>
          [NODE_LOC: 45.92.81]
        </div>}
        {!stacked && <div className="login-enter terminal-mono" style={{
          position: 'absolute', bottom: '15%', right: '10%',
          border: `1px dashed rgba(var(--login-glow-rgb), 0.2)`, padding: '8px',
          color: `rgba(var(--login-glow-rgb), 0.5)`, fontSize: '0.7rem',
          animationDelay: '0.6s',
        }}>
          [SYS_STAT: SECURE]
        </div>}

        {/* Tech header status metrics */}
        <div className="login-enter" style={{
          position: 'absolute', top: '32px', left: '40px', right: '40px',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center', zIndex: 5,
          width: 'calc(100% - 80px)', animationDelay: '0.05s',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: `rgb(var(--login-glow-rgb))`, fontSize: '0.85rem', fontWeight: 600, letterSpacing: '0.12em' }}>
            <div className="pulse-node" />
            <span>LOCAL BIO-ENGINE: ACTIVE</span>
          </div>
          <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: '8px', color: palette.errText, border: `1px solid ${palette.errBorder}55`, padding: '3px 8px', borderRadius: '4px', fontSize: '0.75rem', fontWeight: 700 }} className="terminal-mono">
            <Network size={12} /> AIR-GAPPED ENVIRONMENT
          </div>
        </div>

        {/* Logo + wordmark, no frame — just floating over the animated backdrop */}
        <div className="login-enter" style={{
          position: 'relative', zIndex: 4,
          display: 'flex', flexDirection: 'column', alignItems: 'center',
          animationDelay: '0.15s',
        }}>
          {/* Primary logo */}
          <img
            src={logo}
            alt="CyberJoar AI"
            draggable="false"
            style={{
              maxWidth: '280px',
              width: '100%',
              filter: `drop-shadow(0 0 25px rgba(var(--login-glow-rgb), 0.35))`,
              userSelect: 'none',
              marginBottom: '24px',
              zIndex: 2,
            }}
          />

          {/* Core product title mark */}
          <div style={{ position: 'relative', width: '100%', display: 'flex', justifyContent: 'center' }}>
            <img
              src={pachaan}
              alt="PEHCHAAN"
              draggable="false"
              style={{
                maxWidth: '420px',
                width: '100%',
                userSelect: 'none',
                filter: isDark
                  ? `brightness(0) invert(1) drop-shadow(0 0 15px rgba(var(--login-glow-rgb), 0.6))`
                  : `drop-shadow(0 0 10px rgba(var(--login-glow-rgb), 0.35))`,
                zIndex: 2,
              }}
            />
          </div>
        </div>

        {/* Live functional capability sub-row */}
        <div className="login-enter" style={{
          display: 'flex', gap: '32px', zIndex: 4,
          color: palette.textMuted, fontSize: '0.8rem', letterSpacing: '0.15em', fontWeight: 600,
          animationDelay: '0.3s',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: `rgb(var(--login-glow2-rgb))` }}>
            <ScanFace size={16} /> <span>OFFLINE FACE RECOGNITION</span>
          </div>
          <div style={{ width: '1px', background: palette.hudTagBorder }} />
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: `rgb(var(--login-glow-rgb))` }}>
            <Cpu size={16} /> <span>REAL-TIME ATTENDANCE LOGISTICS</span>
          </div>
        </div>

        {/* Bold tagline */}
        <div className="login-enter" style={{
          fontSize: '1.25rem',
          fontWeight: 600,
          color: palette.text,
          letterSpacing: '0.2em',
          textAlign: 'center',
          zIndex: 4,
          maxWidth: '520px',
          lineHeight: 1.6,
          textTransform: 'uppercase',
          borderTop: `1px solid rgba(var(--login-glow-rgb), 0.25)`,
          paddingTop: '20px',
          textShadow: `0 0 10px rgba(var(--login-glow-rgb), 0.2)`,
          animationDelay: '0.42s',
        }}>
          EVERY WORKER, RECOGNISED. <br />
          <span style={{ color: `rgb(var(--login-glow2-rgb))`, filter: `drop-shadow(0 0 5px rgba(var(--login-glow2-rgb), 0.3))` }}>EVERY SHIFT, ACCOUNTED FOR.</span>
          <span className="login-cursor-blink" />
        </div>
      </div>

      {/* RIGHT: Admin Operations Portal */}
      <div style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '40px',
        position: 'relative',
      }}>
        {/* Secure form boundary wrapper */}
        <div className="login-enter login-card" style={{
          padding: '48px 40px',
          width: '100%',
          maxWidth: '450px',
          background: palette.cardBg,
          backdropFilter: 'blur(20px)',
          position: 'relative',
          overflow: 'hidden',
          animationDelay: '0.2s',
        }}>
          {/* Top accent bar */}
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: '3px', background: `linear-gradient(90deg, rgb(var(--login-glow-rgb)), rgb(var(--login-glow2-rgb)))` }} />

          {/* Form header block */}
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: '16px', marginBottom: '32px' }}>
            <div className="login-icon-badge" style={{
              width: 48, height: 48,
              background: `rgba(var(--login-glow-rgb), 0.08)`, color: `rgb(var(--login-glow-rgb))`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              border: `1px solid rgba(var(--login-glow-rgb), 0.3)`,
              flexShrink: 0,
            }}>
              <Terminal size={22} />
            </div>
            <div>
              <h2 className="login-text-3d" style={{
                fontSize: '1.6rem',
                margin: 0,
                fontWeight: 800,
                textTransform: 'uppercase',
                letterSpacing: '0.08em',
              }}>
                GATEWAY CONTROL
              </h2>
              <div style={{ fontSize: '0.78rem', color: `rgb(var(--login-glow2-rgb))`, letterSpacing: '0.12em', marginTop: '2px', fontWeight: 600 }} className="terminal-mono">
                SECURE OPERATOR AUTHENTICATION<span className="login-cursor-blink" />
              </div>
            </div>
          </div>

          <form onSubmit={handleLogin} style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
            {/* Input: operator designation */}
            <div>
              <label style={{
                fontSize: '0.75rem',
                fontWeight: 600,
                color: palette.textMuted,
                textTransform: 'uppercase',
                letterSpacing: '0.12em',
                marginBottom: '10px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}>
                <User size={14} color={`rgb(var(--login-glow-rgb))`} />
                OPERATOR ID CONFIG
              </label>
              <NeuInput
                type="text"
                value={username}
                onChange={e => setUsername(e.target.value)}
                placeholder="Enter core identifier..."
                autoFocus
                className="login-input"
                style={{
                  width: '100%',
                  background: palette.inputBg,
                  color: palette.inputText,
                  padding: '13px 16px',
                  fontSize: '0.95rem',
                }}
              />
            </div>

            {/* Input: cryptographic access key */}
            <div>
              <label style={{
                fontSize: '0.75rem',
                fontWeight: 600,
                color: palette.textMuted,
                textTransform: 'uppercase',
                letterSpacing: '0.12em',
                marginBottom: '10px',
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
              }}>
                <Lock size={14} color={`rgb(var(--login-glow-rgb))`} />
                SECURITY MATRIX PASSPHRASE
              </label>
              <NeuInput
                type="password"
                value={password}
                onChange={e => setPassword(e.target.value)}
                placeholder="Enter authorization cipher..."
                className="login-input"
                style={{
                  width: '100%',
                  background: palette.inputBg,
                  color: palette.inputText,
                  padding: '13px 16px',
                  fontSize: '0.95rem',
                }}
              />
            </div>

            {/* Error message box */}
            {error && (
              <div className="login-glitch-in" style={{
                fontSize: '0.8rem',
                textAlign: 'left',
                padding: '12px 16px',
                borderRadius: '12px',
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
                border: `1px solid ${palette.errBorder}`,
                background: palette.errBg,
                color: palette.errText,
                fontWeight: 600,
                letterSpacing: '0.05em',
              }} className="terminal-mono">
                <ShieldAlert size={18} style={{ flexShrink: 0 }} />
                <span>{error}</span>
              </div>
            )}

            {/* Action submit control button */}
            <Button3D fullWidth type="submit" className="login-shimmer-btn login-btn" style={{
              marginTop: '8px',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '12px',
              justifyContent: 'center',
              padding: '16px',
              background: `linear-gradient(90deg, rgba(var(--login-glow-rgb), 0.15), rgba(var(--login-glow2-rgb), 0.15))`,
              border: `1px solid rgb(var(--login-glow-rgb))`,
              boxShadow: `0 0 20px rgba(var(--login-glow-rgb), 0.2)`,
              color: `rgb(var(--login-glow-rgb))`,
              cursor: 'pointer',
            }}>
              <LogIn size={18} />
              <BtnTxt style={{ letterSpacing: '0.15em', fontWeight: 700, fontSize: '0.95rem' }}>INITIALIZE COMMAND LINK</BtnTxt>
            </Button3D>
          </form>
        </div>
      </div>
      </div>
    </div>
  )
}

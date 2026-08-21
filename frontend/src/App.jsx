import { useState, useEffect, useCallback, memo } from 'react'
import logo from './assets/logo.png'
import LiveFeed       from './views/LiveFeed.jsx'
import DataLog        from './views/DataLog.jsx'
import Register       from './views/Register.jsx'
import Login          from './views/Login.jsx'
import AdminDashboard from './views/AdminDashboard.jsx'
import UserGuide      from './views/UserGuide.jsx'
import ActivityDashboard from './views/ActivityDashboard.jsx'
import { useTheme }   from './theme.jsx'
import { PulseDot }   from './components/Neumorph.jsx'

/* ── Navigation structure ─────────────────────────────────────────────────── */
const PUBLIC_ITEMS = [
  { id: 'live',     label: 'Live Feed',   icon: 'live'     },
  { id: 'datalog',  label: 'Data Log',    icon: 'datalog'  },
  { id: 'register', label: 'Register',    icon: 'register' },
]
const ADMIN_ITEMS = [
  { id: 'persons',  label: 'Personnel',     icon: 'persons'  },
  { id: 'archived', label: 'Archived',      icon: 'archived' },
  { id: 'report',   label: 'Attendance',    icon: 'report'   },
  { id: 'premises', label: 'Premises',      icon: 'premises' },
  { id: 'cameras',  label: 'Cameras',       icon: 'cameras'  },
  { id: 'analyze',  label: 'Video Analyze', icon: 'analyze'  },
  { id: 'activity', label: 'Activity',      icon: 'activity' },
]
const SUPERADMIN_ITEMS = [
  { id: 'system', label: 'System Settings', icon: 'system' },
]

const ADMIN_VIEWS    = new Set([...ADMIN_ITEMS, ...SUPERADMIN_ITEMS].map(i => i.id))
const ALL_IDS        = new Set([...PUBLIC_ITEMS, ...ADMIN_ITEMS, ...SUPERADMIN_ITEMS].map(i => i.id).concat('login', 'guide'))
const ADMIN_ITEM_IDS = new Set(ADMIN_ITEMS.map(i => i.id))

function adminPageAllowed(id, role, features) {
  if (role === 'superadmin') return true
  if (!ADMIN_ITEM_IDS.has(id)) return true
  return features[id] !== false
}

function navItemsForRole(role, features) {
  if (role === 'superadmin') return [...PUBLIC_ITEMS, ...ADMIN_ITEMS, ...SUPERADMIN_ITEMS]
  if (role === 'admin') return [...PUBLIC_ITEMS, ...ADMIN_ITEMS.filter(i => features[i.id] !== false)]
  return [...PUBLIC_ITEMS, { id: 'login', label: 'Admin Login', icon: 'login' }]
}

/* ════════════════════════════════════════════════════════════════════════════
   SVG Icon library
   ════════════════════════════════════════════════════════════════════════════ */
function Icon({ name, size = 18 }) {
  const p = {
    width: size, height: size, viewBox: '0 0 24 24', fill: 'none',
    stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round',
  }
  switch (name) {
    case 'live':     return <svg {...p}><path d="M4.9 4.9a10 10 0 0 0 0 14.2M19.1 4.9a10 10 0 0 1 0 14.2M7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4"/><circle cx="12" cy="12" r="2"/></svg>
    case 'datalog':  return <svg {...p}><path d="M3 3v18h18"/><rect x="7" y="11" width="3" height="6"/><rect x="12" y="7" width="3" height="10"/><rect x="17" y="13" width="3" height="4"/></svg>
    case 'register': return <svg {...p}><circle cx="9" cy="8" r="3.5"/><path d="M3 20a6 6 0 0 1 12 0"/><path d="M19 8v6M22 11h-6"/></svg>
    case 'guide':    return <svg {...p}><path d="M4 5a2 2 0 0 1 2-2h12v16H6a2 2 0 0 0-2 2V5z"/><path d="M9 7h6M9 11h4"/></svg>
    case 'persons':  return <svg {...p}><circle cx="9" cy="7" r="3.2"/><path d="M2 20a7 7 0 0 1 14 0"/><path d="M16 3.5a3.2 3.2 0 0 1 0 7M22 20a7 7 0 0 0-5-6.7"/></svg>
    case 'archived': return <svg {...p}><rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v11a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8"/><path d="M10 12h4"/></svg>
    case 'report':   return <svg {...p}><rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4"/><path d="M8 14h.01M12 14h.01M16 14h.01"/></svg>
    case 'premises': return <svg {...p}><path d="M3 21h18M5 21V7l8-4v18M19 21V11l-6-3"/><path d="M9 9v.01M9 13v.01M9 17v.01"/></svg>
    case 'cameras':  return <svg {...p}><path d="M23 7l-7 5 7 5V7z"/><rect x="1" y="5" width="15" height="14" rx="2"/></svg>
    case 'analyze':  return <svg {...p}><rect x="2" y="3" width="20" height="18" rx="2"/><path d="M7 3v18M17 3v18M2 9h5M2 15h5M17 9h5M17 15h5"/></svg>
    case 'activity': return <svg {...p}><path d="M22 12h-4l-3 9L9 3l-3 9H2"/><path d="M22 21H2"/><path d="M12 17V7"/><path d="M8 12h8"/></svg>
    case 'system':   return <svg {...p}><circle cx="12" cy="12" r="3"/><path d="M20 12h2M2 12h2M12 2v2M12 20v2M6.3 6.3l-1.4-1.4M19.1 4.9l-1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4"/></svg>
    case 'login':    return <svg {...p}><path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3"/></svg>
    case 'sun':      return <svg {...p}><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19"/></svg>
    case 'moon':     return <svg {...p}><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>
    case 'logout':   return <svg {...p}><path d="M16 17l5-5-5-5M21 12H9M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/></svg>
    case 'chevron-left':  return <svg {...p}><polyline points="15 18 9 12 15 6"/></svg>
    case 'chevron-right': return <svg {...p}><polyline points="9 18 15 12 9 6"/></svg>
    case 'shield':   return <svg {...p}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
    case 'star':     return <svg {...p}><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>
    case 'menu':     return <svg {...p}><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/></svg>
    default: return null
  }
}

/* ════════════════════════════════════════════════════════════════════════════
   Sidebar subcomponents
   ════════════════════════════════════════════════════════════════════════════ */

const SideLabel = memo(function SideLabel({ text, expanded }) {
  if (!expanded) return <div style={{ height: '1px', background: 'rgba(126,184,90,0.2)', margin: '6px 6px' }} />
  return (
    <div style={{
      padding: '10px 14px 3px',
      fontSize: '0.58rem',
      fontWeight: 700,
      letterSpacing: '0.16em',
      textTransform: 'uppercase',
      color: 'rgba(126,184,90,0.45)',
      userSelect: 'none',
      fontFamily: "'Rajdhani', sans-serif",
    }}>
      {text}
    </div>
  )
})

const NavBtn = memo(function NavBtn({ item, expanded, active, onNavigate }) {
  const cls = ['sidebar-nav-wrapper']
  if (active) cls.push('active')
  if (!expanded) cls.push('collapsed')
  return (
    <div className={cls.join(' ')}>
      <button className="sidebar-nav-btn" onClick={() => onNavigate(item.id)}>
        <span className="nav-icon"><Icon name={item.icon || item.id} size={17} /></span>
        {expanded && <span className="sidebar-nav-txt">{item.label}</span>}
        {active && <span className="sidebar-nav-dot pulse" />}
      </button>
    </div>
  )
})

const SideBtn = memo(function SideBtn({ icon, label, onClick, active, danger, gold, expanded }) {
  const cls = ['sidebar-nav-wrapper']
  const variant = danger ? 'danger' : gold ? 'gold' : null
  if (active) cls.push('active')
  if (!expanded) cls.push('collapsed')
  return (
    <div className={cls.join(' ')} data-variant={variant}>
      <button className="sidebar-nav-btn" onClick={onClick}>
        <span className="nav-icon"><Icon name={icon} size={17} /></span>
        {expanded && <span className="sidebar-nav-txt">{label}</span>}
      </button>
    </div>
  )
})

/* ════════════════════════════════════════════════════════════════════════════
   Main App component
   ════════════════════════════════════════════════════════════════════════════ */
export default function App() {
  const { isDark, toggle } = useTheme()

  const [role,          setRole]          = useState(() => localStorage.getItem('pehchan_role') || 'public')
  const [view,          setView]          = useState(() => { const h = window.location.hash.replace('#', ''); return ALL_IDS.has(h) ? h : 'live' })
  const [online,        setOnline]        = useState(false)
  const [isMobile,      setMobile]        = useState(() => window.innerWidth < 1024)
  const [sidebarOpen,   setSidebarOpen]   = useState(() => window.innerWidth >= 1024)
  const [adminFeatures, setAdminFeatures] = useState({})

  const expanded = sidebarOpen
  const navItems = navItemsForRole(role, adminFeatures)

  useEffect(() => {
    const load = () => { fetch('/api/system/admin-features').then(r => r.ok ? r.json() : null).then(d => d && setAdminFeatures(d)).catch(() => {}) }
    load(); const t = setInterval(load, 10000); return () => clearInterval(t)
  }, [])

  useEffect(() => {
    const onResize = () => { const m = window.innerWidth < 1024; setMobile(m); if (!m && !sidebarOpen) setSidebarOpen(true) }
    window.addEventListener('resize', onResize); return () => window.removeEventListener('resize', onResize)
  }, [sidebarOpen])

  useEffect(() => {
    const onHash = () => { const h = window.location.hash.replace('#', ''); if (ALL_IDS.has(h)) setView(h); else { setView('live'); window.location.hash = 'live' }; if (window.innerWidth < 1024) setSidebarOpen(false) }
    window.addEventListener('hashchange', onHash); return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    const ping = async () => { try { setOnline((await fetch('/health', { signal: AbortSignal.timeout(2500) })).ok) } catch { setOnline(false) } }
    ping(); const id = setInterval(ping, 5000); return () => clearInterval(id)
  }, [])

  useEffect(() => {
    if (role !== 'admin' || !ADMIN_VIEWS.has(view) || adminPageAllowed(view, role, adminFeatures)) return
    const f = ADMIN_ITEMS.find(i => adminFeatures[i.id] !== false)
    window.location.hash = f ? f.id : 'live'
  }, [role, view, adminFeatures])

  const navigate = useCallback((id) => { window.location.hash = id }, [])
  const goLogout = useCallback(() => { setRole('public'); localStorage.removeItem('pehchan_role'); window.location.hash = 'live' }, [])

  const needsAuth      = ADMIN_VIEWS.has(view)
  const showLogin      = view === 'login' || (needsAuth && role === 'public')
  const adminSection   = view === 'system' && role !== 'superadmin' ? 'persons' : view
  const sectionAllowed = adminPageAllowed(adminSection, role, adminFeatures)
  const opsItems       = navItems.filter(i => ['live','datalog','register','login'].includes(i.id))
  const adminItemsList = navItems.filter(i => ADMIN_ITEM_IDS.has(i.id))
  const sysItems       = navItems.filter(i => i.id === 'system')

  return (
    <div style={{ display: 'flex', height: '100vh', overflow: 'hidden', background: 'var(--bg)' }}>

      {isMobile && sidebarOpen && (
        <div onClick={() => setSidebarOpen(false)}
          style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.62)', backdropFilter: 'blur(4px)', zIndex: 40 }} />
      )}

      {/* ═══ SIDEBAR ═══════════════════════════════════════════════ */}
      <aside style={{
        width: expanded ? '230px' : '62px',
        flexShrink: 0,
        background: 'var(--sidebar-bg)',
        display: 'flex', flexDirection: 'column',
        transition: 'width 0.24s cubic-bezier(0.16,1,0.3,1)',
        overflow: 'hidden',
        boxShadow: '3px 0 20px rgba(0,0,0,0.45)',
        zIndex: isMobile ? 50 : 'auto',
        position: 'relative',
        ...(isMobile ? {
          position: 'fixed', top: 0, bottom: 0, left: 0,
          transform: sidebarOpen ? 'translateX(0)' : 'translateX(-100%)',
          transition: 'transform 0.24s cubic-bezier(0.16,1,0.3,1)',
        } : {}),
      }}>
        {/* Vertical line texture */}
        <div style={{
          position: 'absolute',
          top: 0,
          right: 0,
          bottom: 0,
          width: '1px',
          background: 'repeating-linear-gradient(0deg, rgba(126,184,90,0.08), rgba(126,184,90,0.08) 4px, transparent 4px, transparent 8px)',
          pointerEvents: 'none',
        }} />

        {/* India tricolor */}
        <div style={{ height: '3px', background: 'linear-gradient(90deg,#f97316 33.33%,rgba(255,255,255,0.88) 33.33% 66.66%,#138808 66.66%)', flexShrink: 0 }} />

        {/* Brand */}
        <div style={{
          display: 'flex', alignItems: 'center', gap: '11px',
          padding: expanded ? '14px 16px' : '14px 0',
          justifyContent: expanded ? 'flex-start' : 'center',
          minHeight: '60px',
          borderBottom: '1px solid rgba(126,184,90,0.15)',
          flexShrink: 0,
        }}>
          <div className="pch-emblem" style={{ width: '46px', height: '46px' }}>
              <img src={logo} alt="CyberJoar AI" draggable="false" style={{ width: '46px', height: '46px', objectFit: 'contain', userSelect: 'none' }} />
            </div>
          {expanded && (
            <div>
              <div style={{
                fontSize: '0.88rem',
                fontWeight: 700,
                letterSpacing: '0.15em',
                lineHeight: 1,
                fontFamily: "'Rajdhani', sans-serif",
                background: 'linear-gradient(135deg,#7eb85a 0%,#5a9a3e 55%,#3d7a2e 100%)',
                WebkitBackgroundClip: 'text',
                WebkitTextFillColor: 'transparent',
                backgroundClip: 'text',
              }}>
                PEHCHAAN
              </div>
              <div style={{
                fontSize: '0.55rem',
                fontWeight: 600,
                color: 'var(--text-muted)',
                letterSpacing: '0.10em',
                marginTop: '3px',
                fontFamily: "'Rajdhani', sans-serif",
                textTransform: 'uppercase',
              }}>
                CyberJoar AI · Defence
              </div>
            </div>
          )}
        </div>

        {/* Nav */}
        <nav style={{
          flex: 1,
          display: 'flex',
          flexDirection: 'column',
          padding: '8px 6px',
          gap: '4px',
          overflowY: 'auto',
          overflowX: 'hidden',
          scrollbarColor: 'rgba(126,184,90,0.15) transparent',
        }}>
          <SideLabel text="Operations" expanded={expanded} />
          {opsItems.map(item => (
            <NavBtn key={item.id} item={item} expanded={expanded} active={view === item.id || (item.id === 'login' && showLogin)} onNavigate={navigate} />
          ))}
          {role !== 'public' && adminItemsList.length > 0 && <>
            <SideLabel text="Admin" expanded={expanded} />
            {adminItemsList.map(item => <NavBtn key={item.id} item={item} expanded={expanded} active={view === item.id} onNavigate={navigate} />)}
          </>}
          {sysItems.length > 0 && <>
            <SideLabel text="System" expanded={expanded} />
            {sysItems.map(item => <NavBtn key={item.id} item={item} expanded={expanded} active={view === item.id} onNavigate={navigate} />)}
          </>}
        </nav>

        {/* Bottom */}
        <div style={{
          borderTop: '1px solid rgba(126,184,90,0.15)',
          padding: '8px 6px',
          display: 'flex',
          flexDirection: 'column',
          gap: '4px',
          flexShrink: 0,
        }}>
          <SideBtn icon="guide" label="User Guide" onClick={() => navigate('guide')} active={view === 'guide'} expanded={expanded} />
          <SideBtn icon={isDark ? 'sun' : 'moon'} label={isDark ? 'Light Mode' : 'Dark Mode'} onClick={toggle} expanded={expanded} />
          <div style={{ height: '1px', background: 'rgba(126,184,90,0.15)', margin: '4px 0' }} />

          {/* Status + Role */}
          <div className="sidebar-surface-bg" style={{
            display: 'flex', alignItems: 'center',
            justifyContent: expanded ? 'space-between' : 'center',
            padding: expanded ? '7px 14px' : '7px 4px',
            borderRadius: '8px',
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '7px' }}>
              <PulseDot color={online ? 'var(--accent)' : 'var(--danger)'} size={7} pulse={online} />
              {expanded && <span className="sidebar-bottom-text" style={{
                fontSize: '0.68rem',
                fontWeight: 700,
                color: online ? 'var(--accent)' : 'var(--danger)',
                letterSpacing: '0.06em',
                textTransform: 'uppercase',
                fontFamily: "'Rajdhani', sans-serif",
              }}>
                {online ? 'Online' : 'Offline'}
              </span>}
            </div>
            {expanded && role !== 'public' && (
              <span style={{
                display: 'inline-flex', alignItems: 'center', gap: '4px',
                fontSize: '0.58rem', fontWeight: 700,
                letterSpacing: '0.07em', textTransform: 'uppercase',
                padding: '3px 8px', borderRadius: '999px',
                fontFamily: "'Rajdhani', sans-serif",
                background: role === 'superadmin' ? 'var(--gold-soft)' : 'var(--accent-soft)',
                color: role === 'superadmin' ? 'var(--gold)' : 'var(--accent)',
                border: `1px solid ${role === 'superadmin' ? 'color-mix(in srgb, var(--gold) 40%, transparent)' : 'color-mix(in srgb, var(--accent) 30%, transparent)'}`,
              }}>
                {role === 'superadmin' ? <><Icon name="star" size={9} /> Superadmin</> : <><Icon name="shield" size={9} /> Admin</>}
              </span>
            )}
          </div>

          {/* Collapse */}
          {!isMobile && (
            <SideBtn icon={sidebarOpen ? 'chevron-left' : 'chevron-right'} label="Collapse" onClick={() => setSidebarOpen(v => !v)} expanded={expanded} />
          )}

          {role !== 'public' && <SideBtn icon="logout" label="Log out" onClick={goLogout} danger expanded={expanded} />}
        </div>
      </aside>

      {/* ═══ MAIN CONTENT ══════════════════════════════════════════ */}
      <main style={{ flex: 1, overflow: 'hidden', background: 'var(--bg)', display: 'flex', flexDirection: 'column' }}>
        {isMobile && (
          <div style={{
            display: 'flex', alignItems: 'center', gap: '12px',
            padding: '10px 16px', position: 'relative',
        background: 'var(--sidebar-bg)',
            borderBottom: '1px solid rgba(126,184,90,0.15)',
            flexShrink: 0,
            boxShadow: '0 2px 10px rgba(0,0,0,0.32)',
          }}>
            <div style={{
              position: 'absolute', top: 0, left: 0, right: 0, height: '3px',
              background: 'linear-gradient(90deg,#f97316 33.33%,rgba(255,255,255,0.88) 33.33% 66.66%,#138808 66.66%)',
            }} />
            <button onClick={() => setSidebarOpen(true)} style={{
              background: 'rgba(126,184,90,0.12)', border: 'none', borderRadius: '8px',
              padding: '7px', cursor: 'pointer', color: '#7eb85a', display: 'flex',
            }}>
              <Icon name="menu" size={20} />
            </button>
            <div className="pch-emblem" style={{ width: '40px', height: '40px' }}>
              <img src={logo} alt="CyberJoar AI" draggable="false" style={{ width: '34px', height: '34px', objectFit: 'contain', userSelect: 'none' }} />
            </div>
            <span style={{
              fontWeight: 700,
              letterSpacing: '0.15em',
              fontSize: '0.85rem',
              fontFamily: "'Rajdhani', sans-serif",
              background: 'linear-gradient(135deg,#7eb85a,#5a9a3e)',
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              backgroundClip: 'text',
            }}>
              PEHCHAAN
            </span>
          </div>
        )}
        <div style={{ flex: 1, overflowY: ['register','datalog','guide'].includes(view) ? 'auto' : 'hidden', overflowX: 'hidden' }}>
          {view === 'live'     && <LiveFeed role={role} />}
          {view === 'datalog'  && <DataLog role={role} />}
          {view === 'register' && <Register onPersonCreated={() => { window.location.hash = 'persons' }} />}
          {view === 'guide'    && <UserGuide />}
          {view === 'activity' && <ActivityDashboard role={role} />}
          {showLogin && <Login onLogin={nr => { setRole(nr); localStorage.setItem('pehchan_role', nr); window.location.hash = 'persons' }} />}
          {needsAuth && role !== 'public' && sectionAllowed && <AdminDashboard role={role} section={adminSection} />}
        </div>
      </main>
    </div>
  )
}

import { useState, useEffect, useCallback, memo } from 'react'
import {
  Radio, ScrollText, UserPlus, BookOpen, Users, Archive, CalendarCheck,
  Building2, Cctv, FileVideo, Activity as ActivityIcon, SlidersHorizontal,
  LogIn, LogOut, Sun, Moon, ChevronLeft, ChevronRight, ShieldCheck, Star, Menu,
  Cpu, Fingerprint,
} from 'lucide-react'
import logo from './assets/logo.png'
import LiveFeed       from './views/LiveFeed.jsx'
import DataLog        from './views/DataLog.jsx'
import Register       from './views/Register.jsx'
import Login          from './views/Login.jsx'
import AdminDashboard from './views/AdminDashboard.jsx'
import UserGuide      from './views/UserGuide.jsx'
import ActivityDashboard from './views/ActivityDashboard.jsx'
import CheckInOut     from './views/CheckInOut.jsx'
import { useTheme }   from './theme.jsx'
import { PulseDot }   from './components/Neumorph.jsx'
import InfoButton     from './components/InfoButton.jsx'

/* ── Navigation structure ─────────────────────────────────────────────────── */
const PUBLIC_ITEMS = [
  { id: 'live',     label: 'Live Monitoring', icon: 'live'     },
  { id: 'datalog',  label: 'Data Log',        icon: 'datalog'  },
  { id: 'register', label: 'Register',        icon: 'register' },
  { id: 'checkinout', label: 'Check In / Out', icon: 'checkinout' },
]
const ADMIN_ITEMS = [
  { id: 'persons',  label: 'Workers',       icon: 'persons'  },
  { id: 'archived', label: 'Archived',      icon: 'archived' },
  { id: 'report',   label: 'Attendance',    icon: 'report'   },
  { id: 'premises', label: 'Premises',      icon: 'premises' },
  { id: 'cameras',  label: 'Cameras',       icon: 'cameras'  },
  { id: 'analyze',  label: 'Analyse Video', icon: 'analyze'  },
  { id: 'activity', label: 'Activity',      icon: 'activity' },
]
const SUPERADMIN_ITEMS = [
  { id: 'system', label: 'Settings', icon: 'system' },
  { id: 'sysinfo', label: 'System Info', icon: 'sysinfo' },
]

const ADMIN_VIEWS    = new Set([...ADMIN_ITEMS, ...SUPERADMIN_ITEMS].map(i => i.id))
const ALL_IDS        = new Set([...PUBLIC_ITEMS, ...ADMIN_ITEMS, ...SUPERADMIN_ITEMS].map(i => i.id).concat('login', 'guide'))
const ADMIN_ITEM_IDS = new Set(ADMIN_ITEMS.map(i => i.id))
// Admin-gated views with their own dedicated top-level component (not one
// of AdminDashboard's own `section` cases) — rendering AdminDashboard for
// these too left its empty section shell stacked below the real page,
// inflating the scrollable area with a blank block the height of the
// viewport (the "page keeps scrolling into blank space" bug). Daily
// Review used to be its own entry here too — it's now a tab inside
// ActivityDashboard itself, not a separate view.
const STANDALONE_ADMIN_VIEWS = new Set(['activity'])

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
   Icon library — one consistent macOS-style rounded set (lucide-react)
   ════════════════════════════════════════════════════════════════════════════ */
const ICONS = {
  live: Radio,
  datalog: ScrollText,
  register: UserPlus,
  guide: BookOpen,
  persons: Users,
  archived: Archive,
  report: CalendarCheck,
  premises: Building2,
  cameras: Cctv,
  analyze: FileVideo,
  activity: ActivityIcon,
  checkinout: Fingerprint,
  system: SlidersHorizontal,
  sysinfo: Cpu,
  login: LogIn,
  logout: LogOut,
  sun: Sun,
  moon: Moon,
  'chevron-left': ChevronLeft,
  'chevron-right': ChevronRight,
  shield: ShieldCheck,
  star: Star,
  menu: Menu,
}

function Icon({ name, size = 18 }) {
  const Cmp = ICONS[name]
  return Cmp ? <Cmp size={size} strokeWidth={1.8} absoluteStrokeWidth /> : null
}

/* ════════════════════════════════════════════════════════════════════════════
   Sidebar subcomponents
   ════════════════════════════════════════════════════════════════════════════ */

const SideLabel = memo(function SideLabel({ text, expanded }) {
  if (!expanded) return (
    <div style={{ height: '1px', background: 'var(--glass-border)', margin: '8px 10px' }} />
  )
  return (
    <div style={{
      padding: '10px 14px 3px',
      fontSize: '0.58rem',
      fontWeight: 700,
      letterSpacing: '0.16em',
      textTransform: 'uppercase',
      color: 'var(--text-subtle)',
      userSelect: 'none',
      fontFamily: "'Inter', sans-serif",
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
  const goLogout = useCallback(() => {
    const token = localStorage.getItem('pehchan_token')
    if (token) fetch('/api/auth/logout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) }).catch(() => {})
    setRole('public'); localStorage.removeItem('pehchan_role'); localStorage.removeItem('pehchan_token'); window.location.hash = 'live'
  }, [])

  const needsAuth      = ADMIN_VIEWS.has(view)
  const showLogin      = view === 'login' || (needsAuth && role === 'public')
  const adminSection   = ['system', 'sysinfo'].includes(view) && role !== 'superadmin' ? 'persons' : view
  const sectionAllowed = adminPageAllowed(adminSection, role, adminFeatures)
  const opsItems       = navItems.filter(i => ['live','datalog','register','checkinout','login'].includes(i.id))
  const adminItemsList = navItems.filter(i => ADMIN_ITEM_IDS.has(i.id))
  const sysItems       = navItems.filter(i => i.id === 'system')

  return (
    <div style={{ display: 'flex', height: '100vh', overflow: 'hidden' }}>

      {isMobile && sidebarOpen && (
        <div onClick={() => setSidebarOpen(false)}
          style={{ position: 'fixed', inset: 0, background: 'var(--overlay)', backdropFilter: 'blur(4px)', zIndex: 40 }} />
      )}

      {/* ═══ SIDEBAR — floating glass rail ═════════════════════════ */}
      <aside style={{
        width: expanded ? '232px' : '62px',
        flexShrink: 0,
        margin: expanded ? '10px 0 10px 10px' : '10px 0 10px 10px',
        borderRadius: '18px',
        background: 'var(--sidebar-bg)',
        backdropFilter: 'blur(22px) saturate(150%)',
        WebkitBackdropFilter: 'blur(22px) saturate(150%)',
        border: '1px solid var(--glass-border)',
        display: 'flex', flexDirection: 'column',
        transition: 'width 0.24s cubic-bezier(0.16,1,0.3,1), margin 0.24s cubic-bezier(0.16,1,0.3,1)',
        overflow: 'hidden',
        boxShadow: 'var(--shadow)',
        zIndex: isMobile ? 50 : 'auto',
        position: 'relative',
        ...(isMobile ? {
          position: 'fixed', top: 0, bottom: 0, left: 0, margin: 0,
          borderRadius: 0,
          transform: sidebarOpen ? 'translateX(0)' : 'translateX(-100%)',
          transition: 'transform 0.24s cubic-bezier(0.16,1,0.3,1)',
        } : {}),
      }}>
        {/* Top accent hairline */}
        <div style={{
          height: '2px', flexShrink: 0,
          background: 'linear-gradient(90deg, transparent, var(--accent), var(--secondary), transparent)',
          opacity: 0.8,
        }} />

        {/* Brand */}
        <div style={{
          display: 'flex', alignItems: 'center', gap: '11px',
          padding: expanded ? '14px 16px' : '14px 0',
          justifyContent: expanded ? 'flex-start' : 'center',
          minHeight: '60px',
          borderBottom: '1px solid var(--glass-border-soft)',
          flexShrink: 0,
        }}>
          <div className="pch-emblem" style={{ width: '44px', height: '44px' }}>
              <img src={logo} alt="PECHAAN" draggable="false" style={{ width: '40px', height: '40px', objectFit: 'contain', userSelect: 'none' }} />
            </div>
          {expanded && (
            <div>
              <div style={{
                fontSize: '0.92rem',
                fontWeight: 800,
                letterSpacing: '0.08em',
                lineHeight: 1,
                fontFamily: "'Inter', sans-serif",
                background: 'linear-gradient(120deg, var(--accent) 0%, var(--accent-bright) 55%, var(--secondary) 100%)',
                WebkitBackgroundClip: 'text',
                WebkitTextFillColor: 'transparent',
                backgroundClip: 'text',
              }}>
                PECHAAN&thinsp;2.0
              </div>
              <div style={{
                fontSize: '0.54rem',
                fontWeight: 600,
                color: 'var(--text-subtle)',
                letterSpacing: '0.12em',
                marginTop: '4px',
                fontFamily: "'Inter', sans-serif",
                textTransform: 'uppercase',
              }}>
                Factory Intelligence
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
          scrollbarColor: 'var(--border-strong) transparent',
        }}>
          <SideLabel text="Operations" expanded={expanded} />
          {opsItems.map(item => (
            <NavBtn key={item.id} item={item} expanded={expanded} active={view === item.id || (item.id === 'login' && showLogin)} onNavigate={navigate} />
          ))}
          {role !== 'public' && adminItemsList.length > 0 && <>
            <SideLabel text="Management" expanded={expanded} />
            {adminItemsList.map(item => <NavBtn key={item.id} item={item} expanded={expanded} active={view === item.id} onNavigate={navigate} />)}
          </>}
          {sysItems.length > 0 && <>
            <SideLabel text="System" expanded={expanded} />
            {sysItems.map(item => <NavBtn key={item.id} item={item} expanded={expanded} active={view === item.id} onNavigate={navigate} />)}
          </>}
        </nav>

        {/* Bottom */}
        <div style={{
          borderTop: '1px solid var(--glass-border-soft)',
          padding: '8px 6px',
          display: 'flex',
          flexDirection: 'column',
          gap: '4px',
          flexShrink: 0,
        }}>
          <SideBtn icon="guide" label="User Guide" onClick={() => navigate('guide')} active={view === 'guide'} expanded={expanded} />
          <SideBtn icon={isDark ? 'sun' : 'moon'} label={isDark ? 'Light Glass' : 'Dark Glass'} onClick={toggle} expanded={expanded} />
          <div style={{ height: '1px', background: 'var(--glass-border-soft)', margin: '4px 0' }} />

          {/* Status + Role */}
          <div className="sidebar-surface-bg" style={{
            display: 'flex', alignItems: 'center',
            justifyContent: expanded ? 'space-between' : 'center',
            padding: expanded ? '7px 14px' : '7px 4px',
            borderRadius: '10px',
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '7px' }}>
              <PulseDot color={online ? 'var(--success)' : 'var(--danger)'} size={7} pulse={online} />
              {expanded && <span className="sidebar-bottom-text" style={{
                fontSize: '0.68rem',
                fontWeight: 700,
                color: online ? 'var(--success)' : 'var(--danger)',
                letterSpacing: '0.06em',
                textTransform: 'uppercase',
                fontFamily: "'Inter', sans-serif",
              }}>
                {online ? 'Online' : 'Offline'}
              </span>}
            </div>
            {expanded && role !== 'public' && (
              <span className={`badge-pill ${role === 'superadmin' ? 'badge-pill-gold' : 'badge-pill-green'}`}>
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
      <main style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column', minWidth: 0, position: 'relative' }}>
        {isMobile && (
          <div style={{
            display: 'flex', alignItems: 'center', gap: '12px',
            padding: '10px 16px', position: 'relative',
            background: 'var(--sidebar-bg)',
            backdropFilter: 'blur(20px)',
            WebkitBackdropFilter: 'blur(20px)',
            borderBottom: '1px solid var(--glass-border)',
            flexShrink: 0,
          }}>
            <div style={{
              position: 'absolute', top: 0, left: 0, right: 0, height: '2px',
              background: 'linear-gradient(90deg, transparent, var(--accent), var(--secondary), transparent)',
            }} />
            <button onClick={() => setSidebarOpen(true)} style={{
              background: 'var(--surface-2)', border: '1px solid var(--glass-border)', borderRadius: '8px',
              padding: '7px', cursor: 'pointer', color: 'var(--accent)', display: 'flex',
            }}>
              <Icon name="menu" size={20} />
            </button>
            <div className="pch-emblem" style={{ width: '40px', height: '40px' }}>
              <img src={logo} alt="PECHAAN" draggable="false" style={{ width: '32px', height: '32px', objectFit: 'contain', userSelect: 'none' }} />
            </div>
            <span style={{
              fontWeight: 800,
              letterSpacing: '0.08em',
              fontSize: '0.88rem',
              fontFamily: "'Inter', sans-serif",
              background: 'linear-gradient(120deg, var(--accent), var(--secondary))',
              WebkitBackgroundClip: 'text',
              WebkitTextFillColor: 'transparent',
              backgroundClip: 'text',
            }}>
              PECHAAN&thinsp;2.0
            </span>
          </div>
        )}
        {!showLogin && <InfoButton pageKey={needsAuth ? adminSection : view} top={isMobile ? 68 : 16}
          side={['live', 'datalog'].includes(view) ? 'left' : 'right'} />}
        <div style={{ flex: 1, overflowY: ['register','datalog','guide','activity','analyze','checkinout','login'].includes(view) ? 'auto' : 'hidden', overflowX: 'hidden' }}>
          {view === 'live'     && <LiveFeed role={role} />}
          {view === 'datalog'  && <DataLog role={role} />}
          {view === 'register' && <Register onPersonCreated={() => { window.location.hash = 'persons' }} />}
          {view === 'guide'    && <UserGuide />}
          {view === 'activity' && <ActivityDashboard role={role} />}
          {view === 'checkinout' && <CheckInOut role={role} />}
          {showLogin && <Login onLogin={nr => { setRole(nr); localStorage.setItem('pehchan_role', nr); window.location.hash = 'persons' }} />}
          {needsAuth && role !== 'public' && sectionAllowed && !STANDALONE_ADMIN_VIEWS.has(view) && <AdminDashboard role={role} section={adminSection} />}
        </div>
      </main>
    </div>
  )
}

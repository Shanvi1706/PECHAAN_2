import { createPortal } from 'react-dom'
import { Inbox, AlertTriangle } from 'lucide-react'

/* ── Raised Card (pressable) ────────────────────────────────────────────── */
export function RecordingCard({ children, className = '', style = {}, onClick, ...rest }) {
  return (
    <div className={`recording-card ${className}`} style={style}
      onClick={onClick} role={onClick ? 'button' : undefined} tabIndex={onClick ? 0 : undefined}
      {...rest}>
      {children}
    </div>
  )
}

/* ── Raised Card (static) ───────────────────────────────────────────────── */
export function CardRaised({ children, className = '', style = {}, ...rest }) {
  return (
    <div className={`card-raised ${className}`} style={style} {...rest}>
      {children}
    </div>
  )
}

/* ── Sunken Tray ────────────────────────────────────────────────────────── */
export function SunkenTray({ children, className = '', style = {}, ...rest }) {
  return (
    <div className={`recording-tray ${className}`} style={style} {...rest}>
      {children}
    </div>
  )
}

/* ── 3D Button ──────────────────────────────────────────────────────────── */
export function Button3D({
  children, className = '', style = {}, onClick, disabled, title, type = 'button',
  blue, green, gold, danger, active, fullWidth, ...rest
}) {
  const cls = `btn${blue ? ' btn-blue' : ''}${green ? ' btn-green' : ''}${gold ? ' btn-gold' : ''}${danger ? ' btn-danger' : ''} ${className}`
  const extra = {
    ...(fullWidth ? { width: '100%' } : {}),
    ...(active ? {
      boxShadow: 'inset 3px 3px 7px var(--neu-dark), inset -3px -3px 7px var(--neu-light)',
      transform: 'translateY(1px) scale(0.98)',
    } : {}),
    ...style,
  }
  return (
    <button className={cls} style={extra} onClick={onClick}
      disabled={disabled} title={title} type={type} {...rest}>
      {children}
    </button>
  )
}

/* ── Button Text ────────────────────────────────────────────────────────── */
export function BtnTxt({ children, color, className = '', style = {} }) {
  const inline = color ? { color, ...style } : style
  return <span className={`btn-txt ${className}`} style={inline}>{children}</span>
}

/* ── Square Icon+Label Tile ────────────────────────────────────────────── */
export function SquareTile({ icon, label, onClick, active, className = '', style = {} }) {
  return (
    <button className={`btn-sq ${className}`} onClick={onClick} style={{
      ...(active ? {
        boxShadow: 'inset 3px 3px 7px var(--neu-dark), inset -3px -3px 7px var(--neu-light)',
        transform: 'translateY(1px) scale(0.97)',
      } : {}),
      ...style,
    }}>
      {icon && <span style={{ fontSize: '1.6rem', lineHeight: 1 }}>{icon}</span>}
      {label && <BtnTxt style={{ fontSize: '0.65rem' }}>{label}</BtnTxt>}
    </button>
  )
}

/* ── Pulse Dot ──────────────────────────────────────────────────────────── */
export function PulseDot({ color, pulse = true, size = 10, style = {} }) {
  return (
    <span className={`dot${pulse ? ' pulse' : ''}`} style={{
      width: size, height: size, color, background: color,
      ...style,
    }} />
  )
}

/* ── 3D Text ────────────────────────────────────────────────────────────── */
export function Text3D({ children, className = '', style = {}, as: Tag = 'span' }) {
  return <Tag className={`text-3d ${className}`} style={style}>{children}</Tag>
}

export function Text3DWhite({ children, className = '', style = {}, as: Tag = 'span' }) {
  return <Tag className={`text-3d-white ${className}`} style={style}>{children}</Tag>
}

/* ── Neumorph Input ─────────────────────────────────────────────────────── */
export function NeuInput({ className = '', style = {}, ...rest }) {
  return <input className={`neu-input ${className}`} style={style} {...rest} />
}

export function NeuSelect({ className = '', style = {}, children, ...rest }) {
  return (
    <select className={`neu-select ${className}`} style={style} {...rest}>
      {children}
    </select>
  )
}

/* ── Neumorph Toggle ────────────────────────────────────────────────────── */
export function NeuToggle({ checked, onChange, className = '', style = {}, ...rest }) {
  return (
    <label className={`neu-toggle ${className}`} style={style}>
      <input type="checkbox" checked={checked} onChange={onChange} {...rest} />
      <span className="neu-toggle-slider" />
    </label>
  )
}

/* ── Toast (neumorphic) ─────────────────────────────────────────────────── */
export function Toast({ message, type = 'success', onDismiss, duration = 3500 }) {
  const color = type === 'success' ? 'var(--success)' : type === 'error' ? 'var(--danger)' : 'var(--info)'
  return createPortal(
    <div style={{
      position: 'fixed', bottom: '28px', right: '28px', zIndex: 9999,
      display: 'flex', alignItems: 'center', gap: '10px',
      padding: '14px 20px', borderRadius: '8px',
      background: 'var(--surface)', color,
      boxShadow: `7px 7px 14px var(--neu-dark), -7px -7px 14px var(--neu-light), 0 0 0 1.5px ${color}40`,
      fontWeight: 700,
      fontSize: '0.875rem',
      fontFamily: "'Rajdhani', 'Inter', sans-serif",
      textTransform: 'uppercase',
      letterSpacing: '0.04em',
      animation: 'slideInUp 0.3s cubic-bezier(0.34, 1.56, 0.64, 1)',
      maxWidth: '360px', cursor: 'pointer',
    }} onClick={onDismiss}>
      <span style={{ fontSize: '1.1rem' }}>
        {type === 'success' ? '✓' : type === 'error' ? '✕' : 'ℹ'}
      </span>
      <span>{message}</span>
    </div>,
    document.body
  )
}

/* ── macOS Traffic Lights Window Controls ───────────────────────────────── */
export function TrafficLights({ onClose, onMinimize, onMaximize, className = '', style = {} }) {
  return (
    <div className={`traffic-lights ${className}`} style={style}>
      <button
        type="button"
        className="tl-dot tl-close"
        onClick={onClose}
        title="Close"
        aria-label="Close"
      />
      <button
        type="button"
        className="tl-dot tl-min"
        onClick={onMinimize}
        title="Minimize"
        aria-label="Minimize"
      />
      <button
        type="button"
        className="tl-dot tl-max"
        onClick={onMaximize}
        title="Zoom / Expand"
        aria-label="Zoom"
      />
    </div>
  )
}

/* ── macOS Segmented Control ────────────────────────────────────────────── */
export function SegmentedControl({ options = [], value, onChange, className = '', style = {} }) {
  return (
    <div className={`mac-segmented ${className}`} style={style}>
      {options.map((opt) => {
        const optVal = typeof opt === 'object' ? opt.value : opt
        const optLabel = typeof opt === 'object' ? opt.label : opt
        const isSelected = value === optVal
        return (
          <button
            key={optVal}
            type="button"
            className={`mac-segment-btn ${isSelected ? 'active' : ''}`}
            onClick={() => onChange(optVal)}
          >
            {optLabel}
          </button>
        )
      })}
    </div>
  )
}

/* ── Neumorph / Liquid Glass Modal ─────────────────────────────────────── */
/* `height`, when passed, makes this a fixed-size window (same rectangle
   every time regardless of content length) — the traffic-lights header
   stays put and only the space below it is a flex column for the caller
   to scroll internally, instead of the whole panel growing/shrinking to
   fit its content like the default (no-height) mode still does. */
export function NeuModal({ children, title, onClose, onMinimize, onMaximize, maxWidth = '480px', height }) {
  // No real minimize/maximize semantics for a plain info/content window —
  // every traffic light closes it unless a caller deliberately wires its
  // own minimize/maximize behavior.
  const closeAll = onClose
  return createPortal(
    <div onClick={e => e.target === e.currentTarget && onClose?.()} style={{
      position: 'fixed', inset: 0, zIndex: 1000,
      background: 'var(--overlay)', backdropFilter: 'blur(12px) saturate(140%)',
      WebkitBackdropFilter: 'blur(12px) saturate(140%)',
      display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '20px',
      animation: 'fadeIn 0.22s ease',
    }}>
      <div className="glass-panel" style={{
        width: '100%', maxWidth,
        height, maxHeight: '90vh',
        display: height ? 'flex' : 'block',
        flexDirection: 'column',
        overflow: height ? 'hidden' : 'auto',
        padding: height ? 0 : '20px 24px',
        borderTop: '2px solid var(--accent)',
        animation: 'scaleIn 0.26s cubic-bezier(0.16,1,0.3,1)',
        position: 'relative',
      }}>
        {onClose && (
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            marginBottom: title && !height ? '14px' : '8px',
            padding: height ? '20px 24px 10px' : undefined,
            flexShrink: 0,
          }}>
            <TrafficLights onClose={closeAll} onMinimize={onMinimize || closeAll} onMaximize={onMaximize || closeAll} />
            {title && (
              <span style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--text-muted)' }}>
                {title}
              </span>
            )}
            <div style={{ width: 40 }} />
          </div>
        )}
        {height ? (
          <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', padding: '0 24px 20px' }}>
            {children}
          </div>
        ) : children}
      </div>
    </div>,
    document.body
  )
}

/* ── Neumorph Badge ─────────────────────────────────────────────────────── */
export function NeuBadge({ text, color, onClick, className = '' }) {
  return (
    <span className={className} onClick={onClick} style={{
      display: 'inline-flex', alignItems: 'center', gap: '4px',
      padding: '4px 10px', borderRadius: '999px',
      fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.06em',
      fontFamily: "'Rajdhani', 'Inter', sans-serif",
      textTransform: 'uppercase',
      background: 'var(--surface)', color,
      boxShadow: `3px 3px 7px var(--neu-dark-soft), -3px -3px 7px var(--neu-light-soft), 0 0 0 1.5px ${color}40`,
      cursor: onClick ? 'pointer' : 'default',
      transition: 'all 0.18s ease', whiteSpace: 'nowrap',
    }}>
      {text}
    </span>
  )
}

/* ── Section Header with 3D text ────────────────────────────────────────── */
export function SectionHeader({ children, style = {} }) {
  return (
    <Text3D as="h2" style={{
      fontSize: '1.2rem', letterSpacing: '0.02em',
      marginBottom: '16px', ...style,
    }}>
      {children}
    </Text3D>
  )
}

/* ═══════════════════════════════════════════════════════════════════════════
   TACTICAL PRECISION v2 — ICON SYSTEM
   ═══════════════════════════════════════════════════════════════════════════ */

/* ── Card with Header Icon + Title ────────────────────────────────────── */
export function CardWithIcon({ icon, title, children, className = '', style = {}, bodyStyle = {} }) {
  return (
    <div className={`card-raised ${className}`} style={{ padding: 0, overflow: 'hidden', ...style }}>
      {(icon || title) && (
        <div style={{
          display: 'flex', alignItems: 'center', gap: '10px',
          padding: '16px 20px',
          borderBottom: '1px solid var(--border)',
          background: 'var(--surface-2)',
        }}>
          {icon && (
            <span style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              width: 32, height: 32, borderRadius: 8,
              background: 'var(--accent-soft)', color: 'var(--accent)',
              flexShrink: 0,
            }}>
              {icon}
            </span>
          )}
          {title && (
            <span style={{
              fontSize: '0.85rem', fontWeight: 700, letterSpacing: '0.04em',
              fontFamily: "'Rajdhani', 'Inter', sans-serif",
              textTransform: 'uppercase', color: 'var(--text)',
            }}>
              {title}
            </span>
          )}
        </div>
      )}
      <div style={{ padding: '20px', ...bodyStyle }}>
        {children}
      </div>
    </div>
  )
}

/* ── Stat Card (icon + value + label) ─────────────────────────────────── */
export function StatCard({ icon, label, value, sub, color, className = '', style = {} }) {
  const accentColor = color || 'var(--accent)'
  return (
    <div className={`card-raised ${className}`} style={{
      padding: '16px 20px', display: 'flex', alignItems: 'center', gap: '14px', ...style,
    }}>
      {icon && (
        <span style={{
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          width: 44, height: 44, borderRadius: 12,
          background: `${accentColor}18`, color: accentColor,
          flexShrink: 0, fontSize: '1.3rem',
        }}>
          {icon}
        </span>
      )}
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{
          fontSize: '1.6rem', fontWeight: 800, lineHeight: 1.2,
          fontFamily: "'Rajdhani', 'Inter', sans-serif",
          color: 'var(--text)',
        }}>{value}</div>
        <div style={{
          fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.06em',
          textTransform: 'uppercase', color: 'var(--text-muted)',
          fontFamily: "'Rajdhani', 'Inter', sans-serif",
        }}>{label}</div>
        {sub && (
          <div style={{
            fontSize: '0.65rem', color: 'var(--text-subtle)', marginTop: 2,
          }}>{sub}</div>
        )}
      </div>
    </div>
  )
}

/* ── Empty State ──────────────────────────────────────────────────────── */
export function EmptyState({ icon, title, message, action, className = '', style = {} }) {
  return (
    <div className={className} style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
      padding: '48px 24px', textAlign: 'center', gap: '12px', ...style,
    }}>
      <span style={{
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        width: 56, height: 56, borderRadius: 14,
        background: 'var(--accent-soft)',
        color: 'var(--text-muted)', opacity: 0.6,
        fontSize: '1.6rem',
      }}>
        {icon || <Inbox size={24} strokeWidth={1.5} />}
      </span>
      {title && (
        <div style={{
          fontSize: '1rem', fontWeight: 700, letterSpacing: '0.03em',
          fontFamily: "'Rajdhani', 'Inter', sans-serif",
          textTransform: 'uppercase', color: 'var(--text)',
        }}>{title}</div>
      )}
      {message && (
        <div style={{
          fontSize: '0.8rem', color: 'var(--text-subtle)', maxWidth: 320, lineHeight: 1.5,
        }}>{message}</div>
      )}
      {action && <div style={{ marginTop: 4 }}>{action}</div>}
    </div>
  )
}

/* ── Error State ──────────────────────────────────────────────────────── */
export function ErrorState({ icon, message, onRetry, retryLabel = 'Retry', className = '', style = {} }) {
  return (
    <div className={className} style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
      padding: '48px 24px', textAlign: 'center', gap: '12px', ...style,
    }}>
      <span style={{
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        width: 56, height: 56, borderRadius: 14,
        background: 'var(--danger-soft)',
        color: 'var(--danger)',
        fontSize: '1.6rem',
      }}>
        {icon || <AlertTriangle size={24} strokeWidth={1.5} />}
      </span>
      <div style={{
        fontSize: '1rem', fontWeight: 700, letterSpacing: '0.03em',
        fontFamily: "'Rajdhani', 'Inter', sans-serif",
        textTransform: 'uppercase', color: 'var(--text)',
      }}>Error</div>
      {message && (
        <div style={{
          fontSize: '0.8rem', color: 'var(--text-subtle)', maxWidth: 320, lineHeight: 1.5,
        }}>{message}</div>
      )}
      {onRetry && (
        <button type="button" onClick={onRetry} style={{
          marginTop: 8, padding: '8px 20px', borderRadius: 8, border: 'none',
          background: 'var(--danger)', color: '#fff', cursor: 'pointer',
          fontWeight: 700, fontSize: '0.8rem', letterSpacing: '0.04em',
          fontFamily: "'Rajdhani', 'Inter', sans-serif",
          textTransform: 'uppercase',
          transition: 'opacity 0.15s ease',
        }}
          onMouseEnter={e => e.currentTarget.style.opacity = '0.85'}
          onMouseLeave={e => e.currentTarget.style.opacity = '1'}
        >
          {retryLabel}
        </button>
      )}
    </div>
  )
}

/* ── Icon badge (small icon in a circle/pill) ─────────────────────────── */
export function IconBadge({ icon, color, size = 28, className = '' }) {
  return (
    <span className={className} style={{
      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
      width: size, height: size, borderRadius: '50%',
      background: `${color || 'var(--accent)'}20`,
      color: color || 'var(--accent)',
      flexShrink: 0, fontSize: typeof size === 'number' ? `${size * 0.5}px` : undefined,
    }}>
      {icon}
    </span>
  )
}

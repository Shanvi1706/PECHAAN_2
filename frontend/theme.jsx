/**
 * Centralized theme management.
 *
 * Colors live as CSS variables in index.css (:root + [data-theme='dark']).
 * This provider just flips `data-theme` on <html>, persists the choice, and
 * exposes a tiny API. Components read colors via var(--token) so there is one
 * source of truth and dark mode stays consistent everywhere.
 */
import { createContext, useContext, useEffect, useState, useCallback } from 'react'

const STORAGE_KEY = 'pehchan_theme'
const ThemeContext = createContext({ theme: 'light', isDark: false, toggle: () => {}, setTheme: () => {} })

function getInitialTheme() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'light' || saved === 'dark') return saved
  } catch { /* ignore */ }
  return 'light'
}

export function ThemeProvider({ children }) {
  const [theme, setThemeState] = useState(getInitialTheme)

  // Apply to <html> as soon as possible and on every change.
  useEffect(() => {
    const root = document.documentElement
    root.setAttribute('data-theme', theme)
    // Enable smooth color transitions only after first paint, so the initial
    // load doesn't visibly fade in.
    const id = requestAnimationFrame(() => root.classList.add('theme-anim'))
    try { localStorage.setItem(STORAGE_KEY, theme) } catch { /* ignore */ }
    return () => cancelAnimationFrame(id)
  }, [theme])

  const setTheme = useCallback((t) => setThemeState(t === 'dark' ? 'dark' : 'light'), [])
  const toggle = useCallback(() => setThemeState((t) => (t === 'dark' ? 'light' : 'dark')), [])

  return (
    <ThemeContext.Provider value={{ theme, isDark: theme === 'dark', toggle, setTheme }}>
      {children}
    </ThemeContext.Provider>
  )
}

export function useTheme() {
  return useContext(ThemeContext)
}

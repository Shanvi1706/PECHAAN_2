// Shared time formatting — everything displays as 12-hour IST.

/**
 * Format a backend "HH:MM" (already local wall-clock) string as 12-hour.
 *   "09:10" -> "9:10 AM",  "17:05" -> "5:05 PM"
 */
export function to12h(hhmm) {
  if (!hhmm || typeof hhmm !== 'string' || !hhmm.includes(':')) return hhmm || '—'
  const [hStr, mStr] = hhmm.split(':')
  let h = parseInt(hStr, 10)
  const m = mStr.padStart(2, '0')
  if (Number.isNaN(h)) return hhmm
  const ampm = h >= 12 ? 'PM' : 'AM'
  h = h % 12
  if (h === 0) h = 12
  return `${h}:${m} ${ampm}`
}

/**
 * Format an ISO timestamp (UTC) as 12-hour IST time.
 * Treats bare timestamps (no trailing Z) as UTC, matching how the API stores them.
 */
export function fmtTimeIST(iso, withSeconds = false) {
  if (!iso) return '—'
  const d = new Date(iso.endsWith('Z') ? iso : iso + 'Z')
  return d.toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: 'numeric',
    minute: '2-digit',
    ...(withSeconds ? { second: '2-digit' } : {}),
    hour12: true,
  })
}

/**
 * Format an ISO timestamp (UTC) as a date in IST.
 */
export function fmtDateIST(iso) {
  if (!iso) return '—'
  const d = new Date(iso.endsWith('Z') ? iso : iso + 'Z')
  return d.toLocaleDateString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: '2-digit', month: 'short', year: 'numeric',
  })
}

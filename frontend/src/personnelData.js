/* ── PECHAAN 2.0 worker reference data ───────────────────────────────────────
   Single source of truth for the directory filters and report grouping.
   UI labels are factory/worker-oriented; the stored `person_type` values and
   field names mirror the existing backend schema exactly (military | civilian |
   vip | suspect) so nothing in the API or database changes. The PEHCHAAN ID
   segment codes here must match backend/services/pehchaan_id.py. */

export const PERSONNEL_TYPES = [
  {
    id: 'military', label: 'Employee', abbr: 'EMP',
    color: '#0ea5e9', bg: 'rgba(14,165,233,0.10)', border: '#7dd3fc',
    desc: 'On-roll staff — Grade · Department · Unit · Designation',
    gradient: 'linear-gradient(135deg, #0369a1, #38bdf8)',
  },
  {
    id: 'civilian', label: 'Worker', abbr: 'WRK',
    color: '#22c55e', bg: 'rgba(34,197,94,0.10)', border: '#86efac',
    desc: 'Floor workers — Permanent / Apprentice / Contract / Intern · Trade · Section',
    gradient: 'linear-gradient(135deg, #15803d, #4ade80)',
  },
  {
    id: 'vip', label: 'Visitor', abbr: 'VIS', icon: 'badge',
    color: '#a855f7', bg: 'rgba(168,85,247,0.10)', border: '#d8b4fe',
    desc: 'Plant visitors — clients, vendors, auditors & officials',
    gradient: 'linear-gradient(135deg, #7e22ce, #c084fc)',
  },
  {
    id: 'suspect', label: 'Restricted', abbr: 'RST', icon: 'alert',
    color: '#ef4444', bg: 'rgba(239,68,68,0.10)', border: '#fca5a5',
    desc: 'Flagged / restricted individuals — triggers a live camera alert',
    gradient: 'linear-gradient(135deg, #b91c1c, #f87171)',
  },
]

/* ── Employee track (stored on the schema's staff fields) ─────────────────── */

/* Employment grades — stored in `category`. Codes must stay in sync with
   backend/services/pehchaan_id.py _CATEGORY_CODE (legacy Officer/JCO/OR codes
   are still honoured there for older records). */
export const CATEGORIES = ['Manager', 'Supervisor', 'Operator']

export const CATEGORY_CODE = { Manager: 'MGR', Supervisor: 'SUP', Operator: 'OPR' }

/* Designations by grade — stored in `rank`. */
export const RANKS_BY_CATEGORY = {
  Manager:    ['Plant Manager', 'Production Manager', 'Quality Manager', 'Floor Manager'],
  Supervisor: ['Shift Supervisor', 'Line Supervisor', 'Quality Supervisor', 'Maintenance Supervisor'],
  Operator:   ['Machine Operator', 'Assembly Operator', 'Packing Operator', 'Material Handler'],
}

/* Short form shown before the name on cards/reports (tight columns) — the
   full designation is what's actually stored/selected, this is display-only. */
export const RANK_ABBR = {
  'Plant Manager':          'Plant Mgr',
  'Production Manager':     'Prod Mgr',
  'Quality Manager':        'Quality Mgr',
  'Floor Manager':          'Floor Mgr',
  'Shift Supervisor':       'Shift Sup',
  'Line Supervisor':        'Line Sup',
  'Quality Supervisor':     'Quality Sup',
  'Maintenance Supervisor': 'Maint Sup',
  'Machine Operator':       'Mach Op',
  'Assembly Operator':      'Assy Op',
  'Packing Operator':       'Pack Op',
  'Material Handler':       'Mat Handler',
}

/** Short form for a designation, e.g. 'Shift Supervisor' -> 'Shift Sup'.
 * Falls back to the value itself if it's not one of the presets (legacy data). */
export function rankAbbr(rank) {
  if (!rank) return ''
  return RANK_ABBR[rank] || rank
}

/* Departments — stored in `arm_service` (schema name kept for compatibility). */
export const ARMS_SERVICES = [
  'Production', 'Maintenance', 'Quality Control', 'Warehouse & Stores',
  'Dispatch & Logistics', 'Electrical', 'Mechanical', 'Instrumentation',
  'Safety', 'Administration',
]

/* ── Worker track ─────────────────────────────────────────────────────────── */

/* Group / site codes for workers (free-text "Other…" also allowed downstream). */
export const GROUPS = ['HQ', 'WM', 'PM', 'ADM']

export const CLASSES = ['NIP', 'IP', 'Apprentice', 'Outsourcing', 'Intern']

export const CLASS_CODE = {
  NIP: 'NIP', IP: 'IP', Apprentice: 'APPR', Outsourcing: 'OUT', Intern: 'INT',
}

/* Industrial Personnel (IP) trades. */
export const TRADES = [
  'TCM', 'Fitter', 'Fitter Mech', 'Arm Mech', 'Blacksmith', 'VMAA/FV', 'Welder',
  'Electrician', 'RPM/Upholster', 'Paint Buffer', 'Attendant', 'Machinist',
  'Instrument Maker', 'Instrument Mechanic', 'Electroplater', 'VMM', 'Grinder',
  'Moulder', 'Turner', 'TCS', 'PTA/BDEC', 'Boiler Attendant',
  'Carpenter & Joiner', 'Pattern Maker', 'Tradesman Mate',
  'Vehicle Mechanic (MV)', 'Vehicle Mechanic (AFV)', 'Laboratory Assistant',
  'Others',
]

/* Apprentice trades. */
export const APPRENTICE_TRADES = [
  'Fitter', 'Electrician', 'Machinist', 'Turner', 'Welder',
  'Welder (Gas and Electric)', 'Electronics Mechanic', 'Mechanic (Motor Vehicle)',
  'COPA', 'MMV', 'Elect Mech', 'Inst Mech', 'Diploma Mech',
  'Diploma Mechanical Engineering', 'Diploma Electrical',
  'Diploma Electrical Engineering', 'B.Tech Mech',
  'B.Tech Computer Science & Technology', 'B.Sc',
]

/* Outsourcing contract / project types. */
export const CONTRACT_TYPES = [
  'Security Staff (Guarding)', 'Canteen Staff (Mess Services)',
  'Housekeeping', 'Civil Manpower for Non-Core Jobs', 'Tradesman Mate', 'Clerk',
]

/* Seed suggestions for the Intern Branch/College free-text autocomplete
   fields — merged with whatever's already in the DB at render time. */
export const BRANCH_SEED  = ['ME', 'ECE', 'CSE']
export const COLLEGE_SEED = ['MIET']

/* Non-Industrial Personnel (NIP) designations, grouped — pick a group, then a
   designation within it. Stored on the same `category` / `appointment`
   columns as the Employee-track Grade/Designation — see the edit forms. */
export const DESIGNATION_GROUPS = [
  'Administrative Staff', 'Technical Staff', 'Multi Tasking Staff (MTS)',
  'NCUE Staff', 'Contract / Outsourced',
]

export const DESIGNATIONS_BY_GROUP = {
  'Administrative Staff': [
    'Office Superintendent', 'Clerk', 'LDC', 'UDC', 'Stenographer Grade-I',
    'Stenographer Grade-II', 'Foreman', 'Chargeman', 'Lab Assistant',
    'Motor Driver', 'Store Superintendent', 'Store Keeper',
    'Storeman', 'SNT', 'IHNT', 'Telephone Operator',
  ],
  'Technical Staff': [
    'Draughtsman', 'Draughtsman Grade', 'Surveyor', 'Fire Engine Driver',
    'Fireman', 'LHFire', 'MTS (Messenger)', 'Pharmacist',
  ],
  'Multi Tasking Staff (MTS)': [
    'Messenger', 'Orderly', 'Searcher', 'Safaiwala (Hospital)',
    'Safaiwala (Workshop)', 'Watchman', 'Gardener (MTS)',
  ],
  'NCUE Staff': ['Safaiwala', 'Mali', 'Cook', 'Barber', 'Tailor'],
  'Contract / Outsourced': ['Canteen Supervisor', 'Tea Vendor'],
}

/* Flattened designation list — used for filter dropdowns where picking a
   group first isn't necessary, only the value to filter by. */
export const ALL_DESIGNATIONS = Object.values(DESIGNATIONS_BY_GROUP).flat()

/* ── PEHCHAAN ID preview (must mirror backend slug rules) ───────────────── */

export function idSlug(value, maxLen = 16) {
  if (!value) return 'NA'
  let s = String(value).trim().toUpperCase().replace(/[^A-Z0-9]+/g, '-')
  s = s.replace(/-+/g, '-').replace(/^-|-$/g, '')
  if (s.length > maxLen) s = s.slice(0, maxLen).replace(/-+$/, '')
  return s || 'NA'
}

/* Build the ID a person *will* get. The real sequence (zero-padded id) is
   assigned by the backend after insert — shown here as 'XXXX'. */
export function previewPehchaanId(data) {
  const seq = data.seq != null ? String(data.seq).padStart(4, '0') : 'XXXX'
  const ptype = data.person_type || 'military'
  if (ptype === 'vip') {
    return ['PEH', 'VIS', idSlug(data.vip_category), seq].join('/')
  }
  if (ptype === 'suspect') {
    return ['PEH', 'RST', idSlug(data.threat_level), seq].join('/')
  }
  if (ptype === 'civilian') {
    // IP workers are slugged by Trade; NIP staff have no Trade, so fall back to
    // Designation (stored in `appointment`). Interns are slugged by Branch.
    const definingAttr = data.personnel_class === 'Intern'
      ? data.branch
      : (data.trade || data.appointment)
    return ['PEH', idSlug(data.group_hq), CLASS_CODE[data.personnel_class] || 'GEN',
            idSlug(definingAttr), seq].join('/')
  }
  return ['PEH', idSlug(data.arm_service), idSlug(data.unit),
          CATEGORY_CODE[data.category] || 'GEN', seq].join('/')
}

/* Status badge presentation, shared by directory + archived pages. */
export const STATUS_BADGES = {
  complete:        { label: 'Completed',    color: '#16a34a', bg: '#dcfce7', border: '#86efac' },
  pending_face:    { label: 'Photo pending', color: '#d97706', bg: '#fffbeb', border: '#fcd34d' },
  pending_details: { label: 'Incomplete',   color: '#ef4444', bg: '#fef2f2', border: '#fecaca' },
}

/* ── Flags ────────────────────────────────────────────────────────────────── */

/* Visitor pass categories — stored in `vip_category`. */
export const VIP_CATEGORIES = ['Client / Customer', 'Vendor / Supplier', 'Auditor / Inspector', 'Government Official', 'Other']

/* Alert levels for restricted individuals — stored in `threat_level`. */
export const THREAT_LEVELS = ['Low', 'Medium', 'High', 'Critical']

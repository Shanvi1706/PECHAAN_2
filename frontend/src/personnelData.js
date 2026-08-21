/* ── PEHCHAAN v2 reference data ──────────────────────────────────────────────
   Single source of truth for the Register flow, directory filters, and report
   grouping. Mirrors PRD v2 §3 (military) and the v1 civilian hierarchy. The
   PEHCHAAN ID segment codes here must match backend/services/pehchaan_id.py. */

export const PERSONNEL_TYPES = [
  {
    id: 'military', label: 'Military', abbr: 'MIL',
    color: '#16a34a', bg: 'rgba(22,163,74,0.10)', border: '#86efac',
    desc: 'Officers, JCOs and Other Ranks (Rank · Arm · Unit · Appointment)',
    gradient: 'linear-gradient(135deg, #166534, #22c55e)',
  },
  {
    id: 'civilian', label: 'Civilian', abbr: 'CIV',
    color: '#0ea5e9', bg: 'rgba(14,165,233,0.10)', border: '#7dd3fc',
    desc: 'Defence civilians — NIP (Designation) / IP (Trade) · Group · Section',
    gradient: 'linear-gradient(135deg, #0369a1, #38bdf8)',
  },
  {
    id: 'vip', label: 'VIP', abbr: 'VIP', icon: 'crown',
    color: '#9333ea', bg: 'rgba(147,51,234,0.10)', border: '#d8b4fe',
    desc: 'Dignitaries, senior officials & other high-priority visitors',
    gradient: 'linear-gradient(135deg, #6b21a8, #a855f7)',
  },
  {
    id: 'suspect', label: 'Suspect', abbr: 'SUS', icon: 'alert',
    color: '#dc2626', bg: 'rgba(220,38,38,0.10)', border: '#fca5a5',
    desc: 'Flagged / watchlisted individuals — triggers a live camera alert',
    gradient: 'linear-gradient(135deg, #991b1b, #ef4444)',
  },
]

/* ── Military ─────────────────────────────────────────────────────────────── */

export const CATEGORIES = ['Officer', 'JCO', 'OR']

export const CATEGORY_CODE = { Officer: 'OFFR', JCO: 'JCO', OR: 'OR' }

export const RANKS_BY_CATEGORY = {
  Officer: ['General Officer', 'Colonel', 'Lieutenant Colonel', 'Major', 'Captain', 'Lieutenant'],
  JCO:     ['Subedar Major', 'Subedar', 'Naib Subedar'],
  OR:      ['Havildar', 'Naik', 'Lance Naik', 'Sepoy'],
}

/* Short form shown before the name on cards/reports (tight columns) — the
   full rank name is what's actually stored/selected, this is display-only. */
export const RANK_ABBR = {
  'General Officer':      'Gen',
  'Colonel':               'Col',
  'Lieutenant Colonel':    'Lt Col',
  'Major':                 'Maj',
  'Captain':               'Capt',
  'Lieutenant':            'Lt',
  'Subedar Major':         'Sub Maj',
  'Subedar':               'Sub',
  'Naib Subedar':          'Nb Sub',
  'Havildar':              'Hav',
  'Naik':                  'Nk',
  'Lance Naik':            'L/NK',
  'Sepoy':                 'Sep',
}

/** Short form for a rank, e.g. 'Lieutenant Colonel' -> 'Lt Col'. Falls back to
 * the rank itself if it's not one of the standard values (e.g. legacy data). */
export function rankAbbr(rank) {
  if (!rank) return ''
  return RANK_ABBR[rank] || rank
}

export const ARMS_SERVICES = [
  'Infantry', 'Armoured Corps', 'Artillery', 'Engineers', 'Signals',
  'Army Aviation', 'Army Air Defence', 'ASC', 'AOC', 'EME', 'AMC',
  'Military Intelligence', 'AEC', 'MP', 'JAT', 'RAJ RIF', 'SIKH',
]

/* ── Civilian ─────────────────────────────────────────────────────────────── */

/* HQ/WM/PM are the original 3; ADM ("Administration") was added after
   showing up as a real, common `NIPS Posted` value in the NIP roster. The
   Group field also allows free-text "Other…" (see Register.jsx/PersonsList
   EditModal) for the handful of rarer values (e.g. "DET BWG") — this list is
   just the curated presets, not a closed enum. */
export const GROUPS = ['HQ', 'WM', 'PM', 'ADM']

export const CLASSES = ['NIP', 'IP', 'Apprentice', 'Outsourcing', 'Intern']

export const CLASS_CODE = {
  NIP: 'NIP', IP: 'IP', Apprentice: 'APPR', Outsourcing: 'OUT', Intern: 'INT',
}

/* Industrial Personnel (IP) trades. Cross-checked against the real IP roster
   (RollReport (8) Est Ind.xlsx) — Fitter, Boiler Attendant, Carpenter & Joiner,
   Pattern Maker, Tradesman Mate, Vehicle Mechanic (MV/AFV), Instrument
   Mechanic and Laboratory Assistant were added after that appeared in the
   real data but weren't previously selectable. */
export const TRADES = [
  'TCM', 'Fitter', 'Fitter Mech', 'Arm Mech', 'Blacksmith', 'VMAA/FV', 'Welder',
  'Electrician', 'RPM/Upholster', 'Paint Buffer', 'Attendant', 'Machinist',
  'Instrument Maker', 'Instrument Mechanic', 'Electroplater', 'VMM', 'Grinder',
  'Moulder', 'Turner', 'TCS', 'PTA/BDEC', 'Boiler Attendant',
  'Carpenter & Joiner', 'Pattern Maker', 'Tradesman Mate',
  'Vehicle Mechanic (MV)', 'Vehicle Mechanic (AFV)', 'Laboratory Assistant',
  'Others',
]

/* Apprentice trades — from the real nominal roll (Apprentice data 2025-26.xlsx). */
export const APPRENTICE_TRADES = [
  'Fitter', 'Electrician', 'Machinist', 'Turner', 'Welder',
  'Welder (Gas and Electric)', 'Electronics Mechanic', 'Mechanic (Motor Vehicle)',
  'COPA', 'MMV', 'Elect Mech', 'Inst Mech', 'Diploma Mech',
  'Diploma Mechanical Engineering', 'Diploma Electrical',
  'Diploma Electrical Engineering', 'B.Tech Mech',
  'B.Tech Computer Science & Technology', 'B.Sc',
]

/* Outsourcing contract / project types — from Outsourcing people.xlsx. */
export const CONTRACT_TYPES = [
  'Unarmed Security Staff (Watch & Ward)', 'Canteen Staff (Mess Services)',
  'CMO', 'Civ Manpower for Non-Core Ancy Jobs', 'Tradesman Mate', 'Clerk',
]

/* Seed suggestions for the Intern Branch/College free-text autocomplete
   fields — merged with whatever's already in the DB at render time. */
export const BRANCH_SEED  = ['ME', 'ECE', 'CSE']
export const COLLEGE_SEED = ['MIET']

/* Non-Industrial Personnel (NIP) designations, grouped — mirrors the
   Category → Rank pattern used for military (pick a group, then a
   designation within it). Stored on the same `category` / `appointment`
   columns as military Category/Rank — see Register.jsx. */
export const DESIGNATION_GROUPS = [
  'Administrative Staff', 'Technical Staff', 'Multi Tasking Staff (MTS)',
  'NCUE Staff', 'Contract / Outsourced',
]

export const DESIGNATIONS_BY_GROUP = {
  /* LDC/UDC (Lower/Upper Division Clerk) and Stenographer Grade-I were added
     after showing up as real designations in the NIP roster (cross-checked
     against NIP 20 Jul 2026.xlsx). */
  'Administrative Staff': [
    'Office Superintendent', 'Clerk', 'LDC', 'UDC', 'Stenographer Grade-I',
    'Stenographer Grade-II', 'Foreman', 'Chargeman', 'Lab Assistant',
    'Civilian Motor Driver', 'Store Superintendent', 'Store Keeper',
    'Storeman', 'SNT', 'IHNT', 'Telephone Operator',
  ],
  'Technical Staff': [
    'Draughtsman', 'Draughtsman Grade', 'Surveyor', 'Fire Engine Driver',
    'Fireman', 'LHFire', 'MTS (Messenger)', 'Pharmacist',
  ],
  'Multi Tasking Staff (MTS)': [
    'Messenger', 'Orderly', 'Searcher', 'Safaiwala (Hospital)',
    'Safaiwala (Workshop)', 'Chowkidar', 'Gardener (MTS)',
  ],
  'NCUE Staff': ['Safaiwala', 'Mali', 'Cook', 'Barber', 'Tailor'],
  'Contract / Outsourced': ['Canteen Supervisor', 'Tea Vendor'],
}

/* Flattened designation list — used for filter dropdowns (Data Log,
   Attendance, Premises, Personnel export) where picking a group first isn't
   necessary, only the value to filter by. */
export const ALL_DESIGNATIONS = Object.values(DESIGNATIONS_BY_GROUP).flat()

/* ── PEHCHAAN ID preview (must mirror backend slug rules) ─────────────────── */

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
    return ['PEH', 'VIP', idSlug(data.vip_category), seq].join('/')
  }
  if (ptype === 'suspect') {
    return ['PEH', 'SUS', idSlug(data.threat_level), seq].join('/')
  }
  if (ptype === 'civilian') {
    // Industrial Personnel are slugged by Trade; Non-Industrial Personnel have
    // no Trade, so fall back to Designation (stored in `appointment`). Interns
    // have neither — they're slugged by Branch instead.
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

/* ── Security flags ───────────────────────────────────────────────────────── */

export const VIP_CATEGORIES = ['Dignitary', 'Senior Official', 'Celebrity/Media', 'Business Executive', 'Other']

export const THREAT_LEVELS = ['Low', 'Medium', 'High', 'Critical']


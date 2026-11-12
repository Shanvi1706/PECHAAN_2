import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import {
  CardRaised, Button3D, BtnTxt, Text3D, PulseDot, NeuModal
} from '../components/Neumorph.jsx'
import {
  Upload, FileVideo, Play, Pause, X, RotateCcw, Clock, Users, Activity,
  Download, Trash2, CheckCircle2, AlertTriangle, RefreshCw, FileText,
  Eye, CornerDownRight, ChevronRight, BarChart2, ShieldAlert, FastForward,
  Rewind, Maximize2, Check, Copy, Pencil
} from 'lucide-react'

const API_BASE = '/api/video-analysis'

const STATE_COLORS = {
  ACTIVE: '#22c55e',
  LOW_MOVEMENT: '#f59e0b',
  IDLE: '#f97316',
  PROLONGED_IDLE: '#ef4444',
  LYING: '#d946ef',
  SMOKING: '#f59e0b',
  UNKNOWN: '#94a3b8',
}

// LEVEL 15 — additive: hand/object contact-event markers on the timeline.
const CONTACT_EVENT_COLORS = {
  OBJECT_INTERACTION: '#0ea5e9',
  CONTACT_ENDED: '#a3a3a3',
}

function fmtDuration(seconds) {
  if (seconds == null || isNaN(seconds)) return '0:00'
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  return `${m}:${s.toString().padStart(2, '0')}`
}

function fmtDate(isoStr) {
  if (!isoStr) return '—'
  try {
    const d = new Date(isoStr)
    return d.toLocaleString(undefined, {
      month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
    })
  } catch {
    return isoStr
  }
}

function formatTrackName(id) {
  if (id >= 10000) return `P-${id - 9990}`
  return `#${id.toString().padStart(2, '0')}`
}

// Every upload always runs the full pipeline (pose, hand/object, object
// detection) — there used to be a per-stage checkbox row exposed to the
// user; removed in favor of one upload that just does everything, same as
// this constant reproduces the old all-true default exactly.
// MediaPipe hand/holistic landmarks (mp_hand / mp_holistic) are deliberately
// NOT listed: the backend falls back to the global Settings → Pipeline toggle
// for any stage key that's absent, so that switch governs uploads too.
const ALL_STAGES = { pose: true, hand_object: true, object_detector: true }

// Phase H: a row of toggle-able chips for picking which open-vocabulary
// detector backend(s) run — reused for both "pick models before uploading"
// and "re-run with different models," so the two pickers always look and
// behave identically.
function BackendChips({ backends, selected, onToggle }) {
  if (!backends || !backends.length) return null
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
      {backends.map(b => {
        const active = (selected || []).includes(b.key)
        return (
          <button
            key={b.key}
            type="button"
            onClick={(e) => { e.stopPropagation(); onToggle(b.key) }}
            title={b.description}
            style={{
              padding: '6px 14px', borderRadius: '999px', fontSize: '0.78rem', fontWeight: 600,
              border: `1px solid ${active ? 'var(--accent)' : 'var(--glass-border)'}`,
              background: active ? 'var(--accent-soft)' : 'var(--surface-2)',
              color: active ? 'var(--accent)' : 'var(--text-subtle)',
              cursor: 'pointer', transition: 'all 0.15s ease',
            }}
          >
            {b.name}
          </button>
        )
      })}
    </div>
  )
}

// Phase J: a small confidence-threshold override, reused for both the
// upload picker and the re-run modal — `value` is a string ('' = inherit
// Settings), `placeholder` shows the current global default so a blank
// field reads as "inherit," not "broken."
function ConfidenceField({ value, onChange, placeholder }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '10px' }}>
      <label style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', fontWeight: 600 }}>
        Confidence
      </label>
      <input
        type="number" min="0.05" max="0.95" step="0.05"
        value={value}
        onChange={e => onChange(e.target.value)}
        placeholder={placeholder != null ? `Settings: ${placeholder}` : '0.05–0.95'}
        style={{
          width: '120px', padding: '5px 8px', borderRadius: '8px', fontSize: '0.78rem',
          border: '1px solid var(--glass-border)', background: 'var(--surface-2)', color: 'var(--text)',
        }}
      />
      <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>
        Lower finds more (with more false positives) — blank inherits Settings.
      </span>
    </div>
  )
}

export default function VideoAnalyze() {
  const [currentAnalysisId, setCurrentAnalysisId] = useState(null)
  const [activeView, setActiveView] = useState('upload') // 'upload' | 'processing' | 'results' | 'history'
  const [isDragging, setIsDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState(null)

  // Polling State for Processing
  const [statusData, setStatusData] = useState(null)

  // Full Details State for Results
  const [analysisDetails, setAnalysisDetails] = useState(null)
  const [timelineRows, setTimelineRows] = useState([])
  // LEVEL 15 — additive: closed hand/object contact events for this job
  // (Level 5's data, already written to disk since Level 5 — this is
  // the first time anything reads it back).
  const [contactEvents, setContactEvents] = useState([])
  // Ad-hoc, post-LEVEL 16 — object detections (LEVEL 6's data; Level 15
  // exposed the endpoint but nothing ever rendered it until now).
  // Phase K: keyed by backend key (e.g. 'yolo_world') so every active
  // backend's results show side-by-side instead of one at a time behind a
  // tab switcher — a job with just one backend still gets a single entry.
  const [objectDetectionsByBackend, setObjectDetectionsByBackend] = useState({})
  const [historyList, setHistoryList] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [selectedIds, setSelectedIds] = useState(() => new Set())

  const [namingBusyKey, setNamingBusyKey] = useState(null)

  // Bug fix: image analysis (POST /analyze-image) already existed
  // backend-side, fully tested — the frontend upload/results UI for it was
  // accidentally deleted in an earlier rebrand rewrite. Restored here as a
  // single unified upload flow (same dropzone as video) rather than the
  // old separate always-visible panel. Synchronous — no job queue, so no
  // 'processing' polling step is needed for images.
  const [imageAnalyzing, setImageAnalyzing] = useState(false)
  const [imageResult, setImageResult] = useState(null)
  const [imageHistoryList, setImageHistoryList] = useState([])

  // Phase H: per-job detector-backend selection — lets a specific upload
  // (or re-run) pick e.g. just one model, instead of always inheriting
  // whatever's toggled active in Settings. `uploadBackends` starts null
  // until the Settings-active set loads, then seeds to exactly that set
  // (so an untouched upload behaves identically to before this phase);
  // the user can then adjust the chips for that one upload.
  const [detectorBackendsInfo, setDetectorBackendsInfo] = useState(null)
  const [uploadBackends, setUploadBackends] = useState(null)
  // Which "re-run with different models" modal is open ('video' | 'image' | null)
  // and the chip selection inside it — seeded from the job being re-run.
  const [rerunPickerFor, setRerunPickerFor] = useState(null)
  const [rerunSelected, setRerunSelected] = useState([])
  const [rerunning, setRerunning] = useState(false)

  // Phase J: per-job confidence override, same "null = inherit Settings"
  // convention as uploadBackends/rerunSelected above. `defaultConfidence`
  // is the global value (loaded once, used to seed both fields and shown
  // as a placeholder) — real footage often needs well below it to find
  // anything with these zero-shot models.
  const [defaultConfidence, setDefaultConfidence] = useState(null)
  const [uploadConfidence, setUploadConfidence] = useState('')
  const [rerunConfidence, setRerunConfidence] = useState('')

  // "Recent Analyses" / History list — one date-sorted entry per video OR
  // image analysis, so images aren't invisible in a separate section
  // nobody looks at (restores dfcb0d3's original merged-history behavior).
  const combinedHistory = useMemo(() => {
    const videos = historyList.map(job => ({
      kind: 'video',
      id: job.analysis_id,
      label: job.display_name || job.source_filename,
      date: job.started_at,
      job,
    }))
    const images = imageHistoryList.map(img => ({
      kind: 'image',
      id: img.analysis_id,
      label: img.source_filename,
      date: img.created_at,
      img,
    }))
    return [...videos, ...images].sort((a, b) => new Date(b.date || 0) - new Date(a.date || 0))
  }, [historyList, imageHistoryList])

  const loadImageHistory = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/images`)
      if (res.ok) setImageHistoryList(await res.json())
    } catch (e) {
      console.error('Failed to load image history:', e)
    }
  }, [])

  useEffect(() => {
    loadImageHistory()
  }, [loadImageHistory])

  // Phase H: load once — the static per-backend info (name/description)
  // plus which are currently active in Settings, to seed the upload picker.
  useEffect(() => {
    fetch('/api/system/detector-backends')
      .then(r => (r.ok ? r.json() : null))
      .then(data => { if (data) setDetectorBackendsInfo(data) })
      .catch(() => {})
  }, [])

  // Phase J: load once — the current global confidence, shown as a
  // placeholder ("Settings: 0.4") so the per-job field's blank/inherit
  // state is legible rather than looking like an empty required input.
  useEffect(() => {
    fetch('/api/system/sampling-settings')
      .then(r => (r.ok ? r.json() : null))
      .then(data => { if (data && typeof data.object_detector_confidence === 'number') {
        setDefaultConfidence(data.object_detector_confidence)
      } })
      .catch(() => {})
  }, [])

  useEffect(() => {
    if (detectorBackendsInfo && uploadBackends === null) {
      setUploadBackends(detectorBackendsInfo.backends.filter(b => b.active).map(b => b.key))
    }
  }, [detectorBackendsInfo, uploadBackends])

  const toggleUploadBackend = (key) => {
    setUploadBackends(prev => {
      const cur = prev || []
      return cur.includes(key) ? cur.filter(k => k !== key) : [...cur, key]
    })
  }

  const toggleRerunBackend = (key) => {
    setRerunSelected(prev => (prev.includes(key) ? prev.filter(k => k !== key) : [...prev, key]))
  }

  const loadImageAnalysisDetail = async (analysisId) => {
    try {
      const res = await fetch(`${API_BASE}/images/${analysisId}`)
      if (!res.ok) throw new Error('Could not load image analysis')
      setImageResult(await res.json())
      setAnalysisDetails(null)
      setActiveView('results')
    } catch (e) {
      setError(e.message)
    }
  }

  const handleDeleteImageAnalysis = async (analysisId) => {
    try {
      await fetch(`${API_BASE}/images/${analysisId}`, { method: 'DELETE' })
      loadImageHistory()
    } catch (e) {
      console.error('Delete failed:', e)
    }
  }

  const openHistoryItem = (item) => {
    if (item.kind === 'image') loadImageAnalysisDetail(item.id)
    else loadAnalysisDetails(item.id)
  }

  // Video Player State
  const [isPlaying, setIsPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [videoDuration, setVideoDuration] = useState(0)
  const [playbackRate, setPlaybackRate] = useState(1.0)
  const [videoError, setVideoError] = useState(false)
  const [copiedReport, setCopiedReport] = useState(false)

  // Snapshot modal
  const [previewSnapshot, setPreviewSnapshot] = useState(null)

  const videoRef = useRef(null)
  const fileInputRef = useRef(null)

  // ── Load History ─────────────────────────────────────────────────────────────
  const loadHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const res = await fetch(API_BASE)
      if (res.ok) {
        const data = await res.json()
        setHistoryList(data)
      }
    } catch (e) {
      console.error('Failed to load history:', e)
    } finally {
      setHistoryLoading(false)
    }
  }, [])

  useEffect(() => {
    loadHistory()
  }, [loadHistory])


  // ── Polling Progress during Processing ────────────────────────────────────────
  useEffect(() => {
    if (activeView !== 'processing' || !currentAnalysisId) return

    let isMounted = true
    const pollInterval = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/${currentAnalysisId}/status`)
        if (!res.ok) return
        const data = await res.json()
        if (!isMounted) return

        setStatusData(data)

        if (data.status === 'COMPLETED') {
          clearInterval(pollInterval)
          loadAnalysisDetails(currentAnalysisId)
        } else if (data.status === 'FAILED') {
          clearInterval(pollInterval)
          setError(data.error || 'Video analysis failed')
        } else if (data.status === 'CANCELLED') {
          clearInterval(pollInterval)
          setError('Analysis was cancelled')
        }
      } catch (e) {
        console.error('Status poll error:', e)
      }
    }, 1500)

    return () => {
      isMounted = false
      clearInterval(pollInterval)
    }
  }, [activeView, currentAnalysisId])

  // ── Fetch Completed Analysis Details ─────────────────────────────────────────
  const loadAnalysisDetails = async (id) => {
    try {
      const res = await fetch(`${API_BASE}/${id}`)
      if (!res.ok) throw new Error('Could not load analysis details')
      const data = await res.json()

      // Fetch timeline rows for visualization
      const timelineRes = await fetch(`${API_BASE}/${id}/timeline?limit=3000`)
      let rows = []
      if (timelineRes.ok) {
        const timelineJson = await timelineRes.json()
        rows = timelineJson.rows || []
      }

      // LEVEL 15 — additive: hand/object contact events, if this job has any
      // (write_all() only writes the file when non-empty, so 404/empty is
      // a normal, expected case, not an error).
      let contacts = []
      try {
        const contactsRes = await fetch(`${API_BASE}/${id}/contact-events`)
        if (contactsRes.ok) contacts = (await contactsRes.json()).items || []
      } catch {}

      // Ad-hoc, post-LEVEL 16 — object detections (same "only-when-non-empty
      // artifact" ambiguity as contact events above). Phase K: fetch every
      // active backend's own list up front (instead of one at a time behind
      // a tab click) so all of them can render side-by-side immediately.
      const backends = data.detector_backends || []
      const objectsByBackend = {}
      if (backends.length > 0) {
        await Promise.all(backends.map(async (b) => {
          try {
            const qs = b.primary ? '' : `?backend=${encodeURIComponent(b.key)}`
            const r = await fetch(`${API_BASE}/${id}/object-detections${qs}`)
            objectsByBackend[b.key] = r.ok ? (await r.json()).items || [] : []
          } catch { objectsByBackend[b.key] = [] }
        }))
      } else {
        // Pre-Phase-D job, or this job's object-detector stage never ran at
        // all — no per-backend list exists; keyed under '_legacy' so the
        // single-video rendering path below still has something to read.
        try {
          const r = await fetch(`${API_BASE}/${id}/object-detections`)
          objectsByBackend['_legacy'] = r.ok ? (await r.json()).items || [] : []
        } catch { objectsByBackend['_legacy'] = [] }
      }

      setAnalysisDetails(data)
      setImageResult(null)
      setTimelineRows(rows)
      setContactEvents(contacts)
      setObjectDetectionsByBackend(objectsByBackend)
      setCurrentAnalysisId(id)
      setVideoError(false)
      setActiveView('results')
      loadHistory()
    } catch (e) {
      setError(e.message)
    }
  }

  // Phase H: open the "re-run with different models" modal, seeded from
  // whichever backend(s) the job actually ran (video: detector_backends.json
  // via analysisDetails; image: only recorded when an explicit selection
  // was made) — falling back to Settings' currently-active set otherwise.
  const openRerunPicker = (kind) => {
    let seed = []
    if (kind === 'video' && analysisDetails?.detector_backends?.length) {
      seed = analysisDetails.detector_backends.map(b => b.key)
    } else if (kind === 'image' && imageResult?.detector_backends?.length) {
      seed = imageResult.detector_backends
    } else if (detectorBackendsInfo) {
      seed = detectorBackendsInfo.backends.filter(b => b.active).map(b => b.key)
    }
    setRerunSelected(seed)
    // Phase J: seed the confidence field from whatever this job actually
    // used, if it was an explicit override — otherwise blank (inherit).
    const priorConfidence = kind === 'video' ? analysisDetails?.meta?.detector_confidence
      : imageResult?.detector_confidence
    setRerunConfidence(priorConfidence != null ? String(priorConfidence) : '')
    setRerunPickerFor(kind)
  }

  const confirmRerun = async () => {
    setRerunning(true)
    setError(null)
    try {
      if (rerunPickerFor === 'video') {
        // Same as a fresh upload: explicitly run every stage. Without this,
        // a re-run falls back to the pipeline's own config default (object
        // detection OFF), silently producing a "0 detections" result no
        // matter which backend was picked.
        const res = await fetch(`${API_BASE}/${currentAnalysisId}/rerun`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            backends: rerunSelected, enabled_stages: ALL_STAGES,
            ...(rerunConfidence !== '' ? { confidence: parseFloat(rerunConfidence) } : {}),
          }),
        })
        if (!res.ok) {
          const j = await res.json().catch(() => ({}))
          throw new Error(j.detail || 'Re-run failed')
        }
        const data = await res.json()
        setRerunPickerFor(null)
        setCurrentAnalysisId(data.analysis_id)
        setStatusData({ status: 'PROCESSING', stage: 'Initializing analysis...', progress: 0.02 })
        setActiveView('processing')
      } else if (rerunPickerFor === 'image') {
        const sourceId = imageResult.analysis_id
        const res = await fetch(`${API_BASE}/images/${sourceId}/rerun`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            backends: rerunSelected,
            ...(rerunConfidence !== '' ? { confidence: parseFloat(rerunConfidence) } : {}),
          }),
        })
        if (!res.ok) {
          const j = await res.json().catch(() => ({}))
          throw new Error(j.detail || 'Re-run failed')
        }
        const data = await res.json()
        setRerunPickerFor(null)
        setImageResult(data)
        setAnalysisDetails(null)
        loadImageHistory()
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setRerunning(false)
    }
  }

  // ── Upload & Auto-start ───────────────────────────────────────────────────────
  // Matches the backend's own ALLOWED_IMAGE_EXTENSIONS
  // (backend/video_analysis/router.py) exactly.
  const IMAGE_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.webp', '.bmp']
  const VIDEO_EXTENSIONS = ['.mp4', '.avi', '.mov', '.mkv', '.webm', '.m4v']

  const handleImageUpload = async (file) => {
    setImageAnalyzing(true)
    setError(null)
    setImageResult(null)
    const formData = new FormData()
    formData.append('file', file)
    formData.append('enabled_stages', JSON.stringify(ALL_STAGES))
    if (uploadBackends) formData.append('backends', JSON.stringify(uploadBackends))
    if (uploadConfidence !== '') formData.append('confidence', uploadConfidence)
    try {
      const res = await fetch(`${API_BASE}/analyze-image`, { method: 'POST', body: formData })
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}))
        throw new Error(errJson.detail || 'Image analysis failed')
      }
      const data = await res.json()
      setImageResult(data)
      setAnalysisDetails(null)
      setActiveView('results')
      loadImageHistory()
    } catch (e) {
      setError(e.message)
    } finally {
      setImageAnalyzing(false)
    }
  }

  const handleUploadFiles = async (files) => {
    if (!files || files.length === 0) return
    const file = files[0]
    const ext = '.' + file.name.split('.').pop().toLowerCase()
    if (IMAGE_EXTENSIONS.includes(ext)) {
      return handleImageUpload(file)
    }
    if (!VIDEO_EXTENSIONS.includes(ext)) {
      setError(`Unsupported format ${ext}. Please upload MP4, AVI, MOV, MKV, or an image (JPG/PNG/WEBP/BMP).`)
      return
    }

    setUploading(true)
    setError(null)
    setImageResult(null)
    setStatusData({ status: 'UPLOADING', stage: 'Uploading video...', progress: 0.0 })
    setActiveView('processing')

    const formData = new FormData()
    formData.append('file', file)
    formData.append('enabled_stages', JSON.stringify(ALL_STAGES))
    if (uploadBackends) formData.append('backends', JSON.stringify(uploadBackends))
    if (uploadConfidence !== '') formData.append('confidence', uploadConfidence)

    try {
      const res = await fetch(`${API_BASE}/upload`, {
        method: 'POST',
        body: formData,
      })
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}))
        throw new Error(errJson.detail || 'Upload failed')
      }
      const data = await res.json()
      setCurrentAnalysisId(data.analysis_id)
      setStatusData({ status: 'PROCESSING', stage: 'Initializing analysis...', progress: 0.02 })
    } catch (e) {
      setError(e.message)
      setActiveView('upload')
    } finally {
      setUploading(false)
    }
  }

  // ── Ad-hoc, post-LEVEL 16: "Name this object" — crops a detection's bbox
  // out of whatever visual source is on screen (the test image, or the
  // video element paused at that detection's timestamp) and uploads it as
  // a new named object's reference photo. ─────────────────────────────────
  const cropSourceToBlob = (sourceEl, naturalWidth, naturalHeight, bbox) => {
    return new Promise((resolve) => {
      const [x1, y1, x2, y2] = bbox
      const full = document.createElement('canvas')
      full.width = naturalWidth
      full.height = naturalHeight
      full.getContext('2d').drawImage(sourceEl, 0, 0, naturalWidth, naturalHeight)

      const cropW = Math.max(1, Math.round(x2 - x1))
      const cropH = Math.max(1, Math.round(y2 - y1))
      const cropped = document.createElement('canvas')
      cropped.width = cropW
      cropped.height = cropH
      cropped.getContext('2d').drawImage(full, x1, y1, cropW, cropH, 0, 0, cropW, cropH)
      cropped.toBlob((blob) => resolve(blob), 'image/png')
    })
  }

  const uploadNamedObject = async (blob, key) => {
    const name = window.prompt('Name this object (e.g. "Wrench #3", "John\'s phone"):', '')
    if (name == null || !name.trim()) return
    setNamingBusyKey(key)
    try {
      const formData = new FormData()
      formData.append('name', name.trim())
      formData.append('file', blob, 'object.png')
      const res = await fetch('/api/named-objects', { method: 'POST', body: formData })
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}))
        throw new Error(errJson.detail || 'Could not save named object')
      }
      alert(`Saved "${name.trim()}". Future detections of this object (when Named-Object Re-Identification is on in Settings) will show this name.`)
    } catch (e) {
      alert(`Failed to save named object: ${e.message}`)
    } finally {
      setNamingBusyKey(null)
    }
  }

  const handleNameVideoDetection = async (detection, key) => {
    if (!videoRef.current) return
    const v = videoRef.current
    const wasPlaying = !v.paused
    await new Promise((resolve) => {
      const onSeeked = () => { v.removeEventListener('seeked', onSeeked); resolve() }
      v.addEventListener('seeked', onSeeked)
      v.currentTime = Math.max(0, parseFloat(detection.timestamp) || 0)
    })
    const blob = await cropSourceToBlob(v, v.videoWidth, v.videoHeight, detection.bbox)
    if (wasPlaying) v.play().catch(() => {})
    if (blob) await uploadNamedObject(blob, key)
  }

  // ── Cancel Active Analysis ───────────────────────────────────────────────────
  const handleCancel = async () => {
    if (!currentAnalysisId) return
    try {
      await fetch(`${API_BASE}/${currentAnalysisId}/cancel`, { method: 'POST' })
      setActiveView('upload')
      setCurrentAnalysisId(null)
    } catch (e) {
      console.error('Failed to cancel:', e)
    }
  }

  // ── Delete Analysis ──────────────────────────────────────────────────────────
  const handleDelete = async (id, e) => {
    if (e) e.stopPropagation()
    if (!id || id === 'undefined') { console.warn('delete: missing id'); loadHistory(); return }
    if (!confirm('Are you sure you want to delete this analysis record and all video artifacts?')) return
    try {
      await fetch(`${API_BASE}/${encodeURIComponent(id)}`, { method: 'DELETE' })
      if (currentAnalysisId === id) {
        setCurrentAnalysisId(null)
        setAnalysisDetails(null)
        setActiveView('upload')
      }
      loadHistory()
    } catch (err) {
      console.error('Delete failed:', err)
    }
  }

  const handleRename = async (job, e) => {
    if (e) e.stopPropagation()
    const cur = job.display_name || job.source_filename || ''
    const next = window.prompt('Rename this analysis (label only — the stored file is unchanged):', cur)
    if (next == null || next.trim() === cur) return
    try {
      await fetch(`${API_BASE}/${encodeURIComponent(job.analysis_id)}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ display_name: next.trim() }),
      })
      loadHistory()
    } catch (err) { console.error('Rename failed:', err) }
  }

  const handlePurge = async () => {
    if (!confirm('Delete every CANCELLED / FAILED / unknown analysis? This cannot be undone.')) return
    try {
      await fetch(`${API_BASE}/purge`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statuses: ['CANCELLED', 'FAILED', 'UNKNOWN'] }),
      })
      setSelectedIds(new Set())
      loadHistory()
    } catch (err) { console.error('Purge failed:', err) }
  }

  const toggleSelect = (id) => setSelectedIds(prev => {
    const n = new Set(prev)
    n.has(id) ? n.delete(id) : n.add(id)
    return n
  })
  const toggleSelectAll = () => setSelectedIds(prev =>
    prev.size === historyList.length ? new Set() : new Set(historyList.map(j => j.analysis_id)))

  const handleDeleteSelected = async () => {
    const ids = [...selectedIds]
    if (!ids.length) return
    if (!confirm(`Delete ${ids.length} selected analysis record(s)? This cannot be undone.`)) return
    try {
      await fetch(`${API_BASE}/bulk-delete`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids }),
      })
      setSelectedIds(new Set())
      loadHistory()
    } catch (err) { console.error('Bulk delete failed:', err) }
  }

  // ── Video Controls ───────────────────────────────────────────────────────────
  const togglePlay = () => {
    if (!videoRef.current) return
    if (videoRef.current.paused) {
      videoRef.current.play().then(() => setIsPlaying(true)).catch(() => {})
    } else {
      videoRef.current.pause()
      setIsPlaying(false)
    }
  }

  // Seek and keep playing (used by the timeline scrubber)
  const seekVideo = (seconds) => {
    if (videoRef.current) {
      videoRef.current.currentTime = Math.max(0, seconds)
      videoRef.current.play().then(() => setIsPlaying(true)).catch(() => {})
    }
  }

  // Seek and PAUSE there (used by the Persons Breakdown cards)
  const seekVideoPaused = (seconds) => {
    if (videoRef.current) {
      videoRef.current.currentTime = Math.max(0, seconds)
      videoRef.current.pause()
      setIsPlaying(false)
    }
  }

  // Phase K: the object-detections table, factored out so it can render
  // once per backend (side-by-side) instead of once total — `prefix`
  // namespaces each row's key so two backends' same-index rows never clash.
  const renderObjectDetectionsTable = (dets, prefix) => (
    <div style={{ overflowX: 'auto', maxHeight: '320px', overflowY: 'auto' }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
        <thead>
          <tr style={{ borderBottom: '1px solid var(--glass-border)', textAlign: 'left', color: 'var(--text-muted)' }}>
            <th style={{ padding: '8px 6px' }}>Time</th>
            <th style={{ padding: '8px 6px' }}>Class</th>
            <th style={{ padding: '8px 6px' }}>Confidence</th>
            <th style={{ padding: '8px 6px' }}>Worker</th>
            <th style={{ padding: '8px 6px', textAlign: 'right' }}>Action</th>
          </tr>
        </thead>
        <tbody>
          {dets.slice(0, 300).map((d, i) => {
            const key = `${prefix}-${i}`
            return (
              <tr key={key} style={{ borderBottom: '1px solid var(--glass-border-soft)' }}>
                <td style={{ padding: '8px 6px', cursor: 'pointer', color: 'var(--accent)' }} onClick={() => seekVideoPaused(d.timestamp)}>
                  {fmtDuration(d.timestamp)}
                </td>
                <td style={{ padding: '8px 6px', fontWeight: 600 }}>
                  {d.matched_name ? <span style={{ color: 'var(--accent)' }}>{d.matched_name}</span> : d.class_label}
                </td>
                <td style={{ padding: '8px 6px' }}>{d.confidence}</td>
                <td style={{ padding: '8px 6px' }}>{d.worker_track_id != null ? formatTrackName(d.worker_track_id) : '—'}</td>
                <td style={{ padding: '8px 6px', textAlign: 'right' }}>
                  <button
                    onClick={() => handleNameVideoDetection(d, key)}
                    disabled={namingBusyKey === key}
                    style={{ background: 'none', border: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: '0.72rem', fontWeight: 600 }}
                  >
                    {namingBusyKey === key ? 'Saving…' : (d.matched_name ? 'Re-name' : 'Name this object')}
                  </button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )

  const skipTime = (delta) => {
    if (videoRef.current) {
      videoRef.current.currentTime = Math.max(0, Math.min(videoRef.current.duration || 9999, videoRef.current.currentTime + delta))
    }
  }

  const changePlaybackRate = (rate) => {
    setPlaybackRate(rate)
    if (videoRef.current) {
      videoRef.current.playbackRate = rate
    }
  }

  const copyReportText = () => {
    if (analysisDetails?.report_md) {
      navigator.clipboard.writeText(analysisDetails.report_md)
      setCopiedReport(true)
      setTimeout(() => setCopiedReport(false), 2000)
    }
  }

  const dur = analysisDetails?.summary?.duration_seconds || videoDuration || 1.0

  return (
    <div style={{ padding: '24px', maxWidth: '1440px', margin: '0 auto', color: 'var(--text)' }}>
      {/* Top Header & Navigation Bar */}
      <div style={{
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        marginBottom: '20px', flexWrap: 'wrap', gap: '12px'
      }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Activity size={26} color="var(--accent)" />
            <h1 style={{ margin: 0, fontSize: '1.4rem', fontWeight: 800, letterSpacing: '-0.02em' }}>
              Offline Video Movement & Posture Analysis
            </h1>
          </div>
          <p style={{ margin: '4px 0 0', fontSize: '0.82rem', color: 'var(--text-subtle)' }}>
            Automated multi-person posture classification, idle tracking, and debounced episode reporting
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
          <Button3D
            active={activeView === 'upload'}
            onClick={() => { setActiveView('upload'); setError(null) }}
            style={{ padding: '8px 14px', fontSize: '0.78rem' }}
          >
            <Upload size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
            <BtnTxt>Upload & Analyze</BtnTxt>
          </Button3D>

          {(analysisDetails || imageResult) && (
            <Button3D
              active={activeView === 'results'}
              onClick={() => setActiveView('results')}
              style={{ padding: '8px 14px', fontSize: '0.78rem' }}
            >
              <BarChart2 size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
              <BtnTxt>Current Results</BtnTxt>
            </Button3D>
          )}

          <Button3D
            active={activeView === 'history'}
            onClick={() => { setActiveView('history'); loadHistory(); loadImageHistory() }}
            style={{ padding: '8px 14px', fontSize: '0.78rem' }}
          >
            <Clock size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
            <BtnTxt>History ({combinedHistory.length})</BtnTxt>
          </Button3D>
        </div>
      </div>

      {/* Global Error Banner */}
      {error && (
        <CardRaised style={{
          padding: '14px 18px', marginBottom: '20px',
          borderLeft: '4px solid var(--danger)',
          background: 'rgba(239, 68, 68, 0.08)',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <AlertTriangle color="var(--danger)" size={18} />
            <span style={{ fontSize: '0.86rem', color: 'var(--danger)', fontWeight: 600 }}>{error}</span>
          </div>
          <Button3D onClick={() => setError(null)} style={{ padding: '4px 8px', fontSize: '0.72rem' }}>
            <BtnTxt>Dismiss</BtnTxt>
          </Button3D>
        </CardRaised>
      )}

      {/* ═══════════════════════════════════════════════════════════════════════
          VIEW 1: UPLOAD (Drag & Drop Zone)
          ═══════════════════════════════════════════════════════════════════════ */}
      {activeView === 'upload' && (
        <div>
          <CardRaised style={{ padding: '48px 24px', textAlign: 'center', marginBottom: '24px' }}>
            <input
              type="file"
              ref={fileInputRef}
              accept=".mp4,.avi,.mov,.mkv,.webm,.m4v,.jpg,.jpeg,.png,.webp,.bmp"
              style={{ display: 'none' }}
              onChange={(e) => handleUploadFiles(e.target.files)}
            />

            <div
              onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(e) => { e.preventDefault(); setIsDragging(false); handleUploadFiles(e.dataTransfer.files) }}
              onClick={() => fileInputRef.current?.click()}
              style={{
                border: `2px dashed ${isDragging ? 'var(--accent)' : 'var(--glass-border)'}`,
                borderRadius: '16px',
                padding: '48px 20px',
                cursor: 'pointer',
                background: isDragging ? 'var(--accent-soft)' : 'var(--surface)',
                transition: 'all 0.2s ease',
                maxWidth: '680px',
                margin: '0 auto',
              }}
            >
              <div style={{
                width: '68px', height: '68px', borderRadius: '50%',
                background: 'var(--surface-2)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                margin: '0 auto 16px',
                boxShadow: 'var(--shadow-sm)'
              }}>
                <Upload size={32} color="var(--accent)" />
              </div>

              <h2 style={{ fontSize: '1.2rem', fontWeight: 700, margin: '0 0 8px' }}>
                Drop factory or workshop footage — or a single photo — here
              </h2>
              <p style={{ fontSize: '0.85rem', color: 'var(--text-subtle)', margin: '0 0 16px' }}>
                Video: MP4, AVI, MOV, MKV · Up to 2 GB &nbsp;·&nbsp; Image: JPG, PNG, WEBP, BMP
              </p>

              <div style={{ display: 'inline-block' }}>
                <Button3D blue style={{ padding: '10px 22px', fontSize: '0.86rem' }}>
                  <FileVideo size={16} style={{ marginRight: '8px', verticalAlign: 'middle' }} />
                  <BtnTxt>{imageAnalyzing ? 'Analyzing image…' : 'Select File from Computer'}</BtnTxt>
                </Button3D>
              </div>

              <p style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginTop: '16px' }}>
                ⚡ Multi-person pose tracking, hand/object contact, object detection, scale-invariant
                activity analysis, and web-ready video burn-in all run automatically.
              </p>
            </div>
          </CardRaised>

          {/* Phase H: pick which detector backend(s) run for the NEXT upload
              — seeded from Settings' active set, adjustable per upload
              without changing Settings itself. Works for both video and
              image uploads (the object-detector stage in both). */}
          {detectorBackendsInfo && (
            <CardRaised style={{ padding: '18px 20px', marginBottom: '24px' }}>
              <div style={{ fontSize: '0.82rem', fontWeight: 700, marginBottom: '4px' }}>
                Detection Models for This Upload
              </div>
              <div style={{ fontSize: '0.74rem', color: 'var(--text-subtle)', marginBottom: '12px' }}>
                Which model(s) look for tools/objects in this upload — pick one to test it alone, or
                several to compare. Defaults to whatever's active in Settings.
              </div>
              <BackendChips
                backends={detectorBackendsInfo.backends}
                selected={uploadBackends || []}
                onToggle={toggleUploadBackend}
              />
              <ConfidenceField
                value={uploadConfidence}
                onChange={setUploadConfidence}
                placeholder={defaultConfidence}
              />
            </CardRaised>
          )}

          {/* Quick past runs list */}
          {combinedHistory.length > 0 && (
            <CardRaised style={{ padding: '20px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>Recent Analyses</h3>
                <button
                  onClick={() => setActiveView('history')}
                  style={{ background: 'none', border: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: '0.78rem', fontWeight: 600 }}
                >
                  View All ({combinedHistory.length}) →
                </button>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: '12px' }}>
                {combinedHistory.slice(0, 4).map((item) => (
                  <div
                    key={item.id}
                    onClick={() => openHistoryItem(item)}
                    style={{
                      padding: '12px 14px', borderRadius: '10px',
                      background: 'var(--surface-2)', border: '1px solid var(--glass-border)',
                      cursor: 'pointer', transition: 'transform 0.15s ease',
                      display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                      {item.kind === 'image'
                        ? <FileText size={15} color="var(--secondary)" style={{ flexShrink: 0 }} />
                        : <FileVideo size={15} color="var(--accent)" style={{ flexShrink: 0 }} />}
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 600, fontSize: '0.82rem', marginBottom: '2px', wordBreak: 'break-all' }}>
                          {item.label}
                        </div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)' }}>
                          {fmtDate(item.date)} · {item.kind === 'image' ? 'Image' : 'Video'}
                        </div>
                      </div>
                    </div>
                    <ChevronRight size={16} color="var(--text-subtle)" style={{ flexShrink: 0 }} />
                  </div>
                ))}
              </div>
            </CardRaised>
          )}
        </div>
      )}

      {/* ═══════════════════════════════════════════════════════════════════════
          VIEW 2: PROCESSING (Live Progress & Stage Tracker)
          ═══════════════════════════════════════════════════════════════════════ */}
      {activeView === 'processing' && (
        <CardRaised style={{ padding: '48px 32px', textAlign: 'center', maxWidth: '640px', margin: '40px auto' }}>
          <div style={{ marginBottom: '20px' }}>
            <RefreshCw
              size={36}
              color="var(--accent)"
              style={{ animation: 'spin 2s linear infinite' }}
            />
          </div>

          <h2 style={{ fontSize: '1.25rem', fontWeight: 700, margin: '0 0 6px' }}>
            {statusData?.stage || 'Analyzing Video...'}
          </h2>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-subtle)', margin: '0 0 24px' }}>
            Analysis ID: <code style={{ fontFamily: 'monospace', color: 'var(--accent)' }}>{currentAnalysisId}</code>
          </p>

          {/* Progress Bar */}
          <div style={{
            background: 'var(--surface-2)',
            height: '14px',
            borderRadius: '7px',
            overflow: 'hidden',
            marginBottom: '16px',
            boxShadow: 'inset 1px 1px 3px rgba(0,0,0,0.2)'
          }}>
            <div style={{
              background: 'linear-gradient(90deg, var(--accent), #3b82f6)',
              height: '100%',
              width: `${Math.round((statusData?.progress || 0) * 100)}%`,
              transition: 'width 0.4s ease',
              borderRadius: '7px',
            }} />
          </div>

          <div style={{
            display: 'flex', justifyContent: 'space-between',
            fontSize: '0.78rem', color: 'var(--text-subtle)', marginBottom: '32px'
          }}>
            <span>Progress: {Math.round((statusData?.progress || 0) * 100)}%</span>
            {statusData?.frames_total > 0 && (
              <span>Frames: {statusData?.frames_done || 0} / {statusData?.frames_total}</span>
            )}
            {statusData?.eta_seconds != null && (
              <span>ETA: {fmtDuration(statusData?.eta_seconds)}</span>
            )}
          </div>

          <Button3D danger onClick={handleCancel} style={{ padding: '8px 20px', fontSize: '0.82rem' }}>
            <X size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
            <BtnTxt>Cancel Analysis</BtnTxt>
          </Button3D>
        </CardRaised>
      )}

      {/* ═══════════════════════════════════════════════════════════════════════
          VIEW 3a: IMAGE RESULTS (single-frame — no video player/timeline)
          ═══════════════════════════════════════════════════════════════════════ */}
      {activeView === 'results' && imageResult && (
        <CardRaised style={{ padding: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
            <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>
              {imageResult.source_filename || 'Image Analysis'}
            </h3>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                Single-frame result — no timeline, no video output
              </span>
              {imageResult.analysis_id && (
                <Button3D onClick={() => openRerunPicker('image')} style={{ padding: '5px 10px', fontSize: '0.72rem' }}>
                  <RotateCcw size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>Re-run</BtnTxt>
                </Button3D>
              )}
            </div>
          </div>
          <div style={{ display: 'flex', gap: '20px', flexWrap: 'wrap', alignItems: 'flex-start' }}>
            {imageResult.annotated_image_b64 && (
              <img
                src={`data:image/png;base64,${imageResult.annotated_image_b64}`}
                alt="Annotated result"
                style={{ flex: '1 1 320px', minWidth: '280px', maxWidth: '520px', width: '100%', borderRadius: '10px', border: '1px solid var(--glass-border)', display: 'block' }}
              />
            )}
            <div style={{ flex: '1 1 260px', minWidth: '240px', display: 'flex', flexDirection: 'column', gap: '6px', maxHeight: '480px', overflowY: 'auto' }}>
              {(imageResult.pose_detections || []).length > 0 && (
                <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: '2px' }}>
                  People ({imageResult.pose_detections.length})
                </div>
              )}
              {(imageResult.pose_detections || []).map((d, i) => (
                <div key={`p-${i}`} style={{ fontSize: '0.78rem', color: 'var(--text-subtle)' }}>
                  Person · conf {Math.round((d.confidence || 0) * 100)}%
                </div>
              ))}
              {(imageResult.hand_object_detections || []).length > 0 && (
                <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', margin: '8px 0 2px' }}>
                  Hand/Object Contact ({imageResult.hand_object_detections.length})
                </div>
              )}
              {(imageResult.hand_object_detections || []).map((d, i) => (
                <div key={`h-${i}`} style={{ fontSize: '0.78rem', color: 'var(--text-subtle)' }}>
                  {d.side} hand · {d.contact_state}{d.object_bbox ? ' (holding object)' : ''}
                </div>
              ))}
              {(imageResult.mp_hands || []).length > 0 && (
                <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', margin: '8px 0 2px' }}>
                  Hand Landmarks ({imageResult.mp_hands.length})
                </div>
              )}
              {(imageResult.mp_hands || []).map((h, i) => (
                <div key={`mh-${i}`} style={{ fontSize: '0.78rem', color: 'var(--text-subtle)' }}>
                  {h.handedness} hand · 21 landmarks · conf {Math.round((h.score || 0) * 100)}%
                </div>
              ))}
              {imageResult.mp_holistic?.present && (
                <>
                  <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', margin: '8px 0 2px' }}>
                    Holistic Landmarks
                  </div>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)' }}>
                    {[imageResult.mp_holistic.pose && 'body', imageResult.mp_holistic.face && 'face', imageResult.mp_holistic.left_hand && 'left hand', imageResult.mp_holistic.right_hand && 'right hand'].filter(Boolean).join(', ')}
                  </div>
                </>
              )}
              {(imageResult.object_detections || []).length > 0 && (
                <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', margin: '8px 0 2px' }}>
                  Object Detections ({imageResult.object_detections.length})
                </div>
              )}
              {(imageResult.object_detections || []).map((d, i) => {
                const backendKey = (d.detected_by || [])[0]
                const backendLabel = backendKey
                  ? (detectorBackendsInfo?.backends || []).find(b => b.key === backendKey)?.name || backendKey
                  : null
                return (
                  <div key={`o-${i}`} style={{ fontSize: '0.78rem', color: 'var(--text-subtle)' }}>
                    {d.matched_name ? <strong style={{ color: 'var(--accent)' }}>{d.matched_name}</strong> : d.class_label}
                    {' '}· conf {Math.round((d.confidence || 0) * 100)}%
                    {backendLabel && <span style={{ color: 'var(--text-muted)' }}> · {backendLabel}</span>}
                  </div>
                )
              })}
              {!(imageResult.pose_detections || []).length && !(imageResult.hand_object_detections || []).length && !(imageResult.object_detections || []).length && !(imageResult.mp_hands || []).length && !imageResult.mp_holistic?.present && (
                <div style={{ fontSize: '0.8rem', color: 'var(--text-subtle)' }}>
                  No detections for the enabled stage(s). If you expected a tool, check Settings →
                  Custom Detection Prompts includes it. If you expected a general object (phone, chair,
                  cup, laptop, etc), turn on Settings → Detection Models → "Also Detect Common Objects" —
                  it's off by default.
                </div>
              )}
            </div>
          </div>
        </CardRaised>
      )}

      {/* ═══════════════════════════════════════════════════════════════════════
          VIEW 3: RESULTS (Video Player, Stats, Cards, Timeline, Events, Report)
          ═══════════════════════════════════════════════════════════════════════ */}
      {activeView === 'results' && analysisDetails && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>

          {/* Top Bar: Headline Stats */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '12px' }}>
            <CardRaised style={{ padding: '14px 16px' }}>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', textTransform: 'uppercase', fontWeight: 700 }}>
                People Detected
              </div>
              <div style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--accent)', marginTop: '4px' }}>
                {analysisDetails.summary?.unique_persons || 0}
              </div>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                Max simultaneous: {analysisDetails.summary?.max_simultaneous_persons || 0}
              </div>
            </CardRaised>

            <CardRaised style={{ padding: '14px 16px' }}>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', textTransform: 'uppercase', fontWeight: 700 }}>
                Working Rate
              </div>
              <div style={{ fontSize: '1.6rem', fontWeight: 800, color: '#22c55e', marginTop: '4px' }}>
                {Math.round((analysisDetails.summary?.aggregate?.activity_rate || 0) * 100)}%
              </div>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                Working: {fmtDuration(analysisDetails.summary?.aggregate?.working_seconds ?? analysisDetails.summary?.aggregate?.active_seconds)}
              </div>
            </CardRaised>

            <CardRaised style={{ padding: '14px 16px' }}>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', textTransform: 'uppercase', fontWeight: 700 }}>
                Not-Working Time
              </div>
              <div style={{ fontSize: '1.6rem', fontWeight: 800, color: '#ef4444', marginTop: '4px' }}>
                {fmtDuration(analysisDetails.summary?.aggregate?.not_working_seconds ?? (
                  (analysisDetails.summary?.aggregate?.idle_seconds || 0) +
                  (analysisDetails.summary?.aggregate?.prolonged_idle_seconds || 0)
                ))}
              </div>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                Lying / still / off-task
              </div>
            </CardRaised>

            <CardRaised style={{ padding: '14px 16px' }}>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', textTransform: 'uppercase', fontWeight: 700 }}>
                Video Duration
              </div>
              <div style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--text)', marginTop: '4px' }}>
                {fmtDuration(analysisDetails.summary?.duration_seconds)}
              </div>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                {analysisDetails.summary?.frames_total} frames @ {analysisDetails.summary?.source_fps} fps
              </div>
            </CardRaised>

            {(analysisDetails.summary?.mp_landmarks?.hand_enabled || analysisDetails.summary?.mp_landmarks?.holistic_enabled) && (() => {
              const m = analysisDetails.summary.mp_landmarks
              return (
                <CardRaised style={{ padding: '14px 16px' }}>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', textTransform: 'uppercase', fontWeight: 700 }}>
                    Hand Landmarks
                  </div>
                  {m.hand_enabled ? (
                    <>
                      <div style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--text)', marginTop: '4px' }}>
                        {m.max_simultaneous_hands}
                        <span style={{ fontSize: '0.8rem', fontWeight: 700, color: 'var(--text-muted)', marginLeft: '6px' }}>max hands</span>
                      </div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                        {m.hand_available === false ? 'Model not downloaded (Settings → Models)' : `Hands in ${m.frames_with_hands}/${m.hand_samples} samples · L ${m.left_hand_detections} · R ${m.right_hand_detections}`}
                      </div>
                    </>
                  ) : null}
                  {m.holistic_enabled && (
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '4px' }}>
                      {m.holistic_available === false ? 'Holistic: model not downloaded' : `Holistic: person tracked in ${m.holistic_frames_with_person} samples`}
                    </div>
                  )}
                </CardRaised>
              )
            })()}
          </div>

          {/* Video full-width, then everything else below in equal bounded cards */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
              <CardRaised style={{ padding: '14px', overflow: 'hidden' }}>
                <div style={{
                  position: 'relative', background: '#090d16', borderRadius: '12px',
                  overflow: 'hidden', minHeight: '340px', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  boxShadow: 'inset 0 0 20px rgba(0,0,0,0.6)'
                }}>
                  {videoError ? (
                    <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-muted)' }}>
                      <AlertTriangle size={36} color="var(--warning)" style={{ margin: '0 auto 12px' }} />
                      <div style={{ fontSize: '0.92rem', fontWeight: 600, color: 'var(--text)' }}>
                        Video preview not available in this browser
                      </div>
                      <p style={{ fontSize: '0.78rem', maxWidth: '360px', margin: '6px auto 14px' }}>
                        You can download the full annotated video below to view all boxes and skeletons in high resolution.
                      </p>
                      <a href={`${API_BASE}/${currentAnalysisId}/download/annotated`} download style={{ textDecoration: 'none' }}>
                        <Button3D blue style={{ padding: '6px 14px', fontSize: '0.78rem' }}>
                          <Download size={13} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
                          <BtnTxt>Download MP4 File</BtnTxt>
                        </Button3D>
                      </a>
                    </div>
                  ) : (
                    <div style={{ position: 'relative', width: '100%' }}>
                      <video
                        ref={videoRef}
                        controls
                        playsInline
                        preload="auto"
                        style={{ width: '100%', maxHeight: '66vh', borderRadius: '12px', display: 'block' }}
                        src={`${API_BASE}/${currentAnalysisId}/video`}
                        onPlay={() => setIsPlaying(true)}
                        onPause={() => setIsPlaying(false)}
                        onTimeUpdate={(e) => setCurrentTime(e.target.currentTime)}
                        onLoadedMetadata={(e) => setVideoDuration(e.target.duration)}
                        onError={() => setVideoError(true)}
                      />
                    </div>
                  )}
                </div>

                {/* Enhanced Player Control Strip */}
                <div style={{
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                  marginTop: '12px', padding: '0 4px', flexWrap: 'wrap', gap: '8px'
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Button3D
                      onClick={togglePlay}
                      style={{ padding: '6px 12px', fontSize: '0.76rem', minWidth: '70px' }}
                    >
                      {isPlaying ? (
                        <><Pause size={13} style={{ marginRight: '4px', verticalAlign: 'middle' }} /><BtnTxt>Pause</BtnTxt></>
                      ) : (
                        <><Play size={13} style={{ marginRight: '4px', verticalAlign: 'middle' }} /><BtnTxt>Play</BtnTxt></>
                      )}
                    </Button3D>

                    <Button3D onClick={() => skipTime(-5)} title="Rewind 5 seconds" style={{ padding: '6px 10px' }}>
                      <Rewind size={13} />
                    </Button3D>

                    <Button3D onClick={() => skipTime(5)} title="Forward 5 seconds" style={{ padding: '6px 10px' }}>
                      <FastForward size={13} />
                    </Button3D>

                    <span style={{ fontSize: '0.78rem', fontFamily: 'monospace', fontWeight: 600, marginLeft: '6px', color: 'var(--text)' }}>
                      {fmtDuration(currentTime)} / {fmtDuration(dur)}
                    </span>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    {/* Playback speed selector */}
                    <div style={{ display: 'flex', background: 'var(--surface-2)', borderRadius: '6px', padding: '2px', border: '1px solid var(--glass-border)' }}>
                      {[0.5, 1.0, 1.5, 2.0].map((rate) => (
                        <button
                          key={rate}
                          onClick={() => changePlaybackRate(rate)}
                          style={{
                            border: 'none',
                            background: playbackRate === rate ? 'var(--accent)' : 'transparent',
                            color: playbackRate === rate ? '#fff' : 'var(--text-subtle)',
                            borderRadius: '4px',
                            padding: '3px 7px',
                            fontSize: '0.68rem',
                            fontWeight: 700,
                            cursor: 'pointer',
                          }}
                        >
                          {rate}x
                        </button>
                      ))}
                    </div>

                    <a
                      href={`${API_BASE}/${currentAnalysisId}/download/annotated`}
                      download
                      style={{ textDecoration: 'none' }}
                    >
                      <Button3D blue style={{ padding: '6px 12px', fontSize: '0.74rem' }}>
                        <Download size={13} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                        <BtnTxt>Download MP4</BtnTxt>
                      </Button3D>
                    </a>
                  </div>
                </div>
              </CardRaised>

              {/* Second output video — object detections only (boxes +
                  names), no pose/skeleton overlay, so it complements the
                  body/pose video above instead of duplicating it. Both come
                  from the same single upload. */}
              <CardRaised style={{ padding: '16px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '10px' }}>
                  <h3 style={{ margin: 0, fontSize: '0.88rem', fontWeight: 700 }}>
                    Object Detection Video
                    {(analysisDetails?.detector_backends?.length || 0) > 1 &&
                      ` — ${analysisDetails.detector_backends.length} models run`}
                  </h3>
                  <Button3D onClick={() => openRerunPicker('video')} style={{ padding: '5px 10px', fontSize: '0.72rem' }}>
                    <RotateCcw size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                    <BtnTxt>Re-run</BtnTxt>
                  </Button3D>
                </div>
                {(analysisDetails?.detector_backends?.length || 0) > 1 ? (
                  /* Phase K: every active backend's video shown side-by-side
                     at once — replaces the old single-video + tab-switcher,
                     which made it easy to miss that N separate results
                     exist, especially when they all happened to find
                     nothing. */
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '14px' }}>
                    {analysisDetails.detector_backends.map(b => {
                      const count = (objectDetectionsByBackend[b.key] || []).length
                      const downloadKey = b.primary ? 'objects' : `objects_${b.key}`
                      return (
                        <div key={b.key}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                            <span style={{ fontSize: '0.78rem', fontWeight: 700 }}>
                              {b.name} — {count} object{count === 1 ? '' : 's'}
                            </span>
                            <a href={`${API_BASE}/${currentAnalysisId}/download/${downloadKey}`} download style={{ textDecoration: 'none' }}>
                              <Button3D style={{ padding: '4px 8px', fontSize: '0.68rem' }}>
                                <Download size={11} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                                <BtnTxt>Download</BtnTxt>
                              </Button3D>
                            </a>
                          </div>
                          <video
                            controls
                            playsInline
                            preload="metadata"
                            style={{ width: '100%', maxHeight: '38vh', borderRadius: '10px', display: 'block', background: '#000' }}
                            src={`${API_BASE}/${currentAnalysisId}/video?kind=objects${b.primary ? '' : `&backend=${encodeURIComponent(b.key)}`}`}
                          />
                        </div>
                      )
                    })}
                  </div>
                ) : (
                  <>
                    <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '8px' }}>
                      <a href={`${API_BASE}/${currentAnalysisId}/download/objects`} download style={{ textDecoration: 'none' }}>
                        <Button3D style={{ padding: '5px 10px', fontSize: '0.72rem' }}>
                          <Download size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                          <BtnTxt>Download</BtnTxt>
                        </Button3D>
                      </a>
                    </div>
                    <video
                      controls
                      playsInline
                      preload="metadata"
                      style={{ width: '100%', maxHeight: '50vh', borderRadius: '10px', display: 'block', background: '#000' }}
                      src={`${API_BASE}/${currentAnalysisId}/video?kind=objects`}
                    />
                  </>
                )}
              </CardRaised>

              {/* Interactive Timeline Strip with Live Playhead */}
              <CardRaised style={{ padding: '16px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Activity size={16} color="var(--accent)" />
                    <h3 style={{ margin: 0, fontSize: '0.88rem', fontWeight: 700 }}>Activity Timeline per Person</h3>
                  </div>
                  <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                    Current Time: <strong style={{ color: 'var(--accent)' }}>{fmtDuration(currentTime)}</strong> · Click anywhere to seek
                  </span>
                </div>
                {contactEvents.length > 0 && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.68rem', color: 'var(--text-subtle)', marginBottom: '8px' }}>
                    <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2, background: CONTACT_EVENT_COLORS.OBJECT_INTERACTION }} />
                    hand/object contact
                  </div>
                )}

                {/* Timeline Bands Container — bounded + scrollable for long videos */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', position: 'relative', maxHeight: '300px', overflowY: 'auto', paddingRight: '4px' }}>
                  {analysisDetails.summary?.persons?.map((person) => {
                    const pRows = timelineRows.filter(r => parseInt(r.track_id) === person.track_id)
                    // LEVEL 15 — additive: this person's closed hand/object contact events.
                    const pContacts = contactEvents.filter(c => parseInt(c.worker_track_id) === person.track_id)

                    return (
                      <div key={person.track_id} style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                        <span style={{
                          fontSize: '0.74rem', fontWeight: 800, width: '48px',
                          color: STATE_COLORS[person.final_state] || 'var(--text)',
                          fontFamily: 'monospace'
                        }}>
                          {formatTrackName(person.track_id)}
                        </span>

                        <div
                          style={{
                            flex: 1, height: '22px', background: 'var(--surface-2)',
                            borderRadius: '6px', position: 'relative', overflow: 'hidden',
                            cursor: 'pointer', border: '1px solid var(--glass-border)'
                          }}
                          onClick={(e) => {
                            const rect = e.currentTarget.getBoundingClientRect()
                            const clickPos = (e.clientX - rect.left) / rect.width
                            seekVideo(clickPos * dur)
                          }}
                        >
                          {pRows.length > 0 ? (
                            pRows.map((r, i) => {
                              const pos = (parseFloat(r.timestamp) / dur) * 100
                              const col = STATE_COLORS[r.state] || '#94a3b8'
                              return (
                                <div
                                  key={i}
                                  title={`${r.timestamp}s: ${r.posture} · ${r.state}`}
                                  style={{
                                    position: 'absolute',
                                    left: `${pos}%`,
                                    width: '3.5px',
                                    top: 0,
                                    bottom: 0,
                                    background: col,
                                  }}
                                />
                              )
                            })
                          ) : (
                            <div
                              style={{
                                position: 'absolute',
                                left: `${(person.first_seen / dur) * 100}%`,
                                width: `${Math.max(1, ((person.last_seen - person.first_seen) / dur) * 100)}%`,
                                top: 0, bottom: 0,
                                background: STATE_COLORS[person.final_state] || 'var(--accent)',
                                opacity: 0.8
                              }}
                            />
                          )}

                          {/* Live Playhead Needle */}
                          <div
                            style={{
                              position: 'absolute',
                              left: `${(currentTime / dur) * 100}%`,
                              top: 0,
                              bottom: 0,
                              width: '2px',
                              background: '#ef4444',
                              boxShadow: '0 0 6px #ef4444',
                              zIndex: 10,
                              pointerEvents: 'none',
                            }}
                          />
                        </div>
                      </div>

                      {/* LEVEL 15 — additive: hand/object contact-event ticks, only
                          rendered when this job actually recorded any for this person. */}
                      {pContacts.length > 0 && (
                        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                          <span style={{ width: '48px' }} />
                          <div style={{ flex: 1, height: '8px', background: 'var(--surface-2)', borderRadius: '3px', position: 'relative', overflow: 'hidden' }}>
                            {pContacts.map((c, i) => {
                              const pos = (parseFloat(c.start_ts) / dur) * 100
                              const width = Math.max(0.5, ((parseFloat(c.end_ts) - parseFloat(c.start_ts)) / dur) * 100)
                              const col = CONTACT_EVENT_COLORS[c.event_type] || '#94a3b8'
                              return (
                                <div
                                  key={c.event_id || i}
                                  title={`${c.event_type} · ${c.start_ts?.toFixed?.(1)}s–${c.end_ts?.toFixed?.(1)}s`}
                                  style={{ position: 'absolute', left: `${pos}%`, width: `${width}%`, top: 0, bottom: 0, background: col }}
                                />
                              )
                            })}
                          </div>
                        </div>
                      )}
                      </div>
                    )
                  })}
                </div>

                {/* Timeline Time Ruler */}
                <div style={{
                  display: 'flex', justifyContent: 'space-between',
                  fontSize: '0.68rem', color: 'var(--text-muted)',
                  marginLeft: '60px', marginTop: '6px', fontFamily: 'monospace'
                }}>
                  <span>0:00</span>
                  <span>{fmtDuration(dur * 0.25)}</span>
                  <span>{fmtDuration(dur * 0.50)}</span>
                  <span>{fmtDuration(dur * 0.75)}</span>
                  <span>{fmtDuration(dur)}</span>
                </div>

                {/* Timeline Legend */}
                <div style={{
                  display: 'flex', gap: '14px', flexWrap: 'wrap',
                  marginTop: '12px', paddingTop: '10px', borderTop: '1px solid var(--glass-border)',
                  fontSize: '0.72rem'
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <div style={{ width: '10px', height: '10px', borderRadius: '2px', background: '#22c55e' }} />
                    <span>Active / Working</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <div style={{ width: '10px', height: '10px', borderRadius: '2px', background: '#f59e0b' }} />
                    <span>Low Movement</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <div style={{ width: '10px', height: '10px', borderRadius: '2px', background: '#f97316' }} />
                    <span>Idle</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <div style={{ width: '10px', height: '10px', borderRadius: '2px', background: '#ef4444' }} />
                    <span>Prolonged Idle</span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <div style={{ width: '10px', height: '10px', borderRadius: '2px', background: '#d946ef' }} />
                    <span>Lying Down</span>
                  </div>
                </div>
              </CardRaised>
            </div>

            {/* Persons Breakdown — full-width grid of equal cards, bounded + scrollable */}
            <CardRaised style={{ padding: '16px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', flexWrap: 'wrap', gap: '6px' }}>
                <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>
                  Persons Breakdown ({analysisDetails.summary?.persons?.length || 0})
                </h3>
                <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>Click a card to jump &amp; pause at that appearance</span>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(232px, 1fr))', gap: '10px', maxHeight: '56vh', overflowY: 'auto', paddingRight: '4px' }}>
                {analysisDetails.summary?.persons?.map((person) => {
                  const notWorking = person.final_verdict === 'not_working'
                  const stateColor = notWorking ? '#ef4444' : (STATE_COLORS[person.final_state] || '#22c55e')
                  const isVisibleNow = currentTime >= person.first_seen && currentTime <= person.last_seen

                  return (
                    <div
                      key={person.track_id}
                      onClick={() => seekVideoPaused(person.first_seen)}
                      style={{
                        padding: '14px 16px', borderRadius: '12px',
                        background: isVisibleNow ? 'rgba(34, 211, 238, 0.08)' : 'var(--surface-2)',
                        border: `1.5px solid ${isVisibleNow ? 'var(--accent)' : 'var(--glass-border)'}`,
                        cursor: 'pointer', transition: 'all 0.15s ease',
                      }}
                      onMouseEnter={(e) => {
                        if (!isVisibleNow) e.currentTarget.style.borderColor = stateColor
                      }}
                      onMouseLeave={(e) => {
                        if (!isVisibleNow) e.currentTarget.style.borderColor = 'var(--glass-border)'
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '8px' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <span style={{
                            padding: '3px 8px', borderRadius: '6px',
                            background: stateColor, color: '#fff',
                            fontSize: '0.78rem', fontWeight: 800, fontFamily: 'monospace'
                          }}>
                            {formatTrackName(person.track_id)}
                          </span>
                          <span style={{ fontWeight: 700, fontSize: '0.86rem' }}>
                            {person.dominant_posture}
                          </span>
                          {isVisibleNow && (
                            <span style={{
                              fontSize: '0.68rem', padding: '1px 6px', borderRadius: '4px',
                              background: 'var(--accent-soft)', color: 'var(--accent)', fontWeight: 700
                            }}>
                              IN FRAME
                            </span>
                          )}
                        </div>

                        <span style={{
                          fontSize: '0.72rem', fontWeight: 800,
                          color: stateColor, textTransform: 'uppercase'
                        }}>
                          {notWorking ? 'Not Working' : 'Working'}
                        </span>
                      </div>

                      {/* Stats grid */}
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px', fontSize: '0.74rem', color: 'var(--text-subtle)' }}>
                        <div>Visible: <strong>{fmtDuration(person.visible_seconds)}</strong> ({fmtDuration(person.first_seen)} → {fmtDuration(person.last_seen)})</div>
                        <div>Working: <strong style={{ color: '#22c55e' }}>{fmtDuration(person.working_seconds ?? person.active_seconds)}</strong></div>
                        <div>Not working: <strong style={{ color: '#ef4444' }}>{fmtDuration(person.not_working_seconds ?? person.idle_seconds)}</strong></div>
                        <div>Move score: <strong>{Math.round((person.avg_move_score || 0) * 100)}%</strong></div>
                      </div>

                      {/* Working Rate Progress Bar */}
                      <div style={{ marginTop: '10px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.70rem', marginBottom: '3px' }}>
                          <span>Working %</span>
                          <strong>{Math.round(person.activity_rate * 100)}%</strong>
                        </div>
                        <div style={{ height: '6px', borderRadius: '3px', background: 'var(--surface)', overflow: 'hidden' }}>
                          <div style={{
                            height: '100%',
                            width: `${Math.round(person.activity_rate * 100)}%`,
                            background: '#22c55e',
                            borderRadius: '3px'
                          }} />
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            </CardRaised>
          </div>

          {/* Ad-hoc, post-LEVEL 16 — Object Detections (LEVEL 6's data;
              first time it's ever rendered). Shown whenever this job
              actually requested the object-detector stage, whether or
              not it found anything — a silent "hide the whole section"
              on zero results was indistinguishable from the feature
              being broken; an explicit empty state disambiguates that
              the detector ran correctly and simply found nothing. Bug
              fix: this used to claim a fixed COCO-80-class limitation —
              stale since the open-vocabulary system (Phase 1) replaced
              that; detection now looks for whatever's configured in
              Settings → Custom Detection Prompts, so zero results means
              either that list doesn't include what's in frame or no
              model is currently active, not a hardcoded class ceiling. */}
          {(() => {
            const backends = analysisDetails?.detector_backends?.length > 0
              ? analysisDetails.detector_backends
              : [{ key: '_legacy', name: 'Detector', primary: true }]
            const totalCount = backends.reduce((sum, b) => sum + (objectDetectionsByBackend[b.key] || []).length, 0)
            if (totalCount === 0 && !analysisDetails?.meta?.enabled_stages?.object_detector) return null
            return (
              <CardRaised style={{ padding: '16px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                  <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>
                    Object Detections ({totalCount})
                  </h3>
                  <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                    Click a row to seek · "Name this object" saves it for future re-identification
                  </span>
                </div>
                {totalCount === 0 ? (
                  <p style={{ fontSize: '0.82rem', color: 'var(--text-subtle)', padding: '12px 0' }}>
                    No objects detected in this recording. Detection looks for whatever's in Settings →
                    Custom Detection Prompts (not a fixed class list) — for general objects (phone, chair,
                    cup, laptop, etc), turn on Settings → Detection Models → "Also Detect Common Objects"
                    too, it's off by default. If the vocabulary is right but nothing's still found, try
                    re-running with a lower confidence — real footage (especially wide/distant shots) often
                    needs well below the 0.4 default. Check Settings → Detection Models if no model is
                    currently active either.
                  </p>
                ) : backends.length > 1 ? (
                  /* Phase K: one block per backend, side-by-side with the
                     videos above, instead of one shared list. */
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
                    {backends.map(b => {
                      const dets = objectDetectionsByBackend[b.key] || []
                      return (
                        <div key={b.key}>
                          <div style={{ fontSize: '0.82rem', fontWeight: 700, marginBottom: '6px' }}>
                            {b.name} ({dets.length})
                          </div>
                          {dets.length === 0 ? (
                            <p style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', margin: '0 0 4px' }}>
                              No detections from this model.
                            </p>
                          ) : renderObjectDetectionsTable(dets, b.key)}
                        </div>
                      )
                    })}
                  </div>
                ) : renderObjectDetectionsTable(objectDetectionsByBackend[backends[0].key] || [], backends[0].key)}
              </CardRaised>
            )
          })()}

          {/* Events Table & Styled Executive Report */}
          <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.2fr) minmax(0, 1fr)', gap: '20px' }}>

            {/* Debounced Events Table */}
            <CardRaised style={{ padding: '20px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>
                    Debounced Activity Episodes ({analysisDetails.events?.length || 0})
                  </h3>
                  <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                    Continuous stretches of idle or anomalous activity
                  </span>
                </div>
              </div>

              {(!analysisDetails.events || analysisDetails.events.length === 0) ? (
                <p style={{ fontSize: '0.82rem', color: 'var(--text-subtle)', textAlign: 'center', padding: '20px 0' }}>
                  No idle or anomalous episodes detected. All workers were active throughout their visible duration.
                </p>
              ) : (
                <div style={{ overflowX: 'auto', maxHeight: '420px' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--glass-border)', textAlign: 'left', color: 'var(--text-muted)' }}>
                        <th style={{ padding: '8px 6px' }}>Event</th>
                        <th style={{ padding: '8px 6px' }}>Person</th>
                        <th style={{ padding: '8px 6px' }}>Type</th>
                        <th style={{ padding: '8px 6px' }}>Start</th>
                        <th style={{ padding: '8px 6px' }}>Duration</th>
                        <th style={{ padding: '8px 6px' }}>Posture</th>
                        <th style={{ padding: '8px 6px' }}>Snapshot</th>
                        <th style={{ padding: '8px 6px', textAlign: 'right' }}>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {analysisDetails.events.map((ev) => {
                        const col = STATE_COLORS[ev.type] || 'var(--text)'
                        return (
                          <tr key={ev.event_id} style={{ borderBottom: '1px solid var(--glass-border-soft)' }}>
                            <td style={{ padding: '8px 6px', fontWeight: 600 }}>{ev.event_id}</td>
                            <td style={{ padding: '8px 6px', fontWeight: 700 }}>{formatTrackName(ev.track_id)}</td>
                            <td style={{ padding: '8px 6px' }}>
                              <span style={{
                                padding: '2px 6px', borderRadius: '4px',
                                background: `${col}22`, color: col, fontWeight: 700, fontSize: '0.70rem'
                              }}>
                                {ev.type === 'SMOKING' ? 'SMOKING (est.)' : ev.type}
                              </span>
                            </td>
                            <td style={{ padding: '8px 6px' }}>{fmtDuration(ev.start_ts)}</td>
                            <td style={{ padding: '8px 6px' }}>{fmtDuration(ev.duration_seconds)}</td>
                            <td style={{ padding: '8px 6px' }}>{ev.posture_during}</td>
                            <td style={{ padding: '8px 6px' }}>
                              {ev.snapshot ? (
                                <img
                                  src={`/api/video-analysis/${currentAnalysisId}/snapshot/${ev.snapshot.split('/').pop()}`}
                                  alt="snapshot"
                                  onClick={() => setPreviewSnapshot(`/api/video-analysis/${currentAnalysisId}/snapshot/${ev.snapshot.split('/').pop()}`)}
                                  style={{
                                    width: '32px', height: '32px', objectFit: 'cover',
                                    borderRadius: '4px', cursor: 'pointer', border: '1px solid var(--glass-border)'
                                  }}
                                />
                              ) : '—'}
                            </td>
                            <td style={{ padding: '8px 6px', textAlign: 'right' }}>
                              <Button3D
                                onClick={() => seekVideo(ev.start_ts)}
                                style={{ padding: '3px 8px', fontSize: '0.70rem' }}
                              >
                                <Play size={10} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                                <BtnTxt>Seek</BtnTxt>
                              </Button3D>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </CardRaised>

            {/* Styled Executive Markdown Report Viewer */}
            <CardRaised style={{ padding: '20px', maxHeight: '520px', overflowY: 'auto' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700, display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <FileText size={16} color="var(--accent)" /> Written Executive Report
                </h3>
                <div style={{ display: 'flex', gap: '8px' }}>
                  <button
                    onClick={copyReportText}
                    style={{
                      background: 'none', border: 'none', color: 'var(--text-subtle)',
                      cursor: 'pointer', fontSize: '0.72rem', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '4px'
                    }}
                  >
                    {copiedReport ? <Check size={12} color="#22c55e" /> : <Copy size={12} />}
                    {copiedReport ? 'Copied' : 'Copy'}
                  </button>

                  <a
                    href={`${API_BASE}/${currentAnalysisId}/download/report`}
                    download
                    style={{ textDecoration: 'none' }}
                  >
                    <button style={{
                      background: 'none', border: 'none', color: 'var(--accent)',
                      cursor: 'pointer', fontSize: '0.72rem', fontWeight: 600
                    }}>
                      Download .md ↓
                    </button>
                  </a>
                </div>
              </div>

              <div style={{
                background: 'var(--surface-2)', padding: '16px', borderRadius: '10px',
                fontSize: '0.80rem', lineHeight: '1.65', color: 'var(--text)',
                border: '1px solid var(--glass-border)'
              }}>
                <div style={{ fontWeight: 800, fontSize: '1.0rem', marginBottom: '8px', color: 'var(--accent)' }}>
                  Video Analysis Summary Report
                </div>
                <div style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', marginBottom: '14px' }}>
                  Source: <strong>{analysisDetails.summary?.source_filename}</strong> · Duration: <strong>{fmtDuration(analysisDetails.summary?.duration_seconds)}</strong> · Persons: <strong>{analysisDetails.summary?.unique_persons}</strong>
                </div>

                <div style={{ marginBottom: '14px' }}>
                  <div style={{ fontWeight: 700, fontSize: '0.84rem', marginBottom: '4px' }}>Overall Metrics</div>
                  <ul style={{ margin: '0 0 10px 18px', padding: 0 }}>
                    <li>Combined Working Time: <strong>{fmtDuration(analysisDetails.summary?.aggregate?.working_seconds ?? analysisDetails.summary?.aggregate?.active_seconds)} ({Math.round((analysisDetails.summary?.aggregate?.activity_rate || 0) * 100)}%)</strong></li>
                    <li>Combined Not-Working Time: <strong>{fmtDuration(analysisDetails.summary?.aggregate?.not_working_seconds ?? analysisDetails.summary?.aggregate?.idle_seconds)}</strong></li>
                    {(analysisDetails.summary?.aggregate?.smoking_est_seconds || 0) > 0 && (
                      <li>Possible Smoking (estimate): <strong>{fmtDuration(analysisDetails.summary?.aggregate?.smoking_est_seconds)}</strong> <span style={{ color: 'var(--text-subtle)' }}>— hand-to-mouth gesture, review the footage</span></li>
                    )}
                  </ul>
                </div>

                <div style={{ marginBottom: '14px' }}>
                  <div style={{ fontWeight: 700, fontSize: '0.84rem', marginBottom: '4px' }}>Posture Distribution</div>
                  <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                    {Object.entries(analysisDetails.summary?.posture_seconds || {}).map(([post, secs]) => (
                      <span key={post} style={{
                        padding: '2px 8px', borderRadius: '4px',
                        background: 'var(--surface)', border: '1px solid var(--glass-border)',
                        fontSize: '0.72rem'
                      }}>
                        {post}: <strong>{fmtDuration(secs)}</strong>
                      </span>
                    ))}
                  </div>
                </div>

                <div>
                  <div style={{ fontWeight: 700, fontSize: '0.84rem', marginBottom: '4px' }}>Per-Person Details</div>
                  {analysisDetails.summary?.persons?.map(p => (
                    <div key={p.track_id} style={{ marginBottom: '6px', fontSize: '0.76rem' }}>
                      • <strong>{formatTrackName(p.track_id)} ({p.dominant_posture}):</strong> Working {fmtDuration(p.working_seconds ?? p.active_seconds)} ({Math.round(p.activity_rate * 100)}%), Not working {fmtDuration(p.not_working_seconds ?? p.idle_seconds)}, Verdict: {p.final_verdict === 'not_working' ? 'NOT WORKING' : 'WORKING'}
                      {(p.smoking_seconds || 0) > 0 && (
                        <span style={{ color: 'var(--warning)' }}> · Smoking (est.) {fmtDuration(p.smoking_seconds)} / {p.smoking_episodes || 0}×</span>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </CardRaised>
          </div>

          {/* Downloads Bar */}
          <CardRaised style={{ padding: '16px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
            <div style={{ fontSize: '0.84rem', fontWeight: 700 }}>
              Export Analysis Files & Datasets:
            </div>

            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              <a href={`${API_BASE}/${currentAnalysisId}/download/objects`} download style={{ textDecoration: 'none' }}>
                <Button3D style={{ padding: '6px 12px', fontSize: '0.74rem' }}>
                  <Download size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>objects.mp4</BtnTxt>
                </Button3D>
              </a>

              <a href={`${API_BASE}/${currentAnalysisId}/download/summary`} download style={{ textDecoration: 'none' }}>
                <Button3D style={{ padding: '6px 12px', fontSize: '0.74rem' }}>
                  <Download size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>summary.json</BtnTxt>
                </Button3D>
              </a>

              <a href={`${API_BASE}/${currentAnalysisId}/download/events`} download style={{ textDecoration: 'none' }}>
                <Button3D style={{ padding: '6px 12px', fontSize: '0.74rem' }}>
                  <Download size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>events.json</BtnTxt>
                </Button3D>
              </a>

              <a href={`${API_BASE}/${currentAnalysisId}/download/timeline`} download style={{ textDecoration: 'none' }}>
                <Button3D style={{ padding: '6px 12px', fontSize: '0.74rem' }}>
                  <Download size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>timeline.csv</BtnTxt>
                </Button3D>
              </a>

              <a href={`${API_BASE}/${currentAnalysisId}/download/report`} download style={{ textDecoration: 'none' }}>
                <Button3D style={{ padding: '6px 12px', fontSize: '0.74rem' }}>
                  <Download size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>report.md</BtnTxt>
                </Button3D>
              </a>
            </div>
          </CardRaised>
        </div>
      )}

      {/* ═══════════════════════════════════════════════════════════════════════
          VIEW 4: HISTORY (Past Runs Table)
          ═══════════════════════════════════════════════════════════════════════ */}
      {activeView === 'history' && (
        <CardRaised style={{ padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '18px', gap: '8px', flexWrap: 'wrap' }}>
            <h2 style={{ margin: 0, fontSize: '1.1rem', fontWeight: 700 }}>Past Analyses</h2>
            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
              {selectedIds.size > 0 && (
                <Button3D danger onClick={handleDeleteSelected} style={{ padding: '6px 12px', fontSize: '0.76rem' }}>
                  <Trash2 size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>Delete selected ({selectedIds.size})</BtnTxt>
                </Button3D>
              )}
              {historyList.some(j => ['CANCELLED', 'FAILED', 'UNKNOWN'].includes(j.status)) && (
                <Button3D danger onClick={handlePurge} style={{ padding: '6px 12px', fontSize: '0.76rem' }}>
                  <Trash2 size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                  <BtnTxt>Clear cancelled / failed</BtnTxt>
                </Button3D>
              )}
              <Button3D onClick={() => { loadHistory(); loadImageHistory() }} style={{ padding: '6px 12px', fontSize: '0.76rem' }}>
                <RefreshCw size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                <BtnTxt>Refresh</BtnTxt>
              </Button3D>
            </div>
          </div>

          {combinedHistory.length === 0 ? (
            <p style={{ textAlign: 'center', padding: '40px 0', color: 'var(--text-subtle)', fontSize: '0.86rem' }}>
              No past analyses found. Upload a video or test a single image to start your first analysis.
            </p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--glass-border)', textAlign: 'left', color: 'var(--text-muted)' }}>
                    <th style={{ padding: '10px 8px', width: 34 }}>
                      <input type="checkbox"
                        checked={historyList.length > 0 && selectedIds.size === historyList.length}
                        ref={el => { if (el) el.indeterminate = selectedIds.size > 0 && selectedIds.size < historyList.length }}
                        onChange={toggleSelectAll}
                        title="Select videos (bulk actions apply to videos only)" />
                    </th>
                    <th style={{ padding: '10px 8px' }}>Type</th>
                    <th style={{ padding: '10px 8px' }}>File Name</th>
                    <th style={{ padding: '10px 8px' }}>Date</th>
                    <th style={{ padding: '10px 8px' }}>Duration</th>
                    <th style={{ padding: '10px 8px' }}>People</th>
                    <th style={{ padding: '10px 8px' }}>Activity Rate</th>
                    <th style={{ padding: '10px 8px' }}>Status</th>
                    <th style={{ padding: '10px 8px', textAlign: 'right' }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {combinedHistory.map((item) => {
                    if (item.kind === 'image') {
                      return (
                        <tr key={`image-${item.id}`} style={{ borderBottom: '1px solid var(--glass-border-soft)' }}>
                          <td style={{ padding: '10px 8px' }} />
                          <td style={{ padding: '10px 8px' }}>
                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '0.7rem', fontWeight: 700, color: 'var(--secondary)' }}>
                              <FileText size={12} /> Image
                            </span>
                          </td>
                          <td style={{ padding: '10px 8px', fontWeight: 600 }}>{item.label}</td>
                          <td style={{ padding: '10px 8px', color: 'var(--text-subtle)' }}>{fmtDate(item.date)}</td>
                          <td style={{ padding: '10px 8px', color: 'var(--text-subtle)' }}>—</td>
                          <td style={{ padding: '10px 8px', color: 'var(--text-subtle)' }}>—</td>
                          <td style={{ padding: '10px 8px', color: 'var(--text-subtle)' }}>—</td>
                          <td style={{ padding: '10px 8px' }}>
                            <span style={{ padding: '2px 8px', borderRadius: '4px', background: 'rgba(34, 197, 94, 0.15)', color: '#22c55e', fontWeight: 700, fontSize: '0.72rem' }}>
                              COMPLETED
                            </span>
                          </td>
                          <td style={{ padding: '10px 8px', textAlign: 'right' }}>
                            <div style={{ display: 'inline-flex', gap: '6px' }}>
                              <Button3D blue onClick={() => loadImageAnalysisDetail(item.id)} style={{ padding: '4px 10px', fontSize: '0.72rem' }}>
                                <Eye size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                                <BtnTxt>Open</BtnTxt>
                              </Button3D>
                              <Button3D danger onClick={() => handleDeleteImageAnalysis(item.id)} style={{ padding: '4px 8px', fontSize: '0.72rem' }}>
                                <Trash2 size={12} />
                              </Button3D>
                            </div>
                          </td>
                        </tr>
                      )
                    }
                    const job = item.job
                    const isDone = job.status === 'COMPLETED'
                    return (
                      <tr
                        key={`video-${job.analysis_id}`}
                        style={{ borderBottom: '1px solid var(--glass-border-soft)', background: selectedIds.has(job.analysis_id) ? 'var(--accent-soft)' : undefined }}
                      >
                        <td style={{ padding: '10px 8px' }}>
                          <input type="checkbox"
                            checked={selectedIds.has(job.analysis_id)}
                            onChange={() => toggleSelect(job.analysis_id)} />
                        </td>
                        <td style={{ padding: '10px 8px' }}>
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '0.7rem', fontWeight: 700, color: 'var(--accent)' }}>
                            <FileVideo size={12} /> Video
                          </span>
                        </td>
                        <td style={{ padding: '10px 8px', fontWeight: 600 }}>
                          {job.display_name || job.source_filename}
                          {job.display_name && (
                            <div style={{ fontWeight: 400, fontSize: '0.68rem', color: 'var(--text-subtle)' }}>{job.source_filename}</div>
                          )}
                        </td>
                        <td style={{ padding: '10px 8px', color: 'var(--text-subtle)' }}>{fmtDate(job.started_at)}</td>
                        <td style={{ padding: '10px 8px' }}>
                          {job.summary?.duration_seconds ? fmtDuration(job.summary.duration_seconds) : '—'}
                        </td>
                        <td style={{ padding: '10px 8px' }}>
                          {job.summary?.unique_persons != null ? job.summary.unique_persons : '—'}
                        </td>
                        <td style={{ padding: '10px 8px' }}>
                          {job.summary?.activity_rate != null ? `${Math.round(job.summary.activity_rate * 100)}%` : '—'}
                        </td>
                        <td style={{ padding: '10px 8px' }}>
                          <span style={{
                            padding: '2px 8px', borderRadius: '4px',
                            background: isDone ? 'rgba(34, 197, 94, 0.15)' : 'rgba(245, 158, 11, 0.15)',
                            color: isDone ? '#22c55e' : '#f59e0b',
                            fontWeight: 700, fontSize: '0.72rem'
                          }}>
                            {job.status}
                          </span>
                        </td>
                        <td style={{ padding: '10px 8px', textAlign: 'right' }}>
                          <div style={{ display: 'inline-flex', gap: '6px' }}>
                            {isDone && (
                              <Button3D
                                blue
                                onClick={() => loadAnalysisDetails(job.analysis_id)}
                                style={{ padding: '4px 10px', fontSize: '0.72rem' }}
                              >
                                <Eye size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                                <BtnTxt>Open</BtnTxt>
                              </Button3D>
                            )}
                            <Button3D
                              onClick={(e) => handleRename(job, e)}
                              style={{ padding: '4px 8px', fontSize: '0.72rem' }}
                              title="Rename this analysis"
                            >
                              <Pencil size={12} />
                            </Button3D>
                            <Button3D
                              danger
                              onClick={(e) => handleDelete(job.analysis_id, e)}
                              style={{ padding: '4px 8px', fontSize: '0.72rem' }}
                            >
                              <Trash2 size={12} />
                            </Button3D>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardRaised>
      )}

      {/* Snapshot Preview Modal */}
      {previewSnapshot && (
        <div
          onClick={() => setPreviewSnapshot(null)}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.85)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            zIndex: 9999, padding: '20px', backdropFilter: 'blur(4px)'
          }}
        >
          <div style={{ position: 'relative', maxWidth: '640px', width: '100%' }}>
            <img
              src={previewSnapshot}
              alt="Snapshot preview"
              style={{ width: '100%', borderRadius: '12px', display: 'block', border: '1px solid var(--glass-border)' }}
            />
            <button
              onClick={() => setPreviewSnapshot(null)}
              style={{
                position: 'absolute', top: '10px', right: '10px',
                background: 'rgba(0,0,0,0.6)', border: 'none', color: '#fff',
                borderRadius: '50%', width: '32px', height: '32px', cursor: 'pointer',
                display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '16px'
              }}
            >
              ✕
            </button>
          </div>
        </div>
      )}

      {/* Phase H: "Re-run with different models" — re-runs the current
          video/image job against its already-saved original file, with a
          different backend selection. */}
      {rerunPickerFor && (
        <NeuModal title="Re-run with Different Models" onClose={() => !rerunning && setRerunPickerFor(null)} maxWidth="440px">
          <p style={{ fontSize: '0.8rem', color: 'var(--text-subtle)', margin: '0 0 14px' }}>
            Runs the same {rerunPickerFor === 'video' ? 'video' : 'image'} again from its saved original
            file — no re-upload needed. Creates a new result; this one is kept.
          </p>
          <BackendChips
            backends={detectorBackendsInfo?.backends}
            selected={rerunSelected}
            onToggle={toggleRerunBackend}
          />
          <ConfidenceField
            value={rerunConfidence}
            onChange={setRerunConfidence}
            placeholder={defaultConfidence}
          />
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '20px' }}>
            <Button3D onClick={() => setRerunPickerFor(null)} disabled={rerunning} style={{ padding: '8px 16px', fontSize: '0.8rem' }}>
              <BtnTxt>Cancel</BtnTxt>
            </Button3D>
            <Button3D blue onClick={confirmRerun} disabled={rerunning || rerunSelected.length === 0} style={{ padding: '8px 16px', fontSize: '0.8rem' }}>
              <BtnTxt>{rerunning ? 'Starting…' : 'Re-run'}</BtnTxt>
            </Button3D>
          </div>
        </NeuModal>
      )}
    </div>
  )
}

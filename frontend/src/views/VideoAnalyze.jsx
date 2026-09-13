import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import {
  CardRaised, Button3D, BtnTxt, Text3D, PulseDot
} from '../components/Neumorph.jsx'
import Sam3Panel, { drawSam3Overlay } from '../components/Sam3Panel.jsx'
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

// Ad-hoc, post-LEVEL 16 — shared pipeline-stage checkbox row, used by both
// the video-upload flow and the single-image test panel.
const STAGE_LABELS = [
  { key: 'pose', label: 'Pose / Body' },
  { key: 'hand_object', label: 'Hand/Object (100DOH)' },
  { key: 'object_detector', label: 'Object Detection' },
]

function StageCheckboxes({ selection, onChange }) {
  return (
    <div style={{ display: 'flex', gap: '14px', flexWrap: 'wrap', justifyContent: 'center' }}>
      {STAGE_LABELS.map(({ key, label }) => (
        <label
          key={key}
          onClick={(e) => e.stopPropagation()}
          style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.8rem', cursor: 'pointer', userSelect: 'none' }}
        >
          <input
            type="checkbox"
            checked={!!selection[key]}
            onChange={(e) => onChange({ ...selection, [key]: e.target.checked })}
          />
          {label}
        </label>
      ))}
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
  const [objectDetections, setObjectDetections] = useState([])
  const [historyList, setHistoryList] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [selectedIds, setSelectedIds] = useState(() => new Set())

  // Ad-hoc, post-LEVEL 16 — per-job pipeline-stage selection for the
  // Upload & Analyze flow. Default: every stage on (reproduces exactly
  // today's behavior — each stage's own config default decides).
  const [stageSelection, setStageSelection] = useState({ pose: true, hand_object: true, object_detector: true })

  // Ad-hoc, post-LEVEL 16 — "test a single image" panel: quick, synchronous,
  // single-frame model testing (no job queue).
  const [imageStageSelection, setImageStageSelection] = useState({ pose: true, hand_object: true, object_detector: true })
  const [imageFile, setImageFile] = useState(null)
  const [imageOriginalUrl, setImageOriginalUrl] = useState(null)
  const [imageAnalyzing, setImageAnalyzing] = useState(false)
  const [imageResult, setImageResult] = useState(null)
  const [imageError, setImageError] = useState(null)
  const imageFileInputRef = useRef(null)
  const imageNaturalSizeRef = useRef({ width: 0, height: 0 })
  const [namingBusyKey, setNamingBusyKey] = useState(null)

  // Ad-hoc — persisted "Test a Single Image" history.
  const [imageHistoryList, setImageHistoryList] = useState([])
  const [viewingImageAnalysis, setViewingImageAnalysis] = useState(null)

  // Ad-hoc — video + image analyses merged into one date-sorted list, so
  // "Recent Analyses" and History show both kinds together instead of
  // images being invisible in a separate section nobody looks at.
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
  const sam3CanvasRef = useRef(null)
  const [sam3Result, setSam3Result] = useState(null)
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

  // Ad-hoc — persisted image-analysis history.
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

  const loadImageAnalysisDetail = async (analysisId) => {
    try {
      const res = await fetch(`${API_BASE}/images/${analysisId}`)
      if (!res.ok) throw new Error('Could not load image analysis')
      setViewingImageAnalysis(await res.json())
    } catch (e) {
      setError(e.message)
    }
  }

  const handleDeleteImageAnalysis = async (analysisId) => {
    if (!confirm('Delete this image analysis?')) return
    try {
      await fetch(`${API_BASE}/images/${analysisId}`, { method: 'DELETE' })
      loadImageHistory()
    } catch (e) {
      console.error('Delete failed:', e)
    }
  }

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
      // artifact" ambiguity as contact events above).
      let objects = []
      try {
        const objectsRes = await fetch(`${API_BASE}/${id}/object-detections`)
        if (objectsRes.ok) objects = (await objectsRes.json()).items || []
      } catch {}

      setAnalysisDetails(data)
      setTimelineRows(rows)
      setContactEvents(contacts)
      setObjectDetections(objects)
      setCurrentAnalysisId(id)
      setVideoError(false)
      setActiveView('results')
      loadHistory()
    } catch (e) {
      setError(e.message)
    }
  }

  // ── Upload & Auto-start ───────────────────────────────────────────────────────
  const handleUploadFiles = async (files) => {
    if (!files || files.length === 0) return
    const file = files[0]
    const ext = '.' + file.name.split('.').pop().toLowerCase()
    if (!['.mp4', '.avi', '.mov', '.mkv', '.webm', '.m4v'].includes(ext)) {
      setError(`Unsupported format ${ext}. Please upload MP4, AVI, MOV, or MKV.`)
      return
    }

    setUploading(true)
    setError(null)
    setStatusData({ status: 'UPLOADING', stage: 'Uploading video...', progress: 0.0 })
    setActiveView('processing')

    const formData = new FormData()
    formData.append('file', file)
    formData.append('enabled_stages', JSON.stringify(stageSelection))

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

  // ── Ad-hoc, post-LEVEL 16: single-image analysis ("test a single image") ────
  const handleImageFileSelected = (files) => {
    if (!files || files.length === 0) return
    const file = files[0]
    const ext = '.' + file.name.split('.').pop().toLowerCase()
    if (!['.jpg', '.jpeg', '.png', '.webp', '.bmp'].includes(ext)) {
      setImageError(`Unsupported format ${ext}. Please upload JPG, PNG, WEBP, or BMP.`)
      return
    }
    if (imageOriginalUrl) URL.revokeObjectURL(imageOriginalUrl)
    setImageFile(file)
    setImageOriginalUrl(URL.createObjectURL(file))
    setImageResult(null)
    setImageError(null)
  }

  const handleAnalyzeImage = async () => {
    if (!imageFile) return
    if (!Object.values(imageStageSelection).some(Boolean)) {
      setImageError('Select at least one pipeline stage to run')
      return
    }
    setImageAnalyzing(true)
    setImageError(null)
    const formData = new FormData()
    formData.append('file', imageFile)
    formData.append('enabled_stages', JSON.stringify(imageStageSelection))
    try {
      const res = await fetch(`${API_BASE}/analyze-image`, { method: 'POST', body: formData })
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}))
        throw new Error(errJson.detail || 'Image analysis failed')
      }
      const data = await res.json()
      setImageResult(data)
      loadImageHistory()
    } catch (e) {
      setImageError(e.message)
    } finally {
      setImageAnalyzing(false)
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

  const handleNameImageDetection = async (bbox, key) => {
    if (!imageOriginalUrl) return
    const img = new Image()
    img.src = imageOriginalUrl
    await img.decode().catch(() => {})
    const blob = await cropSourceToBlob(img, img.naturalWidth, img.naturalHeight, bbox)
    if (blob) await uploadNamedObject(blob, key)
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

  // redraw the SAM 3 overlay whenever the result or the layout changes
  useEffect(() => {
    const redraw = () => drawSam3Overlay(sam3CanvasRef.current, videoRef.current, sam3Result)
    redraw()
    window.addEventListener('resize', redraw)
    const id = setInterval(redraw, 500)   // catch late video layout
    return () => { window.removeEventListener('resize', redraw); clearInterval(id) }
  }, [sam3Result])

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

          {analysisDetails && (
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
            onClick={() => { setActiveView('history'); loadHistory() }}
            style={{ padding: '8px 14px', fontSize: '0.78rem' }}
          >
            <Clock size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
            <BtnTxt>History ({historyList.length})</BtnTxt>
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
              accept=".mp4,.avi,.mov,.mkv,.webm,.m4v"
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
                Drop factory or workshop footage here
              </h2>
              <p style={{ fontSize: '0.85rem', color: 'var(--text-subtle)', margin: '0 0 16px' }}>
                Supports MP4, AVI, MOV, MKV · Up to 2 GB
              </p>

              <div style={{ display: 'inline-block' }}>
                <Button3D blue style={{ padding: '10px 22px', fontSize: '0.86rem' }}>
                  <FileVideo size={16} style={{ marginRight: '8px', verticalAlign: 'middle' }} />
                  <BtnTxt>Select Video from Computer</BtnTxt>
                </Button3D>
              </div>

              <p style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginTop: '16px' }}>
                ⚡ Multi-person pose tracking, scale-invariant activity analysis, and web-ready video burn-in will begin automatically.
              </p>

              {/* Ad-hoc, post-LEVEL 16 — pick which pipeline stages run on this upload */}
              <div style={{ marginTop: '18px', paddingTop: '14px', borderTop: '1px solid var(--glass-border)' }}>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginBottom: '8px', fontWeight: 700, textTransform: 'uppercase' }}>
                  Pipeline Stages to Run
                </div>
                <StageCheckboxes selection={stageSelection} onChange={setStageSelection} />
              </div>
            </div>
          </CardRaised>

          {/* Ad-hoc, post-LEVEL 16 — quick single-frame model testing */}
          <CardRaised style={{ padding: '24px', marginBottom: '24px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
              <Eye size={16} color="var(--accent)" />
              <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>Test a Single Image</h3>
            </div>
            <p style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', margin: '0 0 14px' }}>
              Quick, immediate single-frame model testing — no job queue, no waiting.
            </p>

            <input
              type="file"
              ref={imageFileInputRef}
              accept=".jpg,.jpeg,.png,.webp,.bmp"
              style={{ display: 'none' }}
              onChange={(e) => handleImageFileSelected(e.target.files)}
            />

            <div style={{ display: 'flex', gap: '16px', flexWrap: 'wrap', alignItems: 'flex-start' }}>
              <div style={{ flex: '1 1 260px', minWidth: '260px' }}>
                <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center', marginBottom: '10px' }}>
                  <Button3D onClick={() => imageFileInputRef.current?.click()} style={{ padding: '8px 16px', fontSize: '0.8rem' }}>
                    <FileVideo size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
                    <BtnTxt>Select Image</BtnTxt>
                  </Button3D>
                  {imageFile && <span style={{ fontSize: '0.76rem', color: 'var(--text-subtle)' }}>{imageFile.name}</span>}
                </div>

                <StageCheckboxes selection={imageStageSelection} onChange={setImageStageSelection} />

                <div style={{ marginTop: '12px' }}>
                  <Button3D blue disabled={!imageFile || imageAnalyzing} onClick={handleAnalyzeImage} style={{ padding: '8px 18px', fontSize: '0.8rem' }}>
                    {imageAnalyzing ? <RefreshCw size={13} style={{ marginRight: '6px', verticalAlign: 'middle', animation: 'spin 1s linear infinite' }} /> : <Play size={13} style={{ marginRight: '6px', verticalAlign: 'middle' }} />}
                    <BtnTxt>{imageAnalyzing ? 'Analyzing…' : 'Analyze Image'}</BtnTxt>
                  </Button3D>
                </div>

                {imageError && (
                  <div style={{ marginTop: '10px', fontSize: '0.78rem', color: 'var(--danger)' }}>{imageError}</div>
                )}
              </div>

              {imageResult?.annotated_image_b64 && (
                <div style={{ flex: '1 1 320px', minWidth: '280px' }}>
                  <img
                    src={`data:image/png;base64,${imageResult.annotated_image_b64}`}
                    alt="Annotated result"
                    style={{ width: '100%', borderRadius: '10px', border: '1px solid var(--glass-border)', display: 'block' }}
                  />
                  <div style={{ marginTop: '10px', display: 'flex', flexDirection: 'column', gap: '6px', maxHeight: '220px', overflowY: 'auto' }}>
                    {(imageResult.pose_detections || []).map((d, i) => (
                      <div key={`p-${i}`} style={{ fontSize: '0.74rem', color: 'var(--text-subtle)' }}>
                        Person · conf {d.confidence}
                      </div>
                    ))}
                    {(imageResult.hand_object_detections || []).map((d, i) => (
                      <div key={`h-${i}`} style={{ fontSize: '0.74rem', color: 'var(--text-subtle)' }}>
                        {d.side} hand · {d.contact_state} {d.object_bbox ? '(holding object)' : ''}
                      </div>
                    ))}
                    {(imageResult.object_detections || []).map((d, i) => (
                      <div key={`o-${i}`} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.76rem' }}>
                        <span>
                          {d.matched_name ? (
                            <strong style={{ color: 'var(--accent)' }}>{d.matched_name}</strong>
                          ) : d.class_label}
                          {' '}· conf {d.confidence}
                        </span>
                        <button
                          onClick={() => handleNameImageDetection(d.bbox, `img-${i}`)}
                          disabled={namingBusyKey === `img-${i}`}
                          style={{ background: 'none', border: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: '0.72rem', fontWeight: 600 }}
                        >
                          {namingBusyKey === `img-${i}` ? 'Saving…' : (d.matched_name ? 'Re-name' : 'Name this object')}
                        </button>
                      </div>
                    ))}
                    {imageResult && !imageResult.pose_detections?.length && !imageResult.hand_object_detections?.length && !imageResult.object_detections?.length && (
                      <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>No detections for the selected stage(s).</div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </CardRaised>

          {/* Quick past runs list — videos and images merged into one
              date-sorted list (ad-hoc: images used to be invisible in a
              separate section nobody looked at). */}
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
                    key={`${item.kind}-${item.id}`}
                    onClick={() => openHistoryItem(item)}
                    style={{
                      padding: '12px 14px', borderRadius: '10px',
                      background: 'var(--surface-2)', border: '1px solid var(--glass-border)',
                      cursor: 'pointer', transition: 'transform 0.15s ease',
                      display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                      {item.kind === 'image' ? <Eye size={15} color="#0ea5e9" style={{ flexShrink: 0 }} /> : <FileVideo size={15} color="var(--accent)" style={{ flexShrink: 0 }} />}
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
                        onPlay={() => { setIsPlaying(true); setSam3Result(null) }}
                        onPause={() => setIsPlaying(false)}
                        onSeeked={() => setSam3Result(null)}
                        onTimeUpdate={(e) => setCurrentTime(e.target.currentTime)}
                        onLoadedMetadata={(e) => setVideoDuration(e.target.duration)}
                        onError={() => setVideoError(true)}
                      />
                      <canvas ref={sam3CanvasRef} style={{ position: 'absolute', left: 0, top: 0, pointerEvents: 'none' }} />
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

              {/* SAM 3 — on-demand concept search on the paused frame */}
              {!videoError && (
                <Sam3Panel mediaRef={videoRef} onResult={setSam3Result} />
              )}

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
              the detector ran correctly and simply found nothing (the
              shipped model only recognizes COCO's 80 general classes —
              person, chair, bottle, cell phone, scissors, etc — NOT
              industrial tools/workpieces/machine parts; see LEVEL6_STATUS.md). */}
          {(objectDetections.length > 0 || analysisDetails?.meta?.enabled_stages?.object_detector) && (
            <CardRaised style={{ padding: '16px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>
                  Object Detections ({objectDetections.length})
                </h3>
                <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                  Click a row to seek · "Name this object" saves it for future re-identification
                </span>
              </div>
              {objectDetections.length === 0 ? (
                <p style={{ fontSize: '0.82rem', color: 'var(--text-subtle)', padding: '12px 0' }}>
                  No objects detected in this recording. The object detector ran correctly — it only recognizes
                  COCO's general classes (person, cell phone, scissors, bottle, chair, laptop, etc), not
                  industrial tools/workpieces/machine parts, so footage without those specific objects will
                  correctly show zero results here.
                </p>
              ) : (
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
                    {objectDetections.slice(0, 300).map((d, i) => {
                      const key = `vid-${i}`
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
              )}
            </CardRaised>
          )}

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
                      const img = item.img
                      return (
                        <tr key={`image-${img.analysis_id}`} style={{ borderBottom: '1px solid var(--glass-border-soft)' }}>
                          <td style={{ padding: '10px 8px' }} />
                          <td style={{ padding: '10px 8px' }}>
                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '0.7rem', fontWeight: 700, color: '#0ea5e9' }}>
                              <Eye size={12} /> Image
                            </span>
                          </td>
                          <td style={{ padding: '10px 8px', fontWeight: 600 }}>{img.source_filename}</td>
                          <td style={{ padding: '10px 8px', color: 'var(--text-subtle)' }}>{fmtDate(img.created_at)}</td>
                          <td style={{ padding: '10px 8px' }}>—</td>
                          <td style={{ padding: '10px 8px' }}>{img.person_count}</td>
                          <td style={{ padding: '10px 8px' }}>—</td>
                          <td style={{ padding: '10px 8px' }}>
                            <span style={{ padding: '2px 8px', borderRadius: '4px', background: 'rgba(34, 197, 94, 0.15)', color: '#22c55e', fontWeight: 700, fontSize: '0.72rem' }}>
                              DONE
                            </span>
                          </td>
                          <td style={{ padding: '10px 8px', textAlign: 'right' }}>
                            <div style={{ display: 'inline-flex', gap: '6px' }}>
                              <Button3D blue onClick={() => loadImageAnalysisDetail(img.analysis_id)} style={{ padding: '4px 10px', fontSize: '0.72rem' }}>
                                <Eye size={12} style={{ marginRight: '4px', verticalAlign: 'middle' }} />
                                <BtnTxt>Open</BtnTxt>
                              </Button3D>
                              <Button3D danger onClick={() => handleDeleteImageAnalysis(img.analysis_id)} style={{ padding: '4px 8px', fontSize: '0.72rem' }}>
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

      {/* Ad-hoc — viewing a past image analysis result (reuses the same
          annotated-image + detections layout as the live "Test a Single
          Image" panel). */}
      {viewingImageAnalysis && (
        <div
          onClick={() => setViewingImageAnalysis(null)}
          style={{
            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.85)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            zIndex: 9999, padding: '20px', backdropFilter: 'blur(4px)', overflowY: 'auto',
          }}
        >
          <div onClick={(e) => e.stopPropagation()} style={{ position: 'relative', maxWidth: '720px', width: '100%', background: 'var(--surface)', borderRadius: '14px', padding: '20px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
              <h3 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 700 }}>{viewingImageAnalysis.source_filename}</h3>
              <button onClick={() => setViewingImageAnalysis(null)} style={{ background: 'none', border: 'none', color: 'var(--text-subtle)', cursor: 'pointer', fontSize: '20px' }}>✕</button>
            </div>
            {viewingImageAnalysis.annotated_image_b64 && (
              <img
                src={`data:image/png;base64,${viewingImageAnalysis.annotated_image_b64}`}
                alt="Annotated result"
                style={{ width: '100%', borderRadius: '10px', border: '1px solid var(--glass-border)', display: 'block', marginBottom: '12px' }}
              />
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', maxHeight: '220px', overflowY: 'auto' }}>
              {(viewingImageAnalysis.pose_detections || []).map((d, i) => (
                <div key={`p-${i}`} style={{ fontSize: '0.74rem', color: 'var(--text-subtle)' }}>Person · conf {d.confidence}</div>
              ))}
              {(viewingImageAnalysis.hand_object_detections || []).map((d, i) => (
                <div key={`h-${i}`} style={{ fontSize: '0.74rem', color: 'var(--text-subtle)' }}>{d.side} hand · {d.contact_state}</div>
              ))}
              {(viewingImageAnalysis.object_detections || []).map((d, i) => (
                <div key={`o-${i}`} style={{ fontSize: '0.76rem' }}>
                  {d.matched_name ? <strong style={{ color: 'var(--accent)' }}>{d.matched_name}</strong> : d.class_label} · conf {d.confidence}
                </div>
              ))}
            </div>
          </div>
        </div>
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
    </div>
  )
}

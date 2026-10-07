import React, { useEffect, useRef, useState } from 'react'
import { CardRaised, Button3D, BtnTxt, Text3D, EmptyState } from '../components/Neumorph.jsx'
import {
  Upload, Car, RefreshCw, Trash2, Download, Clock, CheckCircle2,
  AlertTriangle, Eye, X, Pencil, Check,
} from 'lucide-react'

const API_BASE = '/api/vehicle-intel'
const ALLOWED_EXT = '.mp4,.avi,.mov,.mkv,.webm,.m4v'

const STATUS_COLORS = {
  QUEUED: 'var(--text-subtle)',
  PROCESSING: 'var(--accent)',
  COMPLETED: 'var(--success)',
  FAILED: 'var(--danger)',
  CANCELLED: 'var(--text-subtle)',
}

function fmtWhen(iso) {
  if (!iso) return ''
  try { return new Date(iso).toLocaleString() } catch { return iso }
}

export default function VehicleIntelligence() {
  const [activeView, setActiveView] = useState('upload') // 'upload' | 'processing' | 'results'
  const [isDragging, setIsDragging] = useState(false)
  const [confidence, setConfidence] = useState('')
  const [currentId, setCurrentId] = useState(null)
  const [statusData, setStatusData] = useState(null)
  const [error, setError] = useState('')
  const [history, setHistory] = useState([])
  const [historyLoading, setHistoryLoading] = useState(true)
  const [renamingId, setRenamingId] = useState(null)
  const [renameValue, setRenameValue] = useState('')
  const fileInputRef = useRef(null)
  const pollRef = useRef(null)

  const loadHistory = async () => {
    try {
      const r = await fetch(API_BASE)
      if (r.ok) setHistory(await r.json())
    } catch {} finally {
      setHistoryLoading(false)
    }
  }

  useEffect(() => { loadHistory() }, [])

  const stopPolling = () => {
    if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null }
  }

  const pollStatus = (analysisId) => {
    stopPolling()
    const tick = async () => {
      try {
        const r = await fetch(`${API_BASE}/${analysisId}/status`)
        if (!r.ok) return
        const meta = await r.json()
        setStatusData(meta)
        if (meta.status === 'COMPLETED' || meta.status === 'FAILED' || meta.status === 'CANCELLED') {
          stopPolling()
          setActiveView('results')
          loadHistory()
        }
      } catch {}
    }
    tick()
    pollRef.current = setInterval(tick, 1500)
  }

  useEffect(() => () => stopPolling(), [])

  const handleUploadFiles = async (files) => {
    const file = files && files[0]
    if (!file) return
    setError('')
    const formData = new FormData()
    formData.append('file', file)
    if (confidence !== '') formData.append('confidence', confidence)
    try {
      const r = await fetch(`${API_BASE}/upload`, { method: 'POST', body: formData })
      const data = await r.json().catch(() => ({}))
      if (!r.ok) {
        setError(data.detail || 'Upload failed')
        return
      }
      setCurrentId(data.analysis_id)
      setStatusData({ status: 'QUEUED', progress: 0, source_filename: data.filename })
      setActiveView('processing')
      pollStatus(data.analysis_id)
    } catch (e) {
      setError('Upload failed — is the backend running?')
    }
  }

  const openResult = (analysisId) => {
    setCurrentId(analysisId)
    setActiveView('results')
    fetch(`${API_BASE}/${analysisId}/status`).then(r => r.ok && r.json()).then(meta => meta && setStatusData(meta))
  }

  const startNew = () => {
    stopPolling()
    setCurrentId(null)
    setStatusData(null)
    setError('')
    setActiveView('upload')
  }

  const deleteAnalysis = async (analysisId) => {
    try {
      await fetch(`${API_BASE}/${analysisId}`, { method: 'DELETE' })
      if (analysisId === currentId) startNew()
      loadHistory()
    } catch {}
  }

  const confirmRename = async (analysisId) => {
    try {
      await fetch(`${API_BASE}/${analysisId}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ display_name: renameValue }),
      })
      setRenamingId(null)
      loadHistory()
    } catch {}
  }

  return (
    <div style={{ padding: '20px 24px', maxWidth: '980px', margin: '0 auto' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '18px' }}>
        <div>
          <Text3D as="h2" style={{ margin: 0, fontSize: '1.3rem', display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Car size={22} /> Vehicle Intelligence
          </Text3D>
          <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', marginTop: '4px' }}>
            Upload a video — cars are detected and tracked, each keeping one color for the whole clip.
          </div>
        </div>
        {activeView !== 'upload' && (
          <Button3D onClick={startNew}><BtnTxt>+ New Analysis</BtnTxt></Button3D>
        )}
      </div>

      {error && (
        <CardRaised style={{ padding: '12px 16px', marginBottom: '16px', borderLeft: '3px solid var(--danger)' }}>
          <span style={{ color: 'var(--danger)', fontSize: '0.85rem' }}>{error}</span>
        </CardRaised>
      )}

      {/* ── UPLOAD ──────────────────────────────────────────────────── */}
      {activeView === 'upload' && (
        <CardRaised style={{ padding: '48px 24px', textAlign: 'center', marginBottom: '24px' }}>
          <input
            type="file" ref={fileInputRef} accept={ALLOWED_EXT}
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
              borderRadius: '16px', padding: '48px 20px', cursor: 'pointer',
              background: isDragging ? 'var(--accent-soft)' : 'var(--surface)',
              transition: 'all 0.2s ease', maxWidth: '560px', margin: '0 auto',
            }}
          >
            <div style={{
              width: '68px', height: '68px', borderRadius: '50%', background: 'var(--surface-2)',
              display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 16px',
              boxShadow: 'var(--shadow-sm)',
            }}>
              <Upload size={28} color="var(--accent)" />
            </div>
            <div style={{ fontWeight: 700, fontSize: '0.95rem', marginBottom: '6px' }}>
              Drag & drop a video, or click to browse
            </div>
            <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)' }}>
              MP4 · AVI · MOV · MKV · WEBM
            </div>
          </div>
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px',
            marginTop: '18px',
          }}>
            <label style={{ fontSize: '0.76rem', color: 'var(--text-subtle)', fontWeight: 600 }}>Confidence</label>
            <input
              type="number" min="0.02" max="0.9" step="0.01" value={confidence}
              onChange={e => setConfidence(e.target.value)}
              placeholder="0.15 (default)"
              style={{
                width: '130px', padding: '5px 8px', borderRadius: '8px', fontSize: '0.78rem',
                border: '1px solid var(--glass-border)', background: 'var(--surface-2)', color: 'var(--text)',
              }}
            />
            <span style={{ fontSize: '0.7rem', color: 'var(--text-subtle)', maxWidth: '320px', textAlign: 'left' }}>
              Lower finds more cars (with more false positives) — useful for drone/aerial footage where cars look tiny.
            </span>
          </div>
        </CardRaised>
      )}

      {/* ── PROCESSING ──────────────────────────────────────────────── */}
      {activeView === 'processing' && statusData && (
        <CardRaised style={{ padding: '32px 24px', marginBottom: '24px' }}>
          <div style={{ fontSize: '0.85rem', fontWeight: 700, marginBottom: '6px' }}>
            {statusData.source_filename}
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-subtle)', marginBottom: '16px' }}>
            {statusData.stage || 'Queued'}
            {statusData.frames_total > 0 && ` · frame ${statusData.frames_done}/${statusData.frames_total}`}
          </div>
          <div style={{ height: '10px', borderRadius: '6px', background: 'var(--surface-3)', overflow: 'hidden' }}>
            <div style={{
              height: '100%', width: `${Math.round((statusData.progress || 0) * 100)}%`,
              background: 'var(--accent)', transition: 'width 0.3s ease',
            }} />
          </div>
          <div style={{ fontSize: '0.7rem', color: 'var(--text-subtle)', marginTop: '8px', textAlign: 'right' }}>
            {Math.round((statusData.progress || 0) * 100)}%
          </div>
        </CardRaised>
      )}

      {/* ── RESULTS ─────────────────────────────────────────────────── */}
      {activeView === 'results' && currentId && (
        <CardRaised style={{ padding: '20px 24px', marginBottom: '24px' }}>
          {statusData?.status === 'FAILED' ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', color: 'var(--danger)' }}>
              <AlertTriangle size={20} />
              <div>
                <div style={{ fontWeight: 700, fontSize: '0.88rem' }}>Analysis failed</div>
                <div style={{ fontSize: '0.75rem' }}>{statusData.error}</div>
              </div>
            </div>
          ) : (
            <>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
                <div style={{ fontSize: '0.85rem', fontWeight: 700 }}>{statusData?.source_filename}</div>
                <a href={`${API_BASE}/${currentId}/download`} download>
                  <Button3D><BtnTxt><Download size={14} style={{ marginRight: 4, verticalAlign: '-2px' }} />Download</BtnTxt></Button3D>
                </a>
              </div>
              <video
                key={currentId}
                src={`${API_BASE}/${currentId}/video`}
                controls
                style={{ width: '100%', borderRadius: '12px', background: '#000' }}
              />
              {statusData?.vehicle_count != null && (
                <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', marginTop: '10px' }}>
                  {statusData.vehicle_count} vehicle{statusData.vehicle_count === 1 ? '' : 's'} tracked — each kept one box color for the whole clip.
                </div>
              )}
            </>
          )}
        </CardRaised>
      )}

      {/* ── HISTORY ─────────────────────────────────────────────────── */}
      <CardRaised style={{ padding: '18px 20px' }}>
        <Text3D as="h3" style={{ margin: '0 0 12px', fontSize: '0.95rem' }}>History</Text3D>
        {historyLoading ? (
          <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)' }}>Loading…</div>
        ) : history.length === 0 ? (
          <EmptyState icon={<Car size={24} strokeWidth={1.5} />} title="No analyses yet"
            message="Upload a video above to detect and track vehicles." />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {history.map(job => (
              <div key={job.analysis_id} className="glass-inset" style={{
                display: 'flex', alignItems: 'center', gap: '10px', padding: '10px 12px',
              }}>
                <span style={{
                  width: 8, height: 8, borderRadius: '50%', flexShrink: 0,
                  background: STATUS_COLORS[job.status] || 'var(--text-subtle)',
                }} title={job.status} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  {renamingId === job.analysis_id ? (
                    <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
                      <input
                        autoFocus value={renameValue} onChange={e => setRenameValue(e.target.value)}
                        onKeyDown={e => e.key === 'Enter' && confirmRename(job.analysis_id)}
                        style={{
                          flex: 1, fontSize: '0.8rem', padding: '4px 8px', borderRadius: '6px',
                          border: '1px solid var(--glass-border)', background: 'var(--surface-2)', color: 'var(--text)',
                        }}
                      />
                      <Check size={16} style={{ cursor: 'pointer' }} onClick={() => confirmRename(job.analysis_id)} />
                      <X size={16} style={{ cursor: 'pointer' }} onClick={() => setRenamingId(null)} />
                    </div>
                  ) : (
                    <div style={{
                      fontSize: '0.82rem', fontWeight: 600, whiteSpace: 'nowrap',
                      overflow: 'hidden', textOverflow: 'ellipsis',
                    }}>
                      {job.display_name || job.source_filename}
                    </div>
                  )}
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-subtle)' }}>
                    {fmtWhen(job.started_at)}
                    {job.vehicle_count != null && ` · ${job.vehicle_count} vehicle${job.vehicle_count === 1 ? '' : 's'}`}
                  </div>
                </div>
                {job.status === 'COMPLETED' && (
                  <Eye size={16} style={{ cursor: 'pointer', color: 'var(--accent)' }}
                    onClick={() => openResult(job.analysis_id)} title="View result" />
                )}
                <Pencil size={15} style={{ cursor: 'pointer', color: 'var(--text-subtle)' }}
                  onClick={() => { setRenamingId(job.analysis_id); setRenameValue(job.display_name || job.source_filename || '') }}
                  title="Rename" />
                <Trash2 size={15} style={{ cursor: 'pointer', color: 'var(--danger)' }}
                  onClick={() => deleteAnalysis(job.analysis_id)} title="Delete" />
              </div>
            ))}
          </div>
        )}
      </CardRaised>
    </div>
  )
}

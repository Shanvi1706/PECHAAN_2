import { useState, useRef } from 'react'
import {
  CardWithIcon, CardRaised, StatCard, EmptyState, ErrorState,
  Button3D, BtnTxt,
} from '../components/Neumorph.jsx'
import {
  Upload, FileVideo, Play, X, RotateCcw, Clock, Users, UserX, Scan,
  User, AlertTriangle, HelpCircle, BadgeCheck, VideoOff, List,
} from 'lucide-react'

const API = ''

const ICON_SIZE = 18
const ICON_STROKE = 1.5

function nameColor(n) {
  let h = 0
  for (let i = 0; i < n.length; i++) h = (h * 31 + n.charCodeAt(i)) & 0xffff
  return `hsl(${h % 360},55%,45%)`
}

function initials(n) {
  return n.trim().split(/\s+/).map(w => w[0] || '').join('').slice(0, 2).toUpperCase()
}

function fmtDuration(s) {
  if (s == null) return '\u2014'
  const m = Math.floor(s / 60)
  const sec = Math.floor(s % 60)
  return `${m}:${sec.toString().padStart(2, '0')}`
}

function statusColor(s) {
  if (s === 'known')     return 'var(--accent)'
  if (s === 'uncertain') return 'var(--warning)'
  return 'var(--danger)'
}

function statusBg(s) {
  if (s === 'known')     return { bg: 'var(--accent-soft)', border: 'var(--accent)', color: 'var(--accent)' }
  if (s === 'uncertain') return { bg: 'var(--warning-soft)', border: '#fde68a', color: 'var(--warning)' }
  return { bg: 'var(--danger-soft)', border: '#fca5a5', color: 'var(--danger)' }
}

function statusIcon(s) {
  if (s === 'known')     return <BadgeCheck size={12} strokeWidth={2.5} />
  if (s === 'uncertain') return <HelpCircle size={12} strokeWidth={2.5} />
  return <X size={12} strokeWidth={2.5} />
}

export default function VideoAnalyze() {
  const [file,      setFile]      = useState(null)
  const [dragging,  setDragging]  = useState(false)
  const [analyzing, setAnalyzing] = useState(false)
  const [progress,  setProgress]  = useState(0)
  const [result,    setResult]    = useState(null)
  const [error,     setError]     = useState(null)
  const [filter,    setFilter]    = useState('all')
  const fileInput = useRef()

  const accept = files => {
    const f = Array.from(files).find(f => /\.(mp4|avi|mov|mkv|webm|m4v)$/i.test(f.name))
    if (f) { setFile(f); setResult(null); setError(null) }
  }

  const analyze = async () => {
    if (!file || analyzing) return
    setAnalyzing(true)
    setResult(null)
    setError(null)
    setProgress(5)

    const fd = new FormData()
    fd.append('file', file)

    let p = 5
    const tick = setInterval(() => {
      p = Math.min(88, p + (p < 50 ? 1.8 : 0.4))
      setProgress(p)
    }, 350)

    try {
      const r = await fetch(`${API}/analyze-video`, { method: 'POST', body: fd })
      clearInterval(tick)
      if (!r.ok) {
        const err = await r.json().catch(() => ({ detail: 'Analysis failed' }))
        throw new Error(err.detail || 'Analysis failed')
      }
      setProgress(100)
      setResult(await r.json())
    } catch (e) {
      clearInterval(tick)
      setError(e.message)
      setProgress(0)
    } finally {
      setAnalyzing(false)
    }
  }

  const reset = () => {
    setFile(null)
    setResult(null)
    setError(null)
    setProgress(0)
    setFilter('all')
  }

  const filteredDets = result?.detections?.filter(d =>
    filter === 'all'       ? true :
    filter === 'known'     ? d.status === 'known' :
    filter === 'uncertain' ? d.status === 'uncertain' :
                             d.status === 'unknown'
  ) || []

  const statusLabel = p => {
    if (p < 30) return 'Reading video frames\u2026'
    if (p < 65) return 'Detecting faces\u2026'
    if (p < 88) return 'Recognising persons\u2026'
    return 'Finalising results\u2026'
  }

  return (
    <div style={{ padding: '32px', maxWidth: '1050px', margin: '0 auto' }}>
      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }
        @keyframes va-fade-in {
          from { opacity: 0; transform: translateY(10px); }
          to   { opacity: 1; transform: translateY(0); }
        }
        .det-row-va:hover { background: var(--surface-3) !important; }
        .person-card-va:hover {
          border-color: var(--accent) !important;
          transform: translateY(-2px);
          box-shadow: 0 6px 20px rgba(0,0,0,0.1) !important;
        }
      `}</style>

      {/* Page header */}
      <div style={{ marginBottom: '28px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '4px' }}>
          <div style={{
            width: 30, height: 30, borderRadius: 8,
            background: 'var(--accent-soft)', color: 'var(--accent)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            flexShrink: 0,
          }}>
            <VideoOff size={16} strokeWidth={2} />
          </div>
          <h1 style={{ fontSize: '1.1rem', fontWeight: 700, letterSpacing: '0.07em', color: 'var(--text)', margin: 0 }}>
            VIDEO ANALYSIS
          </h1>
        </div>
        <p style={{ color: 'var(--text-subtle)', fontSize: '0.78rem', margin: 0, paddingLeft: '40px' }}>
          Upload a recorded video to detect and identify registered persons across the footage
        </p>
      </div>

      {/* Upload / analysis section */}
      {!result && (
        <div style={{ animation: 'va-fade-in 0.3s ease both' }}>
          <CardWithIcon
            icon={<Upload size={ICON_SIZE} strokeWidth={ICON_STROKE} />}
            title={file ? 'Video Selected' : 'Upload Video'}
            bodyStyle={{ padding: file ? '16px 20px' : '32px 20px' }}
          >
            {/* Drop zone */}
            <div
              onDragOver={e => { e.preventDefault(); setDragging(true) }}
              onDragLeave={() => setDragging(false)}
              onDrop={e => { e.preventDefault(); setDragging(false); accept(e.dataTransfer.files) }}
              onClick={() => !file && !analyzing && fileInput.current?.click()}
              style={{
                border: `2px dashed ${dragging ? 'var(--accent)' : file ? 'var(--accent)' : 'var(--border)'}`,
                borderRadius: 12,
                padding: file ? '0' : '40px 24px',
                textAlign: 'center',
                cursor: file ? 'default' : 'pointer',
                background: dragging ? 'var(--accent-soft)' : file ? 'transparent' : 'var(--surface-2)',
                transition: 'all 200ms',
                marginBottom: file ? 0 : 0,
              }}
            >
              {!file ? (
                <>
                  <div style={{
                    width: 56, height: 56, borderRadius: 14,
                    background: 'var(--accent-soft)',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    margin: '0 auto 16px', color: 'var(--accent)',
                  }}>
                    <Upload size={26} strokeWidth={1.5} />
                  </div>
                  <div style={{ fontSize: '0.92rem', fontWeight: 600, color: 'var(--text)', marginBottom: '6px' }}>
                    Drop a video file here
                  </div>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-subtle)', marginBottom: '16px' }}>
                    or <span style={{ color: 'var(--accent)', textDecoration: 'underline' }}>click to browse</span> your files
                  </div>
                  <div style={{ display: 'inline-flex', gap: '6px', flexWrap: 'wrap', justifyContent: 'center' }}>
                    {['MP4', 'AVI', 'MOV', 'MKV', 'WEBM', 'M4V'].map(ext => (
                      <span key={ext} style={{
                        fontSize: '0.65rem', fontWeight: 700, padding: '2px 9px',
                        background: 'var(--accent-soft)', border: '1px solid var(--accent-ring)',
                        borderRadius: 4, color: 'var(--accent)', letterSpacing: '0.05em',
                      }}>{ext}</span>
                    ))}
                  </div>
                </>
              ) : (
                <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
                  <div style={{
                    width: 44, height: 44, borderRadius: 10,
                    background: 'var(--accent-soft)', color: 'var(--accent)',
                    display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
                  }}>
                    <FileVideo size={20} strokeWidth={1.5} />
                  </div>
                  <div style={{ flex: 1, textAlign: 'left', minWidth: 0 }}>
                    <div style={{ fontSize: '0.88rem', fontWeight: 600, color: 'var(--text)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {file.name}
                    </div>
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-subtle)', marginTop: '2px' }}>
                      {(file.size / 1024 / 1024).toFixed(1)} MB
                    </div>
                  </div>
                  {!analyzing && (
                    <button onClick={e => { e.stopPropagation(); reset() }} style={{
                      background: 'var(--danger-soft)', border: '1px solid var(--danger)', color: 'var(--danger)',
                      borderRadius: 7, padding: '5px 10px', cursor: 'pointer',
                      fontSize: '0.72rem', fontWeight: 600, flexShrink: 0,
                      display: 'flex', alignItems: 'center', gap: 4,
                    }}>
                      <X size={12} strokeWidth={2.5} />
                      Remove
                    </button>
                  )}
                </div>
              )}
              <input ref={fileInput} type="file" accept="video/*" style={{ display: 'none' }}
                onChange={e => accept(e.target.files)} />
            </div>

            {/* Progress */}
            {analyzing && (
              <div style={{ marginTop: '16px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '7px' }}>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{statusLabel(progress)}</span>
                  <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--accent)' }}>{Math.round(progress)}%</span>
                </div>
                <div style={{ height: 6, background: 'var(--surface-3)', borderRadius: 3, overflow: 'hidden' }}>
                  <div style={{
                    height: '100%', borderRadius: 3,
                    background: 'linear-gradient(90deg, var(--accent), var(--accent-strong))',
                    width: `${progress}%`, transition: 'width 0.35s ease',
                  }} />
                </div>
              </div>
            )}

            {/* Error */}
            {error && (
              <div style={{ marginTop: '16px' }}>
                <ErrorState
                  message={error}
                  onRetry={analyze}
                  retryLabel="Retry Analysis"
                />
              </div>
            )}

            {/* Analyze button */}
            {file && !analyzing && !error && (
              <Button3D
                green
                onClick={analyze}
                style={{ marginTop: '16px', display: 'inline-flex', alignItems: 'center', gap: 8 }}
              >
                <Play size={ICON_SIZE} strokeWidth={ICON_STROKE} />
                <BtnTxt>Analyze Video</BtnTxt>
              </Button3D>
            )}

            {/* Analyzing spinner */}
            {analyzing && (
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '16px' }}>
                <div style={{
                  width: 16, height: 16, borderRadius: '50%',
                  border: '2px solid var(--surface-3)', borderTopColor: 'var(--accent)',
                  animation: 'spin 0.8s linear infinite', flexShrink: 0,
                }} />
                <span style={{ fontSize: '0.78rem', color: 'var(--accent)', fontWeight: 500 }}>
                  Processing {file.name}\u2026 This may take a moment for longer videos.
                </span>
              </div>
            )}
          </CardWithIcon>

          {/* Empty state when no file selected */}
          {!file && !analyzing && !error && (
            <EmptyState
              icon={<VideoOff size={24} strokeWidth={1.5} />}
              title="No Video Selected"
              message="Drag and drop a video file above or click to browse your files to get started with face recognition analysis."
            />
          )}
        </div>
      )}

      {/* Results */}
      {result && (
        <div style={{ animation: 'va-fade-in 0.4s ease both' }}>
          {/* Results header bar */}
          <div style={{
            display: 'flex', justifyContent: 'space-between', alignItems: 'center',
            marginBottom: '18px', flexWrap: 'wrap', gap: '8px',
          }}>
            <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: 6 }}>
              <FileVideo size={14} strokeWidth={1.5} />
              <span style={{ fontWeight: 600, color: 'var(--text)' }}>{file?.name}</span>
              <span style={{ color: 'var(--border-strong)' }}>\u00b7</span>
              {fmtDuration(result.duration)} duration
              <span style={{ color: 'var(--border-strong)' }}>\u00b7</span>
              {result.fps} fps
              <span style={{ color: 'var(--border-strong)' }}>\u00b7</span>
              {result.processed_frames} frames sampled
            </div>
            <Button3D onClick={reset} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 16px', fontSize: '0.75rem' }}>
              <RotateCcw size={14} strokeWidth={2} />
              <BtnTxt>New Analysis</BtnTxt>
            </Button3D>
          </div>

          {/* Stats cards */}
          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)',
            gap: '12px', marginBottom: '24px',
          }}>
            {[
              { label: 'Duration',        value: fmtDuration(result.duration),                                          icon: <Clock size={20} strokeWidth={1.5} />, color: 'var(--accent)' },
              { label: 'Persons Found',   value: result.summary.filter(s => s.status !== 'unknown').length,              icon: <Users size={20} strokeWidth={1.5} />, color: 'var(--success)' },
              { label: 'Unknown Faces',   value: result.summary.filter(s => s.status === 'unknown').length,              icon: <UserX size={20} strokeWidth={1.5} />, color: 'var(--warning)' },
              { label: 'Total Detections',value: result.detections.length,                                               icon: <Scan size={20} strokeWidth={1.5} />, color: 'var(--info)' },
            ].map(({ label, value, icon, color }) => (
              <StatCard key={label} icon={icon} label={label} value={value} color={color} />
            ))}
          </div>

          {/* Person summary cards */}
          <CardWithIcon
            icon={<Users size={ICON_SIZE} strokeWidth={ICON_STROKE} />}
            title="Persons Detected"
            bodyStyle={{ padding: '16px 20px' }}
            style={{ marginBottom: '24px' }}
          >
            {result.summary.length > 0 ? (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(195px, 1fr))', gap: '10px' }}>
                {result.summary.map((person, i) => {
                  const isUnknown = person.status === 'unknown'
                  const color = isUnknown ? 'var(--text-subtle)' : nameColor(person.person_name)
                  return (
                    <div key={i} className="person-card-va" style={{
                      background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 11,
                      padding: '14px', display: 'flex', gap: '11px', alignItems: 'flex-start',
                      boxShadow: '0 1px 3px rgba(0,0,0,0.04)',
                      transition: 'all 200ms',
                    }}>
                      <div style={{
                        width: 40, height: 40, borderRadius: '50%',
                        background: color, flexShrink: 0,
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        fontSize: '0.82rem', fontWeight: 700, color: '#fff',
                      }}>
                        {isUnknown ? <User size={16} strokeWidth={2} /> : initials(person.person_name)}
                      </div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{
                          fontSize: '0.85rem', fontWeight: 600, color: 'var(--text)',
                          whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                        }}>
                          {person.person_name}
                        </div>
                        <div style={{ fontSize: '0.67rem', color: 'var(--text-subtle)', marginTop: '3px' }}>
                          {person.appearances}\u00d7 seen \u00b7 {fmtDuration(person.first_seen)}\u2013{fmtDuration(person.last_seen)}
                        </div>
                        {person.avg_similarity != null && (
                          <div style={{ display: 'flex', alignItems: 'center', gap: '5px', marginTop: '6px' }}>
                            <div style={{ flex: 1, height: 3, background: 'var(--border)', borderRadius: 2, overflow: 'hidden' }}>
                              <div style={{
                                height: '100%', borderRadius: 2,
                                width: `${(person.avg_similarity * 100).toFixed(0)}%`,
                                background: person.avg_similarity >= 0.7 ? 'var(--success)' : 'var(--warning)',
                              }} />
                            </div>
                            <span style={{
                              fontSize: '0.64rem', fontWeight: 700, flexShrink: 0,
                              color: person.avg_similarity >= 0.7 ? 'var(--success)' : 'var(--warning)',
                            }}>
                              {(person.avg_similarity * 100).toFixed(0)}%
                            </span>
                          </div>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            ) : (
              <EmptyState
                icon={<UserX size={24} strokeWidth={1.5} />}
                title="No Persons Detected"
                message="The video analysis did not detect any faces in the footage."
              />
            )}
          </CardWithIcon>

          {/* Detection timeline */}
          <CardWithIcon
            icon={<List size={ICON_SIZE} strokeWidth={ICON_STROKE} />}
            title="Detection Timeline"
            bodyStyle={{ padding: '16px 20px' }}
          >
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '6px', marginBottom: '12px' }}>
              {[
                { key: 'all',       label: `All (${result.detections.length})`,  icon: <List size={12} strokeWidth={2} /> },
                { key: 'known',     label: 'Known',                              icon: <BadgeCheck size={12} strokeWidth={2} /> },
                { key: 'uncertain', label: 'Uncertain',                           icon: <HelpCircle size={12} strokeWidth={2} /> },
                { key: 'unknown',   label: 'Unknown',                             icon: <X size={12} strokeWidth={2} /> },
              ].map(({ key, label, icon }) => (
                <button key={key} onClick={() => setFilter(key)} style={{
                  padding: '4px 12px', borderRadius: 9999, cursor: 'pointer',
                  fontSize: '0.68rem', fontWeight: 600, fontFamily: "'Rajdhani', 'Inter', sans-serif",
                  display: 'inline-flex', alignItems: 'center', gap: 5, textTransform: 'uppercase',
                  letterSpacing: '0.03em',
                  background: filter === key ? 'var(--accent)' : 'var(--surface-2)',
                  color: filter === key ? 'var(--accent-contrast)' : 'var(--text-muted)',
                  border: `1px solid ${filter === key ? 'var(--accent)' : 'var(--border)'}`,
                  transition: 'all 150ms',
                }}>{icon}{label}</button>
              ))}
            </div>

            <div style={{
              background: 'var(--surface)', border: '1px solid var(--border)',
              borderRadius: 11, overflow: 'hidden',
              maxHeight: 420, overflowY: 'auto',
            }}>
              {filteredDets.length === 0 ? (
                <EmptyState
                  icon={<VideoOff size={22} strokeWidth={1.5} />}
                  title="No Detections"
                  message={`No ${filter !== 'all' ? filter + ' ' : ''}detections found in this video.`}
                />
              ) : (
                filteredDets.map((det, i) => {
                  const sb = statusBg(det.status)
                  return (
                    <div key={i} className="det-row-va" style={{
                      display: 'flex', alignItems: 'center', gap: '10px',
                      padding: '9px 14px',
                      borderBottom: i < filteredDets.length - 1 ? '1px solid var(--surface-2)' : 'none',
                      background: i % 2 === 0 ? 'var(--surface)' : 'var(--surface-2)',
                      transition: 'background 120ms',
                    }}>
                      {/* Timestamp pill */}
                      <div style={{
                        fontFamily: 'monospace', fontSize: '0.7rem', fontWeight: 700,
                        color: 'var(--accent)', background: 'var(--accent-soft)',
                        border: '1px solid var(--accent-ring)',
                        padding: '3px 8px', borderRadius: 5, flexShrink: 0, minWidth: '46px', textAlign: 'center',
                      }}>
                        {fmtDuration(det.timestamp)}
                      </div>

                      {/* Face thumbnail */}
                      {det.thumbnail ? (
                        <div style={{
                          width: 34, height: 34, borderRadius: 6,
                          overflow: 'hidden', border: '1px solid var(--border)', flexShrink: 0,
                        }}>
                          <img src={det.thumbnail} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
                        </div>
                      ) : (
                        <div style={{
                          width: 34, height: 34, borderRadius: 6, flexShrink: 0,
                          background: det.status === 'unknown' ? 'var(--danger-soft)' : nameColor(det.person_name),
                          display: 'flex', alignItems: 'center', justifyContent: 'center',
                          color: '#fff',
                        }}>
                          {det.status === 'unknown' ? <User size={14} strokeWidth={2} /> : <span style={{ fontSize: '0.7rem', fontWeight: 700 }}>{initials(det.person_name)}</span>}
                        </div>
                      )}

                      {/* Name */}
                      <div style={{
                        fontSize: '0.82rem', fontWeight: 600, flex: 1, minWidth: 0,
                        color: statusColor(det.status),
                        whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                      }}>
                        {det.person_name}
                      </div>

                      {/* Similarity */}
                      {det.similarity != null && (
                        <span style={{
                          fontSize: '0.7rem', fontWeight: 700, flexShrink: 0,
                          color: det.similarity >= 0.7 ? 'var(--success)' : 'var(--warning)',
                          background: det.similarity >= 0.7 ? 'var(--success-soft)' : 'var(--warning-soft)',
                          border: `1px solid ${det.similarity >= 0.7 ? '#bbf7d0' : '#fde68a'}`,
                          padding: '2px 7px', borderRadius: 4,
                        }}>
                          {(det.similarity * 100).toFixed(1)}%
                        </span>
                      )}

                      {/* Status badge */}
                      <span style={{
                        fontSize: '0.6rem', fontWeight: 700, letterSpacing: '0.07em',
                        textTransform: 'uppercase', flexShrink: 0,
                        padding: '2px 7px', borderRadius: 4,
                        display: 'inline-flex', alignItems: 'center', gap: 3,
                        background: sb.bg, color: sb.color, border: `1px solid ${sb.border}`,
                      }}>
                        {statusIcon(det.status)}
                        {det.status}
                      </span>
                    </div>
                  )
                })
              )}
            </div>
          </CardWithIcon>
        </div>
      )}
    </div>
  )
}

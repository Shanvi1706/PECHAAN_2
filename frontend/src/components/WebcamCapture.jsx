import { useState, useRef, useCallback, useEffect } from 'react'

export default function WebcamCapture({ onCapture, captureCount }) {
  const videoRef   = useRef(null)
  const canvasRef  = useRef(null)
  const streamRef  = useRef(null)

  const [deviceList,   setDeviceList]   = useState([])
  const [deviceId,     setDeviceId]     = useState('')
  const [streaming,    setStreaming]    = useState(false)
  const [permDenied,   setPermDenied]   = useState(false)
  const [flashActive,  setFlashActive]  = useState(false)
  const [justCaptured, setJustCaptured] = useState(false)
  const [errorMsg,     setErrorMsg]     = useState('')

  /* ── Start stream with a specific deviceId ─────────────────────────────── */
  const startStream = useCallback(async (dId, retryFallback = true) => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(t => t.stop())
      streamRef.current = null
    }
    setStreaming(false)
    setErrorMsg('')
    try {
      const constraints = {
        video: dId ? { deviceId: { exact: dId }, width: { ideal: 1280 }, height: { ideal: 720 } } : true,
      }
      const stream = await navigator.mediaDevices.getUserMedia(constraints)
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
      }
      setStreaming(true)
      setPermDenied(false)
    } catch (err) {
      if (retryFallback && dId) {
        // Fallback: try without any specific device constraint
        return startStream('', false)
      }
      setPermDenied(true)
      setErrorMsg(err.message || 'Camera access denied or not found')
    }
  }, [])

  /* ── On mount: request permission → enumerate → start default cam ──────── */
  useEffect(() => {
    let cancelled = false

    navigator.mediaDevices.getUserMedia({ video: true })
      .then(tempStream => {
        tempStream.getTracks().forEach(t => t.stop())
        return navigator.mediaDevices.enumerateDevices()
      })
      .then(devices => {
        if (cancelled) return
        const vids = devices.filter(d => d.kind === 'videoinput')
        setDeviceList(vids)
        const firstId = vids[0]?.deviceId || ''
        setDeviceId(firstId)
        startStream(firstId)
      })
      .catch((err) => {
        if (!cancelled) {
          setPermDenied(true)
          setErrorMsg(err.message || 'Camera access denied or not found')
        }
      })

    return () => {
      cancelled = true
      if (streamRef.current) {
        streamRef.current.getTracks().forEach(t => t.stop())
        streamRef.current = null
      }
    }
  }, [startStream])

  /* ── Switch camera ─────────────────────────────────────────────────────── */
  const switchCamera = id => {
    setDeviceId(id)
    startStream(id)
  }

  /* ── Capture frame ─────────────────────────────────────────────────────── */
  const capture = () => {
    const v = videoRef.current
    const c = canvasRef.current
    if (!v || !c || !v.videoWidth) return

    c.width  = v.videoWidth
    c.height = v.videoHeight
    const ctx = c.getContext('2d')
    ctx.drawImage(v, 0, 0)

    setFlashActive(true)
    setTimeout(() => setFlashActive(false), 220)
    setJustCaptured(true)
    setTimeout(() => setJustCaptured(false), 600)

    c.toBlob(blob => {
      const file = new File([blob], `webcam_${Date.now()}.jpg`, { type: 'image/jpeg' })
      onCapture(file)
    }, 'image/jpeg', 0.92)
  }

  if (permDenied) {
    return (
      <>
        <style>{`
          @keyframes error-slide-in {
            0% {
              opacity: 0;
              transform: translateY(16px) scale(0.96);
              filter: blur(4px);
            }
            100% {
              opacity: 1;
              transform: translateY(0) scale(1);
              filter: blur(0);
            }
          }

          @keyframes error-pulse {
            0%, 100% {
              border-color: #fecaca;
              background: #fef2f2;
              box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.1);
            }
            50% {
              box-shadow: 0 0 0 8px rgba(239, 68, 68, 0);
            }
          }

          @keyframes icon-bounce {
            0%, 100% {
              transform: scale(1) rotate(0deg);
            }
            50% {
              transform: scale(1.1) rotate(-5deg);
            }
          }
        `}</style>
        <div style={{
          textAlign: 'center',
          padding: '32px 24px',
          background: 'linear-gradient(135deg, var(--danger-soft) 0%, var(--surface-2) 100%)',
          borderRadius: '12px',
          border: '1.5px solid #fecaca',
          animation: 'error-slide-in 0.4s cubic-bezier(0.16, 1, 0.3, 1) both, error-pulse 2s ease-in-out infinite',
          willChange: 'transform, opacity, border-color, box-shadow',
          boxShadow: '0 4px 20px rgba(239, 68, 68, 0.08), inset 0 0 1px rgba(255, 255, 255, 0.5)',
          backdropFilter: 'blur(10px)',
        }}>
          <div style={{
            fontSize: '2.5rem',
            marginBottom: '16px',
            animation: 'icon-bounce 1.5s ease-in-out infinite',
            willChange: 'transform',
            display: 'inline-block'
          }}>
            
          </div>
          <p style={{
            color: '#dc2626',
            fontWeight: 700,
            margin: '0 0 8px',
            fontSize: '0.95rem',
            letterSpacing: '0.3px'
          }}>
            {errorMsg}
          </p>
          <p style={{
            color: '#78716c',
            fontSize: '0.85rem',
            margin: 0,
            lineHeight: '1.5',
            fontWeight: 500
          }}>
            Check if your camera is connected and permissions are enabled, then refresh the page.
          </p>
        </div>
      </>
    )
  }

  return (
    <>
      <style>{`
        @keyframes webcam-appear {
          0% {
            opacity: 0;
            transform: translateY(12px);
            filter: blur(4px);
          }
          100% {
            opacity: 1;
            transform: translateY(0);
            filter: blur(0);
          }
        }

        @keyframes capture-flash {
          0% {
            opacity: 0;
            background: rgba(255, 255, 255, 0);
          }
          30% {
            opacity: 1;
            background: rgba(255, 255, 255, 0.9);
          }
          100% {
            opacity: 0;
            background: rgba(255, 255, 255, 0);
          }
        }

        @keyframes spin {
          0% { transform: rotate(0deg); }
          100% { transform: rotate(360deg); }
        }

        @keyframes loading-pulse {
          0%, 100% {
            opacity: 0.6;
          }
          50% {
            opacity: 1;
          }
        }

        @keyframes live-indicator-pulse {
          0%, 100% {
            background: #ef4444;
            box-shadow: 0 0 8px rgba(239, 68, 68, 0.6);
          }
          50% {
            background: #dc2626;
            box-shadow: 0 0 12px rgba(239, 68, 68, 0.8);
          }
        }

        @keyframes counter-fade-in {
          0% {
            opacity: 0;
            transform: scale(0.8);
          }
          100% {
            opacity: 1;
            transform: scale(1);
          }
        }

        @keyframes button-pulse {
          0%, 100% {
            box-shadow: 0 2px 12px rgba(61, 122, 46, 0.3);
          }
          50% {
            box-shadow: 0 4px 20px rgba(61, 122, 46, 0.5);
          }
        }

        @keyframes button-capture {
          0% {
            transform: scale(1);
          }
          50% {
            transform: scale(0.98);
          }
          100% {
            transform: scale(1);
          }
        }

        @keyframes success-glow {
          0% {
            box-shadow: 0 2px 8px rgba(22, 163, 74, 0.3);
          }
          50% {
            box-shadow: 0 4px 20px rgba(22, 163, 74, 0.5);
          }
          100% {
            box-shadow: 0 2px 8px rgba(22, 163, 74, 0.3);
          }
        }

        @keyframes camera-label-in {
          0% {
            opacity: 0;
            transform: translateX(-8px);
          }
          100% {
            opacity: 1;
            transform: translateX(0);
          }
        }

        @keyframes select-focus {
          0% {
            border-color: var(--border);
            box-shadow: 0 0 0 0 rgba(61, 122, 46, 0);
          }
          100% {
            border-color: var(--accent-strong);
            box-shadow: 0 0 0 3px rgba(61, 122, 46, 0.1);
          }
        }

        select:focus {
          animation: select-focus 0.3s ease;
        }

        @keyframes video-border-glow {
          0%, 100% {
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.1), 0 0 0 0 rgba(61, 122, 46, 0);
          }
          50% {
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.1), 0 0 16px rgba(61, 122, 46, 0.15);
          }
        }

        .ph-btn {
          position: relative;
          overflow: hidden;
        }

        .ph-btn::before {
          content: '';
          position: absolute;
          top: 0;
          left: -100%;
          width: 100%;
          height: 100%;
          background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.2), transparent);
          transition: left 0.5s ease;
        }

        .ph-btn:active:not(:disabled)::before {
          left: 100%;
        }

        .ph-btn:not(:disabled):hover {
          transform: translateY(-2px);
        }

        .ph-btn:not(:disabled):active {
          animation: button-capture 0.2s ease;
        }
      `}</style>

      <div style={{
        display: 'flex',
        flexDirection: 'column',
        gap: '14px',
        animation: 'webcam-appear 0.35s cubic-bezier(0.16, 1, 0.3, 1) both',
        willChange: 'transform, opacity'
      }}>
        {/* Camera Selector */}
        {deviceList.length > 1 && (
          <div style={{
            display: 'flex',
            gap: '10px',
            alignItems: 'center',
            animation: 'webcam-appear 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.05s both',
            willChange: 'transform, opacity'
          }}>
            <span style={{
              color: 'var(--text-muted)',
              fontSize: '0.75rem',
              fontWeight: 700,
              textTransform: 'uppercase',
              letterSpacing: '0.08em',
              flexShrink: 0,
              animation: 'camera-label-in 0.3s ease 0.1s both',
              willChange: 'transform, opacity'
            }}>
              Camera
            </span>
            <select
              value={deviceId}
              onChange={e => switchCamera(e.target.value)}
              style={{
                background: 'linear-gradient(135deg, var(--surface) 0%, var(--surface-2) 100%)',
                border: '1.5px solid var(--border)',
                color: 'var(--text)',
                padding: '8px 12px',
                borderRadius: '8px',
                fontSize: '0.85rem',
                fontWeight: 500,
                outline: 'none',
                flex: 1,
                cursor: 'pointer',
                transition: 'all 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
                boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04), inset 0 0 1px rgba(255, 255, 255, 0.5)',
                willChange: 'border-color, box-shadow'
              }}
            >
              {deviceList.map((d, idx) => (
                <option key={d.deviceId} value={d.deviceId}>
                  {d.label || `Camera ${idx + 1}`}
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Video Container */}
        <div style={{
          position: 'relative',
          borderRadius: '12px',
          overflow: 'hidden',
          background: '#0f172a',
          aspectRatio: '4/3',
          border: '2px solid var(--border)',
          animation: 'webcam-appear 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.08s both, video-border-glow 3s ease-in-out infinite 0.5s',
          willChange: 'transform, opacity, box-shadow',
          boxShadow: '0 8px 32px rgba(0, 0, 0, 0.12), inset 0 0 1px rgba(255, 255, 255, 0.1)',
          position: 'relative'
        }}>
          {/* Subtle Corner Accents */}
          <div style={{
            position: 'absolute',
            top: 0,
            left: 0,
            width: '40px',
            height: '40px',
            border: '2px solid rgba(61, 122, 46, 0.2)',
            borderRight: 'none',
            borderBottom: 'none',
            borderRadius: '0 0 8px 0',
            pointerEvents: 'none',
            zIndex: 10
          }} />
          <div style={{
            position: 'absolute',
            bottom: 0,
            right: 0,
            width: '40px',
            height: '40px',
            border: '2px solid rgba(61, 122, 46, 0.2)',
            borderLeft: 'none',
            borderTop: 'none',
            borderRadius: '8px 0 0 0',
            pointerEvents: 'none',
            zIndex: 10
          }} />

          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              display: 'block',
              transform: 'scaleX(-1)',
              willChange: 'transform'
            }}
          />

          {/* Capture Flash */}
          {flashActive && (
            <div style={{
              position: 'absolute',
              inset: 0,
              background: 'rgba(255, 255, 255, 0.85)',
              animation: 'capture-flash 0.22s ease both',
              pointerEvents: 'none',
              zIndex: 20
            }} />
          )}

          {/* Loading State */}
          {!streaming && (
            <div style={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '12px',
              background: 'rgba(15, 23, 42, 0.95)',
              backdropFilter: 'blur(4px)',
              zIndex: 15
            }}>
              <div style={{
                width: '36px',
                height: '36px',
                borderRadius: '50%',
                border: '3px solid #1e293b',
                borderTopColor: 'var(--accent)',
                animation: 'spin 0.8s linear infinite',
                willChange: 'transform'
              }} />
              <span style={{
                color: 'var(--text-subtle)',
                fontSize: '0.8rem',
                fontWeight: 500,
                letterSpacing: '0.5px',
                animation: 'loading-pulse 1.5s ease-in-out infinite',
                willChange: 'opacity'
              }}>
                Initializing Camera…
              </span>
            </div>
          )}

          {/* Live Indicator */}
          {streaming && (
            <div style={{
              position: 'absolute',
              top: '12px',
              left: '12px',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              background: 'rgba(0, 0, 0, 0.6)',
              borderRadius: '9999px',
              padding: '5px 12px',
              backdropFilter: 'blur(8px)',
              zIndex: 12,
              boxShadow: '0 4px 16px rgba(0, 0, 0, 0.2)'
            }}>
              <span style={{
                width: '7px',
                height: '7px',
                borderRadius: '50%',
                background: '#ef4444',
                display: 'inline-block',
                animation: 'live-indicator-pulse 1.2s ease-in-out infinite',
                willChange: 'background, box-shadow'
              }} />
              <span style={{
                color: '#fff',
                fontSize: '0.65rem',
                fontWeight: 800,
                letterSpacing: '0.08em',
                textTransform: 'uppercase'
              }}>
                LIVE
              </span>
            </div>
          )}

          {/* Capture Counter */}
          {captureCount > 0 && (
            <div style={{
              position: 'absolute',
              top: '12px',
              right: '12px',
              background: 'linear-gradient(135deg, var(--accent-strong) 0%, var(--accent-strong) 100%)',
              color: '#fff',
              borderRadius: '9999px',
              padding: '6px 14px',
              fontSize: '0.73rem',
              fontWeight: 700,
              backdropFilter: 'blur(8px)',
              boxShadow: '0 4px 16px rgba(61, 122, 46, 0.4)',
              animation: 'counter-fade-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both',
              zIndex: 12,
              willChange: 'transform, opacity, box-shadow',
              letterSpacing: '0.3px'
            }}>
              ✓ {captureCount} {captureCount === 1 ? 'Captured' : 'Captured'}
            </div>
          )}
        </div>

        {/* Capture Button */}
        <button
          onClick={capture}
          disabled={!streaming}
          className="ph-btn"
          style={{
            background: streaming
              ? justCaptured
                ? 'linear-gradient(135deg, #16a34a 0%, #15803d 100%)'
                : 'linear-gradient(135deg, var(--accent-strong) 0%, var(--accent-strong) 100%)'
              : 'linear-gradient(135deg, var(--surface-3) 0%, var(--border-strong) 100%)',
            border: 'none',
            color: streaming ? '#fff' : 'var(--text-subtle)',
            padding: '14px 20px',
            borderRadius: '10px',
            cursor: streaming ? 'pointer' : 'not-allowed',
            fontSize: '0.95rem',
            fontWeight: 600,
            transition: 'all 0.2s cubic-bezier(0.16, 1, 0.3, 1)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '10px',
            boxShadow: streaming
              ? justCaptured
                ? '0 4px 16px rgba(22, 163, 74, 0.3)'
                : '0 4px 16px rgba(61, 122, 46, 0.3)'
              : '0 2px 8px rgba(0, 0, 0, 0.06)',
            animation: streaming && !justCaptured ? 'button-pulse 2s ease-in-out infinite' : (justCaptured ? 'success-glow 0.8s ease-in-out' : 'none'),
            willChange: 'background, transform, box-shadow',
            letterSpacing: '0.3px',
            fontFamily: 'inherit',
            textTransform: 'none'
          }}
        >
          <span style={{ fontSize: '1.1em' }}>
            {justCaptured ? '✓' : ''}
          </span>
          <span>{justCaptured ? 'Captured Successfully!' : 'Capture Photo'}</span>
        </button>

        {/* Video Quality Hint */}
        {streaming && (
          <p style={{
            textAlign: 'center',
            fontSize: '0.75rem',
            color: 'var(--text-subtle)',
            margin: 0,
            fontWeight: 500,
            letterSpacing: '0.3px',
            animation: 'webcam-appear 0.35s cubic-bezier(0.16, 1, 0.3, 1) 0.15s both',
            willChange: 'opacity'
          }}>
            Position face in center for best results
          </p>
        )}
      </div>

      <canvas ref={canvasRef} style={{ display: 'none' }} />
    </>
  )
}

import { useEffect, useRef } from 'react'

/*
 * Live camera feed over a WebSocket (/ws/stream/:id), rendered into a plain
 * <img>. Replaces the old MJPEG <img src="/stream/:id">: browsers allow only
 * 6 open HTTP/1.1 connections per host and every MJPEG image held one open
 * forever, so two cameras + the camera-events stream in two windows (e.g. a
 * second window on an external display/TV) used up all six. Every other
 * request — status, health, detections, hand/face panels — then queued and
 * timed out while the video kept playing. WebSockets don't count toward
 * that limit.
 *
 * Same contract as the <img> it replaces:
 *   onLoad(event)  — first frame, and again whenever the frame size changes
 *                    (not every frame — callers set React state in it)
 *   onError()      — the socket closed/failed; the caller decides whether
 *                    and when to retry (it re-mounts this component).
 */
export default function LiveStream({ cameraId, onLoad, onError, ...imgProps }) {
  const imgRef = useRef(null)
  const onLoadRef = useRef(onLoad)
  const onErrorRef = useRef(onError)
  onLoadRef.current = onLoad
  onErrorRef.current = onError

  useEffect(() => {
    if (cameraId === undefined || cameraId === null) return undefined
    const img = imgRef.current
    let url = null
    let closedByUs = false
    let lastW = 0
    let lastH = 0

    const handleLoad = (e) => {
      const { naturalWidth: w, naturalHeight: h } = e.target
      if (w !== lastW || h !== lastH) {
        lastW = w
        lastH = h
        onLoadRef.current?.(e)
      }
    }
    img?.addEventListener('load', handleLoad)

    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/stream/${cameraId}`)
    ws.binaryType = 'blob'
    ws.onmessage = (e) => {
      const el = imgRef.current
      if (!el) return
      const next = URL.createObjectURL(e.data)
      el.src = next
      if (url) URL.revokeObjectURL(url)
      url = next
    }
    const fail = () => {
      if (closedByUs) return
      closedByUs = true
      onErrorRef.current?.()
    }
    ws.onerror = fail
    ws.onclose = fail

    return () => {
      closedByUs = true
      img?.removeEventListener('load', handleLoad)
      try { ws.close() } catch { /* already closed */ }
      if (url) URL.revokeObjectURL(url)
    }
  }, [cameraId])

  return <img ref={imgRef} {...imgProps} />
}

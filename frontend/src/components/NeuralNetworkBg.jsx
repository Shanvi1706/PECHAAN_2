import { useEffect, useRef } from 'react'

/**
 * Advanced AI Neural-Network and Biometric Data Particle Field.
 * Features interconnected nodes, signal tracking pulses, telemetry overlays, 
 * data packet bitstreams, and responsive local magnetic mouse interaction.
 */
export default function NeuralNetworkBg({ colorRgb = '0, 240, 255', className = '', style = {} }) {
  const canvasRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    
    // Core AI Config Matrices
    const LINK_DIST = 160
    const MOUSE_RADIUS = 120
    
    let width = 0
    let height = 0
    let particles = []
    let pulses = []
    let dataPackets = []
    let frameId
    
    const mouse = { x: null, y: null }

    function init() {
      width = canvas.offsetWidth
      height = canvas.offsetHeight
      canvas.width = width * dpr
      canvas.height = height * dpr
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      
      const count = Math.min(85, Math.max(30, Math.round((width * height) / 14000)))
      particles = Array.from({ length: count }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        baseVx: (Math.random() - 0.5) * 0.25,
        baseVy: (Math.random() - 0.5) * 0.25,
        vx: 0,
        vy: 0,
        r: Math.random() * 1.8 + 0.8,
        pulse: Math.random() * Math.PI * 2,
        isTargeted: Math.random() < 0.05 // Mark special AI target nodes
      }))
      
      // Seed initial float data packets
      dataPackets = Array.from({ length: 12 }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        speed: Math.random() * 0.4 + 0.2,
        value: Math.random() > 0.5 ? '1' : '0',
        alpha: Math.random() * 0.4 + 0.1
      }))
      
      pulses = []
    }

    function maybeSpawnPulse(links) {
      if (reduceMotion || links.length === 0) return
      if (Math.random() < 0.025 && pulses.length < 8) {
        const link = links[Math.floor(Math.random() * links.length)]
        pulses.push({ ...link, t: 0 })
      }
    }

    function handleMouseMove(e) {
      const rect = canvas.getBoundingClientRect()
      mouse.x = e.clientX - rect.left
      mouse.y = e.clientY - rect.top
    }

    function handleMouseLeave() {
      mouse.x = null
      mouse.y = null
    }

    function step() {
      ctx.clearRect(0, 0, width, height)

      // 1. Draw Tactical Matrix Grid Coordinates
      ctx.strokeStyle = `rgba(${colorRgb}, 0.03)`
      ctx.lineWidth = 0.5
      const gridSize = 60
      for (let x = 0; x < width; x += gridSize) {
        ctx.beginPath()
        ctx.moveTo(x, 0)
        ctx.lineTo(x, height)
        ctx.stroke()
      }
      for (let y = 0; y < height; y += gridSize) {
        ctx.beginPath()
        ctx.moveTo(0, y)
        ctx.lineTo(width, y)
        ctx.stroke()
      }

      // 2. Process Data Stream Packet Overlays
      ctx.font = '9px monospace'
      for (const packet of dataPackets) {
        if (!reduceMotion) {
          packet.y -= packet.speed
          if (packet.y < -10) {
            packet.y = height + 10;
            packet.x = Math.random() * width;
          }
        }
        ctx.fillStyle = `rgba(${colorRgb}, ${packet.alpha})`
        ctx.fillText(packet.value, packet.x, packet.y)
      }

      // 3. Update & Move Core AI Nodes
      for (const p of particles) {
        if (!reduceMotion) {
          // Check proximity to operator cursor pointer (magnetic effect)
          if (mouse.x !== null && mouse.y !== null) {
            const dx = mouse.x - p.x
            const dy = mouse.y - p.y
            const dist = Math.hypot(dx, dy)
            if (dist < MOUSE_RADIUS) {
              const force = (MOUSE_RADIUS - dist) / MOUSE_RADIUS
              p.vx -= (dx / dist) * force * 0.08
              p.vy -= (dy / dist) * force * 0.08
            }
          }

          // Blend baseline velocities with interactive physics forces
          p.vx = p.vx * 0.95 + p.baseVx * 0.05
          p.vy = p.vy * 0.95 + p.baseVy * 0.05

          p.x += p.vx
          p.y += p.vy
          p.pulse += 0.025

          if (p.x < 0 || p.x > width) p.baseVx *= -1
          if (p.y < 0 || p.y > height) p.baseVy *= -1
        }
      }

      // 4. Construct Inter-Node Neural Synaptic Pathing
      const links = []
      for (let i = 0; i < particles.length; i++) {
        for (let j = i + 1; j < particles.length; j++) {
          const a = particles[i]
          const b = particles[j]
          const dist = Math.hypot(a.x - b.x, a.y - b.y)
          if (dist < LINK_DIST) {
            const alpha = 0.22 * (1 - dist / LINK_DIST)
            ctx.strokeStyle = `rgba(${colorRgb}, ${alpha})`
            ctx.lineWidth = 0.8
            ctx.beginPath()
            ctx.moveTo(a.x, a.y)
            ctx.lineTo(b.x, b.y)
            ctx.stroke()
            links.push({ ax: a.x, ay: a.y, bx: b.x, by: b.y })
          }
        }
      }

      // 5. Render High-Speed Signal Signal Pulses
      maybeSpawnPulse(links)
      pulses = pulses.filter((pl) => pl.t < 1)
      for (const pl of pulses) {
        pl.t += 0.015
        const x = pl.ax + (pl.bx - pl.ax) * pl.t
        const y = pl.ay + (pl.by - pl.ay) * pl.t
        ctx.beginPath()
        ctx.arc(x, y, 2.5, 0, Math.PI * 2)
        ctx.fillStyle = `rgba(${colorRgb}, ${0.95 * (1 - pl.t)})`
        ctx.fill()
      }

      // 6. Draw AI Biometric Core Nodes & Target Reticles
      for (const p of particles) {
        const glow = 0.5 + Math.sin(p.pulse) * 0.5
        
        ctx.beginPath()
        ctx.arc(p.x, p.y, p.r + glow * 0.8, 0, Math.PI * 2)
        ctx.fillStyle = `rgba(${colorRgb}, ${0.4 + glow * 0.45})`
        ctx.fill()

        // Draw HUD Target Crosshairs around special telemetry points
        if (p.isTargeted) {
          ctx.strokeStyle = `rgba(${colorRgb}, ${0.25 + glow * 0.35})`
          ctx.lineWidth = 0.7
          
          // Outer circular bracket tracking box
          ctx.beginPath()
          ctx.arc(p.x, p.y, 8 + glow * 2, 0, Math.PI * 2)
          ctx.stroke()
          
          // Crosshair tick marks
          ctx.beginPath()
          ctx.moveTo(p.x - 12, p.y)
          ctx.lineTo(p.x - 8, p.y)
          ctx.moveTo(p.x + 8, p.y)
          ctx.lineTo(p.x + 12, p.y)
          ctx.moveTo(p.x, p.y - 12)
          ctx.lineTo(p.x, p.y - 8)
          ctx.moveTo(p.x, p.y + 8)
          ctx.lineTo(p.x, p.y + 12)
          ctx.stroke()
        }
      }

      if (!reduceMotion) frameId = requestAnimationFrame(step)
    }

    init()
    step()

    window.addEventListener('mousemove', handleMouseMove)
    canvas.addEventListener('mouseleave', handleMouseLeave)
    
    const ro = new ResizeObserver(() => {
      init()
      if (reduceMotion) step()
    })
    ro.observe(canvas)

    return () => {
      cancelAnimationFrame(frameId)
      window.removeEventListener('mousemove', handleMouseMove)
      canvas.removeEventListener('mouseleave', handleMouseLeave)
      ro.disconnect()
    }
  }, [colorRgb])

  return (
    <canvas
      ref={canvasRef}
      className={className}
      style={{ 
        position: 'absolute', 
        inset: 0, 
        width: '100%', 
        height: '100%', 
        pointerEvents: 'none',
        ...style 
      }}
    />
  )
}
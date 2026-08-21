/* Synthesized security-alert tone — no external audio asset needed.
   Two-tone siren beep via the Web Audio API, played when a Suspect is
   recognized on a live camera (see SuspectAlertModal). */

let _ctx = null

function getCtx() {
  if (_ctx) return _ctx
  const AC = window.AudioContext || window.webkitAudioContext
  if (!AC) return null
  _ctx = new AC()
  return _ctx
}

export function playAlertSound() {
  const ctx = getCtx()
  if (!ctx) return
  if (ctx.state === 'suspended') ctx.resume()

  const now = ctx.currentTime
  // Two urgent beeps, alternating pitch.
  const tones = [
    { freq: 880, start: 0,    dur: 0.18 },
    { freq: 660, start: 0.22, dur: 0.18 },
    { freq: 880, start: 0.44, dur: 0.18 },
    { freq: 660, start: 0.66, dur: 0.22 },
  ]
  for (const t of tones) {
    const osc  = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = 'square'
    osc.frequency.setValueAtTime(t.freq, now + t.start)
    gain.gain.setValueAtTime(0, now + t.start)
    gain.gain.linearRampToValueAtTime(0.25, now + t.start + 0.02)
    gain.gain.linearRampToValueAtTime(0, now + t.start + t.dur)
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.start(now + t.start)
    osc.stop(now + t.start + t.dur + 0.02)
  }
}

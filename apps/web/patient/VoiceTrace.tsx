import {useEffect, useRef} from 'react'
import type {OrbState} from '../orbState'

// The call's voice line: one canvas trace, like a ward monitor, drawn from real levels only. The caller's microphone
// drives it while Vocura listens, the agent's audio while Vocura speaks, staff audio once staff are on. No level means a
// calm line; nothing here invents activity. One requestAnimationFrame loop, paused when the tab is hidden; under
// reduced motion it draws one still frame per state.
type Look = {color: string, base: number, gain: number, speed: number, dash?: boolean}
const LOOK: Record<OrbState, Look> = {
  idle: {color: 'rgba(255,255,255,0.6)', base: 0.06, gain: 0, speed: 0.6},
  connecting: {color: 'rgba(255,255,255,0.75)', base: 0.05, gain: 0, speed: 2.2, dash: true},
  listening: {color: '#8DF2C9', base: 0.05, gain: 1, speed: 1.4},
  processing: {color: '#FFFFFF', base: 0.1, gain: 0, speed: 3.2},
  speaking: {color: '#FFFFFF', base: 0.06, gain: 1.15, speed: 1.8},
  'staff-wait': {color: '#FFD27A', base: 0.08, gain: 0, speed: 1, dash: true},
  'staff-on': {color: '#8DF2C9', base: 0.05, gain: 1, speed: 1.4},
  ended: {color: 'rgba(255,255,255,0.35)', base: 0.02, gain: 0, speed: 0.3},
}

export default function VoiceTrace({state, getLevel}: {state: OrbState, getLevel: () => number}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const level = useRef(getLevel)
  level.current = getLevel
  const look = useRef(LOOK[state])
  look.current = LOOK[state]
  const redraw = useRef<(() => void) | null>(null)

  useEffect(() => {
    const element = canvas.current!
    const context = element.getContext('2d')!
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)')
    let frame = 0, phase = 0, smooth = 0, amp = look.current.base, last = performance.now()

    const size = () => {
      const ratio = Math.min(2, window.devicePixelRatio || 1)
      const {width, height} = element.getBoundingClientRect()
      element.width = Math.max(1, Math.round(width * ratio))
      element.height = Math.max(1, Math.round(height * ratio))
      context.setTransform(ratio, 0, 0, ratio, 0, 0)
    }
    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      const {color, base, gain, speed, dash} = look.current
      const target = gain ? Math.min(1, Math.max(0, level.current())) : 0
      smooth += (target - smooth) * (target > smooth ? 0.4 : 0.1)
      const goal = base + smooth * gain * 0.85
      amp += (goal - amp) * 0.15
      phase += dt * speed * 2.4
      const {width, height} = element.getBoundingClientRect()
      const mid = height / 2
      context.clearRect(0, 0, width, height)
      // the faint ruled baseline, like monitor paper
      context.strokeStyle = 'rgba(255,255,255,.14)'
      context.lineWidth = 1
      context.setLineDash([2, 6])
      context.beginPath(); context.moveTo(0, mid); context.lineTo(width, mid); context.stroke()
      context.setLineDash(dash ? [10, 8] : [])
      context.lineDashOffset = dash ? -phase * 18 : 0
      context.strokeStyle = color
      context.lineWidth = 3
      context.lineCap = 'round'
      context.lineJoin = 'round'
      context.beginPath()
      const steps = Math.max(60, Math.floor(width / 4))
      for (let i = 0; i <= steps; i++) {
        const x = (i / steps) * width
        const u = i / steps
        // taper at both ends so the line grows out of the baseline
        const envelope = Math.sin(Math.PI * u) ** 1.6
        const wave = Math.sin(u * 9 + phase) * 0.55 + Math.sin(u * 17 - phase * 1.3) * 0.3 + Math.sin(u * 31 + phase * 0.7) * 0.15
        const y = mid - wave * envelope * amp * (height * 0.46)
        if (i) context.lineTo(x, y); else context.moveTo(x, y)
      }
      context.stroke()
      context.setLineDash([])
    }
    const loop = (now: number) => { draw(now); frame = requestAnimationFrame(loop) }
    const sync = () => {
      cancelAnimationFrame(frame)
      frame = 0
      size()
      if (reduce.matches) { amp = look.current.base * 1.5; draw(performance.now()); return }
      if (!document.hidden) frame = requestAnimationFrame(loop)
    }
    sync()
    redraw.current = sync
    const observer = new ResizeObserver(sync)
    observer.observe(element)
    document.addEventListener('visibilitychange', sync)
    reduce.addEventListener('change', sync)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
      document.removeEventListener('visibilitychange', sync)
      reduce.removeEventListener('change', sync)
    }
  }, [])
  // reduced motion: redraw the still frame when the state changes
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) redraw.current?.()
  }, [state])
  return <canvas ref={canvas} className="trace" data-state={state} aria-hidden="true"/>
}

import {useEffect, useRef} from 'react'
import type {OrbState} from '../orbState'
import {Icon, type IconName} from '../ui/Icons'

// The receptionist's presence on the call: one round shape whose edge moves with real audio levels only. The caller's
// microphone drives it while Vocura listens, the agent's audio while Vocura speaks, staff audio once staff are on. No
// level means a calm, slowly breathing circle; nothing here invents activity. Waiting states show a turning arc instead.
// One requestAnimationFrame loop, paused when the tab is hidden; under reduced motion it draws one still frame per state.
type Look = {color: string, base: number, gain: number, speed: number, spin?: boolean, icon: IconName}
const LOOK: Record<OrbState, Look> = {
  idle: {color: '#2b50d8', base: 0.025, gain: 0, speed: 0.5, icon: 'phone'},
  connecting: {color: '#2b50d8', base: 0.02, gain: 0, speed: 1.6, spin: true, icon: 'phone'},
  listening: {color: '#1f8a6d', base: 0.03, gain: 1, speed: 1.2, icon: 'ear'},
  processing: {color: '#2b50d8', base: 0.03, gain: 0, speed: 2.2, spin: true, icon: 'wave'},
  speaking: {color: '#2b50d8', base: 0.03, gain: 1.1, speed: 1.5, icon: 'sound'},
  'staff-wait': {color: '#b86e00', base: 0.02, gain: 0, speed: 1.1, spin: true, icon: 'person'},
  'staff-on': {color: '#7b4182', base: 0.03, gain: 1, speed: 1.2, icon: 'person'},
  ended: {color: '#93a2bd', base: 0, gain: 0, speed: 0.2, icon: 'phone'},
}

const alpha = (hex: string, a: number) => {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`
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
    const shape = (cx: number, cy: number, r: number, a: number) => {
      context.beginPath()
      for (let i = 0; i <= 120; i++) {
        const t = (i / 120) * Math.PI * 2
        const wobble = Math.sin(3 * t + phase) * 0.5 + Math.sin(5 * t - phase * 1.3) * 0.3 + Math.sin(8 * t + phase * 0.7) * 0.2
        const rr = r * (1 + wobble * a)
        const x = cx + Math.cos(t) * rr, y = cy + Math.sin(t) * rr
        if (i) context.lineTo(x, y); else context.moveTo(x, y)
      }
      context.closePath()
    }
    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      const {color, base, gain, speed, spin} = look.current
      const target = gain ? Math.min(1, Math.max(0, level.current())) : 0
      smooth += (target - smooth) * (target > smooth ? 0.35 : 0.08)
      const goal = base + Math.abs(Math.sin(phase * 0.8)) * base + smooth * gain * 0.16
      amp += (goal - amp) * 0.18
      phase += dt * speed * 2
      const {width, height} = element.getBoundingClientRect()
      const cx = width / 2, cy = height / 2, R = Math.min(width, height) * 0.27
      context.clearRect(0, 0, width, height)

      // voice ripples: only while someone is actually heard
      if (smooth > 0.04) for (let k = 0; k < 2; k++) {
        const t = (phase * 0.18 + k / 2) % 1
        context.beginPath()
        context.arc(cx, cy, R * (1.18 + t * 0.55), 0, Math.PI * 2)
        context.strokeStyle = alpha(color, (1 - t) * Math.min(0.35, smooth * 0.9))
        context.lineWidth = 2
        context.stroke()
      }
      // the quiet outer track
      context.beginPath()
      context.arc(cx, cy, R * 1.32, 0, Math.PI * 2)
      context.strokeStyle = alpha(color, 0.14)
      context.lineWidth = 1.5
      context.stroke()
      // waiting: an arc turning on the track
      if (spin) {
        context.beginPath()
        context.arc(cx, cy, R * 1.32, phase, phase + 1.4)
        context.strokeStyle = color
        context.lineWidth = 3
        context.lineCap = 'round'
        context.stroke()
      }
      // the living shape: a soft wash, then the moving edge
      shape(cx, cy, R * 1.08, amp * 1.4)
      context.fillStyle = alpha(color, 0.08)
      context.fill()
      shape(cx, cy, R * 0.92, amp)
      context.fillStyle = alpha(color, 0.14)
      context.fill()
      context.strokeStyle = alpha(color, 0.5)
      context.lineWidth = 2
      context.stroke()
      // the core, behind the icon
      context.beginPath()
      context.arc(cx, cy, R * 0.6, 0, Math.PI * 2)
      context.fillStyle = color
      context.fill()
    }
    const loop = (now: number) => { draw(now); frame = requestAnimationFrame(loop) }
    const sync = () => {
      cancelAnimationFrame(frame)
      frame = 0
      size()
      if (reduce.matches) { amp = look.current.base; draw(performance.now()); return }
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
  return <div className="orb" data-state={state} aria-hidden="true">
    <canvas ref={canvas} className="orb-canvas"/>
    <span className="orb-icon"><Icon name={LOOK[state].icon}/></span>
  </div>
}

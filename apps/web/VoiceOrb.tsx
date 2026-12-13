import React, {useEffect, useRef} from 'react'
import {Icon} from './Icons'
import type {OrbState} from './orbState'

// The voice orb. Colour and motion per state live in style.css (data-state); live audio level reaches it as the
// --level CSS variable. One requestAnimationFrame loop writes that variable straight to the element, so no React
// state changes per frame. The loop stops while the tab is hidden and under prefers-reduced-motion.
//
// It is a real button so a click starts a call, but it is hidden from assistive technology and skipped by the tab
// order: the call bar's Start/End button is the one control, and the orb's state is announced by the status line.
export default function VoiceOrb({state, getLevel, onActivate, disabled}:
  {state: OrbState, getLevel: () => number, onActivate: () => void, disabled?: boolean}) {
  const element = useRef<HTMLButtonElement>(null)
  const level = useRef(getLevel)
  level.current = getLevel
  useEffect(() => {
    const orb = element.current!
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)')
    let frame = 0
    let smooth = 0
    const paint = () => {
      const target = Math.min(1, Math.max(0, level.current()))
      // Fast attack, slower release, so speech reads as a pulse and not a flicker.
      smooth += (target - smooth) * (target > smooth ? 0.35 : 0.12)
      orb.style.setProperty('--level', smooth.toFixed(3))
      frame = requestAnimationFrame(paint)
    }
    const stop = () => { cancelAnimationFrame(frame); frame = 0 }
    const sync = () => {
      stop()
      if (reduce.matches) { smooth = 0; orb.style.setProperty('--level', '0'); return }
      if (!document.hidden) frame = requestAnimationFrame(paint)
    }
    sync()
    document.addEventListener('visibilitychange', sync)
    reduce.addEventListener('change', sync)
    return () => {
      stop()
      document.removeEventListener('visibilitychange', sync)
      reduce.removeEventListener('change', sync)
    }
  }, [])
  return <button type="button" ref={element} className="orb-wrap" data-state={state} aria-hidden="true" tabIndex={-1}
    disabled={disabled} onClick={onActivate}>
    <span className="orb-glow"></span><span className="orb-ring"></span><span className="orb-core"></span>
    <Icon name="mic" className="orb-icon"/>
    <span className="orb-badge"><Icon name="person"/></span>
  </button>
}

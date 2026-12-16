import {useEffect, useRef, useState} from 'react'
import type {Handoff} from './data'

// An urgent caller must reach a person even when nobody is looking at this screen. Every open desk (and the wall
// screen) rings until someone accepts: a repeating chime, a desktop notification, and a flashing tab title.
// Phones are rung by the API (PAGER_URL), so a nurse away from the desk is reached too.

export const urgentWaiting = (handoffs: Handoff[] | null) => (handoffs ?? []).filter(item => item.urgency === 'Urgent' && !item.ended
  && !item.history.some(event => event.kind === 'accepted' || event.kind === 'joined') && item.state !== 'Staff microphone connected')

export function useSetting(key: string, fallback: boolean): [boolean, (value: boolean) => void] {
  const [value, setValue] = useState(() => { try { const v = localStorage.getItem(key); return v === null ? fallback : v === 'true' } catch { return fallback } })
  return [value, next => { setValue(next); try { localStorage.setItem(key, String(next)) } catch { /* kept for this tab */ } }]
}

const RING_EVERY = 8000

export function useUrgentAlerts(handoffs: Handoff[] | null, onCall: boolean, title: string) {
  const [sound, setSound] = useSetting('vocura.alerts.sound', true)
  const [desktop, setDesktopSetting] = useSetting('vocura.alerts.desktop', true)
  const [soundReady, setSoundReady] = useState(false)
  const [permission, setPermission] = useState(() => typeof Notification === 'undefined' ? 'unsupported' : Notification.permission)
  const audio = useRef<AudioContext | null>(null)
  const notified = useRef(new Set<string>())
  const waiting = urgentWaiting(handoffs)
  const ringing = waiting.length > 0 && !onCall
  const key = waiting.map(item => item.call).join(',')

  // Browsers only play sound after the person has clicked or typed on the page once; the sign-in click counts.
  useEffect(() => {
    if (soundReady) return
    const unlock = () => {
      try {
        audio.current ??= new AudioContext()
        const context = audio.current
        void context.resume().then(() => setSoundReady(context.state === 'running'), () => undefined)
      } catch { /* no audio device: the screen still alerts */ }
    }
    unlock()
    addEventListener('pointerdown', unlock, true); addEventListener('keydown', unlock, true)
    return () => { removeEventListener('pointerdown', unlock, true); removeEventListener('keydown', unlock, true) }
  }, [soundReady])

  useEffect(() => {
    if (!ringing || !sound || !soundReady) return
    const chime = () => {
      const context = audio.current
      if (!context || context.state !== 'running') return
      const now = context.currentTime
      ;[0, .18, .36].forEach((offset, i) => {
        const osc = context.createOscillator(), gain = context.createGain()
        osc.type = 'sine'
        osc.frequency.value = [988, 1319, 988][i]
        gain.gain.setValueAtTime(.0001, now + offset)
        gain.gain.exponentialRampToValueAtTime(.25, now + offset + .02)
        gain.gain.exponentialRampToValueAtTime(.0001, now + offset + .3)
        osc.connect(gain).connect(context.destination)
        osc.start(now + offset); osc.stop(now + offset + .32)
      })
    }
    chime()
    const timer = setInterval(chime, RING_EVERY)
    return () => clearInterval(timer)
  }, [ringing, sound, soundReady, key])

  useEffect(() => {
    if (!ringing || !desktop || permission !== 'granted') return
    for (const item of waiting) {
      if (notified.current.has(item.call)) continue
      notified.current.add(item.call)
      try {
        const note = new Notification('Urgent caller waiting', {body: item.reason + '. Open Vocura to accept.', tag: 'vocura-' + item.call, requireInteraction: true})
        note.onclick = () => { focus(); note.close() }
      } catch { /* notifications blocked by the system */ }
    }
  }, [ringing, desktop, permission, key])

  useEffect(() => {
    document.title = title
    if (!ringing) return
    let on = true
    const timer = setInterval(() => { on = !on; document.title = on ? '● Urgent caller waiting' : title }, 1000)
    document.title = '● Urgent caller waiting'
    return () => { clearInterval(timer); document.title = title }
  }, [ringing, title])

  async function askDesktop() {
    if (typeof Notification === 'undefined') return
    setPermission(await Notification.requestPermission())
    setDesktopSetting(true)
  }
  return {waiting, ringing, sound, setSound, soundReady, desktop, setDesktop: setDesktopSetting, permission, askDesktop}
}

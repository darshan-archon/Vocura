import {useEffect, useState} from 'react'

type Prompt = Event & {prompt: () => Promise<void>, userChoice: Promise<{outcome: string}>}

// The browser offers to install once, soon after the page loads, so the offer is kept from the start and outlives a call.
let offer: Prompt | null = null
let installed = false
const watchers = new Set<() => void>()
const tell = () => watchers.forEach(watcher => watcher())
window.addEventListener('beforeinstallprompt', event => { event.preventDefault(); offer = event as Prompt; tell() })
window.addEventListener('appinstalled', () => { offer = null; installed = true; tell() })

export const isApp = () => matchMedia('(display-mode: standalone)').matches || (navigator as {standalone?: boolean}).standalone === true
export const isApple = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)

export type Device = 'iphone' | 'android' | 'mac-safari' | 'computer' | 'other'
export function device(): Device {
  const agent = navigator.userAgent
  if (isApple()) return 'iphone'
  if (/Android/.test(agent)) return 'android'
  if (/Chrome|Edg/.test(agent)) return 'computer'
  return /Macintosh/.test(agent) && /Safari/.test(agent) ? 'mac-safari' : 'other'
}

export function useInstall() {
  const [, redraw] = useState(0)
  useEffect(() => {
    const watcher = () => redraw(n => n + 1)
    watchers.add(watcher)
    return () => { watchers.delete(watcher) }
  }, [])
  return {ready: Boolean(offer), installed, install: async () => {
    const asked = offer
    if (!asked) return
    await asked.prompt()
    await asked.userChoice
    offer = null            // a browser lets each offer be used once
    tell()
  }}
}

import {useEffect, useState} from 'react'
import {Icon} from '../../ui/Icons'
import type {Lang} from '../copy'
import type {Send} from './api'
import {A} from './copy'
import {isApp, isApple} from './install'

const can = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
const subscription = async () => can() ? await (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription() ?? null : null

// Turned off when this person logs out here. The browser's own subscription stays: the staff desk may be using it.
export async function silence(send: Send) {
  const has = await subscription()
  if (has) await send('device', 'DELETE', {endpoint: has.endpoint})
}

export function Notices({send, lang, linked, push}: {send: Send, lang: Lang, linked: boolean, push: string | null}) {
  const t = A[lang]
  const [on, setOn] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let live = true
    if (!linked) { setOn(false); return }
    void subscription().then(has => has ? send<{on: boolean}>('device', 'POST', {endpoint: has.endpoint}) : {on: false})
      .then(state => { if (live) setOn(state.on) }).catch(() => {})
    return () => { live = false }
  }, [linked, send])
  const cannot = !linked ? t.alertsFirst : !can() ? (isApple() && !isApp() ? t.alertsInstall : t.alertsNone) : !push ? t.alertsServer : ''
  async function change() {
    setBusy(true); setProblem('')
    try {
      if (on) await silence(send)
      else {
        if (await Notification.requestPermission() !== 'granted') { setProblem(t.alertsBlocked); return }
        const worker = await navigator.serviceWorker.ready
        const has = await worker.pushManager.getSubscription() ?? await worker.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: push!})
        const {endpoint, keys} = has.toJSON()
        await send('device', 'PUT', {endpoint, keys, language: lang})
      }
      setOn(!on)
    } catch { setProblem(t.alertsFailed) } finally { setBusy(false) }
  }
  return <section className={'ac-alerts' + (on ? ' is-on' : '')}>
    <span className="ac-icon"><Icon name="bell"/></span>
    <div><b id="ac-alerts">{t.alerts}</b><p id="ac-alerts-text">{cannot || (on ? t.alertsOn : t.alertsOff)}</p>
      {on && <p>{t.alertsPrivate}</p>}
      {problem && <p className="ac-bad" role="alert">{problem}</p>}</div>
    <button type="button" className="ac-switch" role="switch" aria-checked={on} aria-labelledby="ac-alerts" aria-describedby="ac-alerts-text"
      disabled={busy || Boolean(cannot)} onClick={() => void change()}><span/></button>
  </section>
}

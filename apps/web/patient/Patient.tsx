import React, {useEffect, useRef, useState} from 'react'
import {Room, RoomEvent, Track} from 'livekit-client'
import {Icon} from '../ui/Icons'
import {useOrbState} from '../useOrbState'
import {transferText, STAFF_ON, STAFF_WAIT} from '../orbState'
import VoiceTrace from './VoiceTrace'
import VisitSlip, {type Progress} from './VisitSlip'
import Identify, {admissionIdentity, markLinked, releaseRegistry} from './Identify'
import Microphone from './Microphone'
import FreeTimes from './FreeTimes'
import Prepare from './Prepare'
import Wayfinding from '../ui/Wayfinding'
import {STATE, T, type Lang} from './copy'

type Access = {call: string, secret: string}

// A random id for this browser, so a call that drops can be picked up again on the next call. Only its digest is kept.
function deviceId() {
  try {
    let id = localStorage.getItem('vocura.device')
    if (!id) { id = crypto.randomUUID(); localStorage.setItem('vocura.device', id) }
    return id
  } catch { return '' }
}

export default function Patient() {
  const current = useRef<Room | null>(null)
  const [hospital, setHospital] = useState<{name: string, name_hi: string, connected?: boolean} | null>(null)
  const [language, setLanguage] = useState('en-IN')
  const [status, setStatus] = useState('Ready to call')
  const [failure, setFailure] = useState('')
  const [active, setActive] = useState(false)
  const [access, setAccess] = useState<Access | null>(null)
  const [identityMode, setIdentityMode] = useState<'lookup' | 'register' | null>(null)
  const [observed, setObserved] = useState(false)
  const [transfer, setTransfer] = useState('')
  const [progress, setProgress] = useState<Progress | null>(null)
  const [caption, setCaption] = useState<{text: string, who: string} | null>(null)
  const [history, setHistory] = useState<{id: string, text: string, who: string}[]>([])
  const [sheet, setSheet] = useState(false)
  const [queue, setQueue] = useState<{position: number, minutes: number} | null>(null)
  const lang: Lang = language === 'hi-IN' ? 'hi' : 'en'
  const t = T[lang]

  useEffect(() => { fetch('/api/hospital').then(r => r.ok ? r.json() : null).then(setHospital).catch(() => {}) }, [])
  const hospitalName = (lang === 'hi' ? hospital?.name_hi : hospital?.name) || ''
  useEffect(() => { document.documentElement.lang = lang; document.title = (hospitalName ? hospitalName + ' · ' : '') + (lang === 'hi' ? 'ओपीडी रिसेप्शन' : 'Outpatient reception') }, [lang, hospitalName])
  useEffect(() => () => { void current.current?.disconnect() }, [])

  // Transfer status, registry mode and the visit-slip progress, every two seconds while the call is open.
  useEffect(() => {
    if (!access) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const response = await fetch('/api/calls/' + access!.call + '/transfer', {method: 'POST',
          headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret: access!.secret})})
        if (!response.ok) throw Error()
        const data = await response.json()
        if (!stopped) { setTransfer(data.status || ''); setIdentityMode(data.registry_mode || null); if (data.progress) setProgress(data.progress) }
      } catch { if (!stopped) setTransfer(previous => previous ? 'Transfer status unavailable' : '') }
      finally { if (!stopped) timer = setTimeout(refresh, 2000) }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer) }
  }, [access])

  function reset(message: string) {
    setActive(false); setAccess(null); setIdentityMode(null); setTransfer(''); setQueue(null); setStatus(message)
  }

  async function start() {
    if (current.current) return
    const room = new Room()
    current.current = room
    setProgress(null); setFailure('')
    const syncObservers = () => setObserved([...room.remoteParticipants.values()].some(p =>
      (p.identity.startsWith('listen-') || p.identity.startsWith('join-')) && p.identity.endsWith('-' + room.name)))
    room.on(RoomEvent.ParticipantConnected, syncObservers)
    room.on(RoomEvent.ParticipantDisconnected, syncObservers)
    room.on(RoomEvent.Reconnected, syncObservers)
    setObserved(false)
    setActive(true); setTransfer(''); setHistory([]); setCaption(null); setStatus('Joining reception…')
    room.on(RoomEvent.TrackSubscribed, (track, _publication, participant) => {
      if (track.kind === Track.Kind.Audio) {
        const element = track.attach()
        element.dataset.speaker = participant.identity
        document.body.appendChild(element)
      }
    })
    room.on(RoomEvent.TrackUnsubscribed, track => track.detach().forEach(el => el.remove()))
    room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
      if (current.current !== room) return
      const who = !participant || participant.identity === room.localParticipant.identity ? 'you' : participant.isAgent ? 'reception' : 'staff'
      setCaption({text: segments.map(s => s.text).join(' '), who})
      const finals = segments.filter(s => s.final)
      if (finals.length) setHistory(old => {
        const next = [...old]
        for (const s of finals) {
          const at = next.findIndex(line => line.id === s.id)
          if (at >= 0) next[at] = {id: s.id, text: s.text, who}
          else next.push({id: s.id, text: s.text, who})
        }
        return next
      })
    })
    room.on(RoomEvent.Disconnected, () => { if (current.current === room) { current.current = null; reset('Call ended') } })
    try {
      const res = await fetch('/api/calls', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({...admissionIdentity(), language, device: deviceId()})})
      if (!res.ok) throw Error(res.status === 429 ? t.capacity : t.unavailable)
      let admission = await res.json()
      if (admission.queued) {
        // Every line is busy: wait in line, asking every few seconds (call_queue.py). Asking keeps the place.
        const leave = () => void fetch('/api/calls/' + admission.call + '/end', {method: 'POST', keepalive: true,
          headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret: admission.close_secret})}).catch(() => {})
        setQueue({position: admission.position, minutes: admission.minutes}); setStatus('Waiting for a free line')
        for (let misses = 0; ;) {
          await new Promise(resolve => setTimeout(resolve, 3000))
          if (current.current !== room) { leave(); return }
          let place
          try {
            const asked = await fetch('/api/calls/' + admission.call + '/wait', {method: 'POST',
              headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret: admission.close_secret})})
            if (!asked.ok) throw Error()
            place = await asked.json(); misses = 0
          } catch { if (++misses >= 5) throw Error(t.unavailable); continue }
          if (current.current !== room) { leave(); return }
          if (place.admitted) { admission = {...admission, token: place.token, rtc_url: place.rtc_url}; break }
          if (place.ended) throw Error(t.waitEnded)
          setQueue({position: place.position, minutes: place.minutes})
        }
        setQueue(null); setStatus('Joining reception…')
      }
      const {token, rtc_url, call, close_secret} = admission
      const release = () => { releaseRegistry(call); void fetch('/api/calls/' + call + '/end', {method: 'POST', keepalive: true, headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret: close_secret})}).catch(() => {}) }
      if (current.current !== room) { release(); return }
      room.once(RoomEvent.Disconnected, release)
      await room.connect(rtc_url || (location.protocol === 'https:' ? 'wss://' + location.host + '/media' : 'ws://' + location.hostname + ':7880'), token)
      if (current.current !== room) { await room.disconnect(); return }
      await room.startAudio()
      if (current.current !== room) { await room.disconnect(); return }
      await room.localParticipant.setMicrophoneEnabled(true)
      if (current.current !== room) { await room.disconnect(); return }
      syncObservers()
      markLinked(call)
      setAccess({call, secret: close_secret})
      setStatus('Microphone on · connected to room')
    } catch (e) {
      if (current.current === room) {
        current.current = null
        const message = (e as Error).message
        setFailure(/permission|NotAllowed|denied/i.test(message)
          ? (lang === 'hi' ? 'माइक्रोफ़ोन की अनुमति नहीं मिली। ब्राउज़र के पता बार में माइक आइकन से अनुमति दें।' : 'The microphone was blocked. Allow it from the mic icon in the address bar, then start again.')
          : [t.capacity, t.unavailable, t.waitEnded].includes(message) ? message : t.unavailable)
        reset('Call failed')
      }
      await room.disconnect()
    }
  }
  async function end() { const room = current.current; current.current = null; await room?.disconnect(); reset('Call ended') }
  function newCall() { setProgress(null); setHistory([]); setCaption(null); setStatus('Ready to call'); setFailure('') }

  const {state, getLevel} = useOrbState(active ? current.current : null, active, status === 'Call failed' ? 'Call ended' : status, transfer)
  const [headline, helper] = failure ? [t.failed, failure] : queue ? [t.waitTitle, t.waitLine(queue.position, queue.minutes)] : STATE[lang][state]
  const staffNote = transfer && (STAFF_ON.has(transfer) || STAFF_WAIT.has(transfer) || transfer === 'Resolved') ? transferText(lang, transfer) : ''
  const connected = active && status.startsWith('Microphone on')
  const ended = !active && (status === 'Call ended' || status === 'Call failed')
  // After the call, show the last finished line rather than a half-streamed one.
  const shown = !active && history.length ? history[history.length - 1] : caption

  return <div className="pt" lang={lang}>
    <a className="skip" href="#call">{lang === 'hi' ? 'कॉल पर जाएँ' : 'Skip to the call'}</a>
    <header className="pt-top">
      <span className="brand hospital"><span className="h-mark" aria-hidden="true"><Icon name="plus"/></span><span className="brand-name">{hospitalName || (lang === 'hi' ? 'अस्पताल' : 'Hospital')}</span><span className="brand-sub">{lang === 'hi' ? 'ओपीडी रिसेप्शन' : 'Outpatient reception'}</span></span>
      <div className="lang" role="radiogroup" aria-label={'Call language / कॉल की भाषा'}>
        {[['en-IN', 'English'], ['hi-IN', 'हिन्दी']].map(([value, label]) =>
          <label key={value} className={language === value ? 'on' : ''} lang={value === 'hi-IN' ? 'hi' : 'en'}>
            <input type="radio" name="lang" value={value} checked={language === value} disabled={active}
              onChange={() => { setLanguage(value); setCaption(null) }}/>{label}</label>)}
      </div>
    </header>
    <p className="emergency-band" role="note"><Icon name="alert"/><span>{t.emergency999}</span></p>

    {!active && !ended && <section className="pt-hero" aria-labelledby="pt-title">
      <div className="pt-hero-text">
        <h1 id="pt-title">{t.title}</h1>
        <p className="lede">{t.lede}</p>
        <p className="disclosure"><Icon name="info"/>{t.disclosure}</p>
      </div>
      <Wayfinding labels className="hero-lines"/>
    </section>}

    <main className="pt-main" inert={sheet}>
      <div className="call-col">
      <section className={'call stage' + (active ? ' on' : '') + ' s-' + state} id="call" aria-label={lang === 'hi' ? 'वॉइस कॉल' : 'Voice call'}>
        {(active || ended) && <h1 className="sr">{t.title}</h1>}

        <div className="line">
          <VoiceTrace state={failure ? 'ended' : state} getLevel={getLevel}/>
          <div className="line-state">
            <p className="headline" role="status" aria-live="polite">{headline}</p>
            <p className="helper">{helper}</p>
            {queue && <p className="tag wait emergency" role="note"><Icon name="info"/>{t.emergency}</p>}
            {staffNote && active && <p className={'tag ' + (STAFF_ON.has(transfer) ? 'live' : 'wait')}><Icon name="person"/>{staffNote}</p>}
            {active && observed && <p className="tag ai" role="status"><Icon name="ear"/>{t.observer}</p>}
          </div>
        </div>

        {(shown || (active && connected)) && <figure className="caption" aria-live="polite">
          <figcaption>{shown ? (shown.who === 'you' ? (lang === 'hi' ? 'आप' : 'You') : shown.who === 'staff' ? (lang === 'hi' ? 'स्टाफ' : 'Staff') : t.reception) : t.caption}</figcaption>
          <blockquote className={shown ? 'w-' + shown.who : 'empty'}>{shown?.text ?? (lang === 'hi' ? 'बातचीत यहाँ लिखी दिखेगी।' : 'What is said appears here as text.')}</blockquote>
          {active && history.length > 0 && <button type="button" className="btn quiet sm" onClick={() => setSheet(true)}><Icon name="text"/>{t.transcript}</button>}
        </figure>}

        <div className="controls" role="group" aria-label={lang === 'hi' ? 'कॉल नियंत्रण' : 'Call controls'}>
          {connected && current.current && <Microphone room={current.current} hindi={lang === 'hi'} listening={state === 'listening'}/>}
          {active ? <button className="btn lg danger" onClick={end}><Icon name="end"/>{queue ? t.leave : t.end}</button>
            : <button className="btn lg call-start" onClick={() => void start()}><Icon name="phone"/>{t.start}</button>}
          {ended && history.length > 0 && <button type="button" className="btn lg ghost" onClick={() => setSheet(true)}><Icon name="text"/>{t.transcript}</button>}
        </div>
        {!active && !ended && <p className="tip"><Icon name="info"/>{t.tip}</p>}
      </section>

      {active && progress?.times ? <FreeTimes times={progress.times} lang={lang}/> : (active || ended) && <div className="say">
        <h2>{t.sayTitle}</h2>
        <ul>{t.say.map(line => <li key={line} lang={lang}>“{line}”</li>)}</ul>
      </div>}
      </div>

      <aside className="side">
        {active || ended || progress ? <VisitSlip lang={lang} active={active && !queue} progress={progress} staff={active ? staffNote : ''}/>
          : <Prepare lang={lang} connected={Boolean(hospital?.connected)}/>}
        {ended && <button className="btn quiet sm new-call" onClick={newCall}><Icon name="refresh"/>{lang === 'hi' ? 'नई कॉल के लिए पर्ची साफ़ करें' : 'Clear the slip for a new call'}</button>}
        {/* Connected to the hospital system, callers identify themselves by voice (mobile number and date of birth). */}
        {!hospital?.connected && <Identify callAccess={access} voiceMode={identityMode} hindi={lang === 'hi'}/>}
        <p className="fine">{t.consent}</p>
      </aside>
    </main>

    {sheet && <Transcript lines={history} lang={lang} onClose={() => setSheet(false)}/>}
  </div>
}

function Transcript({lines, lang, onClose}: {lines: {id: string, text: string, who: string}[], lang: Lang, onClose: () => void}) {
  const close = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    close.current?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); if (opener?.isConnected) opener.focus() }
  }, [])
  const who = (w: string) => w === 'you' ? (lang === 'hi' ? 'आप' : 'You') : w === 'staff' ? (lang === 'hi' ? 'स्टाफ' : 'Staff') : T[lang].reception
  return <div className="scrim" onClick={onClose}>
    <div className="sheet" role="dialog" aria-modal="true" aria-label={T[lang].transcript === 'Full transcript' ? 'Call transcript' : 'कॉल ट्रांसक्रिप्ट'} onClick={e => e.stopPropagation()}>
      <header><h2>{T[lang].transcript}</h2><button ref={close} className="icon-btn" aria-label={T[lang].closeTranscript} onClick={onClose}><Icon name="x"/></button></header>
      {lines.length ? <ol className="talk">{lines.map(line => <li key={line.id} className={'w-' + line.who}><b>{who(line.who)}</b><p>{line.text}</p></li>)}</ol>
        : <p className="slip-hint">{T[lang].noTranscript}</p>}
    </div>
  </div>
}

import React, {useEffect, useRef, useState} from 'react'
import {Room, RoomEvent, Track} from 'livekit-client'
import {Brand, Icon} from '../ui/Icons'
import {useOrbState} from '../useOrbState'
import {transferText, STAFF_ON, STAFF_WAIT} from '../orbState'
import VoiceTrace from './VoiceTrace'
import VisitSlip, {type Progress} from './VisitSlip'
import Identify, {admissionIdentity, markLinked, releaseRegistry} from './Identify'
import Assistance from './Assistance'
import Microphone from './Microphone'
import FreeTimes from './FreeTimes'
import Prepare from './Prepare'
import {STATE, T, type Lang} from './copy'

type Access = {call: string, secret: string}

// Reading the start screen must not create a caller before the first call.
function savedDeviceId() {
  try { return localStorage.getItem('vocura.device') } catch { return null }
}

function deviceId() {
  const saved = savedDeviceId()
  if (saved) return saved
  try {
    const id = crypto.randomUUID()
    localStorage.setItem('vocura.device', id)
    return id
  } catch { return '' }
}

// Only retry operations with a stable idempotency key. Keep credentials in memory.
async function sendLifecycle(path: string, payload: object, closing = false) {
  const body = JSON.stringify(payload)
  for (let i = 0; i < 3; i++) {
    if (i) await new Promise(resolve => setTimeout(resolve, i * 450))
    try {
      const response = await fetch(path, {method: 'POST', headers: {'Content-Type':'application/json'},
        body, keepalive: closing, signal: AbortSignal.timeout(closing ? 3000 : 6000)})
      if (!response.ok && response.status < 500) return {status: response.status, data: null}
      if (response.ok) {
        const data = await response.json()
        if (closing ? data?.ended === true : data?.call && data?.close_secret && (data.queued || data.token))
          return {status: response.status, data}
      }
    } catch { /* The server may already have committed this exact request. */ }
  }
  return {status: 0, data: null}
}

// The slip is optional. A partial response must not take down the call
// controls or turn a missing booking status into a confirmation.
function readProgress(value?: Progress | null): Progress | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const strings = (items: unknown) => Array.isArray(items) && items.every(s => typeof s === 'string')
  const {booking, times, selection} = value
  if (booking && (typeof booking.cancelled !== 'boolean' || typeof booking.reference !== 'string'
      || !booking.reference.trim())) return null
  if (times && (!strings(times.slots) || !strings(times.options))) return null
  if (selection && (!strings(selection.names) || (selection.labels != null && !strings(selection.labels)))) return null
  return value
}

export default function Patient() {
  const current = useRef<Room | null>(null)
  const generation = useRef(0)
  const cleanup = useRef<(() => void) | null>(null)
  const [hospital, setHospital] = useState<{name: string, name_hi: string, connected?: boolean} | null>(null)
  const [language, setLanguage] = useState(() => navigator.language.toLowerCase().startsWith('hi') ? 'hi-IN' : 'en-IN')
  const [waitingAccess, setWaitingAccess] = useState<Access | null>(null)
  const [attempt, setAttempt] = useState<string>()
  const [verificationPaused, setVerificationPaused] = useState(false)
  const [correction, setCorrection] = useState<{id: string, mode: 'review' | 'withdraw' | 'noted'}>()
  const [confirmed, setConfirmed] = useState(false)
  const [notice, setNotice] = useState('')
  const [urgentNotice, setUrgentNotice] = useState('')
  const [closure, setClosure] = useState<'idle'|'pending'|'unknown'>('idle')
  const [voiceDelayed, setVoiceDelayed] = useState(false)
  const [offline, setOffline] = useState(false)
  const [statusLost, setStatusLost] = useState(false)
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

  useEffect(() => { fetch('/api/hospital', {signal:AbortSignal.timeout(6000)}).then(r => { if (!r.ok) throw Error(); return r.json() }).then(setHospital).catch(() => setOffline(true)) }, [])
  const hospitalName = (lang === 'hi' ? hospital?.name_hi : hospital?.name) || ''
  useEffect(() => { document.documentElement.lang = lang; document.title = (hospitalName ? hospitalName + ' · ' : '') + (lang === 'hi' ? 'ओपीडी रिसेप्शन' : 'Outpatient reception') }, [lang, hospitalName])
  useEffect(() => {
    const leave = () => {
      cleanup.current?.()
      void current.current?.disconnect().catch(() => {})
    }
    window.addEventListener('pagehide', leave)
    return () => { window.removeEventListener('pagehide', leave); leave() }
  }, [])

  // Transfer status, registry mode and the visit-slip progress, every two seconds while the call is open.
  useEffect(() => {
    if (!access) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const response = await fetch('/api/calls/' + access!.call + '/transfer', {method: 'POST', signal: AbortSignal.timeout(6000),
          headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret: access!.secret})})
        if (!response.ok) throw Error()
        const data = await response.json()
        if (!stopped) {
          if (data?.ended === true) {
            // The server confirmed a spoken hang-up on this admission.
            stopped = true
            end()
            return
          }
          if (!data || (data.status !== null && typeof data.status !== 'string')
              || typeof data.confirmed !== 'boolean'
              || (data.attempt != null && typeof data.attempt !== 'string')) throw Error()
          setStatusLost(false); setTransfer(data.status || ''); setConfirmed(data.confirmed === true)
          if (data.urgentRecorded === true && data.attempt)
            setUrgentNotice((data.language ?? language) === 'hi-IN'
              ? 'आपातकाल हो तो अभी 112 डायल करें। ज़रूरी अनुरोध दर्ज हुआ। ऊपर स्टाफ की स्थिति देखें।'
              : 'If this is an emergency, call 112 now. Urgent request recorded. Check staff status above.')
          setVerificationPaused(data.verificationPaused === true)
          setCorrection(data.attempt && ['withdraw','review','noted'].includes(data.correctionMode)
            ? {id: data.attempt, mode: data.correctionMode} : undefined)
          if (data.status === 'Resolved') setUrgentNotice('')
          setAttempt(['checking_audio','connected','connection_lost'].includes(data.phase) ? data.attempt : undefined)
          if (data.language === 'hi-IN' || data.language === 'en-IN') setLanguage(data.language)
          setIdentityMode(data.registry_mode || null); setProgress(readProgress(data.progress))
        }
      } catch {
        if (!stopped) {
          setStatusLost(true)
          setConfirmed(false)
          // Keep staff help available. Do not reuse a stale audio attempt
          // or let ending an offline call reveal a previous offer.
          setTransfer('')
          setAttempt(undefined)
          setCorrection(undefined)
          setVerificationPaused(false)
          setProgress(null)
        }
      }
      finally { if (!stopped) timer = setTimeout(refresh, 2000) }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer) }
  }, [access])

  function reset(message: string) {
    cleanup.current = null
    setVerificationPaused(false)
    setCorrection(undefined); setSheet(false); setObserved(false)
    setUrgentNotice(''); setWaitingAccess(null); setConfirmed(false); setAttempt(undefined); setStatusLost(false)
    setActive(false); setAccess(null); setIdentityMode(null); setTransfer(''); setQueue(null); setStatus(message)
  }

  async function start() {
    if (current.current) return
    const generationId = ++generation.current
    const room = new Room({ audioCaptureDefaults: { echoCancellation: true, noiseSuppression: true } })
    current.current = room
    setProgress(null); setFailure(''); setNotice(''); setClosure('idle')
    const syncObservers = () => current.current === room && setObserved([...room.remoteParticipants.values()].some(p =>
      (p.identity.startsWith('listen-') || p.identity.startsWith('join-')) && p.identity.endsWith('-' + room.name)))
    room.on(RoomEvent.ParticipantConnected, syncObservers)
    room.on(RoomEvent.ParticipantDisconnected, syncObservers)
    room.on(RoomEvent.Reconnected, syncObservers)
    setObserved(false)
    setActive(true); setTransfer(''); setHistory([]); setCaption(null); setStatus('Joining reception…')
    room.on(RoomEvent.TrackSubscribed, (track, _publication, participant) => {
      if (track.kind === Track.Kind.Audio) {
        if (current.current !== room) return
        // Replacements may arrive before the retired track's unsubscribe.
        document.querySelectorAll<HTMLAudioElement>('audio[data-speaker]').forEach(previous => {
          const live = previous.srcObject instanceof MediaStream &&
            previous.srcObject.getAudioTracks().some(track => track.readyState === 'live')
          if (!live || previous.dataset.speaker === participant.identity) {
            previous.pause(); previous.srcObject = null; previous.remove()
          }
        })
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
      const result = await sendLifecycle('/api/calls',
        {...admissionIdentity(), language, device: deviceId(), request_id: crypto.randomUUID()})
      if (!result.data) throw Error(result.status === 429 ? t.capacity : t.unavailable)
      let admission = result.data
      const closeAdmission = async () => {
        if (generation.current === generationId) setClosure('pending')
        const closed = await sendLifecycle('/api/calls/' + admission.call + '/end', {secret: admission.close_secret}, true)
        if (generation.current !== generationId) return
        setClosure(closed.data ? 'idle' : 'unknown')
        if (closed.data?.progress) setProgress(readProgress(closed.data.progress))
        if (!closed.data) setNotice(lang === 'hi'
          ? 'आपका कनेक्शन बंद है। अस्पताल से कॉल बंद होने की पुष्टि नहीं हुई। ज़रूरत हो तो सीधे संपर्क करें।'
          : 'You disconnected. The hospital has not confirmed closure. Contact reception directly if you still need help.')
      }
      if (admission.queued) {
        if (current.current === room) setWaitingAccess({call:admission.call, secret:admission.close_secret})
        // Every line is busy: wait in line, asking every few seconds (call_queue.py). Asking keeps the place.
        let left = false
        const leave = () => { if (!left) { left = true; void closeAdmission() } }
        if (current.current !== room) { leave(); return }
        cleanup.current = leave
        setQueue({position: admission.position, minutes: admission.minutes}); setStatus('Waiting for a free line')
        for (let misses = 0; ;) {
          await new Promise(resolve => setTimeout(resolve, 3000))
          if (current.current !== room) { leave(); return }
          let place
          try {
            const asked = await fetch('/api/calls/' + admission.call + '/wait', {method: 'POST', signal: AbortSignal.timeout(6000),
              headers: {'Content-Type': 'application/json'}, body: JSON.stringify({secret: admission.close_secret})})
            if (!asked.ok) throw Error()
            place = await asked.json()
            if (!place || !(place.ended || (place.admitted && typeof place.token === 'string' && place.token)
                || (place.waiting && Number.isFinite(place.position) && Number.isFinite(place.minutes)))) throw Error()
            misses = 0
          } catch { if (++misses >= 5) throw Error(t.unavailable); continue }
          if (current.current !== room) { leave(); return }
          if (place.admitted) { admission = {...admission, token: place.token, rtc_url: place.rtc_url}; break }
          if (place.ended) throw Error(t.waitEnded)
          setQueue({position: place.position, minutes: place.minutes})
        }
        setQueue(null); setWaitingAccess(null); setStatus('Joining reception…')
      }
      const {token, rtc_url, call, close_secret} = admission
      let released = false
      const release = () => {
        if (released) return
        released = true
        void closeAdmission()
        releaseRegistry(call)
      }
      if (current.current !== room) { release(); return }
      cleanup.current = release
      room.once(RoomEvent.Disconnected, release)
      await room.connect(rtc_url || (location.protocol === 'https:' ? 'wss://' + location.host + '/media' : 'ws://' + location.hostname + ':7880'), token)
      if (current.current !== room) { await room.disconnect(); return }
      await room.startAudio()
      if (current.current !== room) { await room.disconnect(); return }
      try { await room.localParticipant.setMicrophoneEnabled(true) }
      catch { setNotice(lang === 'hi' ? 'माइक उपलब्ध नहीं है। इसी कॉल पर लिखें।' : 'Microphone unavailable. You can type on this call.') }
      if (current.current !== room) { await room.disconnect(); return }
      syncObservers()
      markLinked(call)
      setAccess({call, secret: close_secret})
      setStatus('Microphone on · connected to room')
    } catch (e) {
      if (current.current === room) {
        current.current = null
        cleanup.current?.()
        const message = (e as Error).message
        setFailure(/permission|NotAllowed|denied/i.test(message)
          ? (lang === 'hi' ? 'माइक्रोफ़ोन की अनुमति नहीं मिली। ब्राउज़र के पता बार में माइक आइकन से अनुमति दें।' : 'The microphone was blocked. Allow it from the mic icon in the address bar, then start again.')
          : [t.capacity, t.unavailable, t.waitEnded].includes(message) ? message : t.unavailable)
        reset('Call failed')
      }
      await room.disconnect()
    }
  }
  function end() {
    const room = current.current
    if (!room) return
    current.current = null
    // Drop the mic, playback and UI locally. A disconnected signaling
    // server must never hold the caller hostage or reset a subsequent room.
    try {
      cleanup.current?.()
    } finally {
      reset('Call ended')
      room.localParticipant.audioTrackPublications.forEach(({track}) => {
        track?.mediaStreamTrack.stop()
      })
      document.querySelectorAll<HTMLAudioElement>('audio[data-speaker]').forEach(node => {
        node.pause()
        node.srcObject = null
        node.remove()
      })
      void room.disconnect().catch(() => {})
    }
  }
  function newCall() {
    try { localStorage.removeItem('vocura.device') } catch {
      if (savedDeviceId()) {
        setNotice(lang === 'hi' ? 'सत्र साफ़ नहीं हुआ। निजी विंडो में खोलें।' : 'Could not clear this session. Open a private window for a new caller.')
        return
      }
    }
    ++generation.current
    setClosure('idle'); setProgress(null); setHistory([]); setCaption(null); setStatus('Ready to call'); setFailure('')
    setNotice(lang === 'hi' ? 'नए कॉलर के लिए तैयार है।' : 'Ready for a new caller.')
  }

  const {state, getLevel} = useOrbState(active ? current.current : null, active, status === 'Call failed' ? 'Call ended' : status, transfer)
  const noAgent = !!access && state === 'connecting' && !transfer
  useEffect(() => {
    if (!noAgent) { setVoiceDelayed(false); return }
    const timer = setTimeout(() => setVoiceDelayed(true), 10000)
    return () => clearTimeout(timer)
  }, [noAgent])
  const [headline, helper] = statusLost && active
    ? (lang === 'hi' ? ['कॉल की स्थिति जाँच रहे हैं', 'लाइन पर रहें। हम फिर से जाँच कर रहे हैं।']
      : ['Checking call status', 'Stay on the line while we reconnect to reception.'])
    : noAgent && voiceDelayed
    ? (lang === 'hi' ? ['आवाज़ से संपर्क नहीं हुआ', 'लिखें या स्टाफ से बात करने के लिए कहें।']
      : ['Voice reception hasn’t connected', 'Type instead or ask for staff.'])
    : closure === 'unknown' && !active
    ? (lang === 'hi' ? ['कनेक्शन बंद है', 'अस्पताल से पुष्टि नहीं हुई।']
      : ['Disconnected', 'Call closure unconfirmed'])
    : closure === 'pending' && !active
    ? (lang === 'hi' ? ['कनेक्शन बंद है', 'कॉल बंद होने की पुष्टि कर रहे हैं।']
      : ['Disconnected', 'Checking that reception closed the call.'])
    : correction?.mode === 'noted'
    ? (lang === 'hi' ? ['स्टाफ की प्रतीक्षा है', 'आप अस्पताल के बारे में सामान्य सवाल पूछ सकते हैं।']
      : ['Waiting for staff', 'You can ask about the hospital while you wait.'])
    : transfer === 'Resolved'
    ? (lang === 'hi' ? ['स्टाफ ने अनुरोध पूरा किया', 'रिसेप्शन अभी रुका है।'] : ['Staff request completed', 'Automated reception is paused.'])
    : transfer === 'Connection lost'
    ? (lang === 'hi' ? ['स्टाफ से संपर्क टूटा', 'कॉल पर बने रहें।'] : ['Staff connection lost', 'Stay on the line while we reconnect.'])
    : transfer === 'Staff accepted' || transfer === 'Accepted'
    ? (lang === 'hi' ? ['स्टाफ ने अनुरोध स्वीकार किया', 'आवाज़ जुड़ने तक लाइन पर रहें।'] : ['Staff accepted your request', 'Stay on the line while audio connects.'])
    : !confirmed && state === 'staff-on'
    ? (lang === 'hi' ? ['आवाज़ जाँच रहे हैं', 'क्या आपको स्टाफ सुनाई दे रहा है?'] : ['Checking audio', 'Can you hear the staff member?'])
    : failure ? [t.failed, failure] : queue ? [t.waitTitle, t.waitLine(queue.position, queue.minutes)] : STATE[lang][state]
  const staffNote = statusLost ? '' : transfer === 'Resolved' || STAFF_ON.has(transfer) ? headline
    : STAFF_WAIT.has(transfer) ? transferText(lang, transfer) : ''
  const connected = active && status.startsWith('Microphone on')
  const ended = !active && (status === 'Call ended' || status === 'Call failed')
  useEffect(() => {
    if (!ended) return
    const timer = setTimeout(() => {
      ++generation.current
      setProgress(null); setHistory([]); setCaption(null); setSheet(false); setStatus('Ready to call')
      setClosure('idle'); setNotice(''); setFailure('')
    }, 120000)
    return () => clearTimeout(timer)
  }, [ended])
  // After the call, show the last finished line rather than a half-streamed one.
  const shown = !active && history.length ? history[history.length - 1] : caption

  return <div className="pt" lang={lang}>
    <a inert={sheet} className="skip" href="#call">{lang === 'hi' ? 'कॉल पर जाएँ' : 'Skip to the call'}</a>
    <header className="pt-top" inert={sheet}>
      <Brand sub={hospitalName && !['Hospital','अस्पताल'].includes(hospitalName) ? hospitalName : (lang === 'hi' ? 'ओपीडी रिसेप्शन' : 'Outpatient reception')}/>
      <div className="lang" role="radiogroup" aria-label={'Call language / कॉल की भाषा'}>
        {[['en-IN', 'English'], ['hi-IN', 'हिन्दी']].map(([value, label]) =>
          <label key={value} className={language === value ? 'on' : ''} lang={value === 'hi-IN' ? 'hi' : 'en'}>
            <input type="radio" name="lang" value={value} checked={language === value} disabled={active}
              onChange={() => { setLanguage(value); setCaption(null) }}/>{label}</label>)}
      </div>
    </header>
    <p className="emergency-band" role="note"><Icon name="alert"/><span>{t.emergency999}</span></p>

    <main className={'pt-main' + (!active && !ended && !progress ? ' welcome' : '')} inert={sheet}>
      <div className="call-col">
      <section className={'call stage' + (active ? ' on' : '') + (!active && !ended ? ' pre' : '') + ' s-' + state} id="call" aria-label={lang === 'hi' ? 'वॉइस कॉल' : 'Voice call'}>
        <div className="line">
          {!active && !ended ? <img className="courtyard" src="/courtyard.svg" alt="" width="760" height="420" fetchPriority="high"/>
            : <VoiceTrace state={failure ? 'ended' : state} getLevel={getLevel}/>}
          <div className="line-state">
            <h1 className={active || ended ? 'sr' : ''}>{t.title}</h1>
            {!active && !ended && <p className="lede">{t.lede}</p>}
            <p className="headline" role="status" aria-live="polite">{headline}</p>
            <p className="helper">{!active && !ended && <Icon name="mic"/>}{helper}</p>
            {queue && <p className="tag wait emergency" role="note"><Icon name="info"/>{t.emergency}</p>}
            {active && observed && <p className="tag ai" role="status"><Icon name="ear"/>{t.observer}</p>}
            <div className="controls" role="group" aria-label={lang === 'hi' ? 'कॉल नियंत्रण' : 'Call controls'}>
              {connected && current.current && <Microphone room={current.current} hindi={lang === 'hi'} listening={state === 'listening'}/>}
              {active ? <button className="btn lg danger" onClick={end}><Icon name="end"/>{queue ? t.leave : t.end}</button>
                : <button id="start-voice" aria-label={t.start} className="btn lg call-start" onClick={() => void start()}><Icon name="phone"/>{t.start}{!ended && <span className="voice-glyph" aria-hidden="true"><i/><i/><i/><i/><i/></span>}</button>}
              {ended && history.length > 0 && <button type="button" className="btn lg ghost" onClick={() => setSheet(true)}><Icon name="text"/>{t.transcript}</button>}
            </div>
            {!active && (ended || (hospital?.connected && savedDeviceId())) &&
              <button type="button" className="btn quiet sm new-call" onClick={newCall}>
                <Icon name="refresh"/>{lang === 'hi' ? 'नए कॉलर के लिए सत्र साफ़ करें' : 'Clear this session · new caller'}
              </button>}
          </div>
        </div>

        {notice && <p role="status">{notice}</p>}
        {statusLost && <p className="notice warn" role="alert">{lang === 'hi' ? 'स्थिति की पुष्टि नहीं हो सकी।' : 'Call updates unavailable. Displayed details may be out of date.'}</p>}
        {offline && <p className="notice warn">{lang === 'hi' ? 'अस्पताल का कनेक्शन जाँच नहीं पाए।' : 'Unable to verify the hospital connection.'}</p>}
        {active && urgentNotice && <p className="notice warn" role="alert">{urgentNotice}</p>}
        {active && current.current && (access || waitingAccess) && <Assistance key={queue ? 'waiting' : 'admitted'}
          access={(access || waitingAccess)!} room={current.current} hi={lang === 'hi'} queued={Boolean(queue)}
          onUrgent={(room, message) => { if (current.current === room) setUrgentNotice(message) }}
          selection={statusLost ? null : progress?.selection}
          verificationPaused={verificationPaused} correction={correction} attempt={attempt} transfer={transfer} activity={caption?.text ?? ''}
          onCallback={message => {setNotice(message); void end()}}
          onLine={(id,who,text) => {setCaption({who,text}); setHistory(old => [...old,{id,who,text}])}}/>}
        {(shown || (active && connected)) && <figure className="caption" aria-live="polite">
          <figcaption>{shown ? (shown.who === 'you' ? (lang === 'hi' ? 'आप' : 'You') : shown.who === 'staff' ? (lang === 'hi' ? 'स्टाफ' : 'Staff') : t.reception) : t.caption}</figcaption>
          <blockquote className={shown ? 'w-' + shown.who : 'placeholder'}>{shown?.text ?? (lang === 'hi' ? 'बातचीत यहाँ लिखी दिखेगी।' : 'What is said appears here as text.')}</blockquote>
          {active && history.length > 0 && <button type="button" className="btn quiet sm" onClick={() => setSheet(true)}><Icon name="text"/>{t.transcript}</button>}
        </figure>}

        {!ended && <footer className="stage-foot">
          <p className="disclosure"><Icon name="wave"/>{t.disclosure}</p>
          {!active && <p className="tip"><Icon name="sound"/>{t.tip}</p>}
        </footer>}
      </section>

      {active && !statusLost && progress?.times ? <FreeTimes times={progress.times} lang={lang}/> : (active || ended) && <div className="say">
        <h2>{t.sayTitle}</h2>
        <ul>{t.say.map(line => <li key={line} lang={lang}>“{line}”</li>)}</ul>
      </div>}
      </div>

      <aside className="side">
        {statusLost && active ? <p className="notice warn">{lang === 'hi'
          ? 'अपॉइंटमेंट की ताज़ा जानकारी अभी उपलब्ध नहीं है।'
          : 'Appointment details will return when the hospital confirms the latest status.'}</p>
          : active || ended || progress ? <VisitSlip lang={lang} active={active && !queue} progress={progress} staff={active ? staffNote : ''}/>
          : <Prepare lang={lang} connected={Boolean(hospital?.connected)}/>}
        {/* Connected to the hospital system, callers identify themselves by voice (mobile number and date of birth). */}
        {hospital?.connected === false && <Identify callAccess={access} voiceMode={identityMode} hindi={lang === 'hi'}/>}
        <p className="fine"><Icon name="shield"/>{t.consent}</p>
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
      {lines.length ? <ol tabIndex={0} className="talk">{lines.map(line => <li key={line.id} className={'w-' + line.who}><b>{who(line.who)}</b><p>{line.text}</p></li>)}</ol>
        : <p className="slip-hint">{T[lang].noTranscript}</p>}
    </div>
  </div>
}

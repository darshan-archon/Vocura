import {useEffect, useRef, useState} from 'react'
import {Room, RoomEvent, Track} from 'livekit-client'
import {Brand, Icon} from '../ui/Icons'
import {useOrbState} from '../useOrbState'
import {transferText, STAFF_ON, STAFF_WAIT} from '../orbState'
import VoiceTrace from './VoiceTrace'
import Account, {type ReceptionAccount} from './Account'
import {InstallGuide} from './account/InstallGuide'
import {VisitUpdates} from './VisitUpdates'
import VisitSlip, {type Progress} from './VisitSlip'
import Identify, {admissionIdentity, markLinked, releaseRegistry} from './Identify'
import Assistance from './Assistance'
import Microphone from './Microphone'
import FreeTimes from './FreeTimes'
import Conversation from './Conversation'
import Welcome, {Asks, type Guide} from './Welcome'
import Recap, {type CallRecap} from './Recap'
import Scene, {skyNow} from './Scene'
import TextSize from '../ui/TextSize'
import {STATE, T, type Lang} from './copy'

type Access = {call: string, secret: string}

function preferredLanguage() {
  try {
    const saved = localStorage.getItem('vocura.language')
    if (saved === 'hi-IN' || saved === 'en-IN') return saved
  } catch { /* storage can be unavailable */ }
  return navigator.language.toLowerCase().startsWith('hi') ? 'hi-IN' : 'en-IN'
}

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
async function sendLifecycle(path: string, payload: object, closing = false, accountToken?: string) {
  const body = JSON.stringify(payload)
  const headers: Record<string, string> = {'Content-Type': 'application/json'}
  if (accountToken && path === '/api/calls') headers.Authorization = 'Bearer ' + accountToken
  for (let i = 0; i < 3; i++) {
    if (i) await new Promise(resolve => setTimeout(resolve, i * 450))
    try {
      const response = await fetch(path, {method: 'POST', headers,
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
  const {booking, earlier, times, selection} = value
  if (booking && (typeof booking.cancelled !== 'boolean' || typeof booking.reference !== 'string'
      || !booking.reference.trim())) return null
  if (earlier && (!Array.isArray(earlier) || !earlier.every(v => v && typeof v.reference === 'string'))) return null
  if (times && (!strings(times.slots) || !strings(times.options))) return null
  if (selection && (!strings(selection.names) || (selection.labels != null && !strings(selection.labels)))) return null
  return value
}

export default function Patient() {
  const current = useRef<Room | null>(null)
  const generation = useRef(0)
  const cleanup = useRef<(() => void) | null>(null)
  const [hospital, setHospital] = useState<{name: string, name_hi: string, connected?: boolean} | null>(null)
  const [language, setLanguage] = useState<string>(preferredLanguage)
  const reception = useRef<ReceptionAccount>(null)
  const [signedIn, setSignedIn] = useState(false)
  const [waitingAccess, setWaitingAccess] = useState<Access | null>(null)
  const [attempt, setAttempt] = useState<string>()
  const [verificationPaused, setVerificationPaused] = useState(false)
  const [taps, setTaps] = useState(false)  // reception has said that it takes tapped words (docs/v2s/M7-WIRING.md)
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
  const [recap, setRecap] = useState<CallRecap | null>(null)
  const [picker, setPicker] = useState<HTMLDivElement | null>(null)
  const [controls, setControls] = useState<HTMLDivElement | null>(null)
  const [accountPlace, setAccountPlace] = useState<HTMLElement | null>(null)
  const [sky, setSky] = useState(skyNow)
  const [caption, setCaption] = useState<{text: string, who: string, final?: boolean} | null>(null)
  const [guide, setGuide] = useState<Guide | null>(null)
  const [muted, setMuted] = useState(false)
  // Something the caller pressed on the start page. It is said for them once reception has said hello.
  const asking = useRef('')
  const greeted = useRef(false)
  const [history, setHistory] = useState<{id: string, text: string, who: string}[]>([])
  const [queue, setQueue] = useState<{position: number, minutes: number} | null>(null)
  const lang: Lang = language === 'hi-IN' ? 'hi' : 'en'
  const t = T[lang]

  useEffect(() => { fetch('/api/hospital', {signal:AbortSignal.timeout(6000)}).then(r => { if (!r.ok) throw Error(); return r.json() }).then(setHospital).catch(() => setOffline(true)) }, [])
  useEffect(() => { fetch('/api/hospital/guide?lang=' + lang, {signal:AbortSignal.timeout(6000)}).then(r => { if (!r.ok) throw Error(); return r.json() })
    .then(data => { if (Array.isArray(data?.facts) && Array.isArray(data?.departments)) setGuide(data) }).catch(() => { /* the page works without it */ }) }, [lang])
  useEffect(() => { const timer = setInterval(() => setSky(skyNow()), 60000); return () => clearInterval(timer) }, [])
  // A hospital that has not set its name yet answers with the plain word.
  const named = (lang === 'hi' ? hospital?.name_hi : hospital?.name) || ''
  const hospitalName = ['Hospital', 'अस्पताल'].includes(named) ? '' : named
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
    setCorrection(undefined); setObserved(false); setMuted(false); setTaps(false)
    setUrgentNotice(''); setWaitingAccess(null); setConfirmed(false); setAttempt(undefined); setStatusLost(false)
    setActive(false); setAccess(null); setIdentityMode(null); setTransfer(''); setQueue(null); setStatus(message)
  }

  async function start(ask = '', appointment?: number) {
    if (current.current) return
    // This is a lookup hint. The server checks the current account link and visit permissions.
    const accountToken = hospital?.connected === false ? undefined : reception.current?.token
    if (appointment != null && !accountToken) {
      setNotice(t.reopenVisit)
      window.scrollTo({top: 0, behavior: 'smooth'})
      return
    }
    asking.current = ask
    greeted.current = false
    window.scrollTo({top: 0, behavior: 'smooth'})
    const generationId = ++generation.current
    const room = new Room({ audioCaptureDefaults: { echoCancellation: true, noiseSuppression: true } })
    current.current = room
    setProgress(null); setRecap(null); setFailure(''); setNotice(''); setClosure('idle')
    const syncObservers = () => current.current === room && setObserved([...room.remoteParticipants.values()].some(p =>
      (p.identity.startsWith('listen-') || p.identity.startsWith('join-')) && p.identity.endsWith('-' + room.name)))
    room.on(RoomEvent.ParticipantConnected, syncObservers)
    room.on(RoomEvent.ParticipantDisconnected, syncObservers)
    room.on(RoomEvent.Reconnected, syncObservers)
    const syncTaps = () => current.current === room && setTaps([...room.remoteParticipants.values()].some(p =>
      p.isAgent && p.attributes['vocura.ask'] === '1'))
    for (const event of [RoomEvent.ParticipantConnected, RoomEvent.ParticipantDisconnected, RoomEvent.Reconnected,
      RoomEvent.ParticipantAttributesChanged] as const) room.on(event, syncTaps)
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
      const finals = segments.filter(s => s.final)
      setCaption({text: segments.map(s => s.text).join(' '), who, final: finals.length === segments.length})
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
        {...(accountToken ? {appointment_id: appointment} : admissionIdentity()), language, device: deviceId(), request_id: crypto.randomUUID()}, false, accountToken)
      if (!result.data) throw Error(appointment != null && result.status === 409 ? t.reopenVisit
        : result.status === 429 ? t.capacity : t.unavailable)
      let admission = result.data
      const closeAdmission = async () => {
        if (generation.current === generationId) setClosure('pending')
        const closed = await sendLifecycle('/api/calls/' + admission.call + '/end', {secret: admission.close_secret}, true)
        if (generation.current !== generationId) return
        setClosure(closed.data ? 'idle' : 'unknown')
        if (closed.data?.progress) setProgress(readProgress(closed.data.progress))
        if (Array.isArray(closed.data?.recap?.asked)) setRecap(closed.data.recap)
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
      syncObservers(); syncTaps()
      if (!accountToken) markLinked(call)
      setAccess({call, secret: close_secret})
      setStatus('Microphone on · connected to room')
    } catch (e) {
      if (current.current === room) {
        current.current = null
        cleanup.current?.()
        const message = (e as Error).message
        setFailure(/permission|NotAllowed|denied/i.test(message)
          ? (lang === 'hi' ? 'माइक्रोफ़ोन की अनुमति नहीं मिली। ब्राउज़र के पता बार में माइक आइकन से अनुमति दें।' : 'The microphone was blocked. Allow it from the mic icon in the address bar, then start again.')
          : [t.capacity, t.unavailable, t.waitEnded, t.reopenVisit].includes(message) ? message : t.unavailable)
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
      window.scrollTo({top: 0, behavior: 'smooth'})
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
  async function newCall() {
    const signOut = reception.current?.signOut
    if (signOut && (!signedIn || !(await signOut()))) return
    try { localStorage.removeItem('vocura.device') } catch {
      if (savedDeviceId()) {
        setNotice(lang === 'hi' ? 'सत्र साफ़ नहीं हुआ। निजी विंडो में खोलें।' : 'Could not clear this session. Open a private window for a new caller.')
        return
      }
    }
    clear()
    setNotice(t.freshDone)
  }
  // The page forgets the last call: on request, or by itself, since the next person may use the same screen.
  function clear() {
    ++generation.current
    setClosure('idle'); setProgress(null); setRecap(null); setHistory([]); setCaption(null)
    setStatus('Ready to call'); setNotice(''); setFailure('')
  }

  const {state, deaf, getLevel} = useOrbState(active ? current.current : null, active, status === 'Call failed' ? 'Call ended' : status, transfer)
  const connected = active && status.startsWith('Microphone on')
  const noAgent = !!access && state === 'connecting' && !transfer
  useEffect(() => {
    if (!noAgent) { setVoiceDelayed(false); return }
    const timer = setTimeout(() => setVoiceDelayed(true), 10000)
    return () => clearTimeout(timer)
  }, [noAgent])
  const shown = statusLost && active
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
    : failure ? [t.failed, failure] : deaf && connected && (state === 'listening' || state === 'speaking') ? t.deaf : muted && connected && state === 'listening' ? t.muted : queue ? [t.waitTitle, t.waitLine(queue.position, queue.minutes)] : STATE[lang][state]
  const [headline, helper] = shown
  // Spoken by a screen reader. The turns of the talk itself are not: the caller hears those on the line.
  const spoken = [statusLost || (shown === STATE[lang][state] && !transfer) ? '' : [headline, helper].filter(Boolean).join('. '),
    active && observed ? t.observer : '', notice]
  const staffNote = statusLost ? '' : transfer === 'Resolved' || STAFF_ON.has(transfer) ? headline
    : STAFF_WAIT.has(transfer) ? transferText(lang, transfer) : ''
  // Pressing a suggestion is the caller's own turn: reception hears it as if they had said it, and answers aloud.
  function ask(text: string, appointment?: number) {
    const room = current.current
    if (!room) { void start(text, appointment); return }
    if (!taps) { setNotice(t.sayIt(text)); return }
    void room.localParticipant.publishData(new TextEncoder().encode(text), {reliable: true, topic: 'vocura.ask'})
      .then(() => { if (current.current === room) setHistory(old => [...old, {id: crypto.randomUUID(), who: 'you', text}]) })
      .catch(() => setNotice(lang === 'hi' ? 'यह भेजा नहीं जा सका। बोलकर या लिखकर बताएँ।' : 'That couldn’t be sent. Say it or type it instead.'))
  }
  useEffect(() => {
    if (state === 'speaking') greeted.current = true
    if (!asking.current || !connected || state !== 'listening') return
    const timer = setTimeout(() => { const text = asking.current; asking.current = ''; ask(text) }, greeted.current ? 250 : 5000)
    return () => clearTimeout(timer)
  }, [state, connected])
  const choiceKey = active && !statusLost && !transfer
    ? progress?.selection?.names.join('|') || progress?.times?.options.join('|') || progress?.times?.slots.join('|') : ''
  useEffect(() => {
    if (!choiceKey || !picker || document.activeElement?.matches('textarea,input')) return
    const panel = picker.closest('.call')
    const frame = requestAnimationFrame(() => {
      const rect = panel?.getBoundingClientRect()
      if (rect && (rect.top < 0 || rect.bottom > window.innerHeight))
        picker.scrollIntoView({block: 'center', behavior: 'instant'})
    })
    return () => cancelAnimationFrame(frame)
  }, [choiceKey, picker])
  const ended = !active && (status === 'Call ended' || status === 'Call failed')
  useEffect(() => {
    if (!ended) return
    const timer = setTimeout(clear, 120000)
    return () => clearTimeout(timer)
  }, [ended])
  const live = active && caption && !caption.final ? caption : null
  // A few things to say, until the caller has said something.
  const unspoken = connected && !transfer && !live && !history.some(line => line.who === 'you')
  const visited = Boolean(progress?.booking || progress?.earlier?.length || progress?.change?.changedTo)
  const showRecap = status === 'Call ended' && !active && (visited || history.length > 0 || Boolean(recap?.staff) || closure !== 'idle')
  // The start page and the call replace each other. A focus that this removed moves to what took its place.
  const wasActive = useRef<boolean | null>(null)
  useEffect(() => {
    const swapped = wasActive.current !== null && wasActive.current !== active
    if (active || swapped) wasActive.current = active
    if (wasActive.current === null || document.activeElement !== document.body) return
    document.querySelector<HTMLElement>(active ? '.call .headline' : '.recap h2, #start-voice')?.focus({preventScroll: active || !swapped})
  }, [active, showRecap])
  const warnings = <>
    {notice && <p className="notice">{notice}</p>}
    {statusLost && <p className="notice warn" role="alert">{lang === 'hi' ? 'ताज़ा स्थिति नहीं मिल रही। यहाँ दिख रही जानकारी पुरानी हो सकती है।' : 'We can’t get updates right now. What you see here may be out of date.'}</p>}
    {offline && <p className="notice warn">{lang === 'hi' ? 'अस्पताल से संपर्क जाँच नहीं पाए।' : 'We couldn’t reach the hospital system.'}</p>}
    {active && urgentNotice && <p className="notice bad" role="alert"><Icon name="alert"/>{urgentNotice}</p>}
  </>

  return <div className={'pt ' + (active ? 'on-call' : 'is-home')} lang={lang}>
    <div className="sr" role="status" aria-atomic="false">{spoken.map((text, i) => <p key={i}>{text}</p>)}</div>
    <a className="skip" href="#call">{lang === 'hi' ? 'कॉल पर जाएँ' : 'Skip to the call'}</a>
    <aside className="emergency-band" aria-label={t.emergencyCall}><Icon name="alert"/><p>{t.emergency999} <a href="tel:112">{t.emergencyCall}</a> <span>{t.emergencyOr}</span></p></aside>
    <header className="pt-top">
      <Brand sub={hospitalName || (lang === 'hi' ? 'ओपीडी रिसेप्शन' : 'Outpatient reception')}/>
      <div className="pt-tools">
        {!active && <span className="ac-place" ref={setAccountPlace}/>}
        {progress && (active || showRecap) && closure==='idle' && <VisitUpdates progress={progress} hi={lang==='hi'}/>}
        <TextSize label={t.textSize} sizes={t.sizes}/>
        <div className="lang" role="radiogroup" aria-label={'Call language / कॉल की भाषा'}>
          {[['en-IN', 'English'], ['hi-IN', 'हिन्दी']].map(([value, label]) =>
            <label key={value} className={language === value ? 'on' : ''} lang={value === 'hi-IN' ? 'hi' : 'en'}>
              <input type="radio" name="lang" value={value} checked={language === value} disabled={active}
                onChange={() => {
                  setLanguage(value); setCaption(null)
                  try { localStorage.setItem('vocura.language', value) } catch { /* use this page only */ }
                }}/>{label}</label>)}
        </div>
      </div>
    </header>

    {active ? <main className="pt-main">
      <h1 className="sr">{t.title(hospitalName)}</h1>
      <section className={'call s-' + (muted && connected && state === 'listening' ? 'muted' : state)} id="call" aria-label={lang === 'hi' ? 'वॉइस कॉल' : 'Voice call'}>
        <VoiceTrace state={state} getLevel={getLevel}/>
        <div className="line-state">
          <p className="headline" tabIndex={-1}>{headline}</p>
          {helper && <p className="helper">{helper}</p>}
          {observed && <p className="tag staff"><Icon name="ear"/>{t.observer}</p>}
        </div>
        <div className="call-picker" ref={setPicker}/>
        {!statusLost && !transfer && !progress?.selection && progress?.times && <FreeTimes key={progress.times.offer ?? progress.times.day} times={progress.times} lang={lang} onPick={ask} disabled={!connected || Boolean(transfer) || (state !== 'listening' && state !== 'speaking')}/>}
        <div className="controls" role="group" aria-label={lang === 'hi' ? 'कॉल नियंत्रण' : 'Call controls'}>
          <div className="call-more" ref={setControls}/>
          <button className="btn round danger" onClick={end}><span><Icon name="end"/></span>{queue ? t.leave : t.end}</button>
        </div>
        {connected && current.current && <Microphone room={current.current} hindi={lang === 'hi'} listening={state === 'listening' && !muted}/>}
      </section>

      <aside className="side">
        {statusLost ? <p className="notice warn">{lang === 'hi'
          ? 'अपॉइंटमेंट की ताज़ा जानकारी अभी उपलब्ध नहीं है।'
          : 'Your appointment details will come back once the hospital confirms them.'}</p>
          : <VisitSlip lang={lang} active={!queue} progress={progress} staff={staffNote}/>}
      </aside>

      <section className="talkbox" aria-label={t.conversation}>
        {warnings}
        {connected && <Conversation lines={history} live={live} lang={lang}/>}
        {unspoken && <Asks title={taps ? t.sayTitle : t.sayOnly} lines={t.say} onAsk={taps ? ask : undefined} disabled={state !== 'listening' && state !== 'speaking'}/>}
        {current.current && (access || waitingAccess) && <Assistance key={queue ? 'waiting' : 'admitted'} controls={controls} picker={picker} onFinished={end}
          access={(access || waitingAccess)!} room={current.current} hi={lang === 'hi'} queued={Boolean(queue)}
          onUrgent={(room, message) => { if (current.current === room) setUrgentNotice(message) }}
          selection={statusLost ? null : progress?.selection} onMuted={setMuted}
          verificationPaused={verificationPaused} correction={correction} attempt={attempt} transfer={transfer} activity={caption?.text ?? ''}
          onCallback={message => {setNotice(message); void end()}}
          onLine={(id,who,text) => {setCaption({who,text,final:true}); setHistory(old => [...old,{id,who,text}])}}/>}
      </section>
      {hospital?.connected === false && <Identify callAccess={access} voiceMode={identityMode} hindi={lang === 'hi'}/>}
    </main> : <main>
      <section className="hero" data-sky={sky} id="call" aria-label={lang === 'hi' ? 'वॉइस कॉल' : 'Voice call'}>
        <div className="hero-in">
          {showRecap && <Recap lang={lang} progress={progress} recap={recap} lines={history} headline={headline} helper={helper}
            settled={closure === 'idle'} onClear={clear}/>}
          <div className="hero-text">
            <h1>{t.title(hospitalName)}</h1>
            <p className="lede">{t.lede}</p>
            {!showRecap && <p className={failure ? 'headline' : 'headline sr'}>{headline}</p>}
            {failure && <p className="helper">{helper}</p>}
            {warnings}
            <button id="start-voice" className="btn call-start" onClick={() => void start()}><span className="call-icon"><Icon name="phone"/></span>{ended ? t.again : t.start}</button>
            <div className="pre-notes"><p>{t.disclosure}</p><p>{t.consent}</p></div>
            {(ended || (hospital?.connected && savedDeviceId())) &&
              <button type="button" className="new-call" onClick={newCall}>{signedIn ? t.signOutFresh : t.fresh}</button>}
          </div>
          <Scene/>
        </div>
      </section>
      <div className="pt-home">
        {/* Without a hospital system, callers identify themselves on this page. With one, they do it by voice. */}
        {hospital?.connected === false && <Identify callAccess={access} voiceMode={identityMode} hindi={lang === 'hi'}/>}
        <Account lang={lang} onAsk={ask} header={accountPlace} reception={reception} onSignedIn={setSignedIn}/>
        <Welcome lang={lang} guide={guide} onAsk={ask}/>
        <InstallGuide lang={lang}/>
      </div>
    </main>}
  </div>
}

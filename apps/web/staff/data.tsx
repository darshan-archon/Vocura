import React, {createContext, useCallback, useContext, useEffect, useMemo, useRef, useState} from 'react'
import {Room, RoomEvent, Track} from 'livekit-client'
import {openStream} from '../lib/stream'
import type {Operator} from '../lib/auth'

// One provider for everything live on the console: the booking stream (SSE), call events, the handoff queue and active
// calls (2 s polls), and this tab's own staff audio connection. Views read from it, so switching views never drops a
// call or opens a second poll.

export type Booking = {reference: string, slot: string, visitType: string | null, arrivalSupport: boolean | null,
  visitStatus: string | null, followUp: string | null, starts?: string | null, cancelled?: boolean, clinic?: string | null,
  doctor?: string | null, patient?: number | null, name?: string | null, language?: string | null}
export type CallEvent = {seq: number, call: string, kind: string, at: string, detail: Record<string, unknown>}
// Who is on a call: the hospital patient once identified (name and MRN), or the name a new caller gave.
export type Caller = {name: string, mrn?: string, id?: number, new?: boolean} | null
// What staff need the moment they look at a call: what the caller wants, what is done, what they are doing now.
export type Did = {text: string, kind: 'done' | 'staff' | 'open' | 'quiet', handoff?: boolean}
export type Brief = {wanted: string, did: Did[], now: string | null, todo?: boolean, context?: string[]}
export type HandoffEvent = {kind: string, at: string, detail: Record<string, string | boolean>}
async function communicate(call: string, attempt: string, action: string) {
  const res = await fetch('/api/staff/handoffs/' + call + '/communication', {
    method:'POST', headers: {...session, 'Content-Type':'application/json'}, body: JSON.stringify({attempt, action}),
    keepalive: action === 'failed', signal: AbortSignal.timeout(5000)
  }).catch(() => null)
  return res?.ok
}
const session = {'X-Desk-Session': crypto.randomUUID()}
export const alertKey = (item: Handoff) => [item.call,item.urgency,item.attempt].join('/')
export type Handoff = {attempt?: string, confirmed?: boolean, waiting?: boolean, call: string, reason: string, state: string, urgency: string, level?: number, levelName?: string, summary: string, owner: string | null,
  context: Record<string, string>, canAccept: boolean, canResolve: boolean, history: HandoffEvent[], ended?: boolean,
  patient?: Caller, brief?: Brief | null, number?: string | null, canMessage?: boolean, lastSaid?: string[], repeatAfter?: number, phonesAfter?: number}
export type ActiveCall = {call: string, language: string, stage: string, resolved?: boolean, patient?: Caller, brief?: Brief | null}
export type Mode = 'listen' | 'join' | 'takeover'
export type Connection = {playback?: boolean, attempt?: string, call: string | null, mode: Mode | 'handoff' | null, state: string, microphone: boolean | null, joined: boolean}

// Staff-facing stage of one handoff: the latest server event wins, plus this tab's own join attempt.
export const STAGES: Record<string, string> = {requested: 'Queued', alerted: 'Queued', accepted: 'Accepted', joined: 'Joined',
  connection_lost: 'Connection lost', fallback: 'Failed or timed out', failed: 'Failed or timed out'}
export function takeoverStage(item: Handoff, joining: string | null, failed: string | undefined) {
  if (item.ended) return item.confirmed ? 'Contact confirmed'
    : item.history.some(event => event.kind === 'joined') ? 'Audio unconfirmed' : 'Failed or timed out'
  if (failed && !item.owner && joining !== item.call) return 'Failed or timed out'
  const last = [...item.history].reverse().find(event => event.kind in STAGES)
  const stage = last ? STAGES[last.kind] : 'Queued'
  if (joining === item.call && stage !== 'Joined') return 'Joining'
  if (stage === 'Queued' && item.state === 'Staff microphone connected') return 'Joined'
  if (stage === 'Queued' && item.state === 'Waiting for staff' && item.history.some(event => event.kind === 'fallback')) return 'Failed or timed out'
  return stage
}
// One card per call, and no waiting card for a caller who has hung up, even if a snapshot is older than the hang-up.
export function currentQueue(items: Handoff[], gone: Set<string>) {
  const byCall = new Map<string, Handoff>()
  for (const item of items) if (!byCall.has(item.call) || byCall.get(item.call)!.ended) byCall.set(item.call, item)
  return [...byCall.values()].map(item => gone.has(item.call) ? {...item, ended: true} : item)
}
export function grantRoom(token: string) {
  try {
    const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    return JSON.parse(atob(part.padEnd(part.length + (4 - part.length % 4) % 4, '='))).video?.room as string | undefined
  } catch { return undefined }
}

type Live = {
  user: Operator
  live: 'connecting' | 'live' | 'reconnecting'
  bookings: Booking[]
  events: CallEvent[]
  handoffs: Handoff[] | null
  queueStatus: string
  report: (action: "confirmed" | "failed") => Promise<void>
  calls: ActiveCall[] | null
  callsUnavailable: boolean
  connection: Connection
  joining: string | null
  failed: Record<string, string>
  error: string
  freshUrgent: number
  timeline: string
  setTimeline: (call: string) => void
  accept: (call: string, mode?: Mode) => Promise<void>
  leave: () => void
  toggleMicrophone: () => Promise<void>
  handback: (call: string) => Promise<void>
  resolve: (call: string, note: string, callBack?: {phone?: string, message?: boolean}) => Promise<'saved' | 'number' | 'failed'>
  clearError: () => void
  clearConnection: () => void
  stageOf: (item: Handoff) => string
  callerOf: (call: string | null) => Caller | undefined
}
const Ctx = createContext<Live | null>(null)
export function useLive() {
  const value = useContext(Ctx)
  if (!value) throw Error('useLive outside StaffProvider')
  return value
}

const rtcUrl = (url?: string) => url || (location.protocol === 'https:' ? 'wss://' + location.host + '/media' : 'ws://' + location.hostname + ':7880')

export function StaffProvider({user, onSignedOut, children}: {user: Operator, onSignedOut: () => void, children: React.ReactNode}) {
  const [live, setLive] = useState<Live['live']>('connecting')
  const [bookings, setBookings] = useState<Booking[]>([])
  const [events, setEvents] = useState<CallEvent[]>([])
  const [queueStatus, setQueueStatus] = useState('Checking staff queue…')
  const [handoffs, setHandoffs] = useState<Handoff[] | null>(null)
  const [calls, setCalls] = useState<ActiveCall[] | null>(null)
  const [callsUnavailable, setCallsUnavailable] = useState(false)
  const [timeline, setTimeline] = useState('')
  const [revision, setRevision] = useState(0)
  const lastId = useRef('')
  const wakeQueue = useRef<() => void>(() => {})
  const gone = useRef(new Set<string>())  // callers who hung up while waiting for staff

  // ---- booking and call-event stream (every desk) ----
  useEffect(() => {
    let closed = false, retry: ReturnType<typeof setTimeout> | undefined, stop = () => {}
    const open = (after: string) => {
      stop = openStream('/api/staff/events' + (after ? '?after=' + encodeURIComponent(after) : ''), {
        onOpen: () => { if (!closed) setLive('live') },
        onFrame: (event, data, id) => {
          if (closed) return
          if (id) lastId.current = id
          if (!data) return
          if (event === 'message') setBookings(JSON.parse(data))
          else if (event === 'changes') {
            const updates: Booking[] = JSON.parse(data)
            setBookings(old => {
              const updated = new Map(old.map(row => [row.reference, row]))
              for (const row of updates) updated.set(row.reference, row)
              const fresh = updates.filter(row => !old.some(previous => previous.reference === row.reference))
              return [...new Set([...fresh.map(row => row.reference).reverse(), ...old.map(row => row.reference)])].slice(0, 100).map(ref => updated.get(ref)!)
            })
          } else if (event === 'call') {
            const item: CallEvent = JSON.parse(data)
            if (item.kind === 'handoff.failed' && item.detail.reason === 'call_closed') {
              gone.current.add(item.call)
              setHandoffs(old => old && currentQueue(old, gone.current))
            }
            if (item.kind.startsWith('handoff.')) wakeQueue.current()
            setEvents(old => old.some(previous => previous.seq === item.seq) ? old : [...old, item].sort((a, b) => a.seq - b.seq).slice(-80))
          } else if (event === 'stream.reset') {
            lastId.current = ''
            setRevision(r => r + 1)
          }
        },
        onDrop: status => {
          if (closed) return
          if (status === 401) { onSignedOut(); return }
          setLive('reconnecting')
          retry = setTimeout(() => { if (!closed) open(lastId.current) }, 2500)
        },
      })
    }
    open('')
    return () => { closed = true; clearTimeout(retry); stop() }
  }, [revision])

  // Queue snapshots remain authoritative. Wake the poll on alerts and
  // coalesce events during a read so an older snapshot can't overwrite a newer one.
  useEffect(() => {
    let stopped = false, pending = false, running = false
    let timer: ReturnType<typeof setTimeout>
    wakeQueue.current = () => {
      if (running) { pending = true; return }
      clearTimeout(timer)
      timer = setTimeout(refresh, 0)
    }
    async function refresh() {
      if (stopped) return
      running = true
      try {
        const response = await fetch('/api/staff/handoffs', {cache: 'no-store', signal: AbortSignal.timeout(6000)})
        if (response.status === 401) { onSignedOut(); return }
        if (!response.ok) throw Error()
        const data = await response.json()
        if (!Array.isArray(data)) throw Error()
        if (!stopped) { setHandoffs(currentQueue(data, gone.current)); setQueueStatus('') }
      } catch { if (!stopped) setQueueStatus('Staff queue offline. Check the backup desk. Any calls shown may be out of date.') }
      finally {
        running = false
        if (!stopped) timer = setTimeout(refresh, pending ? 0 : 2000)
        pending = false
      }
    }
    void refresh()
    return () => { stopped = true; wakeQueue.current = () => {}; clearTimeout(timer) }
  }, [])

  // ---- active calls ----
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const response = await fetch('/api/staff/active-calls', {signal: AbortSignal.any([controller.signal, AbortSignal.timeout(6000)]), cache: 'no-store'})
        if (!response.ok) throw Error()
        const snapshot: ActiveCall[] = await response.json()
        if (!Array.isArray(snapshot)) throw Error()
        if (!controller.signal.aborted) { setCalls(snapshot); setCallsUnavailable(false) }
      } catch { if (!controller.signal.aborted) setCallsUnavailable(true) }
      finally { if (!controller.signal.aborted) timer = setTimeout(refresh, 2000) }
    }
    void refresh()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [])

  // ---- new urgent detection (first load skipped) ----
  const seen = useRef<Set<string> | null>(null)
  const [freshUrgent, setFreshUrgent] = useState(0)
  useEffect(() => {
    if (!handoffs) return
    const known = seen.current
    seen.current = new Set(handoffs.map(alertKey))
    if (!known) return
    if (handoffs.some(item => !known.has(alertKey(item)) && item.urgency === 'Urgent')) setFreshUrgent(n => n + 1)
  }, [handoffs])

  // ---- this tab's staff audio connection ----
  const room = useRef<Room | null>(null)
  const speakers = useRef(new Set<HTMLMediaElement>())
  const [connection, setConnection] = useState<Connection>({call: null, mode: null, state: '', microphone: null, joined: false})
  // Evidence of playback, not proof of human hearing. Keep confirmation explicit.
  useEffect(() => {
    if (!connection.joined || !connection.attempt) return
    const check = () => {
      // This browser may have listened to the same room earlier. Only this
      // connection's live caller track can unlock the human audio check.
      const playback = [...speakers.current].some(audio =>
        audio.dataset.speaker === 'demo-' + connection.call && audio.isConnected &&
        !audio.paused && !audio.muted && audio.volume > 0 && audio.currentTime > 0 &&
        audio.srcObject instanceof MediaStream && audio.srcObject.getAudioTracks().some(t => t.readyState === 'live'))
      setConnection(c => c.playback === playback ? c : {...c, playback})
    }
    check()
    const timer = setInterval(check,500)
    return () => clearInterval(timer)
  }, [connection.joined, connection.attempt, connection.call])
  const accepting = useRef(false)
  const leaving = useRef(false)
  // Suppress late hang-up reports only for the exact attempt saved by this tab.
  const savedAttempt = useRef<string | null>(null)
  const [joining, setJoining] = useState<string | null>(null)
  const [failed, setFailed] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  useEffect(() => () => { void room.current?.disconnect() }, [])

  const accept = useCallback(async (call: string, mode?: Mode) => {
    if (room.current || accepting.current) return
    accepting.current = true
    savedAttempt.current = null
    leaving.current = false
    setJoining(call)
    setConnection({call, mode: mode ?? 'handoff', state: 'Connecting', microphone: null, joined: false})
    setFailed(({[call]: _, ...rest}) => rest)
    setError('')
    const connectionRoom = new Room()
    room.current = connectionRoom
    const attached = new Set<HTMLMediaElement>()
    speakers.current = attached
    const releaseAudio = () => {
      for (const element of attached) {
        element.pause()
        element.srcObject = null
        element.remove()
      }
      attached.clear()
    }
    connectionRoom.on(RoomEvent.TrackSubscribed, (track, _publication, participant) => {
      if (room.current === connectionRoom && track.kind === Track.Kind.Audio) {
        const element = track.attach()
        attached.add(element)
        element.dataset.speaker = participant.identity
        document.body.appendChild(element)
      }
    })
    connectionRoom.on(RoomEvent.TrackUnsubscribed, track => track.detach().forEach(el => {
      attached.delete(el)
      el.remove()
    }))
    let attempt: string | undefined
    const ready = mode === 'listen' ? 'Listening' : mode === 'join' ? 'In the conversation' : mode === 'takeover' ? 'Checking audio' : 'Checking audio'
    connectionRoom.on(RoomEvent.Reconnecting, () => setConnection(c => ({...c, state: 'Reconnecting'})))
    connectionRoom.on(RoomEvent.Reconnected, () => setConnection(c => ({...c, state: ready})))
    connectionRoom.on(RoomEvent.Disconnected, () => {
      releaseAudio()
      if (room.current !== connectionRoom) return
      if (attempt && !leaving.current && attempt !== savedAttempt.current) void communicate(call, attempt, 'failed')
      room.current = null
      const state = leaving.current ? 'You left the call' : attempt && savedAttempt.current === attempt ? 'Audio ended · Outcome saved' : 'Disconnected from the caller'
      leaving.current = false
      setConnection(c => ({...c, joined: false, microphone: null, state}))
    })
    try {
      const response = mode
        ? await fetch('/api/staff/calls/' + call + '/supervision', {method: 'POST', headers: {...session, 'Content-Type': 'application/json'}, signal: AbortSignal.timeout(10000), body: JSON.stringify({mode})})
        : await fetch('/api/staff/handoffs/' + call + '/accept', {method: 'POST', headers: session, signal: AbortSignal.timeout(10000)})
      if (response.status === 409 || response.status === 403 || response.status === 404) {
        wakeQueue.current()
        room.current = null
        const detail = (await response.json()).detail || 'This call is unavailable'
        setFailed(old => ({...old, [call]: detail}))
        setConnection({call: null, mode: null, state: '', microphone: null, joined: false})
        setError(detail)
        return
      }
      if (!response.ok) throw Error()
      const grant = await response.json()
      const {token, rtc_url, call: granted} = grant
      attempt = grant.attempt
      wakeQueue.current()
      if (granted !== call || grantRoom(token) !== call) {
        room.current = null
        setFailed(old => ({...old, [call]: 'This grant does not match the selected call'}))
        setConnection({call: null, mode: null, state: '', microphone: null, joined: false})
        setError('This grant does not match the selected call')
        return
      }
      await connectionRoom.connect(rtcUrl(rtc_url), token)
      await connectionRoom.startAudio()
      let microphone: boolean | null = null
      if (mode !== 'listen') {
        await connectionRoom.localParticipant.setMicrophoneEnabled(true)
        microphone = connectionRoom.localParticipant.isMicrophoneEnabled
      }
      if (room.current !== connectionRoom) throw Error()
      setConnection({attempt, call, mode: mode ?? 'handoff', state: ready, microphone, joined: true})
    } catch {
      if (attempt) void communicate(call, attempt, 'failed')
      releaseAudio()
      await connectionRoom.disconnect()
      room.current = null
      setFailed(old => ({...old, [call]: 'Could not connect'}))
      setConnection({call, mode: mode ?? 'handoff', state: 'Connection failed', microphone: null, joined: false})
      setError('Could not connect to the caller. Check microphone access and retry.')
    } finally { accepting.current = false; setJoining(null) }
  }, [])

  // Release only this authenticated tab's current attempt. If the browser
  // dies without pagehide, server-side media monitoring remains authoritative.
  useEffect(() => {
    const {call, attempt, joined} = connection
    if (!call || !attempt || !joined) return
    const abandon = () => { if (savedAttempt.current !== attempt) void communicate(call, attempt, 'failed') }
    window.addEventListener('pagehide', abandon)
    return () => window.removeEventListener('pagehide', abandon)
  }, [connection.call, connection.attempt, connection.joined])

  const report = useCallback(async (action: 'confirmed' | 'failed') => {
    const {call, attempt} = connection
    if (!call || !attempt) return
    const current = room.current
    if (!await communicate(call, attempt, action)) {
      setError('Could not update this connection. Check the staff queue and retry.')
      return
    }
    wakeQueue.current()
    if (action === 'failed' && current) {
      leaving.current = true
      await current.disconnect()
    }
  }, [connection])

  const toggleMicrophone = useCallback(async () => {
    const current = room.current
    if (!current) return
    try {
      await current.localParticipant.setMicrophoneEnabled(!current.localParticipant.isMicrophoneEnabled)
      if (room.current === current) setConnection(c => ({...c, microphone: current.localParticipant.isMicrophoneEnabled}))
    } catch { setError('Could not change the staff microphone. Check device access.') }
  }, [])

  const handback = useCallback(async (call: string) => {
    const response = await fetch('/api/staff/calls/' + call + '/handback', {method: 'POST'}).catch(() => null)
    if (!response?.ok) setError('Hand-back failed. Record the handoff outcome first, then retry.')
    else { setError(''); setConnection(c => ({...c, state: 'Returned to Vocura'})) }
  }, [])

  const resolve = useCallback(async (call: string, note: string, callBack?: {phone?: string, message?: boolean}) => {
    try {
      const res = await fetch('/api/staff/handoffs/' + call + '/resolve', {method: 'POST', signal: AbortSignal.timeout(callBack?.message ? 30000 : 10000), headers: {...session, 'Content-Type': 'application/json'}, body: JSON.stringify({note, ...(callBack && {call_back: true, ...callBack})})})
      if (res.status === 422 && callBack) return 'number'       // nobody gave a number on the call, so ask for one
      if (!res.ok) throw Error()
      if (connection.call === call && connection.attempt) savedAttempt.current = connection.attempt
      setHandoffs(old => old?.filter(i => i.call !== call) ?? old)
      wakeQueue.current()
      return 'saved'
    } catch { setError('Saving the outcome failed. Refresh and retry.'); return 'failed' }
  }, [connection.call, connection.attempt])

  const value = useMemo<Live>(() => ({
    queueStatus, report, user, live, bookings, events, handoffs, calls, callsUnavailable, connection, joining, failed, error, freshUrgent, timeline, setTimeline,
    accept, toggleMicrophone, handback, resolve,
    leave: () => {
      leaving.current = true
      if (connection.call && connection.attempt && connection.joined && savedAttempt.current !== connection.attempt)
        void communicate(connection.call, connection.attempt, 'failed')
      void room.current?.disconnect()
    },
    clearError: () => setError(''),
    clearConnection: () => setConnection({call: null, mode: null, state: '', microphone: null, joined: false}),
    stageOf: (item: Handoff) => takeoverStage(item, joining, failed[item.call]),
    callerOf: (call: string | null) => call ? (calls?.find(c => c.call === call)?.patient ?? handoffs?.find(h => h.call === call)?.patient ?? undefined) : undefined,
  }), [queueStatus, report, user, live, bookings, events, handoffs, calls, callsUnavailable, connection, joining, failed, error, freshUrgent, timeline, accept, toggleMicrophone, handback, resolve])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

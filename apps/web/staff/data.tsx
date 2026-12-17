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
export type HandoffEvent = {kind: string, at: string, detail: Record<string, string | boolean>}
export type Handoff = {call: string, reason: string, state: string, urgency: string, summary: string, owner: string | null,
  context: Record<string, string>, canAccept: boolean, canResolve: boolean, history: HandoffEvent[], ended?: boolean,
  patient?: Caller, lastSaid?: string[], phonesAfter?: number}
export type ActiveCall = {call: string, language: string, stage: string, resolved?: boolean, patient?: Caller}
export type Mode = 'listen' | 'join' | 'takeover'
export type Connection = {call: string | null, mode: Mode | 'handoff' | null, state: string, microphone: boolean | null, joined: boolean}

// Staff-facing stage of one handoff: the latest server event wins, plus this tab's own join attempt.
export const STAGES: Record<string, string> = {requested: 'Queued', alerted: 'Queued', accepted: 'Accepted', joined: 'Joined',
  connection_lost: 'Connection lost', fallback: 'Failed or timed out', failed: 'Failed or timed out'}
export function takeoverStage(item: Handoff, joining: string | null, failed: string | undefined) {
  if (item.ended) return item.history.some(event => event.kind === 'joined') ? 'Joined' : 'Failed or timed out'
  if (failed && joining !== item.call) return 'Failed or timed out'
  const last = [...item.history].reverse().find(event => event.kind in STAGES)
  const stage = last ? STAGES[last.kind] : 'Queued'
  if (joining === item.call && stage !== 'Joined') return 'Joining'
  if (stage === 'Queued' && item.state === 'Staff microphone connected') return 'Joined'
  if (stage === 'Queued' && item.state === 'Waiting for staff' && item.history.some(event => event.kind === 'fallback')) return 'Failed or timed out'
  return stage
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
  resolve: (call: string, note: FormDataEntryValue | null) => Promise<boolean>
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
  const [handoffs, setHandoffs] = useState<Handoff[] | null>(null)
  const [calls, setCalls] = useState<ActiveCall[] | null>(null)
  const [callsUnavailable, setCallsUnavailable] = useState(false)
  const [timeline, setTimeline] = useState('')
  const [revision, setRevision] = useState(0)
  const lastId = useRef('')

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

  // ---- handoff queue ----
  useEffect(() => {
    let stopped = false, timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const response = await fetch('/api/staff/handoffs', {cache: 'no-store'})
        if (response.status === 401) { onSignedOut(); return }
        if (!response.ok) throw Error()
        const data = await response.json()
        if (!stopped) setHandoffs(data)
      } catch { /* the next poll retries; the stream shows the connection state */ }
      finally { if (!stopped) timer = setTimeout(refresh, 2000) }
    }
    void refresh()
    return () => { stopped = true; clearTimeout(timer) }
  }, [])

  // ---- active calls ----
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const response = await fetch('/api/staff/active-calls', {signal: controller.signal, cache: 'no-store'})
        if (!response.ok) throw Error()
        const snapshot: ActiveCall[] = await response.json()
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
    seen.current = new Set(handoffs.map(item => item.call))
    if (!known) return
    if (handoffs.some(item => !known.has(item.call) && item.urgency === 'Urgent')) setFreshUrgent(n => n + 1)
  }, [handoffs])

  // ---- this tab's staff audio connection ----
  const room = useRef<Room | null>(null)
  const accepting = useRef(false)
  const leaving = useRef(false)
  const [connection, setConnection] = useState<Connection>({call: null, mode: null, state: '', microphone: null, joined: false})
  const [joining, setJoining] = useState<string | null>(null)
  const [failed, setFailed] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  useEffect(() => () => { void room.current?.disconnect() }, [])

  const accept = useCallback(async (call: string, mode?: Mode) => {
    if (room.current || accepting.current) return
    accepting.current = true
    setJoining(call)
    setConnection({call, mode: mode ?? 'handoff', state: 'Connecting', microphone: null, joined: false})
    setFailed(({[call]: _, ...rest}) => rest)
    setError('')
    const connectionRoom = new Room()
    room.current = connectionRoom
    connectionRoom.on(RoomEvent.TrackSubscribed, (track, _publication, participant) => {
      if (track.kind === Track.Kind.Audio) {
        const element = track.attach()
        element.dataset.speaker = participant.identity
        document.body.appendChild(element)
      }
    })
    connectionRoom.on(RoomEvent.TrackUnsubscribed, track => track.detach().forEach(el => el.remove()))
    const ready = mode === 'listen' ? 'Listening' : mode === 'join' ? 'In the conversation' : mode === 'takeover' ? 'Took over the call' : 'Connected to caller'
    connectionRoom.on(RoomEvent.Reconnecting, () => setConnection(c => ({...c, state: 'Reconnecting'})))
    connectionRoom.on(RoomEvent.Reconnected, () => setConnection(c => ({...c, state: ready})))
    connectionRoom.on(RoomEvent.Disconnected, () => {
      if (room.current === connectionRoom) { room.current = null; const state = leaving.current ? 'You left the call' : 'Disconnected from the caller'; leaving.current = false; setConnection(c => ({...c, joined: false, microphone: null, state})) }
    })
    try {
      const response = mode
        ? await fetch('/api/staff/calls/' + call + '/supervision', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({mode})})
        : await fetch('/api/staff/handoffs/' + call + '/accept', {method: 'POST'})
      if (response.status === 409) {
        room.current = null
        const detail = (await response.json()).detail || 'This call is unavailable'
        setFailed(old => ({...old, [call]: detail}))
        setConnection({call: null, mode: null, state: '', microphone: null, joined: false})
        setError(detail)
        return
      }
      if (!response.ok) throw Error()
      const {token, rtc_url, call: granted} = await response.json()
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
      setConnection({call, mode: mode ?? 'handoff', state: ready, microphone, joined: true})
    } catch {
      await connectionRoom.disconnect()
      room.current = null
      setFailed(old => ({...old, [call]: 'Could not connect'}))
      setConnection({call, mode: mode ?? 'handoff', state: 'Connection failed', microphone: null, joined: false})
      setError('Could not connect to the caller. Check microphone access and retry.')
    } finally { accepting.current = false; setJoining(null) }
  }, [])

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

  const resolve = useCallback(async (call: string, note: FormDataEntryValue | null) => {
    try {
      const res = await fetch('/api/staff/handoffs/' + call + '/resolve', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({note})})
      if (!res.ok) throw Error()
      setHandoffs(old => old?.filter(i => i.call !== call) ?? old)
      return true
    } catch { setError('Saving the outcome failed. Refresh and retry.'); return false }
  }, [])

  const value = useMemo<Live>(() => ({
    user, live, bookings, events, handoffs, calls, callsUnavailable, connection, joining, failed, error, freshUrgent, timeline, setTimeline,
    accept, toggleMicrophone, handback, resolve,
    leave: () => { leaving.current = true; void room.current?.disconnect() },
    clearError: () => setError(''),
    clearConnection: () => setConnection({call: null, mode: null, state: '', microphone: null, joined: false}),
    stageOf: (item: Handoff) => takeoverStage(item, joining, failed[item.call]),
    callerOf: (call: string | null) => call ? (calls?.find(c => c.call === call)?.patient ?? handoffs?.find(h => h.call === call)?.patient ?? undefined) : undefined,
  }), [user, live, bookings, events, handoffs, calls, callsUnavailable, connection, joining, failed, error, freshUrgent, timeline, accept, toggleMicrophone, handback, resolve])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

import {useCallback, useEffect, useRef, useState} from 'react'
import {Room, RoomEvent, Participant} from 'livekit-client'
import {callPhase, deriveOrbState, type OrbState} from './orbState'

const AGENT_STATE = 'lk.agent.state'
const HEARING = 'vocura.hearing'        // "lost" while no speech service can turn the caller's words into text (worker.py)

// The AI receptionist. livekit-client marks it with isAgent; staff observers (listen-/join-) and staff takeover
// participants are ordinary participants and never match.
function findAgent(room: Room): Participant | undefined {
  return [...room.remoteParticipants.values()].find(p => p.isAgent)
}

// Orb state from real signals only: the call's own status, the transfer status, the agent's lk.agent.state attribute
// (falling back to the agent's isSpeaking flag), and the room's connection events.
export function useOrbState(room: Room | null, active: boolean, status: string, transfer: string) {
  const [agentAttribute, setAgentAttribute] = useState<string | undefined>()
  const [agentSpeaking, setAgentSpeaking] = useState(false)
  const [agentPresent, setAgentPresent] = useState(false)
  const [deaf, setDeaf] = useState(false)
  useEffect(() => {
    setAgentAttribute(undefined)
    setAgentSpeaking(false)
    setAgentPresent(false)
    setDeaf(false)
    if (!room) return
    const sync = () => {
      const agent = findAgent(room)
      setAgentPresent(!!agent)
      setAgentAttribute(agent?.attributes?.[AGENT_STATE])
      setAgentSpeaking(!!agent?.isSpeaking)
      setDeaf(agent?.attributes?.[HEARING] === 'lost')
    }
    const events = [RoomEvent.ParticipantAttributesChanged, RoomEvent.ParticipantConnected, RoomEvent.ParticipantDisconnected,
      RoomEvent.ActiveSpeakersChanged, RoomEvent.Connected, RoomEvent.Reconnected]
    events.forEach(event => room.on(event as RoomEvent.Connected, sync))
    sync()
    return () => { events.forEach(event => room.off(event as RoomEvent.Connected, sync)) }
  }, [room])

  const phase = callPhase(active, status)
  const state: OrbState = deriveOrbState({phase, transfer, agentPresent, agentAttribute, agentSpeaking})

  // Read by the orb's animation loop. Agent level while it speaks, the caller's microphone while listening, and the
  // loudest remote participant once staff are on the call. Quiet otherwise.
  const live = useRef({room, state})
  live.current = {room, state}
  const getLevel = useCallback(() => {
    const {room: current, state: now} = live.current
    if (!current) return 0
    if (now === 'speaking') return findAgent(current)?.audioLevel ?? 0
    if (now === 'listening') return current.localParticipant.audioLevel
    if (now === 'staff-on') return Math.max(0, ...[...current.remoteParticipants.values()].map(p => p.audioLevel))
    return 0
  }, [])
  return {state, failed: phase === 'failed', deaf, getLevel}
}

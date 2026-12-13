// Offline stand-in for livekit-client, aliased in by nurse-queue.mjs. Just enough Room to accept, mute and leave a call.
// The page's latest Room is on window.__room so the test can fire Reconnecting / Reconnected like the SDK would.
export const RoomEvent = {TrackSubscribed: 'trackSubscribed', TrackUnsubscribed: 'trackUnsubscribed', Reconnecting: 'reconnecting',
  Reconnected: 'reconnected', Disconnected: 'disconnected'}
export const Track = {Kind: {Audio: 'audio', Video: 'video'}}
export class Room {
  constructor() {
    this.handlers = {}
    this.localParticipant = {isMicrophoneEnabled: false, setMicrophoneEnabled: async on => { this.localParticipant.isMicrophoneEnabled = on }}
    window.__room = this
  }
  on(event, handler) { (this.handlers[event] ??= []).push(handler); return this }
  emit(event) { (this.handlers[event] ?? []).forEach(handler => handler()) }
  async connect() {}
  async startAudio() {}
  async disconnect() { this.emit(RoomEvent.Disconnected) }
}

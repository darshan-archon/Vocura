// Only the LiveKit boundary is mocked. Exercise the actual patient page and its tap-to-talk path.
export const RoomEvent = new Proxy({}, {get: (_, name) => name})
export const Track = {Kind: {Audio: 'audio'}, Source: {Microphone: 'mic'}}
export class Room {
  constructor() {
    this.handlers = {}
    this.agent = {isAgent: true, identity: 'reception', attributes: {'vocura.ask': '1', 'lk.agent.state': 'speaking'}}
    this.remoteParticipants = new Map([['reception', this.agent]])
    this.localParticipant = {
      getTrackPublication() {}, audioTrackPublications: new Map(),
      setMicrophoneEnabled: async on => { this.localParticipant.isMicrophoneEnabled = on },
      publishData: async (data, {topic}) => window.sent.push([topic, new TextDecoder().decode(data)]),
    }
    window.sent = []
    window.room = this
  }
  on(event, handler) { (this.handlers[event] ??= new Set()).add(handler) }
  off(event, handler) { this.handlers[event]?.delete(handler) }
  once(event, handler) {
    const single = () => { this.off(event, single); handler() }
    this.on(event, single)
  }
  emit(event) { this.handlers[event]?.forEach(handler => handler()) }
  listen() {
    this.agent.attributes['lk.agent.state'] = 'listening'
    this.emit(RoomEvent.ParticipantAttributesChanged)
  }
  async connect() {}
  async startAudio() {}
  async disconnect() { this.emit(RoomEvent.Disconnected) }
}

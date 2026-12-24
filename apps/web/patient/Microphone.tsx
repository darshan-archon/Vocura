import {useEffect, useRef, useState} from 'react'
import {Room, Track} from 'livekit-client'
import {Icon} from '../ui/Icons'

// Microphone picker and input level for the patient's call bar. The level comes from the published track through an
// analyser; six and a half seconds of silence raises a hint, since a muted headset is the commonest failed call.
export default function Microphone({room, hindi, listening}: {room: Room, hindi: boolean, listening: boolean}) {
  const currentTrack = () => room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track?.mediaStreamTrack
  const [track, setTrack] = useState(currentTrack)
  const [inputs, setInputs] = useState<MediaDeviceInfo[]>([])
  const [switching, setSwitching] = useState(false)
  const [error, setError] = useState('')
  const [silent, setSilent] = useState(false)
  const [open, setOpen] = useState(false)
  const meter = useRef<HTMLSpanElement>(null)
  const wrap = useRef<HTMLDivElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let active = true
    async function refresh() {
      try {
        const devices = await navigator.mediaDevices.enumerateDevices()
        if (active) setInputs(devices.filter(device => device.kind === 'audioinput' && device.deviceId))
      } catch { /* the published microphone still works */ }
    }
    void refresh()
    navigator.mediaDevices.addEventListener('devicechange', refresh)
    return () => { active = false; navigator.mediaDevices.removeEventListener('devicechange', refresh) }
  }, [])

  useEffect(() => {
    setSilent(false)
    if (!track || !window.AudioContext) return
    const audio = new AudioContext()
    const source = audio.createMediaStreamSource(new MediaStream([track]))
    const analyser = audio.createAnalyser()
    analyser.fftSize = 1024
    source.connect(analyser)
    void audio.resume().catch(() => {})
    const samples = new Float32Array(analyser.fftSize)
    let lastSound = Date.now()
    const timer = window.setInterval(() => {
      if (audio.state !== 'running') return
      analyser.getFloatTimeDomainData(samples)
      let sum = 0
      for (const sample of samples) sum += sample * sample
      const rms = Math.sqrt(sum / samples.length)
      if (rms > 0.003) lastSound = Date.now()
      const level = Math.max(0, Math.min(1, (20 * Math.log10(Math.max(rms, 0.0001)) + 60) / 60))
      meter.current?.style.setProperty('--mic', level.toFixed(2))
      setSilent(Date.now() - lastSound > 6500)
    }, 100)
    return () => {
      window.clearInterval(timer)
      source.disconnect()
      analyser.disconnect()
      void audio.close().catch(() => {})
    }
  }, [track])

  useEffect(() => {
    if (!open) return
    const close = (event: PointerEvent) => { if (!wrap.current?.contains(event.target as Node)) setOpen(false) }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])

  async function select(deviceId: string) {
    setSwitching(true)
    setError('')
    try {
      if (!await room.switchActiveDevice('audioinput', deviceId)) throw new Error()
    } catch {
      setError(hindi ? 'माइक्रोफ़ोन नहीं बदल सका। देखें कि डिवाइस जुड़ा है।' : 'Could not switch microphones. Check that the device is connected.')
    } finally {
      setTrack(currentTrack())
      setSwitching(false)
    }
  }
  const selected = track?.getSettings().deviceId
  return <div className="mic" ref={wrap} onKeyDown={event => { if (event.key === 'Escape' && open) { setOpen(false); toggle.current?.focus() } }}>
    <button ref={toggle} type="button" className={'mic-btn' + (silent ? ' silent' : '')} aria-expanded={open} aria-controls="mic-pop"
      aria-label={(hindi ? 'माइक्रोफ़ोन सेटिंग' : 'Microphone settings') + (silent ? (hindi ? ' (आवाज़ नहीं आ रही)' : ' (hearing silence)') : '')}
      onClick={() => setOpen(value => !value)}>
      <Icon name="mic"/><span className="mic-meter" ref={meter} aria-hidden="true"><i/><i/><i/><i/><i/></span>
    </button>
    <div role="status">{silent && listening && !open && <p className="mic-tip">{hindi ? 'आवाज़ नहीं आ रही। माइक म्यूट तो नहीं?' : 'We can’t hear you. Is the mic muted?'}</p>}</div>
    {open && <div className="mic-pop" id="mic-pop">
      <label className="field"><span>{hindi ? 'माइक्रोफ़ोन इनपुट' : 'Microphone input'}</span>
        <select value={selected ?? ''} disabled={switching || !inputs.length} onChange={event => void select(event.target.value)}>
          {!inputs.some(input => input.deviceId === selected) && <option value="">{track?.label || (hindi ? 'मौजूदा माइक्रोफ़ोन' : 'Current microphone')}</option>}
          {inputs.map((input, index) => <option value={input.deviceId} key={input.deviceId}>{input.label || 'Microphone ' + (index + 1)}</option>)}
        </select></label>
      {silent && <p className="notice warn">{hindi ? 'कुछ बोलें और स्तर देखें। न हिले तो म्यूट जाँचें या दूसरा माइक चुनें।' : 'Say something and watch the bars. If they stay flat, check mute or pick another microphone.'}</p>}
      {error && <p className="notice bad" role="alert">{error}</p>}
    </div>}
  </div>
}

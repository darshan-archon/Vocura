import {useEffect, useState} from 'react'
import {Room, Track} from 'livekit-client'
import {Icon} from './Icons'

export default function MicrophoneInput({room}: {room: Room}) {
  const currentTrack = () => room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track?.mediaStreamTrack
  const [track, setTrack] = useState(currentTrack)
  const [inputs, setInputs] = useState<MediaDeviceInfo[]>([])
  const [switching, setSwitching] = useState(false)
  const [error, setError] = useState('')
  const [level, setLevel] = useState<number | null>(null)
  const [silent, setSilent] = useState(false)

  useEffect(() => {
    let active = true
    async function refresh() {
      try {
        const devices = await navigator.mediaDevices.enumerateDevices()
        if (active) setInputs(devices.filter(device => device.kind === 'audioinput' && device.deviceId))
      } catch { /* The published microphone can still be used. */ }
    }
    void refresh()
    navigator.mediaDevices.addEventListener('devicechange', refresh)
    return () => {
      active = false
      navigator.mediaDevices.removeEventListener('devicechange', refresh)
    }
  }, [])

  useEffect(() => {
    setLevel(null)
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
      setLevel(Math.max(0, Math.min(1, (20 * Math.log10(Math.max(rms, 0.0001)) + 60) / 60)))
      setSilent(Date.now() - lastSound > 6500)
    }, 120)
    return () => {
      window.clearInterval(timer)
      source.disconnect()
      analyser.disconnect()
      void audio.close().catch(() => {})
    }
  }, [track])

  async function selectInput(deviceId: string) {
    setSwitching(true)
    setError('')
    try {
      if (!await room.switchActiveDevice('audioinput', deviceId)) throw new Error()
    } catch {
      setError('Could not switch microphones. Check that the device is connected.')
    } finally {
      setTrack(currentTrack())
      setSwitching(false)
    }
  }

  const selected = track?.getSettings().deviceId
  return <MicrophoneView inputs={inputs} selected={selected} trackLabel={track?.label} switching={switching}
    level={level} silent={silent} error={error} onSelect={deviceId => void selectInput(deviceId)}/>
}

// Presentation only. On desktop the selector, level and warnings sit inline in the call bar. At 600px or narrower the
// selector moves behind a mic button (popover above the bar) so the bar stays one row; the level meter stays in the
// bar, and a silence warning shows as a badge on the button plus a notice above the bar even while the popover is closed.
export function MicrophoneView({inputs, selected, trackLabel, switching, level, silent, error, onSelect}: {
  inputs: MediaDeviceInfo[], selected?: string, trackLabel?: string, switching: boolean,
  level: number | null, silent: boolean, error: string, onSelect: (deviceId: string) => void}) {
  const [open, setOpen] = useState(false)
  return <div className={'mic-input' + (open ? ' open' : '')} onKeyDown={event => { if (event.key === 'Escape') setOpen(false) }}>
    <button type="button" className="icon-btn mic-toggle" aria-expanded={open} aria-controls="mic-float"
      aria-label={silent ? 'Microphone settings (hearing silence)' : 'Microphone settings'} onClick={() => setOpen(value => !value)}>
      <Icon name="mic"/>{silent && <span className="mic-badge" aria-hidden="true"></span>}
    </button>
    <div className="mic-float" id="mic-float">
      <div className="mic-pop">
        {inputs.length > 0 && <label className="mic-pick"><Icon name="mic"/><span className="sr">Microphone input</span><select value={selected ?? ''} disabled={switching}
          onChange={event => onSelect(event.target.value)}>
          {!inputs.some(input => input.deviceId === selected) && <option value="">{trackLabel || 'Current microphone'}</option>}
          {inputs.map((input, index) => <option value={input.deviceId} key={input.deviceId}>{input.label || 'Microphone ' + (index + 1)}</option>)}
        </select></label>}
      </div>
      {silent && <p className="mic-note" role="status">Hearing silence. Speak and watch the input level. If it stays flat, check mute or select another microphone.</p>}
      {error && <p className="mic-note error" role="alert">{error}</p>}
    </div>
    {level !== null && <label className="mic-level"><span className="sr">Input level</span><meter min={0} max={1} value={level}/></label>}
  </div>
}

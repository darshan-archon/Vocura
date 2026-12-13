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
  return <div className="mic-input">
    {inputs.length > 0 && <label className="mic-pick"><Icon name="mic"/><span className="sr">Microphone input</span><select value={selected ?? ''} disabled={switching}
      onChange={event => void selectInput(event.target.value)}>
      {!inputs.some(input => input.deviceId === selected) && <option value="">{track?.label || 'Current microphone'}</option>}
      {inputs.map((input, index) => <option value={input.deviceId} key={input.deviceId}>{input.label || 'Microphone ' + (index + 1)}</option>)}
    </select></label>}
    {level !== null && <label className="mic-level"><span className="sr">Input level</span><meter min={0} max={1} value={level}/></label>}
    {silent && <p className="mic-note" role="status">Hearing silence. Speak and watch the input level. If it stays flat, check mute or select another microphone.</p>}
    {error && <p className="mic-note error" role="alert">{error}</p>}
  </div>
}

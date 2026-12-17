import {useEffect, useRef, useState} from 'react'
import type {Room} from 'livekit-client'

type Props = {
  access: {call: string, secret: string}
  room: Room
  hi: boolean
  queued: boolean
  transfer: string
  attempt?: string
  activity: string
  onLine: (id: string, who: string, text: string) => void
  onCallback: (message: string) => void
}

// No second conversation: typed and spoken turns are attached to the same admission.
export default function Assistance({access, room, hi, queued, transfer, attempt, activity, onLine, onCallback}: Props) {
  const [muted, setMuted] = useState(!room.localParticipant.isMicrophoneEnabled)
  const [typing, setTyping] = useState(muted)
  const [value, setValue] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [quiet, setQuiet] = useState(false)
  const [callback, setCallback] = useState(false)
  const retry = useRef<{id:string, text:string} | null>(null)
  const alive = useRef(true)
  useEffect(() => {alive.current = true; return () => {alive.current = false}}, [])
  useEffect(() => {
    setQuiet(false)
    if (queued || transfer || typing || busy) return
    const timer = setTimeout(() => setQuiet(true), 18000)
    return () => clearTimeout(timer)
  }, [activity, queued, transfer, typing, busy])
  const label = (en:string, hindi:string) => hi ? hindi : en
  async function send(path:string, fields:Record<string, unknown>) {
    const res = await fetch('/api/calls/' + access.call + '/' + path, {
      method:'POST', headers:{'Content-Type':'application/json'}, signal:AbortSignal.timeout(20000),
      body: JSON.stringify({secret:access.secret, ...fields})
    })
    if (!res.ok) throw Error()
    return res.json()
  }
  const uncertain = label('Could not confirm. Check the call status or ask staff before repeating a request.',
    'पुष्टि नहीं हुई। दोहराने से पहले स्थिति जाँचें या स्टाफ से पूछें।')
  async function help(action:'staff'|'urgent'|'audio_failed') {
    // Assistance stays available even if a typed turn or the speech provider is stalled.
    try {
      const result = await send(queued ? 'urgent' : 'assist', {action,attempt})
      setNotice(result.message || label('Staff request recorded. Follow the status above.', 'स्टाफ का अनुरोध दर्ज हुआ। स्थिति ऊपर देखें।'))
    } catch { setNotice(uncertain) }
  }
  async function mic(enable:boolean) {
    try {
      await room.localParticipant.setMicrophoneEnabled(enable)
      setMuted(!room.localParticipant.isMicrophoneEnabled)
      setNotice('')
    } catch { setNotice(label('Microphone unavailable. You can type here.', 'माइक उपलब्ध नहीं है। यहाँ लिखें।')); setTyping(true) }
  }
  async function submit() {
    const text = value.trim()
    if (!text || busy) return
    setBusy(true); setNotice('')
    try {
      if (queued) {
        const result = await send('callback',{phone:text})
        if (alive.current) onCallback(result.message)
        return
      }
      const id = retry.current?.text === text ? retry.current.id : crypto.randomUUID()
      if (retry.current?.id !== id) onLine(id, 'you', text)
      retry.current = {id,text}
      const result = await send('text',{turn_id:id,text})
      if (!alive.current) return
      if (result.reply) onLine(id + '-reply','reception',result.reply)
      else setNotice(label('Message recorded on this call. Staff may not have read it yet.', 'संदेश दर्ज हुआ। स्टाफ ने अभी तक इसे पढ़ा नहीं होगा।'))
      retry.current = null
      setValue('')
    } catch { setNotice(uncertain) }
    finally { setBusy(false) }
  }
  return <div className="assistance">
    {quiet && <p role="status">{label('Still there? You can type or reach staff if speaking is difficult.', 'क्या आप लाइन पर हैं? आप लिख सकते हैं या स्टाफ को बुला सकते हैं।')}</p>}
    <div className="assist-actions">
      {!queued && <>
        <button className="btn sm" onClick={() => void mic(muted)}>{muted ? label('Turn mic on','माइक चालू करें') : label('Mute','म्यूट करें')}</button>
        <button className="btn sm" aria-expanded={typing} onClick={() => setTyping(!typing)}><span>{label('Type instead','लिखें')}</span></button>
        {!transfer && <button className="btn sm" onClick={() => void help('staff')}>{label('Ask for staff','स्टाफ बुलाएँ')}</button>}
        {attempt && <button className="btn sm" onClick={() => void help('audio_failed')}>{label('I can’t hear staff','स्टाफ की आवाज़ नहीं आ रही')}</button>}
      </>}
      {queued && <button className="btn sm" aria-expanded={callback} onClick={() => setCallback(!callback)}>{label('Request a call back','वापस कॉल करें')}</button>}
      <button className="btn sm help-urgent" onClick={() => void help('urgent')}>{label('Urgent help','तुरंत मदद')}</button>
    </div>
    {(queued ? callback : typing) && <form onSubmit={e => {e.preventDefault(); void submit()}}>
      <label className="field"><span>{queued ? label('Leave this queue and receive a call at','कतार छोड़कर इस नंबर पर कॉल पाएँ') : label('Type a message on this call','इसी कॉल पर संदेश लिखें')}</span>
        <input autoComplete="off" type={queued ? 'tel' : 'text'} inputMode={queued ? 'tel' : 'text'} maxLength={queued ? 20 : 1000}
          disabled={busy} value={value} onChange={e => setValue(e.target.value)} required/></label>
      <button className="btn primary" disabled={busy || !value.trim()}>{busy ? '…' : label('Send','भेजें')}</button>
    </form>}
    {notice && <p role="status">{notice}</p>}
  </div>
}

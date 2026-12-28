import {Icon, type IconName} from '../ui/Icons'
import {useEffect, useRef, useState} from 'react'
import {createPortal} from 'react-dom'
import type {Room} from 'livekit-client'
import type {Progress} from './VisitSlip'

type Props = {
  access: {call: string, secret: string}
  room: Room
  controls?: HTMLElement | null  // where the call buttons go: beside the End button
  hi: boolean
  queued: boolean
  transfer: string
  attempt?: string
  verificationPaused?: boolean
  correction?: {id: string, mode: "withdraw" | "review" | "noted"}
  picker?: HTMLElement | null
  onFinished?: () => void
  selection?: Progress["selection"]
  activity: string
  onLine: (id: string, who: string, text: string) => void
  onUrgent: (room: Room, message: string) => void
  onCallback: (message: string) => void
  onMuted: (muted: boolean) => void
}

// No second conversation: typed and spoken turns are attached to the same admission.
export default function Assistance({access, room, controls, picker, onFinished, hi, queued, transfer, attempt, verificationPaused, correction, activity, selection, onLine, onCallback, onUrgent, onMuted}: Props) {
  const [muted, setMuted] = useState(!room.localParticipant.isMicrophoneEnabled)
  const [value, setValue] = useState('')
  const typing = value !== ''
  useEffect(() => onMuted(muted), [muted])
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [quiet, setQuiet] = useState(false)
  const [callback, setCallback] = useState(false)
  const urgentPending = useRef(false)
  const retry = useRef<{id:string, text:string, displayed_turn?:string} | null>(null)
  const displayed = useRef<{call:string, turn:string} | null>(null)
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
      method:'POST', headers:{'Content-Type':'application/json'}, signal:AbortSignal.timeout(fields.action === 'urgent' ? 3500 : 20000),
      body: JSON.stringify({secret:access.secret, ...fields})
    })
    if (!res.ok) throw Error()
    return res.json()
  }
  const uncertain = label('Could not confirm. Check the call status or ask staff before repeating a request.',
    'पुष्टि नहीं हुई। दोहराने से पहले स्थिति जाँचें या स्टाफ से पूछें।')
  const emergency = label('If this is an emergency, call 112 now.', 'आपातकाल हो तो अभी 112 डायल करें।')
  async function help(action:'staff'|'urgent'|'audio_failed') {
    // Keep urgent feedback separate from ordinary replies, across queue admission.
    const urgent = action === 'urgent'
    if (urgent) {
      if (urgentPending.current) return
      urgentPending.current = true
      onUrgent(room, emergency + ' ' + label('Sending urgent request…', 'ज़रूरी अनुरोध भेज रहे हैं…'))
    }
    try {
      setNotice('')
      const result = await send(queued ? 'urgent' : 'assist', {action,attempt})
      const recorded = queued
        ? !result?.ended && typeof result?.message === 'string' && result.message.trim() &&
          ((result.waiting === true && !result.admitted && Number.isInteger(result.position) && result.position > 0) ||
           (result.admitted === true && !result.waiting && typeof result.token === 'string' && result.token.trim()))
        : (!urgent || result?.urgentRecorded === true) && typeof result?.attempt === 'string' && result.attempt.trim() &&
          ['requested','fallback','accepted','checking_audio','connected','connection_lost'].includes(result.phase)
      if (!recorded) throw Error()
      if (urgent) {
        onUrgent(room, emergency + ' ' + label('Urgent request recorded. Check staff status above.',
          'ज़रूरी अनुरोध दर्ज हुआ। ऊपर स्टाफ की स्थिति देखें।'))
      } else {
        setNotice(label('Staff request recorded. Follow the status above.', 'स्टाफ का अनुरोध दर्ज हुआ। स्थिति ऊपर देखें।'))
      }
    } catch {
      if (urgent) onUrgent(room, emergency + ' ' + label('Urgent request unconfirmed. Contact the hospital directly.',
        'ज़रूरी अनुरोध की पुष्टि नहीं हुई। सीधे अस्पताल से संपर्क करें।'))
      else setNotice(uncertain)
    } finally {
      if (urgent) urgentPending.current = false
    }
  }
  const [correcting, setCorrecting] = useState(false)
  async function correct() {
    if (!correction || correcting) return
    setCorrecting(true)
    try {
      const result = await send('assist', {action: 'correct', attempt: correction.id})
      if (result?.correction === 'resumed') {
        setNotice(label('Staff request withdrawn. You can carry on with reception.',
          'स्टाफ का अनुरोध वापस लिया गया। आप रिसेप्शन से बात जारी रख सकते हैं।'))
      } else if (result?.correction === 'review') {
        setNotice('')
      } else throw Error()
    } catch {
      setNotice(label('The request may have changed. Check the staff status above.',
        'अनुरोध बदल सकता है। ऊपर स्टाफ की स्थिति देखें।'))
    } finally {
      setCorrecting(false)
    }
  }
  async function mic(enable:boolean) {
    try {
      await room.localParticipant.setMicrophoneEnabled(enable)
      setMuted(!room.localParticipant.isMicrophoneEnabled)
      setNotice('')
    } catch { setNotice(label('Microphone unavailable. You can type here.', 'माइक उपलब्ध नहीं है। यहाँ लिखें।')) }
  }
  async function submit(choice?: string) {
    const text = choice ?? value.trim()
    if (!text || busy) return
    setBusy(true); setNotice('')
    try {
      if (queued) {
        const result = await send('callback',{phone:text})
        if (!Number.isInteger(result?.callback) || result.callback <= 0 ||
            typeof result.message !== 'string' || !result.message.trim()) throw Error()
        if (alive.current) onCallback(result.message)
        return
      }
      const id = retry.current?.text === text ? retry.current.id : crypto.randomUUID()
      if (retry.current?.id !== id) onLine(id, 'you', text)
      const displayed_turn = retry.current?.id === id ? retry.current.displayed_turn
        : displayed.current?.call === access.call ? displayed.current.turn : undefined
      retry.current = {id,text,displayed_turn}
      const result = await send('text',{turn_id:id,text,displayed_turn})
      if (!alive.current) return
      if (typeof result?.reply !== 'string') throw Error()
      if (result.triage === true) onUrgent(room, emergency + ' ' + label('Urgent request recorded.', 'ज़रूरी अनुरोध दर्ज हुआ।'))
      if (result.reply) onLine(id + '-reply','reception',result.reply)
      else setNotice(label('Message recorded on this call. Staff may not have read it yet.', 'संदेश दर्ज हुआ। स्टाफ ने अभी तक इसे पढ़ा नहीं होगा।'))
      if (result.ended === true) onFinished?.()
      displayed.current = result.reply ? {call:access.call, turn:id} : null
      retry.current = null
      if (!choice) setValue('')
    } catch { setNotice(uncertain) }
    finally { setBusy(false) }
  }
  const round = (icon: IconName, text: string, press: () => void, more: {className?: string, pressed?: boolean, expanded?: boolean} = {}) =>
    <button type="button" className={'btn round ' + (more.className ?? '')} aria-pressed={more.pressed} aria-expanded={more.expanded} onClick={press}>
      <span><Icon name={icon}/></span>{text}</button>
  const actions = <div className="assist-actions">
    {queued ? round('phone', label('Call me back instead','मुझे वापस कॉल करें'), () => setCallback(!callback), {expanded: callback}) : <>
      {round(muted ? 'micoff' : 'mic', muted ? label('Unmute','माइक चालू करें') : label('Mute','म्यूट करें'), () => void mic(muted), {pressed: muted, className: muted ? 'is-muted' : ''})}
      {!transfer && round('person', label('Get a person','किसी व्यक्ति को बुलाएँ'), () => void help('staff'))}
      {attempt && round('ear', label('I can’t hear staff','स्टाफ की आवाज़ नहीं आ रही'), () => void help('audio_failed'))}
    </>}
    {round('alert', label('It’s urgent','ज़रूरी है'), () => void help('urgent'), {className: 'help-urgent'})}
  </div>
  const paused = verificationPaused && !transfer && !queued ? label('Verification paused. You can still ask questions or check times.',
    'पहचान की जाँच रुकी है। आप अब भी सवाल पूछ सकते हैं या समय देख सकते हैं।') : ''
  const noted = correction?.mode === 'noted' && transfer && !queued ? label('Correction recorded. Staff will still need to check on you. You can ask general questions while waiting.',
    'सुधार दर्ज हुआ। स्टाफ को अभी भी आपसे बात करनी होगी। इस बीच आप सामान्य सवाल पूछ सकते हैं।') : ''
  const still = quiet ? label('Still there? If speaking is hard, you can type or ask for a person.', 'क्या आप लाइन पर हैं? बोलना मुश्किल हो तो लिखें या किसी को बुलाएँ।') : ''
  return <div className="assistance">
    <div className="sr" role="status" aria-atomic="false">{[paused, noted, still, notice].map((text, i) => <p key={i}>{text}</p>)}</div>
    {paused && <div className="assist-recovery">
      <p>{paused}</p>
      <button type="button" className="btn sm" disabled={busy || Boolean(value.trim())}
        onClick={() => void submit(label('Resume booking', 'बुकिंग जारी रखें'))}>
        <Icon name="back"/>{label('Resume verification', 'पहचान की जाँच जारी रखें')}
      </button>
    </div>}
    {correction && transfer && !queued && <div className="assist-recovery">
      {noted ? <p>{noted}</p>
        : <>
          <button type="button" disabled={correcting} className="btn sm" onClick={() => void correct()}>
            <Icon name="back"/>{correction.mode === 'withdraw'
              ? label('I don’t need staff any more', 'अब मुझे स्टाफ की ज़रूरत नहीं')
              : label('That was a misunderstanding', 'यह गलतफ़हमी थी')}
          </button>
          {correction.mode === 'review' && <p>{label('This tells staff about the mistake and keeps your request open.',
            'इससे स्टाफ को जानकारी मिलेगी। अनुरोध खुला रहेगा।')}</p>}
        </>}
    </div>}
    {still && <p>{still}</p>}
    {controls ? createPortal(actions, controls) : actions}
    {!queued && !transfer && !verificationPaused && selection && selection.names.length > 0 && createPortal(<section className="choice-strip" aria-live="polite">
      <p>{selection.kind === 'doctor' ? label('Choose a doctor', 'डॉक्टर चुनें') : label('Choose a department', 'विभाग चुनें')}</p>
      <div className="assist-actions">
        {selection.names.map((name, index) => <button type="button" key={name} className="btn sm"
          disabled={busy || Boolean(value.trim())} onClick={() => void submit(name)}>{selection.labels?.[index] ?? name}</button>)}
        {selection.kind === 'doctor' && <button type="button" className="btn sm" disabled={busy || Boolean(value.trim())}
          onClick={() => void submit(label('earliest', 'सबसे पहले'))}>{label('Earliest available', 'सबसे पहले उपलब्ध')}</button>}
      </div>
    </section>, picker ?? controls ?? document.body)}
    {(!queued || callback) && <form onSubmit={e => {e.preventDefault(); void submit()}}>
      <label className="field"><span>{queued ? label('Leave the queue and get a call on this number','कतार छोड़कर इस नंबर पर कॉल पाएँ') : label('Or type here','या यहाँ लिखें')}</span>
        <input autoComplete="off" type={queued ? 'tel' : 'text'} inputMode={queued ? 'tel' : 'text'} maxLength={queued ? 20 : 1000}
          disabled={busy} value={value} onChange={e => setValue(e.target.value)} required/></label>
      <button className="btn primary" disabled={busy || !value.trim()}><Icon name="send"/>{busy ? label('Sending…','भेज रहे हैं…') : queued ? label('Call me','कॉल करें') : label('Send','भेजें')}</button>
    </form>}
    {notice && <p>{notice}</p>}
  </div>
}

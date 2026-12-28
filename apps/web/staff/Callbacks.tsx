import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {saidWhen, when as at} from '../lib/time'
import {act} from './poll'
import {personName} from '../lib/auth'
import {Lang, Person} from './parts'
import {useLive, type Caller} from './data'

// Callers who would rather be called back than wait in line (a phone caller presses 1, a browser caller asks on the
// waiting page). One owner each; a try that does not reach them is counted and the next try comes due later. The number
// is shown with its middle hidden; the Call link dials it from the desk phone. Where WhatsApp is set up, staff write to them
// first: the message asks whether to call, and the answer shows here.
export type CallbackRequest = {id: number, call: string | null, source: string, phone: string | null, language: string, reason: string, urgent: boolean,
  state: 'queued' | 'assigned' | 'attempted', owner: string | null, attempts: number, nextAttemptAt: string | null, createdAt: string,
  due: boolean | null, patient?: Caller, canMessage?: boolean,
  trail?: {at: string, action: string, result: string | null, note: string | null}[]}

const masked = (phone: string | null) => phone && phone.length >= 10 ? phone.slice(-10, -8) + '•• ••' + phone.slice(-2) : 'Number hidden'
const ANSWERS: Record<string, string> = {call_me: 'Wants you to call now', will_call: 'Will call reception', fine: 'Says they are fine now'}
const RESULTS: [string, string][] = [['reached', 'Reached them'], ['no_answer', 'No answer'], ['wrong_number', 'Wrong number']]

export const takenByOther = (item: {owner: string | null}, me: string) => item.owner !== null && item.owner !== me

// One list per place on the home page: the urgent ones there, the rest here. What a colleague has taken needs nobody else,
// so it is folded away.
export default function Callbacks({list, urgent, refresh}: {list: CallbackRequest[] | null, urgent: boolean, refresh: () => void}) {
  const {user} = useLive()
  const all = (list ?? []).filter(item => item.urgent === urgent)
  if (!all.length) return null
  const taken = all.filter(item => takenByOther(item, user.username))
  const open = all.filter(item => !taken.includes(item))
  return <section className="need-group" aria-label={urgent ? 'Urgent patients to call back' : 'Patients to call back'}>
    <h3>{all.some(item => item.phone) ? 'Get back to them' : 'Messages from callers'}</h3>
    {open.length > 0 && <ul className="cb-list">{open.map(item => <CallbackRow key={item.id} item={item} done={refresh}/>)}</ul>}
    {taken.length > 0 && <details className="older"><summary>{taken.length} taken by a colleague</summary>
      <ul>{taken.map(item => <CallbackRow key={item.id} item={item} done={refresh}/>)}</ul></details>}
  </section>
}

function CallbackRow({item, done}: {item: CallbackRequest, done: () => void}) {
  const {user, setTimeline} = useLive()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const mine = item.owner === user.username
  async function run(path: string, body: unknown = {}) {
    setBusy(true); setError('')
    try { await act('/api/staff/callbacks/' + item.id + '/' + path, body); done() }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const trail = item.trail ?? []
  const message = trail.filter(e => e.action === 'messaged').at(-1)
  const sent = message?.result === 'sent'
  const answers = trail.filter(e => e.action === 'answered').slice(-3)
  const writable = Boolean(item.canMessage && item.phone && (!item.owner || mine))
  const when = item.attempts && item.nextAttemptAt && !item.due ? 'Try again ' + saidWhen(item.nextAttemptAt) : 'Asked ' + saidWhen(item.createdAt)
  return <li className={'cb' + (item.urgent ? ' is-urgent' : '') + (item.due ? ' is-due' : '')}>
    <div className="cb-top">
      {item.patient && <Person who={item.patient}/>}
      {item.phone ? <b className="num">{masked(item.phone)}</b> : <b>Message, no call needed</b>}
      <Lang code={item.language}/>
    </div>
    <p className="cb-why">{(item.source === 'handoff' && item.reason ? `“${item.reason}”` : item.reason) || (item.source === 'queue' ? 'Asked for a call back while waiting in line' : 'Call back')}</p>
    <p className="cb-meta">{when}{item.attempts ? `, tried ${item.attempts} of 3` : ''}{item.owner && !mine ? `, ${personName(item.owner)} has it` : ''}</p>
    {answers.length > 0 ? <ul className="cb-answer" aria-label="Their answer on WhatsApp">{answers.map(e => <li key={e.at}>
        <Icon name="text"/><span><b>{e.result === 'wrote' ? `“${e.note}”` : ANSWERS[e.result ?? ''] ?? 'Answered'}</b> <small className="num">{at(e.at)}</small></span></li>)}</ul>
      : sent ? <p className="cb-sent" role="status"><Icon name="check"/>WhatsApp sent {saidWhen(message!.at)}. Their answer will show here.</p>
      : message && <p className="why" role="status"><Icon name="alert"/>WhatsApp not sent. {message.note}.</p>}
    <div className="cb-acts">
      {writable && !sent && <button className="btn sm primary" disabled={busy} onClick={() => void run('message')}><Icon name="send"/>{busy ? 'Sending…' : 'Message on WhatsApp'}</button>}
      {!item.phone ? <button className="btn sm" disabled={busy} onClick={() => void run('attempts', {result: 'read', note: ''})}><Icon name="check"/>Mark as read</button>
        : !item.owner ? !item.canMessage && <button className="btn sm" disabled={busy} onClick={() => void run('claim')}><Icon name="phone"/>I'll call back</button>
        : mine ? <>
          {item.phone && <a className={'btn sm' + (item.canMessage && !answers.length ? '' : ' primary')} href={'tel:+91' + item.phone.slice(-10)}><Icon name="phone"/>Call</a>}
          {RESULTS.map(([result, label]) => <button key={result} className="btn sm quiet" disabled={busy} onClick={() => void run('attempts', {result, note: ''})}>{label}</button>)}
        </> : null}
      {item.call && <button className="linkish" onClick={() => setTimeline(item.call!)}>Read the call</button>}
    </div>
    {error && <p className="why" role="alert"><Icon name="alert"/>{error}</p>}
  </li>
}

import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {shiftDay, slotDate, slotDay, slotFull, slotTime, todayIST, wallTime, when} from '../lib/time'
import {personName} from '../lib/auth'
import {act} from './poll'
import {Empty, Lang, Panel, Person} from './parts'
import {useLive} from './data'
import type {Desk} from './Console'

// After a visit WhatsApp asks each patient we know there how they feel. Whoever feels worse, has a problem or wants a person
// comes first here and on the home page; everyone else is one line. Staff read the patient's own words, never a diagnosis.
export type Checkin = {id: number, patient: number, name: string, mrn: string, phone: string, language: string, doctor: string, visitAt: string,
  state: 'waiting' | 'failed' | 'asked' | 'wrote' | 'better' | 'same' | 'worse' | 'urgent', needs: 'staff' | 'concern' | 'worse' | 'urgent' | null,
  said: {at: string, words: string}[], problem: string | null, dueAt: string, askedAt: string | null, answeredAt: string | null,
  bookedFor: string | null, kind?: 'feeling' | 'report' | 'return' | 'long-term' | 'vaccine', label?: string | null, careOn?: string | null, owner: string | null, closedAt: string | null, closedBy: string | null, attention: boolean}
export type Checkins = {items: Checkin[], ready: boolean}

const NEEDS = {urgent: 'May be an emergency', worse: 'Feels worse', concern: 'Still has a problem', staff: 'Wants to talk to staff'}
const STATE: Record<Checkin['state'], [string, string]> = {waiting: ['Not asked yet', ''], failed: ['Not sent', 'alert'], asked: ['No answer yet', 'wait'],
  wrote: ['Wrote to us', 'ai'], better: ['Feels better', 'live'], same: ['About the same', 'wait'], worse: ['Feels worse', 'alert'], urgent: ['May be an emergency', 'alert']}

// The other messages after a visit: what each is called, in a row and on a card.
const CARE = {report: 'Report ready', return: 'Come back', 'long-term': 'Check-up due', vaccine: 'Vaccination due'}
const cared = (item: Checkin) => item.kind && item.kind !== 'feeling' ? CARE[item.kind] : null
const reason = (item: Checkin) => item.kind === 'report' ? item.label + ', ' + item.doctor : item.label + ', ' + slotDay(item.careOn!) + ', ' + item.doctor

export const needing = (list: Checkins | null) => (list?.items ?? []).filter(item => item.attention)
export const pressing = (item: Checkin) => item.needs === 'urgent' || item.needs === 'worse'
const moment = (instant: string) => {
  const at = wallTime(instant), day = slotDate(at)
  return (day === todayIST() ? '' : day === shiftDay(todayIST(), 1) ? 'tomorrow, ' : slotDay(at) + ', ') + slotTime(at)
}

// The first tab of the Messages page.
export default function Followups({desk, list, error, refresh}: {desk: Desk, list: Checkins | null, error: string, refresh: () => void}) {
  const items = list?.items ?? []
  const needs = needing(list), rest = items.filter(item => !item.attention)
  const feeling = rest.filter(item => !cared(item)), care = rest.filter(cared)
  const count = (states: Checkin['state'][]) => feeling.filter(item => states.includes(item.state)).length
  const asked = count(['asked']), better = count(['better']), waiting = count(['waiting'])
  return <div className="followups">
    {error && <p className="notice warn" role="status"><Icon name="refresh"/>{error}</p>}
    {!list ? !error && <p className="muted" role="status">Loading follow-ups…</p>
      : !list.ready && !items.length ? <Empty icon="send" title="WhatsApp is not set up here">Once it is, patients hear from us after a visit.</Empty>
      : !items.length ? <Empty icon="check" title="No follow-ups yet">When a visit is marked as seen, its patient shows up here.</Empty>
      : <>
        <ul className="daysum" aria-label="The last seven days">
          <li className={needs.length ? 's-missed' : 's-seen'}><b className="num">{needs.length}</b> {needs.length === 1 ? 'needs' : 'need'} you</li>
          <li className={asked ? 's-waiting' : ''}><b className="num">{asked}</b> not answered yet</li>
          <li className="s-seen"><b className="num">{better}</b> {better === 1 ? 'feels' : 'feel'} better</li>
          {waiting > 0 && <li><b className="num">{waiting}</b> to be asked</li>}
        </ul>
        {needs.length > 0 && <Panel title="Needs you"><CheckinCards items={needs} desk={desk} refresh={refresh}/></Panel>}
        {care.length > 0 && <Panel title="Reports and reminders" count={care.length}>
          <ul className="fu-list">{care.map(item => <Row key={item.id} item={item} desk={desk} refresh={refresh}/>)}</ul></Panel>}
        {feeling.length > 0 && <Panel title="How they feel" count={feeling.length}>
          <ul className="fu-list">{feeling.map(item => <Row key={item.id} item={item} desk={desk} refresh={refresh}/>)}</ul></Panel>}
      </>}
  </div>
}

function useAct(item: Checkin, refresh: () => void) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run(what: 'ask' | 'stop' | 'take' | 'done') {
    setBusy(true); setError('')
    try {
      const answer = await act<{why?: string | null}>('/api/staff/checkins/' + item.id + '/' + what, {})
      if (answer.why) setError(answer.why + '.')
      refresh()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return {busy, error, run}
}

const Name = ({item, desk}: {item: Checkin, desk: Desk}) =>
  <button className="rowlink" title={'Open ' + item.name + '’s record'} onClick={() => desk.open(item.patient)}><Person who={item}/></button>

// The patients who need a person, on this page and on the home page.
export function CheckinCards({items, desk, refresh}: {items: Checkin[], desk: Desk, refresh: () => void}) {
  return <ul className="cb-list">{items.map(item => <Card key={item.id} item={item} desk={desk} refresh={refresh}/>)}</ul>
}

function Card({item, desk, refresh}: {item: Checkin, desk: Desk, refresh: () => void}) {
  const {user} = useLive()
  const {busy, error, run} = useAct(item, refresh)
  const mine = item.owner === user.username
  const said = item.said.slice(-3)
  return <li className={'cb ' + (pressing(item) ? 'is-urgent' : 'is-due')}>
    <div className="cb-top"><Name item={item} desk={desk}/>
      <span className={'tag ' + (item.needs === 'urgent' ? 'urgent' : item.needs === 'worse' ? 'alert' : 'wait')}>{NEEDS[item.needs!]}</span><Lang code={item.language}/></div>
    {said.length > 0 && <ul className="cb-answer" aria-label="What they wrote">{said.map(line => <li key={line.at}>
      <Icon name="text"/><span><b>“{line.words}”</b> <small className="num">{when(line.at)}</small></span></li>)}</ul>}
    <p className="cb-meta">{cared(item) ? cared(item) + ': ' + reason(item) + '.' : 'Saw ' + item.doctor + ', ' + slotFull(item.visitAt) + '.'}{item.answeredAt ? ' Answered ' + moment(item.answeredAt) + '.' : ''}{item.state === 'better' ? ' Says they feel better.' : ''}</p>
    {item.bookedFor && <p className="cb-sent"><Icon name="cal"/>Booked with the doctor: {slotFull(item.bookedFor)}</p>}
    <div className="cb-acts">
      {!item.owner ? <button className="btn sm primary" disabled={busy} onClick={() => void run('take')}><Icon name="take"/>I’ll take this</button>
        : mine ? <><a className="btn sm primary" href={'tel:+91' + item.phone}><Icon name="phone"/>Call {item.phone}</a>
          <button className="btn sm" disabled={busy} onClick={() => void run('done')}><Icon name="check"/>Done</button></>
        : <p className="cb-meta">{personName(item.owner)} is looking after this</p>}
    </div>
    {error && <p className="why" role="alert"><Icon name="alert"/>{error}</p>}
  </li>
}

function Row({item, desk, refresh}: {item: Checkin, desk: Desk, refresh: () => void}) {
  const {busy, error, run} = useAct(item, refresh)
  const care = cared(item)
  const [label, tone] = !care ? STATE[item.state] : item.bookedFor ? ['Booked', 'live'] : item.state === 'asked' ? ['Sent', 'ai'] : item.state === 'waiting' ? ['Going out', ''] : STATE[item.state]
  const words = item.said.at(-1)?.words
  const open = item.state === 'waiting' || item.state === 'failed'
  const line = item.state === 'waiting' ? (care ? '' : 'WhatsApp asks them ') + moment(item.dueAt) : item.state === 'failed' ? item.problem + '.'
    : item.state === 'asked' ? (care ? '' : 'Asked ') + moment(item.askedAt!) : words ? '“' + words + '”' : 'Answered ' + moment(item.answeredAt ?? item.askedAt!)
  return <li>
    <div className="fu-who"><Name item={item} desk={desk}/><small>{care ? reason(item) : item.doctor + ', ' + slotFull(item.visitAt)}</small></div>
    <div className="fu-what">{care && <b className="fu-kind">{care}</b>}<span className={'tag ' + tone}>{label}</span><span>{line}</span>
      {item.bookedFor && <span className="fu-booked"><Icon name="cal"/>Coming back {slotFull(item.bookedFor)}</span>}
      {item.closedBy && item.needs && <span className="muted">{personName(item.closedBy)} looked after this</span>}
      {error && item.state !== 'failed' && <span className="why" role="alert">{error}</span>}</div>
    {open && <div className="fu-acts"><button className="btn sm primary" disabled={busy} onClick={() => void run('ask')}><Icon name="send"/>{busy ? 'Sending…' : item.state === 'failed' ? 'Try again' : care ? 'Send now' : 'Ask now'}</button>
      <button className="btn quiet sm" disabled={busy} onClick={() => void run('stop')}>{care ? 'Don’t send' : 'Don’t ask'}</button></div>}
  </li>
}

// On a patient's record: the doctor has seen them. What follows is said at once, and can be sent without waiting the few days.
// A visit on a later day can be marked only in the demo, and the button says so; a real hospital's system refuses it.
export function MarkSeen({visit, name, later, done}: {visit: number, name: string, later: boolean, done: () => void}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [checkin, setCheckin] = useState<number | null>()
  const [sent, setSent] = useState(false)
  async function run(work: () => Promise<void>) {
    setBusy(true); setError('')
    try { await work() } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const first = name.split(' ')[0]
  return <div className="mark-seen">
    {checkin === undefined ? <button className="btn sm" disabled={busy} onClick={() => void run(async () => {
        setCheckin((await act<{checkin: number | null}>('/api/staff/desk/visits/' + visit + '/seen', {})).checkin); done()
      })}><Icon name="check"/>{busy ? 'Saving…' : later ? 'Demo: mark as seen now' : 'Mark as seen'}</button>
      : sent ? <p role="status"><Icon name="check"/>WhatsApp has asked {first} how they feel. The answer shows in <a href="#messages?tab=followups">Follow-ups</a>.</p>
      : checkin ? <><p role="status"><Icon name="check"/>Seen. WhatsApp asks {first} how they feel in 3 days.</p>
        <button className="btn sm primary" disabled={busy} onClick={() => void run(async () => {
          const answer = await act<{sent: boolean, why: string | null}>('/api/staff/checkins/' + checkin + '/ask', {})
          if (answer.sent) setSent(true); else setError(answer.why + '.')
        })}><Icon name="send"/>{busy ? 'Sending…' : 'Ask now'}</button></>
      : <p role="status"><Icon name="check"/>Seen. {first} has no WhatsApp chat with us, so no check-in will go out.</p>}
    {error && <p className="why" role="alert"><Icon name="alert"/>{error}</p>}
  </div>
}

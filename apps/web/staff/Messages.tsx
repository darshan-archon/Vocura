import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotDate, slotFull, slotTime, stamp, todayIST} from '../lib/time'
import {act, usePoll} from './poll'
import {SMS_KIND, type Sms} from './hospital'
import {Empty, Lang, Note, Panel, Person} from './parts'
import {VisitDesk} from './desk'
import type {Desk} from './Console'

type Kind = 'reminder' | 'after-visit' | 'missed-visit'
type Message = {id: number, kind: Kind, reference: string, patient: number, name: string, mrn: string, language: string, visitAt: string,
  doctor: string, department: string, body: string, status: 'waiting' | 'sent' | 'skipped' | 'expired', dueAt?: string,
  decidedBy: string | null, decidedAt: string | null, problem: string | null}
type Rule = {kind: Kind, paused: boolean, changedBy: string | null, changedAt: string | null}

const KIND: Record<Kind, {title: string, when: string}> = {
  reminder: {title: 'Reminder', when: '24 hours before the visit, with the department\'s preparation and where to check in.'},
  'after-visit': {title: 'After the visit', when: 'When the doctor marks the visit seen. Says to call the hospital if they feel worse.'},
  'missed-visit': {title: 'Missed visit', when: 'When a visit is marked missed. Asks them to call for a new time.'},
}
const KINDS = Object.keys(KIND) as Kind[]
const RESULT: Record<string, [string, string]> = {sent: ['Sent', 'live'], skipped: ['Stopped', ''], expired: ['Not sent: visit changed', 'wait']}
const when = (at: string) => slotDate(at) === todayIST() ? 'Today, ' + slotTime(at) : slotFull(at)

type Tab = 'due' | 'sent'
export default function Messages({desk}: {desk: Desk}) {
  const [tab, setTab] = useState<Tab>('due')
  if (desk.link && !desk.link.connected) return <VisitDesk/>
  return <div className="view">
    <header className="view-head"><div><h1>Messages</h1>
      <p className="lede">Reminders and after-visit messages go out on their own. They only say what to bring, where to go and when to call; never anything about medicines or treatment.</p></div></header>
    <div className="split wide-left msgs">
      <div className="col">
        <div className="tabs" role="tablist" aria-label="Messages">
          {([['due', 'Going out'], ['sent', 'Sent this week']] as [Tab, string][]).map(([id, label]) =>
            <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)}>{label}</button>)}
        </div>
        {tab === 'due' ? <Due/> : <Sent/>}
      </div>
      <div className="col"><Kinds/></div>
    </div>
  </div>
}

function Due() {
  const due = usePoll<Message[]>('/api/staff/outreach?view=due', 10000)
  const rules = usePoll<Rule[]>('/api/staff/outreach/rules', 15000).data
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  const [busy, setBusy] = useState(false)
  async function check() {
    setBusy(true)
    try {
      const r = await act<{written: number, sent: number}>('/api/staff/outreach/check')
      setNote({ok: true, text: r.written || r.sent ? [r.written && r.written + ' new from the day book', r.sent && r.sent + ' sent'].filter(Boolean).join(', ') + '.' : 'Up to date with the day book.'})
      due.refresh()
    } catch (e) { setNote({ok: false, text: (e as Error).message}) } finally { setBusy(false) }
  }
  const paused = new Set((rules ?? []).filter(r => r.paused).map(r => r.kind))
  const list = due.data ?? []
  return <>
    <div className="toolbar">
      <p className="muted">Nothing goes between 9 p.m. and 8 a.m. Each visit is checked again just before its message goes.</p>
      <button className="btn sm" disabled={busy} onClick={() => void check()}><Icon name="refresh"/>Check the day book now</button>
    </div>
    <Note value={note}/>
    {due.error && <p className="notice warn" role="alert"><Icon name="alert"/>{due.error}</p>}
    {due.data === null ? <p className="muted" role="status">Loading messages…</p>
      : !list.length ? <Empty icon="check" title="Nothing waiting to go">Reminders are written the day before each visit; after-visit and missed-visit messages as visits are updated.</Empty>
      : <section className="panel flush"><table className="table msg-table">
        <thead><tr><th scope="col">Goes out</th><th scope="col">Patient</th><th scope="col">Message</th><th scope="col">Visit</th><th scope="col"><span className="sr">Actions</span></th></tr></thead>
        <tbody>{list.map(m => <DueRow key={m.id} item={m} paused={paused.has(m.kind)} done={due.refresh}/>)}</tbody>
      </table></section>}
  </>
}

function DueRow({item, paused, done}: {item: Message, paused: boolean, done: () => void}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function run(path: 'send' | 'skip') {
    setBusy(true); setError('')
    try { await act('/api/staff/outreach/' + item.id + '/' + path); done() }
    catch (e) { setError((e as Error).message); setOpen(true); done() } finally { setBusy(false) }
  }
  return <>
    <tr className={open ? 'open' : ''}>
      <td className="num">{paused ? <span className="tag wait">Paused</span> : item.dueAt ? when(item.dueAt) : ''}</td>
      <td><Person who={{name: item.name, mrn: item.mrn}}/></td>
      <td>{KIND[item.kind].title}<small className="sub"><Lang code={item.language}/></small></td>
      <td><span className="num">{slotFull(item.visitAt)}</span><small className="sub">{item.doctor}, {item.department}</small></td>
      <td className="acts">
        <button className="btn quiet sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide text' : 'Read'}</button>
        <button className="btn sm quiet" disabled={busy} onClick={() => void run('skip')}>Stop</button>
        <button className="btn sm" disabled={busy} onClick={() => void run('send')}><Icon name="send"/>Send now</button>
      </td>
    </tr>
    {open && <tr className="detail"><td colSpan={5}>
      <p className="sms" lang={item.language}>{item.body}</p>
      <div className="draft-acts"><code className="ref">{item.reference}</code>{error && <span className="why" role="alert"><Icon name="alert"/>{error}</span>}</div>
    </td></tr>}
  </>
}

function Sent() {
  const decided = usePoll<Message[]>('/api/staff/outreach?view=sent', 15000)
  const sms = usePoll<Sms[]>('/api/staff/desk/messages', 15000)
  return <>
    <Panel title="Reminders and follow-ups" count={decided.data?.length || null}>
      {decided.data === null ? <p className="muted">Loading…</p> : decided.data.length ? <ul className="decisions">{decided.data.map(d => <li key={d.id}>
        <div><Person who={{name: d.name, mrn: d.mrn}}/><span className="muted">{KIND[d.kind].title}, visit {slotFull(d.visitAt)}</span></div>
        <span className={'tag ' + RESULT[d.status][1]}>{RESULT[d.status][0]}</span>
        <small className="muted">{d.decidedBy === 'Vocura' || d.decidedBy === 'automatic' ? 'On schedule' : 'By ' + d.decidedBy}{d.decidedAt ? ', ' + stamp(d.decidedAt) : ''}</small>
        {d.problem && <small className="why">{d.problem}</small>}
      </li>)}</ul> : <Empty icon="send" title="Nothing sent this week">Messages appear here once they go out.</Empty>}
    </Panel>
    <Panel title="Every SMS the hospital sent" aside={<span className="muted">Including booking confirmations</span>}>
      {sms.error ? <p className="notice warn"><Icon name="alert"/>{sms.error}</p> : sms.data === null ? <p className="muted">Loading…</p>
        : sms.data.length ? <ul className="smslog">{sms.data.map(m => <li key={m.id}>
          <div className="smslog-top">{m.patient ? <Person who={m.patient}/> : <span className="muted">Patient</span>}<span className="tag noDot">{SMS_KIND[m.kind] ?? m.kind}</span><time className="muted">{stamp(m.at)}</time></div>
          <p className="sms small">{m.body}</p></li>)}</ul>
        : <Empty icon="send" title="No messages yet">Booking confirmations, codes and reminders appear here once the hospital sends them.</Empty>}
    </Panel>
  </>
}

function Kinds() {
  const rules = usePoll<Rule[]>('/api/staff/outreach/rules')
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  async function set(kind: Kind, paused: boolean) {
    try { rules.setData(await act<Rule[]>('/api/staff/outreach/rules', {kind, paused}, 'PUT')); setNote({ok: true, text: KIND[kind].title + (paused ? ' messages are paused.' : ' messages go out again.')}) }
    catch (e) { setNote({ok: false, text: (e as Error).message}) }
  }
  return <Panel title="What goes out">
    <ul className="rules">{KINDS.map(kind => {
      const rule = rules.data?.find(r => r.kind === kind)
      return <li key={kind}>
        <div><b>{KIND[kind].title}</b><span>{KIND[kind].when}</span>
          {rule?.changedBy && <small className="muted">{rule.paused ? 'Paused' : 'Turned on'} by {rule.changedBy}{rule.changedAt ? ', ' + stamp(rule.changedAt) : ''}</small>}</div>
        <label className="toggle"><input type="checkbox" role="switch" aria-label={KIND[kind].title + " messages"} checked={rule ? !rule.paused : true} disabled={!rule} onChange={e => void set(kind, !e.target.checked)}/>
          <span>{rule?.paused ? 'Paused' : 'On'}</span></label>
      </li>})}</ul>
    <Note value={note}/>
  </Panel>
}

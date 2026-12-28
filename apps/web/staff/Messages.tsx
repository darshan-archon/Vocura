import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotDate, slotFull, slotTime, stamp, todayIST} from '../lib/time'
import {act, usePoll} from './poll'
import {SMS_KIND, type Sms} from './hospital'
import {DeskTabs, Empty, Lang, Note, Panel, Person} from './parts'
import {VisitDesk} from './desk'
import Followups, {needing, pressing, type Checkins} from './Followups'
import type {Desk} from './Console'

type Kind = 'reminder' | 'after-visit' | 'missed-visit' | 'report' | 'return' | 'long-term' | 'vaccine'
type Message = {id: number, kind: Kind, reference: string, patient: number, name: string, mrn: string, language: string, visitAt: string,
  doctor: string, department: string, body: string, status: 'waiting' | 'sent' | 'skipped' | 'expired', dueAt?: string,
  decidedBy: string | null, decidedAt: string | null, problem: string | null, onWhatsapp?: boolean}
type Rule = {kind: Kind, paused: boolean, changedBy: string | null, changedAt: string | null}

const KIND: Record<Kind, {title: string, when: string}> = {
  reminder: {title: 'Reminder', when: 'The day before the visit: what to bring and where to go.'},
  'after-visit': {title: 'After the visit', when: 'Once the doctor has seen them.'},
  'missed-visit': {title: 'Missed visit', when: 'Asks them to call for a new time.'},
  report: {title: 'Report is ready', when: 'When a lab report comes in. Never the result.'},
  return: {title: 'Come back', when: 'Three days before the date the doctor gave, with free times.'},
  'long-term': {title: 'Regular check-up', when: 'A week before a long-term check-up is due.'},
  vaccine: {title: 'Vaccination', when: 'A week before a vaccination is due.'},
}
const KINDS = Object.keys(KIND) as Kind[]
const when = (at: string) => slotDate(at) === todayIST() ? 'Today, ' + slotTime(at) : slotFull(at)

// Everything between the desk and a patient outside a call: how they feel after a visit, what goes out next, what went out.
export type Tab = 'followups' | 'due' | 'sent'
const TABS: Record<Tab, string> = {followups: 'Follow-ups', due: 'Going out', sent: 'Sent'}
export const messageTab = (query: URLSearchParams): Tab => (Object.keys(TABS) as Tab[]).find(tab => tab === query.get('tab')) ?? 'followups'

export default function Messages({desk, query, checkins, error, refresh}: {desk: Desk, query: URLSearchParams, checkins: Checkins | null, error: string, refresh: () => void}) {
  const tab = messageTab(query), whatsapp = Boolean(checkins?.ready)
  const needs = needing(checkins).filter(item => !item.owner)
  const about: Record<Tab, string> = {
    followups: 'Staying in touch after a visit, on WhatsApp.',
    due: 'Reminders and follow-ups that go out next. They go by themselves.',
    sent: whatsapp ? 'What went out. In this demo, only patients linked on WhatsApp receive it.' : 'What went out. In this demo it is recorded, not sent to a real phone.',
  }
  if (desk.link && !desk.link.connected) return <VisitDesk/>
  return <div className="view messages-view">
    <header className="view-head"><div><h1>Messages</h1><p className="lede">{about[tab]}</p></div><a className="btn sm" href="#settings"><Icon name="sliders"/>Choose which messages go out</a></header>
    <DeskTabs<Tab> label="Messages" selected={tab} onSelect={to => desk.go('messages', 'tab=' + to)} items={[
      ['followups', TABS.followups, needs.length > 0 && <span className={'count num ' + (needs.some(pressing) ? 'hot' : 'warm')}>{needs.length}<span className="sr"> need someone</span></span>],
      ['due', TABS.due], ['sent', TABS.sent]]}/>
    <div id="desk-tab-content" role="tabpanel" aria-labelledby={'tab-' + tab} tabIndex={0}>
      {tab === 'followups' ? <Followups desk={desk} list={checkins} error={error} refresh={refresh}/>
        : tab === 'due' ? <Due whatsapp={whatsapp}/> : <Sent/>}
    </div>
  </div>
}

function Due({whatsapp}: {whatsapp: boolean}) {
  const due = usePoll<Message[]>('/api/staff/outreach?view=due', 10000)
  const rules = usePoll<Rule[]>('/api/staff/outreach/rules', 15000).data
  const paused = new Set((rules ?? []).filter(r => r.paused).map(r => r.kind))
  const list = due.data ?? []
  return <>
    {due.error && <p className="notice warn" role="alert"><Icon name="alert"/>{due.error}</p>}
    {due.data === null ? <p className="muted" role="status">Loading messages…</p>
      : !list.length ? <Empty icon="check" title="Nothing waiting to go out">Reminders line up here the day before a visit.</Empty>
      : <section className="panel flush"><table className="table msg-table">
        <thead><tr><th scope="col">Goes out</th><th scope="col">Patient</th><th scope="col">Message</th><th scope="col">Visit</th><th scope="col"><span className="sr">Actions</span></th></tr></thead>
        <tbody>{list.map(m => <DueRow key={m.id} item={m} paused={paused.has(m.kind)} whatsapp={whatsapp && Boolean(m.onWhatsapp)}/>)}</tbody>
      </table></section>}
  </>
}

function DueRow({item, paused, whatsapp}: {item: Message, paused: boolean, whatsapp: boolean}) {
  const [open, setOpen] = useState(false)
  return <>
    <tr className={open ? 'open' : ''}>
      <td className="num">{paused ? <span className="tag wait">Paused in Settings</span> : item.dueAt ? <><b>{when(item.dueAt)}</b><small className="sub">Goes out by itself{whatsapp ? ', on WhatsApp' : ''}</small></> : ''}</td>
      <td><Person who={{name: item.name, mrn: item.mrn}}/></td>
      <td>{KIND[item.kind].title}<small className="sub"><Lang code={item.language}/></small></td>
      <td><span className="num">{slotFull(item.visitAt)}</span><small className="sub">{item.doctor}, {item.department}</small></td>
      <td className="acts">
        <button className="btn quiet sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide message' : 'Read message'}</button>
      </td>
    </tr>
    {open && <tr className="detail"><td colSpan={5}>
      <p className="sms" lang={item.language}>{item.body}</p>
      <div className="draft-acts"><code className="ref">{item.reference}</code></div>
    </td></tr>}
  </>
}

function Sent() {
  const sms = usePoll<Sms[]>('/api/staff/desk/messages', 15000)
  return <section className="panel">
    {sms.error ? <p className="notice warn"><Icon name="alert"/>{sms.error}</p> : sms.data === null ? <p className="muted">Loading…</p>
      : sms.data.length ? <ul className="smslog">{sms.data.map(m => <li key={m.id}>
        <div className="smslog-top">{m.patient ? <Person who={m.patient}/> : <span className="muted">Patient</span>}<span className="tag noDot">{SMS_KIND[m.kind] ?? m.kind}</span>{m.whatsapp && <span className="tag live noDot"><Icon name="check"/>Sent on WhatsApp</span>}<time className="muted">{stamp(m.at)}</time></div>
        <p className="sms small">{m.body}</p></li>)}</ul>
      : <Empty icon="send" title="Nothing sent yet"/>}
  </section>
}

// The three kinds of text and their on/off switches; shown on Settings.
export function MessageSwitches() {
  const rules = usePoll<Rule[]>('/api/staff/outreach/rules')
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  async function set(kind: Kind, paused: boolean) {
    try { rules.setData(await act<Rule[]>('/api/staff/outreach/rules', {kind, paused}, 'PUT')); setNote({ok: true, text: KIND[kind].title + (paused ? ' messages are paused.' : ' messages go out again.')}) }
    catch (e) { setNote({ok: false, text: (e as Error).message}) }
  }
  return <Panel title="Messages to patients">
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

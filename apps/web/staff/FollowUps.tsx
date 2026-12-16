import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {slotFull, slotTime, stamp} from '../lib/time'
import {useLive} from './data'
import {act, usePoll} from './poll'
import {SMS_KIND, type Sms} from './hospital'
import {Empty, Lang, Note, Panel, Person} from './parts'
import {VisitDesk} from './desk'
import type {Desk} from './Console'

type Draft = {id: number, kind: Kind, reference: string, patient: number, name: string, mrn: string, language: string, visitAt: string,
  doctor: string, department: string, body: string, status: string, draftedAt: string, decidedBy: string | null, decidedAt: string | null, problem: string | null}
type Kind = 'reminder' | 'after-visit' | 'missed-visit'
type Rule = {kind: Kind, automatic: boolean, changedBy: string | null, changedAt: string | null}

const KIND: Record<Kind, {title: string, when: string}> = {
  reminder: {title: 'Reminders for tomorrow', when: 'The day before the visit, with the department\'s approved preparation.'},
  'after-visit': {title: 'After today\'s visits', when: 'After the doctor marks the visit seen. Says what to do if they feel worse.'},
  'missed-visit': {title: 'Missed visits', when: 'When the front desk marks a visit missed. Asks them to call for a new time.'},
}
const KINDS = Object.keys(KIND) as Kind[]
const DECISION: Record<string, [string, string]> = {sent: ['Sent', 'live'], skipped: ['Skipped', ''], expired: ['Not sent: visit changed', 'wait']}

type Tab = 'approve' | 'sent' | 'rules'
export default function FollowUps({desk}: {desk: Desk}) {
  const {user} = useLive()
  const [tab, setTab] = useState<Tab>('approve')
  if (desk.link && !desk.link.connected) return user.role === 'triage_nurse'
    ? <div className="view"><header className="view-head"><div><h1>Follow-ups</h1></div></header>
      <Empty icon="stamp" title="Nothing for the triage desk here">Callbacks and visit updates are handled at reception.</Empty></div>
    : <VisitDesk/>
  return <div className="view">
    <header className="view-head"><div><h1>Follow-ups</h1>
      <p className="lede">Messages Vocura drafts for patients. Nothing is sent until a supervisor approves it.</p></div></header>
    <div className="tabs" role="tablist" aria-label="Follow-ups">
      {([['approve', 'To approve', desk.waiting], ['sent', 'Sent', null], ['rules', 'Rules', null]] as [Tab, string, number | null][]).map(([id, label, n]) =>
        <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'on' : ''} onClick={() => setTab(id)}>{label}{n ? <span className="count num">{n}</span> : null}</button>)}
    </div>
    {tab === 'approve' && <Approve/>}
    {tab === 'sent' && <Sent/>}
    {tab === 'rules' && <Rules/>}
  </div>
}

function Approve() {
  const {user} = useLive()
  const supervisor = user.role === 'supervisor'
  const drafts = usePoll<Draft[]>('/api/staff/outreach', 5000)
  const rules = usePoll<Rule[]>('/api/staff/outreach/rules').data
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  const [busy, setBusy] = useState('')
  async function check() {
    setBusy('check')
    try { const r = await act<{drafted: number, sent: number}>('/api/staff/outreach/check'); setNote({ok: true, text: r.drafted ? r.drafted + ' new draft' + (r.drafted === 1 ? '' : 's') + ' from the day book.' : 'Up to date with the day book.'}); drafts.refresh() }
    catch (e) { setNote({ok: false, text: (e as Error).message}) } finally { setBusy('') }
  }
  async function all(kind: Kind) {
    setBusy(kind)
    try {
      const r = await act<{sent: number, expired: number}>('/api/staff/outreach/send-all', {kind})
      setNote({ok: true, text: 'Sent ' + r.sent + (r.expired ? '. ' + r.expired + ' not sent because the visit changed.' : '.')}); drafts.refresh()
    } catch (e) { setNote({ok: false, text: (e as Error).message}) } finally { setBusy('') }
  }
  const list = drafts.data ?? []
  return <>
    <div className="toolbar">
      <p className="muted">{supervisor ? 'Read, edit if needed, then approve. Each visit is checked again just before sending.' : 'A supervisor approves these. You can read what will go out.'}</p>
      <button className="btn sm" disabled={busy === 'check'} onClick={() => void check()}><Icon name="refresh"/>Check the day book</button>
    </div>
    <Note value={note}/>
    {drafts.error && <p className="notice warn" role="alert"><Icon name="alert"/>{drafts.error}</p>}
    {drafts.data === null ? <p className="muted" role="status">Loading drafts…</p>
      : !list.length ? <Empty icon="check" title="Nothing waiting for approval">Reminders appear the day before each visit; after-visit and missed-visit messages appear as the front desk updates visits.</Empty>
      : KINDS.map(kind => {
        const rows = list.filter(d => d.kind === kind)
        if (!rows.length) return null
        const auto = rules?.find(r => r.kind === kind)?.automatic
        return <Panel key={kind} title={KIND[kind].title} count={rows.length}
          aside={supervisor && rows.length > 1 && <button className="btn sm primary" disabled={Boolean(busy)} onClick={() => void all(kind)}><Icon name="send"/>Approve all {rows.length}</button>}>
          {auto && <p className="notice"><Icon name="info"/>This kind is set to send automatically; these are left from before the switch.</p>}
          <div className="samples">{[...new Map(rows.map(d => [d.language.slice(0, 2), d])).values()].map(d => <figure key={d.id}>
            <figcaption>{d.language.startsWith('hi') ? 'हिन्दी' : 'English'}, as {d.name} will get it</figcaption>
            <p className="sms" lang={d.language}>{d.body}</p></figure>)}</div>
          <table className="table drafts-table">
            <thead><tr><th scope="col">Patient</th><th scope="col">Visit</th><th scope="col">Language</th><th scope="col"><span className="sr">Actions</span></th></tr></thead>
            <tbody>{rows.map(d => <DraftRow key={d.id} draft={d} supervisor={supervisor} done={drafts.refresh}/>)}</tbody>
          </table>
        </Panel>
      })}
  </>
}

function DraftRow({draft, supervisor, done}: {draft: Draft, supervisor: boolean, done: () => void}) {
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(draft.body)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function send(path: 'send' | 'skip') {
    setBusy(true); setError('')
    try { await act('/api/staff/outreach/' + draft.id + '/' + path, path === 'send' ? {body: editing && text !== draft.body ? text : undefined} : undefined); done() }
    catch (e) { setError((e as Error).message); setOpen(true); done() } finally { setBusy(false) }
  }
  return <>
    <tr className={open ? 'open' : ''}>
      <td><Person who={{name: draft.name, mrn: draft.mrn}}/></td>
      <td><span className="num">{draft.kind === 'reminder' ? slotFull(draft.visitAt) : 'Today, ' + slotTime(draft.visitAt)}</span><small className="sub">{draft.doctor}, {draft.department}</small></td>
      <td><Lang code={draft.language}/></td>
      <td className="acts">
        <button className="btn quiet sm" aria-expanded={open} onClick={() => { setOpen(!open); setEditing(false); setText(draft.body) }}>{open ? 'Close' : supervisor ? 'Read or edit' : 'Read'}</button>
        {supervisor && <>
          <button className="btn sm quiet" disabled={busy} onClick={() => void send('skip')}>Skip</button>
          <button className="btn sm go" disabled={busy || !text.trim()} onClick={() => void send('send')}><Icon name="send"/>{editing ? 'Send edited' : 'Send'}</button>
        </>}
      </td>
    </tr>
    {open && <tr className="detail"><td colSpan={4}>
      {editing ? <label className="field"><span className="sr">Message</span><textarea value={text} maxLength={600} rows={4} onChange={e => setText(e.target.value)} lang={draft.language}/></label>
        : <p className="sms" lang={draft.language}>{draft.body}</p>}
      <div className="draft-acts">
        <code className="ref">{draft.reference}</code>
        {supervisor && !editing && <button className="btn sm quiet" onClick={() => setEditing(true)}><Icon name="edit"/>Edit the text</button>}
        {!supervisor && <span className="muted draft-wait"><Icon name="clock"/>Waiting for a supervisor</span>}
        {error && <span className="why" role="alert"><Icon name="alert"/>{error}</span>}
      </div>
    </td></tr>}
  </>
}

function Sent() {
  const decided = usePoll<Draft[]>('/api/staff/outreach?view=done', 10000)
  const sms = usePoll<Sms[]>('/api/staff/desk/messages', 10000)
  return <div className="split">
    <Panel title="Follow-up decisions" aside={<span className="muted">Last 3 days</span>}>
      {decided.data === null ? <p className="muted">Loading…</p> : decided.data.length ? <ul className="decisions">{decided.data.map(d => <li key={d.id}>
        <div><Person who={{name: d.name, mrn: d.mrn}}/><span className="muted">{KIND[d.kind].title.replace(/ for tomorrow| today's/, '')}</span></div>
        <span className={'tag ' + DECISION[d.status][1]}>{DECISION[d.status][0]}</span>
        <small className="muted">{d.decidedBy === 'automatic' ? 'Sent automatically' : d.decidedBy ?? 'Day book'}{d.decidedAt ? ', ' + stamp(d.decidedAt) : ''}</small>
        {d.problem && <small className="why">{d.problem}</small>}
      </li>)}</ul> : <Empty icon="stamp" title="No decisions yet">Approved and skipped messages are listed here.</Empty>}
    </Panel>
    <Panel title="SMS sent through the hospital" aside={<span className="muted">From the hospital's message log</span>}>
      {sms.error ? <p className="notice warn"><Icon name="alert"/>{sms.error}</p> : sms.data === null ? <p className="muted">Loading…</p>
        : sms.data.length ? <ul className="smslog">{sms.data.map(m => <li key={m.id}>
          <div className="smslog-top">{m.patient ? <Person who={m.patient}/> : <span className="muted">Patient</span>}<span className="tag noDot">{SMS_KIND[m.kind] ?? m.kind}</span><time className="muted">{stamp(m.at)}</time></div>
          <p className="sms small">{m.body}</p></li>)}</ul>
        : <Empty icon="send" title="No messages yet">Booking confirmations, codes and approved follow-ups appear here once the hospital sends them.</Empty>}
    </Panel>
  </div>
}

function Rules() {
  const {user} = useLive()
  const supervisor = user.role === 'supervisor'
  const rules = usePoll<Rule[]>('/api/staff/outreach/rules')
  const [note, setNote] = useState<{ok: boolean, text: string} | null>(null)
  async function set(kind: Kind, automatic: boolean) {
    try { rules.setData(await act<Rule[]>('/api/staff/outreach/rules', {kind, automatic}, 'PUT')); setNote({ok: true, text: KIND[kind].title + (automatic ? ' now send automatically.' : ' now wait for approval.')}) }
    catch (e) { setNote({ok: false, text: (e as Error).message}) }
  }
  return <Panel title="When Vocura may send on its own">
    <p className="muted">Start with every kind on approval. Switch one to automatic only once its drafts have been right for a while.</p>
    <ul className="rules">{(rules.data ?? []).map(rule => <li key={rule.kind}>
      <div><b>{KIND[rule.kind].title}</b><span>{KIND[rule.kind].when}</span>
        {rule.changedBy && <small className="muted">Changed by {rule.changedBy}{rule.changedAt ? ', ' + stamp(rule.changedAt) : ''}</small>}</div>
      <div className="seg" role="radiogroup" aria-label={KIND[rule.kind].title}>
        {[[false, 'Ask a supervisor'], [true, 'Send automatically']].map(([value, label]) => <label key={String(value)}>
          <input type="radio" name={'rule-' + rule.kind} checked={rule.automatic === value} disabled={!supervisor} onChange={() => void set(rule.kind, value as boolean)}/><span>{label as string}</span></label>)}
      </div>
    </li>)}</ul>
    {!supervisor && <p className="muted">Only a supervisor can change these.</p>}
    <Note value={note}/>
  </Panel>
}

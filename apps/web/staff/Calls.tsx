import {useEffect, useMemo, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, dayName, duration, shiftDay, stamp, todayIST} from '../lib/time'
import type {Caller, Did} from './data'
import {act, usePoll} from './poll'
import {personName} from '../lib/auth'
import {script} from '../patient/Conversation'
import {DeskTabs, DidList, Empty, Lang, Panel, Person, Safe} from './parts'
import type {Desk} from './Console'

export type CallItem = {call: string, at: string, seconds: number | null, live: boolean, language: 'en' | 'hi', channel: string | null,
  patient?: Caller, number?: string | null, asked: string | null, outcome: string, tone: 'done' | 'quiet' | 'staff' | 'urgent' | 'missed', flags: string[],
  handledBy: string, reason: string | null, summary?: string, todo?: boolean, wanted?: string, did?: Did[], next?: {text: string, todo: boolean}, now?: string | null, turns: number, instant: number, ms: number | null}
type Totals = {calls: number, byVocura: number, booked: number, answered: number, toStaff: number, urgent: number, unanswered: number,
  hindi: number, answerMs: number | null, byHour: {hour: number, calls: number}[]}
type History = {more?:boolean, calls: CallItem[], today: Totals | null, unanswered: {call: string, at: string, said: string}[]}
type Line = {at: string, who: 'caller' | 'vocura' | 'step', text: string, english?: string | null, instant?: boolean, ms?: number | null, kind?: string,
  language?: 'hi' | 'en', playback?: 'committed' | 'started' | 'completed' | 'suppressed' | 'interrupted' | null}
// Said only when the caller may not have heard the line; a line that played normally needs no note.
const audioStatus: {[state: string]: string | undefined} = {interrupted: 'The caller spoke over this', suppressed: 'The caller did not hear this'}
type Transcript = {call: string, at: string | null, endedAt: string | null, language: 'en' | 'hi', channel: string | null, patient?: Caller,
  recorded: boolean, lines: Line[], notes?: Note[], actions?: Action[], summary?: Summary, number?: string | null}
type Note = {person: string, items: {what: string, value: string, replaced: boolean}[]}
type Action = {tool: string, state: string, at: string}
type Summary = {wanted: string, did: Did[], now?: string | null, next: {text: string, todo: boolean}}

// The tag colour for a call's outcome.
export const TONE: Record<string, string> = {done: 'live', quiet: '', staff: 'wait', urgent: 'urgent', missed: 'alert'}
const FLAG: Record<string, string> = {urgent: 'Urgent', 'call back': 'Call back', unanswered: 'Question not answered', 'booking problem': 'Booking problem', 'called again': 'Called again', symptom: 'Mentioned a symptom'}
type Filter = 'all' | 'staff' | 'urgent' | 'call back' | 'unanswered' | 'booking problem'
const FILTERS: [Filter, string][] = [['all', 'All'], ['staff', 'Passed to staff'], ['urgent', 'Urgent'], ['call back', 'Call back'],
  ['unanswered', 'Question not answered'], ['booking problem', 'Booking problem']]

// Every call, what came of it, and the conversation itself.
export default function Calls({query}: {desk: Desk, query: URLSearchParams}) {
  const [day, setDay] = useState(() => query.get('day') || todayIST())
  const [open, setOpen] = useState<string | null>(query.get('call'))
  const [reading, setReading] = useState<string | null>(query.get('call'))     // opened to read the words, not the summary
  const [filter, setFilter] = useState<Filter>('all')
  const [text, setText] = useState('')
  // A link to a call (from a patient's record, say) opens it once; after that the list is the staff member's to click.
  const asked = query.get('call'), askedDay = query.get('day')
  useEffect(() => { if (asked) { setOpen(asked); setReading(asked) } }, [asked])
  useEffect(() => { if (askedDay) setDay(askedDay) }, [askedDay])
  const [page,setPage] = useState(1)
  useEffect(() => setPage(1),[day])
  const history = usePoll<History>('/api/staff/calls?day=' + day + '&page=' + page, day === todayIST() ? 8000 : 0)
  const all = history.data?.calls ?? []
  const q = text.trim().toLowerCase()
  const rows = all.filter(c => (filter === 'all' || (filter === 'staff' ? Boolean(c.reason) : c.flags.includes(filter)))
    && (!q || [c.patient?.name, c.patient?.mrn, c.asked, c.summary, c.outcome].some(v => v && v.toLowerCase().includes(q))))
  const totals = useMemo(() => sum(all), [all])
  const [tab, setTab] = useState<'calls' | 'questions'>('calls')
  const missing = history.data?.unanswered ?? null
  // Each line already says what happened, so a call opens only when somebody wants to read the words.
  const shown = open && ((!q && filter === 'all') || rows.some(c => c.call === open)) ? open : null
  const move = (by: number) => { setDay(d => shiftDay(d, by)); setOpen(null) }

  return <div className="view calls-view">
    <header className="view-head"><div><h1>Calls</h1><p className="lede">{!history.data ? 'Every call, what came of it, and what was said.' : all.length ? some(totals.calls, 'call') + (page > 1 || history.data.more ? ' on this page' : '') + ': '
      + totals.booked + ' booked or changed a visit, ' + totals.toStaff + ' passed to staff' + (totals.urgent ? ', ' + totals.urgent + ' urgent' : '') + '.' : 'No calls on this day.'}</p></div>
      <DeskTabs<'calls' | 'questions'> label="Calls" items={[['calls', 'All calls'], ['questions', 'Questions we couldn’t answer' + (missing?.length ? ' (' + missing.length + ')' : '')]]} selected={tab} onSelect={setTab}/>
    </header>
    <div id="desk-tab-content" className="view" role="tabpanel" aria-labelledby={'tab-' + tab}>
    {tab === 'questions' ? <Unanswered items={missing} open={call => { setOpen(call); setReading(call); setTab('calls') }}/> : <>
    <div className="toolbar">
      <div className="daynav">
        <button className="icon-btn" aria-label="Previous day" onClick={() => move(-1)}><Icon name="left"/></button>
        <h2 className="day-label">{dayName(day)}</h2>
        <button className="icon-btn" aria-label="Next day" disabled={day >= todayIST()} onClick={() => move(1)}><Icon name="right"/></button>
        {day !== todayIST() && <button className="btn sm quiet" onClick={() => { setDay(todayIST()); setOpen(null) }}>Today</button>}
      </div>
      <label className="search"><Icon name="search"/><span className="sr">Search calls</span>
        <input type="search" placeholder="Name, MRN or what they asked" value={text} onChange={e => setText(e.target.value)}/></label>
    </div>
    {(filter !== 'all' || FILTERS.some(([value]) => value !== 'all' && tally(all, value))) && <div className="seg filters" role="radiogroup" aria-label="Show">
      {FILTERS.map(([value, label]) => {
        const n = tally(all, value)
        return (value === 'all' || n > 0 || filter === value) && <label key={value}><input type="radio" name="call-filter" checked={filter === value} onChange={() => setFilter(value)}/>
          <span>{label} <small className="num">{n}</small></span></label>
      })}
    </div>}
    <div className={'calls-split' + (shown ? '' : ' alone')}>
      <section className="panel flush" aria-label="Calls">
        {history.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{history.error}</p>
          : !history.data ? <p className="muted pad" role="status">Loading calls…</p>
          : rows.length ? <><p className="call-heads" aria-hidden="true"><span>Time</span><span>Caller</span><span>Why they called</span><span>What happened</span></p>
            <ul className="call-log">{rows.map(c => <CallLine key={c.call} item={c} open={shown === c.call} pick={() => setOpen(open === c.call ? null : c.call)}/>)}</ul></>
          : <Empty icon="phone" title={all.length ? 'No calls match' : day === todayIST() ? 'No calls yet today' : 'No calls on this day'}>
            {all.length ? 'Clear the search or pick another filter.' : 'Calls appear here as soon as a caller connects.'}
            {all.length > 0 && <button className="btn sm" onClick={() => {setText(''); setFilter('all')}}>Clear filters</button>}</Empty>}
      </section>
      {shown && <aside className="calls-side"><TranscriptPanel key={shown} call={shown} words={reading === shown} close={() => setOpen(null)}/></aside>}
    </div>
    {(page>1 || history.data?.more) && <div className="toolbar">
      <button className="btn sm" disabled={page===1} onClick={() => {setOpen(null);setPage(page-1)}}>Newer calls</button>
      <span className="muted">Page {page}. Search and filters look at this page only.</span>
      <button className="btn sm" disabled={!history.data?.more} onClick={() => {setOpen(null);setPage(page+1)}}>Older calls</button>
    </div>}
    </>}
    </div>
  </div>
}

const some = (n: number, one: string) => n + ' ' + one + (n === 1 ? '' : 's')
const tally = (calls: CallItem[], value: Filter) => value === 'all' ? calls.length : calls.filter(c => value === 'staff' ? c.reason : c.flags.includes(value)).length

function sum(calls: CallItem[]) {
  return {
    calls: calls.length,
    booked: calls.filter(c => ['Booked', 'Moved', 'Cancelled'].includes(c.outcome)).length,
    toStaff: calls.filter(c => c.reason).length,
    urgent: calls.filter(c => c.flags.includes('urgent')).length,
  }
}

// The number a caller we could not name rang from. The middle stays hidden until somebody takes the call back.
export function NumberHint({number}: {number?: string | null}) {
  return number ? <span className="number-hint"><Icon name="phone"/><span className="num">{number.slice(0, 2)}•• ••{number.slice(-2)}</span></span> : null
}

// One call, readable without opening it: who, what they wanted, what came of it, and anything left to do.
function CallLine({item, open, pick}: {item: CallItem, open: boolean, pick: () => void}) {
  const did = (item.did ?? []).filter(d => !(d.kind === 'open' && item.next?.todo && d.handoff))
  const marks = item.flags.filter(f => f === 'urgent' || f === 'symptom' || f === 'called again')
  return <li className={'call-line' + (open ? ' on' : '') + (item.live ? ' is-live' : '')}>
    <button aria-expanded={open} onClick={pick}>
      <span className="call-when"><time className="num" dateTime={item.at}>{clock(item.at)}</time><small>{item.live ? 'On the line' : item.seconds ? duration(item.seconds) : ''}</small></span>
      <span className="call-who"><Person who={item.patient} fallback="Caller not identified"/>{!item.patient && <NumberHint number={item.number}/>}
        <small>{item.language === 'hi' ? 'Hindi' : 'English'}{item.handledBy !== 'Vocura' && ', with ' + personName(item.handledBy)}</small></span>
      <span className="call-want">{item.wanted ?? item.summary ?? (item.asked && '“' + item.asked + '”')}
        {marks.length > 0 && <span className="call-marks">{marks.map(f => <span key={f} className={'tag noDot' + (f === 'urgent' ? ' urgent' : '')}>{FLAG[f]}</span>)}</span>}</span>
      <span className="call-came">{item.live && item.now ? <><DidList items={did.filter(d => d.kind === 'done')}/><span className="gist-now"><span>Now</span>{item.now}</span></>
        : did.length ? <DidList items={did}/> : !item.next?.todo && <span>{item.outcome}</span>}
        {!item.live && item.next?.todo && <span className="call-todo"><Icon name="alert"/>{item.next.text}</span>}</span>
    </button>
  </li>
}

function TranscriptPanel({call, words, close}: {call: string, words: boolean, close: () => void}) {
  return <Panel title="Call summary" className="transcript" scrolls aside={<button className="icon-btn" aria-label="Close this call" onClick={close}><Icon name="x"/></button>}>
    <CallStory call={call} words={words}/>
  </Panel>
}

const TOOL: Record<string, string> = {book: 'Book an appointment', move: 'Move an appointment', cancel: 'Cancel an appointment',
  register: 'Register a patient', send_code: 'Send a code', waitlist: 'Join the waiting list', callback: 'Ask for a call back'}
// Only the hospital's own answer may look like success. An offer or a request on its way must not.
const ACTION: Record<string, [string, string]> = {offered: ['Offered, waiting for the caller’s yes', 'noDot'],
  sent: ['Sent, waiting for the hospital', 'wait'], confirmed: ['Confirmed by the hospital', 'live'],
  rejected: ['The hospital refused', 'alert'], unknown: ['Unclear: check the hospital book', 'urgent'],
  expired: ['Offer ran out', 'noDot'], dropped: ['Offered, not taken up', 'noDot']}
function Actions({actions}: {actions?: Action[]}) {
  if (!actions?.length) return null
  return <section className="tl-actions" aria-label="Requests to the hospital">
    <h3>Requests to the hospital</h3>
    <ul>{actions.map((action, i) => {
      const [words, tone] = ACTION[action.state] ?? ['Unknown state', 'alert']
      return <li key={i} data-state={action.state}><time dateTime={action.at} className="num">{clock(action.at)}</time>
        <b>{TOOL[action.tool] ?? 'Other request'}</b><span className={'tag ' + tone}>{words}</span></li>
    })}</ul>
  </section>
}

// The number is kept for a day after a phone call, so a caller who was cut off can be rung. It then waits on the home page.
function RingBack({call, number, done}: {call: string, number?: string | null, done: () => void}) {
  const [state, setState] = useState<'' | 'saving' | 'listed'>('')
  const [error, setError] = useState('')
  async function add() {
    setState('saving'); setError('')
    try { await act('/api/staff/calls/' + call + '/callback', {}); setState('listed'); done() }
    catch (e) { setState(''); setError((e as Error).message) }
  }
  if (state === 'listed') return <p className="ring-back" role="status"><Icon name="check"/>On your list. <a href="#live">Call them from Home</a></p>
  if (!number) return error ? <p className="why" role="alert"><Icon name="alert"/>{error}</p> : null
  return <div className="ring-back"><button className="btn sm" disabled={state === 'saving'} onClick={() => void add()}>
    <Icon name="phone"/>Call back <span className="num">{number.slice(0, 2)}•• ••{number.slice(-2)}</span></button>
    {error && <p className="why" role="alert"><Icon name="alert"/>{error}</p>}</div>
}

// What the call was about and what came of it. The words themselves stay folded unless somebody came to read them.
export function CallStory({call, words = false}: {call: string, words?: boolean}) {
  const found = usePoll<Transcript>('/api/staff/calls/' + call + '/transcript', 5000)
  const t = found.data
  return <>
    {found.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{found.error}</p>
      : !t ? <p className="muted" role="status">Loading the conversation…</p> : <>
      <div className="transcript-head">
        <Person who={t.patient} fallback="Caller not identified"/>
        <span className="muted">{t.at ? clock(t.at) : ''}{t.at && t.endedAt ? ', ' + duration(Math.round((Date.parse(t.endedAt) - Date.parse(t.at)) / 1000)) : t.endedAt ? '' : ', still on the line'}</span>
        <Lang code={t.language}/>
      </div>
      <RingBack key={call} call={call} number={t.number} done={found.refresh}/>
      {t.summary && <dl className="call-sum">
        <div><dt>Why they called</dt><dd>{t.summary.wanted}</dd></div>
        <div><dt>What happened</dt><dd><DidList items={t.summary.did}/></dd></div>
        {t.summary.now ? <div><dt>Now</dt><dd>{t.summary.now}</dd></div> : <div className={t.summary.next.todo ? 'is-todo' : ''}><dt>{t.summary.next.todo ? 'What to do next' : 'What’s next'}</dt><dd>{t.summary.next.text}</dd></div>}
      </dl>}
      {t.notes && t.notes.length > 0 && <section className="call-notes" aria-label="What the caller told us">
        <h3>What the caller told us</h3>
        <ul>{t.notes.map(n => <li key={n.person}><b>{n.person[0].toUpperCase() + n.person.slice(1)}</b>
          <span>{n.items.map((item, i) => <span key={i} className={item.replaced ? 'replaced' : ''}
            title={item.replaced ? 'The caller corrected this later' : undefined}>{item.value}</span>)}</span></li>)}</ul>
      </section>}
      <Actions actions={t.actions}/>
      <details className="said" open={words}><summary>Read what was said</summary>
      {t.lines.length ? <ol className="convo">{t.lines.map((line, i) => line.who === 'step'
        ? <li key={i} className="convo-step"><span>{line.text}</span><time className="num">{clock(line.at)}</time></li>
        : <li key={i} className={'convo-' + line.who}>
          <span className="convo-who">{line.who === 'caller' ? 'Caller' : 'Receptionist'}</span>
          <p lang={script(line.text)}>{line.text}</p>
          {line.who === 'vocura' && line.playback && audioStatus[line.playback] && <small className="convo-heard"><Icon name="info"/>{audioStatus[line.playback]}</small>}
          {line.english && line.english !== line.text && <p className="convo-english" lang="en">{line.english}</p>}
        </li>)}</ol>
        : <Empty icon="text" title={t.recorded ? 'Nothing was said' : 'No words were recorded'}>{t.endedAt ? 'The call ended before anyone spoke.' : 'What is said appears here as it happens.'}</Empty>}
      </details>
    </>}
  </>
}

function Unanswered({items, open}: {items: History['unanswered'] | null, open: (call: string) => void}) {
  return <section className="panel" aria-label="Questions we could not answer">
    <p className="muted">From the last 7 days. The receptionist only gives answers the hospital has approved, so these callers were offered a person instead.</p>
    {items === null ? <p className="muted" role="status">Loading…</p> : items.length ? <ul className="asked-list">{items.map(item => <li key={item.call + item.at}>
      <p>“{item.said}”</p><time className="muted num">{stamp(item.at)}</time><button className="btn sm" onClick={() => open(item.call)}>Read the call</button></li>)}</ul>
      : <Empty icon="check" title="Every question was answered"/>}
  </section>
}

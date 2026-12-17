import {useEffect, useMemo, useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock, dayName, duration, shiftDay, stamp, todayIST} from '../lib/time'
import {useLive, type Caller} from './data'
import {usePoll} from './poll'
import {Empty, Lang, Panel, Person} from './parts'
import type {Desk} from './Console'

export type CallItem = {call: string, at: string, seconds: number | null, live: boolean, language: 'en' | 'hi', channel: string | null,
  patient?: Caller, asked: string | null, outcome: string, tone: 'done' | 'quiet' | 'staff' | 'urgent' | 'missed', flags: string[],
  handledBy: string, reason: string | null, turns: number, instant: number, ms: number | null}
type Totals = {calls: number, byVocura: number, booked: number, answered: number, toStaff: number, urgent: number, unanswered: number,
  hindi: number, answerMs: number | null, byHour: {hour: number, calls: number}[]}
type History = {calls: CallItem[], today: Totals | null, unanswered: {call: string, at: string, said: string}[]}
type Line = {at: string, who: 'caller' | 'vocura' | 'step', text: string, english?: string | null, instant?: boolean, ms?: number | null, kind?: string}
type Transcript = {call: string, at: string | null, endedAt: string | null, language: 'en' | 'hi', channel: string | null, patient?: Caller,
  recorded: boolean, lines: Line[]}

// The tag colour for a call's outcome.
export const TONE: Record<string, string> = {done: 'live', quiet: '', staff: 'wait', urgent: 'urgent', missed: 'alert'}
const FLAG: Record<string, string> = {urgent: 'Urgent', 'call back': 'Call back', unanswered: 'Question not answered', 'booking problem': 'Booking problem'}
type Filter = 'all' | 'staff' | 'urgent' | 'call back' | 'unanswered' | 'booking problem'
const FILTERS: [Filter, string][] = [['all', 'All'], ['staff', 'Passed to staff'], ['urgent', 'Urgent'], ['call back', 'Call back'],
  ['unanswered', 'Not answered'], ['booking problem', 'Booking problem']]
const hourName = (hour: number) => (hour % 12 || 12) + (hour < 12 ? ' a.m.' : ' p.m.')

// Every call, what came of it, and the conversation itself.
export default function Calls({query}: {desk: Desk, query: URLSearchParams}) {
  const [day, setDay] = useState(() => query.get('day') || todayIST())
  const [open, setOpen] = useState<string | null>(query.get('call'))
  const [filter, setFilter] = useState<Filter>('all')
  const [text, setText] = useState('')
  useEffect(() => { if (query.get('call')) setOpen(query.get('call')) }, [query])
  const history = usePoll<History>('/api/staff/calls?day=' + day, day === todayIST() ? 8000 : 0)
  const all = history.data?.calls ?? []
  const q = text.trim().toLowerCase()
  const rows = all.filter(c => (filter === 'all' || (filter === 'staff' ? Boolean(c.reason) : c.flags.includes(filter)))
    && (!q || [c.patient?.name, c.patient?.mrn, c.asked, c.outcome].some(v => v && v.toLowerCase().includes(q))))
  const totals = useMemo(() => sum(all), [all])
  const busiest = history.data?.today?.byHour.reduce((a, b) => b.calls > a.calls ? b : a)
  const move = (by: number) => { setDay(d => shiftDay(d, by)); setOpen(null) }

  return <div className="view calls-view">
    <header className="view-head"><div><h1>Calls</h1><p className="lede">Every call Vocura took, what came of it, and what was said.</p></div></header>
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
    {history.data && all.length > 0 && <dl className="daysum calls-sum">
      <div><dt>Calls</dt><dd className="num">{totals.calls}</dd></div>
      <div className="by-ai"><dt>Handled by Vocura alone</dt><dd className="num">{totals.byVocura}</dd></div>
      <div><dt>Booked, moved or cancelled</dt><dd className="num">{totals.booked}</dd></div>
      <div><dt>Passed to staff</dt><dd className="num">{totals.toStaff}</dd></div>
      {totals.urgent > 0 && <div className="urgent"><dt>Urgent</dt><dd className="num">{totals.urgent}</dd></div>}
      <div><dt>In Hindi</dt><dd className="num">{totals.hindi}</dd></div>
      {history.data.today?.answerMs != null && <div><dt>Typical reply time</dt><dd className="num">{(history.data.today.answerMs / 1000).toFixed(1)} s</dd></div>}
      {busiest && busiest.calls > 1 && <div><dt>Busiest hour</dt><dd>{hourName(busiest.hour)}<small className="num"> {busiest.calls} calls</small></dd></div>}
    </dl>}
    <div className="seg filters" role="radiogroup" aria-label="Show">
      {FILTERS.map(([value, label]) => {
        const n = value === 'all' ? all.length : all.filter(c => value === 'staff' ? c.reason : c.flags.includes(value)).length
        return (value === 'all' || n > 0 || filter === value) && <label key={value}><input type="radio" name="call-filter" checked={filter === value} onChange={() => setFilter(value)}/>
          <span>{label} <small className="num">{n}</small></span></label>
      })}
    </div>
    <div className="calls-split">
      <section className="panel flush" aria-label="Calls">
        {history.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{history.error}</p>
          : !history.data ? <p className="muted pad" role="status">Loading calls…</p>
          : rows.length ? <ul className="call-log">{rows.map(c => <CallLine key={c.call} item={c} open={open === c.call} pick={() => setOpen(open === c.call ? null : c.call)}/>)}</ul>
          : <Empty icon="phone" title={all.length ? 'No calls match' : day === todayIST() ? 'No calls yet today' : 'No calls on this day'}>
            {all.length ? 'Clear the search or pick another filter.' : 'Calls appear here as soon as a caller connects.'}</Empty>}
      </section>
      <aside className="calls-side">
        {open ? <TranscriptPanel call={open} close={() => setOpen(null)}/>
          : <Unanswered items={history.data?.unanswered ?? null} open={setOpen}/>}
      </aside>
    </div>
  </div>
}

function sum(calls: CallItem[]) {
  return {
    calls: calls.length,
    byVocura: calls.filter(c => !c.live && c.handledBy === 'Vocura' && (c.tone === 'done' || c.tone === 'quiet')).length,
    booked: calls.filter(c => ['Booked', 'Moved', 'Cancelled'].includes(c.outcome)).length,
    toStaff: calls.filter(c => c.reason).length,
    urgent: calls.filter(c => c.flags.includes('urgent')).length,
    hindi: calls.filter(c => c.language === 'hi').length,
  }
}

function CallLine({item, open, pick}: {item: CallItem, open: boolean, pick: () => void}) {
  return <li className={'call-line' + (open ? ' on' : '') + (item.live ? ' is-live' : '')}>
    <button aria-expanded={open} onClick={pick}>
      <time className="num" dateTime={item.at}>{clock(item.at).replace(/:\d\d(?= )/, '')}</time>
      <span className="call-who"><Person who={item.patient} fallback="Caller not identified"/>
        {item.asked && <span className="call-asked">“{item.asked}”</span>}</span>
      <span className="call-meta">
        {item.live ? <span className="tag live">On the line</span> : <span className={'tag ' + (TONE[item.tone] ?? '')}>{item.outcome}</span>}
        {item.flags.filter(f => f !== 'urgent').map(f => <span key={f} className="tag noDot wait">{FLAG[f] ?? f}</span>)}
        <small className="muted">{item.language === 'hi' ? 'Hindi' : 'English'}{item.seconds != null ? ', ' + duration(item.seconds) : ''}
          {item.handledBy !== 'Vocura' ? ', with ' + item.handledBy : ''}</small>
      </span>
    </button>
  </li>
}

export function TranscriptPanel({call, close}: {call: string, close?: () => void}) {
  const {setTimeline} = useLive()
  const found = usePoll<Transcript>('/api/staff/calls/' + call + '/transcript', 5000)
  const t = found.data
  return <Panel title="What was said" className="transcript" aside={close && <button className="icon-btn" aria-label="Close the transcript" onClick={close}><Icon name="x"/></button>}>
    {found.error ? <p className="notice warn" role="alert"><Icon name="alert"/>{found.error}</p>
      : !t ? <p className="muted" role="status">Loading the conversation…</p> : <>
      <div className="transcript-head">
        <Person who={t.patient} fallback="Caller not identified"/>
        <span className="muted">{t.at ? clock(t.at) : ''}{t.at && t.endedAt ? ', ' + duration(Math.round((Date.parse(t.endedAt) - Date.parse(t.at)) / 1000)) : t.endedAt ? '' : ', still on the line'}</span>
        <Lang code={t.language}/>
        <button className="linkish" onClick={() => setTimeline(call)}>Every step</button>
      </div>
      {!t.recorded && <p className="notice"><Icon name="info"/>This call was taken before Vocura kept transcripts. Only its steps are shown.</p>}
      {t.lines.length ? <ol className="convo">{t.lines.map((line, i) => line.who === 'step'
        ? <li key={i} className="convo-step"><span>{line.text}</span><time className="num">{clock(line.at)}</time></li>
        : <li key={i} className={'convo-' + line.who}>
          <span className="convo-who">{line.who === 'caller' ? 'Caller' : 'Vocura'}<time className="num">{clock(line.at)}</time></span>
          <p lang={t.language === 'hi' && line.who === 'vocura' ? 'hi' : undefined}>{line.text}</p>
          {line.english && line.english !== line.text && <p className="convo-english">{line.english}</p>}
          {line.who === 'vocura' && line.ms != null && <small className="convo-speed">{line.instant ? 'Answered at once' : 'Replied in ' + (line.ms / 1000).toFixed(1) + ' s'}</small>}
        </li>)}</ol>
        : <Empty icon="text" title="Nothing said yet">The caller's words and Vocura's replies appear here as they talk.</Empty>}
      <p className="fine">Dates of birth, codes and phone numbers are hidden before anything is saved.</p>
    </>}
  </Panel>
}

function Unanswered({items, open}: {items: History['unanswered'] | null, open: (call: string) => void}) {
  return <Panel title="Questions Vocura could not answer" count={items?.length || null}>
    <p className="muted">From the last 7 days. Callers were offered a staff member. Adding these to the hospital guide lets Vocura answer next time.</p>
    {items === null ? <p className="muted">Loading…</p> : items.length ? <ul className="asked-list">{items.map(item => <li key={item.call + item.at}>
      <p>“{item.said}”</p><button className="linkish" onClick={() => open(item.call)}>Open the call</button><time className="muted num">{stamp(item.at)}</time></li>)}</ul>
      : <Empty icon="check" title="Every question was answered">Anything the guide cannot answer shows up here.</Empty>}
  </Panel>
}

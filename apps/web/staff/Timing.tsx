import {useState} from 'react'
import {Brand} from '../ui/Icons'
import {Panel} from './parts'
import {usePoll} from './poll'

// Where the time of each caller turn goes, for engineers. Opened at /engineering, not linked from the desk.
// The API sends stage names, durations and outcomes only.
type Stage = {stage: string, n: number, p50: number | null, p95: number | null, p99: number | null, max: number | null}
type Span = {ms: number, outcome: string}
type Api = {outcome: string, ms: number, queue_ms: number, decided_by: string | null, model: (Span & {purpose: string})[], hospital: (Span & {op: string})[]}
type Voice = {stt_ms?: number, turn_end_ms?: number, api_ms?: number, tts_ms?: number, first_audio_ms?: number, played_ms?: number, spoken: boolean, interrupted: boolean, hold: boolean}
type Report = {hours: number, limited: boolean, turns: number, stages: Stage[], counts: Record<'voice_turns' | 'spoken' | 'interrupted' | 'holds' | 'unknown', number>,
  decided_by: Record<string, number>, model: Record<string, number>, hospital: Record<string, number>,
  recent: {trace: string, at: string, api: Api | null, voice: Voice | null}[], model_now: {breaker: string, queued: number, in_use: number, places: number}}

const STAGE: Record<string, string> = {
  stt: 'Speech to text', turn_end: 'Deciding the caller finished', api_round_trip: 'Turn request, seen by the worker',
  api_queue: 'Waiting for a place in the API', api_turn: 'Turn inside the API', model: 'Each model answer', hospital: 'Each hospital request',
  tts: 'Text to speech, first audio', first_audio: 'Caller stops → reply starts', played: 'Reply playing'}
const RANGES = [[1, 'Last hour'], [24, 'Last day'], [168, 'Last week']] as const
const ms = (value?: number | null) => value == null ? '–' : value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`
const total = (spans?: Span[]) => spans?.length ? `${ms(spans.reduce((sum, span) => sum + span.ms, 0))} (${spans.length})` : '–'

function result({api, voice}: Report['recent'][number]) {
  if (api?.outcome === 'unknown') return 'Outcome unknown'
  if (!voice) return 'No playback report'
  return (voice.interrupted ? 'Interrupted' : voice.spoken ? 'Spoken' : 'Not spoken') + (voice.hold ? ', after a hold phrase' : '')
}

function Tally({title, items}: {title: string, items: Record<string, number>}) {
  const rows = Object.entries(items)
  return <Panel title={title}>{rows.length === 0 ? <p className="muted">None in this period.</p>
    : <div className="scroll-x"><table className="table"><thead><tr><th scope="col">What</th><th scope="col">Count</th></tr></thead>
      <tbody>{rows.map(([name, count]) => <tr key={name}><td>{name}</td><td className="num">{count}</td></tr>)}</tbody></table></div>}</Panel>
}

export default function Timing({onSignOut}: {onSignOut: () => void}) {
  const [hours, setHours] = useState(24)
  const {data, error} = usePoll<Report>(`/api/staff/engineering/timing?hours=${hours}`, 10000)
  return <main className="timing view">
    <header className="view-head"><div><Brand/><h1>Turn timing</h1>
      <p className="lede">Measured at the voice worker. The network and the caller's own device add to these times.</p></div>
      <button className="btn sm" onClick={onSignOut}>Sign out</button></header>
    <div className="seg filters" role="radiogroup" aria-label="Period">
      {RANGES.map(([value, label]) => <label key={value}><input type="radio" name="timing-hours" checked={hours === value} onChange={() => setHours(value)}/><span>{label}</span></label>)}
    </div>
    {error && <p role="alert">{error}{data && ' The numbers below are out of date.'}</p>}
    {!data && !error && <p className="muted" role="status">Loading timing…</p>}
    {data && data.turns === 0 && <p className="muted">No turns in this period.</p>}
    {data && data.turns > 0 && <>
      <p>{data.turns} turns{data.limited && ' (the newest only)'} · {data.counts.voice_turns} by voice · {data.counts.spoken} spoken · {data.counts.interrupted} interrupted · {data.counts.holds} hold phrases · {data.counts.unknown} unknown outcomes · model breaker {data.model_now.breaker}, {data.model_now.in_use} of {data.model_now.places} places in use</p>
      <Panel title="Stages"><div className="scroll-x"><table className="table">
        <thead><tr><th scope="col">Stage</th><th scope="col">Count</th><th scope="col">P50</th><th scope="col">P95</th><th scope="col">P99</th><th scope="col">Longest</th></tr></thead>
        <tbody>{data.stages.map(row => <tr key={row.stage}><th scope="row">{STAGE[row.stage] ?? row.stage}</th><td className="num">{row.n}</td>
          <td className="num">{ms(row.p50)}</td><td className="num">{ms(row.p95)}</td><td className="num">{ms(row.p99)}</td><td className="num">{ms(row.max)}</td></tr>)}</tbody>
      </table></div></Panel>
      <Tally title="Decided by" items={data.decided_by}/>
      <Tally title="Model answers" items={data.model}/>
      <Tally title="Hospital requests" items={data.hospital}/>
      <Panel title="Latest turns"><div className="scroll-x"><table className="table">
        <thead><tr><th scope="col">Trace</th><th scope="col">Time</th><th scope="col">First audio</th><th scope="col">API</th><th scope="col">Model</th><th scope="col">Hospital</th><th scope="col">Result</th></tr></thead>
        <tbody>{data.recent.map(row => <tr key={row.trace}><td><code>{row.trace}</code></td>
          <td>{new Date(row.at).toLocaleTimeString('en-IN', {timeZone: 'Asia/Kolkata'})}</td><td className="num">{ms(row.voice?.first_audio_ms)}</td>
          <td className="num">{ms(row.api?.ms)}</td><td className="num">{total(row.api?.model)}</td><td className="num">{total(row.api?.hospital)}</td><td>{result(row)}</td></tr>)}</tbody>
      </table></div></Panel>
    </>}
  </main>
}

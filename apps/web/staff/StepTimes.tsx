import {usePoll} from './poll'

type Spread = {average: number, usual: number, slow: number, n: number}
type Step = 'hearing' | 'pause' | 'model' | 'hospital' | 'wording' | 'backend' | 'voice'
type Times<K extends string> = Partial<Record<K, Spread>>
type Trace = {turns: (Partial<Record<Step | 'total', number>> & {n: number, at: string})[], steps: Times<Step | 'total'>, staff: {pickup?: number, connect?: number}}
export type AllTimes = {days: number, turns: Times<Step | 'total'>, staff: Times<'pickup' | 'connect'>}

// In the order they happen, from the moment the caller stops speaking.
const STEPS: [Step, string, string][] = [
  ['hearing', 'Hearing the words', 'Turning speech into text'],
  ['pause', 'Waiting for them to finish', 'A short pause, so nobody is cut off'],
  ['model', 'Understanding', 'Checking for an emergency and what they want'],
  ['hospital', 'Hospital records', 'Doctors, times and bookings'],
  ['wording', 'Choosing the words', 'Putting the answer in a natural sentence'],
  ['backend', 'Everything else', 'Our own rules and records'],
  ['voice', 'Starting to speak', 'Until the caller hears the first sound']]

export const secs = (ms: number) => ms > 0 && ms < 50 ? 'under 0.1 s' : (ms / 1000).toFixed(1) + ' s'

export function StepList({times}: {times: Times<Step | 'total'>}) {
  const rows = STEPS.filter(([key]) => times[key]), most = Math.max(1, ...rows.map(([key]) => times[key]!.average))
  return <ol className="step-times">{rows.map(([key, name, what]) => <li key={key} title={'Nine out of ten took less than ' + secs(times[key]!.slow)}>
    <div><b>{name}</b><small>{what}</small></div>
    <span className="step-bar" aria-hidden="true"><i style={{width: Math.max(times[key]!.average ? 2 : 0, 100 * times[key]!.average / most) + '%'}}/></span>
    <span className="num">{secs(times[key]!.average)}</span></li>)}</ol>
}

const slowest = (turn: Trace['turns'][number]) => STEPS.filter(([key]) => turn[key] !== undefined).sort((a, b) => turn[b[0]]! - turn[a[0]]!)[0]

// One call: how long the caller waited for each answer and where the time went. Loaded only when somebody opens it.
export function CallTimes({call}: {call: string}) {
  const {data: t, error} = usePoll<Trace>('/api/staff/calls/' + call + '/times', 0)
  if (error) return <p className="muted" role="alert">{error}</p>
  if (!t) return <p className="muted" role="status">Loading…</p>
  const timed = t.turns.filter(turn => turn.total !== undefined)
  if (!timed.length && t.staff.pickup === undefined) return <p className="muted">Nothing was timed on this call.</p>
  return <div className="call-times">
    {timed.length > 0 && <>
      <p>On average the caller heard an answer <b>{secs(t.steps.total!.average)}</b> after they stopped speaking.</p>
      <StepList times={t.steps}/>
      <table><thead><tr><th scope="col">Answer</th><th scope="col">Wait</th><th scope="col">Longest step</th></tr></thead>
        <tbody>{timed.map(turn => <tr key={turn.n}><td className="num">{turn.n}</td><td className="num">{secs(turn.total!)}</td>
          <td>{slowest(turn)[1]}, {secs(turn[slowest(turn)[0]]!)}</td></tr>)}</tbody></table>
    </>}
    {t.staff.pickup !== undefined && <p>Staff picked up after <b>{secs(t.staff.pickup * 1000)}</b>{t.staff.connect !== undefined && <> and were on the line <b>{secs(t.staff.connect * 1000)}</b> later</>}.</p>}
  </div>
}

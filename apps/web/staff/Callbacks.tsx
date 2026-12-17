import {useState} from 'react'
import {Icon} from '../ui/Icons'
import {clock} from '../lib/time'
import {act, usePoll} from './poll'
import {Empty, Lang} from './parts'
import {useLive} from './data'

// Callers who would rather be called back than wait in line (a phone caller presses 1, a browser caller asks on the
// waiting page). One owner each; a try that does not reach them is counted and the next try comes due later. The number
// is shown with its middle hidden; the Call link dials it from the desk phone.
type Request = {id: number, call: string | null, source: string, phone: string | null, language: string, reason: string, urgent: boolean,
  state: 'queued' | 'assigned' | 'attempted', owner: string | null, attempts: number, nextAttemptAt: string | null, createdAt: string,
  due: boolean | null}

const masked = (phone: string | null) => phone && phone.length >= 10 ? phone.slice(-10, -8) + '•• ••' + phone.slice(-2) : 'Number hidden'
const RESULTS: [string, string][] = [['reached', 'Reached them'], ['no_answer', 'No answer'], ['wrong_number', 'Wrong number']]

export default function Callbacks() {
  const list = usePoll<Request[]>('/api/staff/callbacks', 10000)
  if (list.error) return <p className="notice warn" role="status"><Icon name="refresh"/>{list.error}</p>
  if (list.data === null) return <p className="muted" role="status">Loading call-backs…</p>
  if (!list.data.length) return <Empty icon="phone" title="No one to call back"/>
  return <ul className="cb-list">{list.data.map(item => <CallbackRow key={item.id} item={item} done={list.refresh}/>)}</ul>
}

function CallbackRow({item, done}: {item: Request, done: () => void}) {
  const {user} = useLive()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const mine = item.owner === user.username
  async function run(path: string, body: unknown = {}) {
    setBusy(true); setError('')
    try { await act('/api/staff/callbacks/' + item.id + '/' + path, body); done() }
    catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  const when = item.attempts && item.nextAttemptAt && !item.due ? 'Try again at ' + clock(item.nextAttemptAt) : 'Asked at ' + clock(item.createdAt)
  return <li className={'cb' + (item.urgent ? ' is-urgent' : '') + (item.due ? ' is-due' : '')}>
    <div className="cb-top">
      <b className="num">{masked(item.phone)}</b>
      {item.urgent && <span className="tag urgent">Urgent</span>}
      <Lang code={item.language}/>
    </div>
    <p className="cb-why">{item.reason || (item.source === 'queue' ? 'Asked for a call back while waiting in line' : 'Call back')}</p>
    <p className="cb-meta">{when}{item.attempts ? ` · tried ${item.attempts} of 3` : ''}{item.owner && !mine ? ` · ${item.owner} has it` : ''}</p>
    <div className="cb-acts">
      {!item.owner ? <button className="btn sm" disabled={busy} onClick={() => void run('claim')}><Icon name="phone"/>I'll call back</button>
        : mine ? <>
          {item.phone && <a className="btn sm primary" href={'tel:' + item.phone}><Icon name="phone"/>Call</a>}
          {RESULTS.map(([result, label]) => <button key={result} className="btn sm quiet" disabled={busy} onClick={() => void run('attempts', {result, note: ''})}>{label}</button>)}
        </> : null}
    </div>
    {error && <p className="why" role="alert"><Icon name="alert"/>{error}</p>}
  </li>
}

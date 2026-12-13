import { FormEvent, useState } from 'react'

type Callback={reference:string,owner:string,outcome:string|null,closed_by:string|null}
export default function VisitDesk({user}:{user:{username:string,role:string}}) {
  const [message, setMessage] = useState('')
  const [requests, setRequests] = useState<Callback[]>([])
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const { reference, ...fields } = Object.fromEntries(new FormData(event.currentTarget))
    try {
      const result = await fetch('/api/staff/bookings/' + encodeURIComponent(String(reference)) + '/visit', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(fields),
      })
      setMessage(result.ok ? 'Visit status saved.' : 'Check the active booking reference and all status fields.')
    } catch { setMessage('Unable to save. Check the connection.') }
  }
  async function loadRequests() {
    try {
      const response = await fetch('/api/staff/followups')
      if (!response.ok) throw Error()
      const rows: Callback[] = await response.json()
      setRequests(rows)
      setMessage(rows.length ? 'Follow-up requests loaded.' : 'No follow-up requests.')
    } catch { setMessage('Unable to load follow-up requests.') }
  }
  async function finish(event:FormEvent<HTMLFormElement>,reference:string){
    event.preventDefault()
    const outcome=new FormData(event.currentTarget).get('outcome')
    try{
      const r=await fetch('/api/staff/visits/'+encodeURIComponent(reference)+'/callback/close',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({outcome})})
      if(!r.ok)throw Error()
      await loadRequests()
    }catch{setMessage('Could not close the callback. Refresh the requests and retry.')}
  }
  return <section id="callback-desk" data-views="visits"><h2>Visit desk</h2><details><summary>Update a synthetic visit</summary>
    <form onSubmit={save}>
      <label>Visit reference <input name="reference" required /></label>
      <label>Queue status <input name="queue_status" required maxLength={140} /></label>
      <label>Billing status <input name="billing_status" required maxLength={140} /></label>
      <label>Report availability <input name="report_status" required maxLength={140} /></label>
      <button>Save visit status</button>
    </form></details><button onClick={loadRequests}>Show follow-up requests</button>
    <p aria-live="polite">{message}</p>{requests.map(c=><article key={c.reference}><strong>{c.reference}</strong>
      <p>Owner · {c.owner} · {c.outcome||'Pending'}{c.closed_by&&' · Closed by '+c.closed_by}</p>
      {!c.outcome&&(user.username===c.owner||user.role==='supervisor')&&<form onSubmit={e=>finish(e,c.reference)}>
        <label>Callback outcome <select required name="outcome" defaultValue=""><option value="">Select outcome</option>
          {['Reached patient','Left message','Unable to reach patient','Referred to reception'].map(o=><option key={o}>{o}</option>)}
        </select></label><button>Record outcome and close</button></form>}</article>)}</section>
}

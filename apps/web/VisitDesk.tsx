import { FormEvent, useState } from 'react'

export default function VisitDesk() {
  const [message, setMessage] = useState('')
  const [requests, setRequests] = useState<string[]>([])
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
      const rows: { reference: string }[] = await response.json()
      setRequests(rows.map(row => row.reference))
      setMessage(rows.length ? 'Follow-up requests loaded.' : 'No follow-up requests.')
    } catch { setMessage('Unable to load follow-up requests.') }
  }
  return <section><h2>Visit desk</h2><details><summary>Update a synthetic visit</summary>
    <form onSubmit={save}>
      <label>Visit reference <input name="reference" required /></label>
      <label>Queue status <input name="queue_status" required maxLength={140} /></label>
      <label>Billing status <input name="billing_status" required maxLength={140} /></label>
      <label>Report availability <input name="report_status" required maxLength={140} /></label>
      <button>Save visit status</button>
    </form></details><button onClick={loadRequests}>Show follow-up requests</button>
    <p aria-live="polite">{message}</p>{requests.map(ref => <p key={ref}>{ref}</p>)}</section>
}

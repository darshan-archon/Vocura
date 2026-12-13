import {Fragment} from 'react'
import {Icon, type IconName} from './Icons'

type View = {id: string, label: string, title: string, icon: IconName, group?: string, supervisor?: boolean}
export const VIEWS: View[] = [
  {id: 'overview', label: 'Overview', title: 'Overview', icon: 'grid'},
  {id: 'calls', label: 'Live calls', title: 'Live calls', icon: 'wave'},
  {id: 'handoffs', label: 'Handoffs', title: 'Staff handoffs', icon: 'alert'},
  {id: 'appointments', label: 'Appointments', title: 'Appointments', icon: 'cal'},
  {id: 'visits', label: 'Visit desk', title: 'Visit desk', icon: 'desk'},
  {id: 'registry', label: 'Registry', title: 'Patient registry', icon: 'book', group: 'Records'},
  {id: 'verify', label: 'Verification', title: 'Caller verification', icon: 'shield', group: 'Records'},
  {id: 'records', label: 'Record status', title: 'Hospital record status', icon: 'file', group: 'Records'},
  {id: 'coverage', label: 'Triage coverage', title: 'Triage coverage', icon: 'roster', group: 'Supervisor', supervisor: true},
  {id: 'guides', label: 'Reminder guides', title: 'Reminder guides', icon: 'bell', group: 'Supervisor', supervisor: true},
]

// The URL hash picks the view. Supervisor-only views fall back to Overview for other roles, as do unknown hashes.
export function resolveView(hash: string, supervisor: boolean): View {
  const id = hash === 'callback-desk' ? 'visits' : hash
  return VIEWS.find(view => view.id === id && (supervisor || !view.supervisor)) ?? VIEWS[0]
}

export type NavCounts = {calls: number | null, urgent: number | null}

export default function StaffNav({view, supervisor, counts}: {view: string, supervisor: boolean, counts: NavCounts}) {
  const visible = VIEWS.filter(item => supervisor || !item.supervisor)
  return <nav className="rail-nav" aria-label="Staff sections">
    {visible.map((item, i) => <Fragment key={item.id}>
      {item.group && item.group !== visible[i - 1]?.group && <><div className="sep" role="presentation"></div><div className="grp">{item.group}</div></>}
      <a href={'#' + item.id} aria-current={item.id === view ? 'page' : undefined}><Icon name={item.icon}/>{item.label}
        {item.id === 'calls' && counts.calls !== null && <span className="count num">{counts.calls}<span className="sr"> active</span></span>}
        {item.id === 'handoffs' && !!counts.urgent && <span className="badge num">{counts.urgent}<span className="sr"> urgent</span></span>}
      </a></Fragment>)}
  </nav>
}

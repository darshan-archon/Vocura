import PatientRecord from './PatientRecord'
import {useEffect,useRef,useState} from 'react'

type Offer={clinic:string,doctor:string,id:number,slot:string,expires:string}
type Visit={reminder_due:boolean,slot:string,clinic:string,doctor:string,visit_type:string,documents:string,preparation:string,location:string}
type Schedule={callback?:string|null,visit?:Visit,slots?:string[],offer?:Offer,waiting?:boolean,message?:string}
const slotTime=(s:string)=>s.replace('T',' ').slice(0,16)+' IST'
const deadline=(s:string)=>new Date(s).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST'

export function Appointments({id,token}:{id:string,token:string}){
  const [clinics,setClinics]=useState<{id:string,label:string}[]>([])
  const [clinic,setClinic]=useState('general')
  const [visitType,setVisitType]=useState('General visit')
  const [day,setDay]=useState('')
  const [period,setPeriod]=useState('any')
  const [state,setState]=useState<Schedule>({})
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const version=useRef(0)
  const active=useRef(false)
  useEffect(()=>{fetch('/api/clinics').then(r=>r.json()).then(setClinics).catch(()=>{})},[])
  async function send(action='view',slot?:string,offer?:number){
    if(active.current&&action==='view')return
    const current=++version.current
    active.current=true
    if(action!=='view')setBusy(true)
    try{
      const r=await fetch('/api/registry/requests/'+id+'/appointments',{method:'POST',
        headers:{'Content-Type':'application/json','X-Registry-Token':token},
        body:JSON.stringify({action,clinic,visit_type:visitType,day:day||null,period,slot,offer})})
      if(!r.ok)throw Error(r.status===409?'That opening is no longer available. Choose another time.':
        'Schedule unavailable. Check your verified session and try again.')
      const result=await r.json()
      if(current===version.current){setState(result);setError('')}
    }catch(e){if(current===version.current){setError((e as Error).message);setState({})}}
    finally{if(current===version.current){active.current=false;setBusy(false)}}
  }
  useEffect(()=>{
    setState({});setError('');setBusy(false);active.current=false
    void send()
    const timer=setInterval(()=>void send(),5000)
    return ()=>{version.current++;clearInterval(timer)}
  },[id,token,clinic,day,period,visitType])
  return <section><h2>Appointments</h2>{state.message?<p role="status">{state.message}</p>:<>
    <fieldset disabled={busy}><label>Department and doctor <select value={clinic} onChange={e=>setClinic(e.target.value)}>
      {clinics.map(c=><option key={c.id} value={c.id}>{c.label}</option>)}</select></label>
    <label>Visit type <select value={visitType} onChange={e=>setVisitType(e.target.value)}>{['General visit','New visit','Follow-up','referral'].map(v=><option key={v}>{v}</option>)}</select></label>
    <label>Preferred date <input type="date" value={day} onChange={e=>setDay(e.target.value)}/></label>
    <label>Time of day <select value={period} onChange={e=>setPeriod(e.target.value)}>
      <option value="any">Any time</option><option value="morning">Morning</option><option value="afternoon">Afternoon</option>
    </select></label>
    {state.slots?.map(s=><button key={s} onClick={()=>void send('book',s)}>Book {slotTime(s)}</button>)}
    {state.slots?.length===0&&<p>No matching appointments are available.</p>}
    {state.offer?<div role="status"><p>Waitlist opening · {state.offer.clinic}, {state.offer.doctor} · {slotTime(state.offer.slot)} · Accept by {deadline(state.offer.expires)}</p>
      <button onClick={()=>void send('accept',undefined,state.offer!.id)}>Accept offer</button>
      <button onClick={()=>void send('decline',undefined,state.offer!.id)}>Decline offer</button></div>:
      state.waiting?<p role="status">On the waitlist. Check here for an opening.</p>:
      state.slots&&<button onClick={()=>void send('join')}>Join waitlist with these preferences</button>}
    </fieldset></>}{state.visit&&<article><h3>{state.visit.reminder_due?'Pre-visit reminder':'Your visit details'}</h3>
      <p>{state.visit.visit_type} · {state.visit.clinic}, {state.visit.doctor} · {slotTime(state.visit.slot)}</p>
      <dl><dt>Documents</dt><dd>{state.visit.documents}</dd><dt>Preparation</dt><dd>{state.visit.preparation}</dd>
      <dt>Check-in location</dt><dd>{state.visit.location}</dd></dl>
      {state.callback&&<p>Callback · {state.callback}</p>}
      <PatientRecord ticket={id} token={token} kind="report"/><PatientRecord ticket={id} token={token} kind="billing"/></article>}{error&&<p role="alert">{error}</p>}</section>
}

export function StaffOffers(){
  const [rows,setRows]=useState<{patient:number,clinic:string,doctor:string,slot:string,expires:string}[]>([])
  const [error,setError]=useState(false)
  useEffect(()=>{
    let stopped=false
    async function refresh(){
      try{
        const r=await fetch('/api/staff/waitlist',{cache:'no-store'})
        if(!r.ok)throw Error()
        const data=await r.json()
        if(!stopped){setRows(data);setError(false)}
      }catch{if(!stopped)setError(true)}
    }
    void refresh()
    const timer=setInterval(refresh,5000)
    return ()=>{stopped=true;clearInterval(timer)}
  },[])
  return <section data-views="appointments"><h2>Pending waitlist offers</h2>{error?<p>Offers unavailable.</p>:rows.length?
    <ul>{rows.map(r=><li key={r.patient}>Patient {r.patient} · {r.clinic}, {r.doctor} · {slotTime(r.slot)} · Expires {deadline(r.expires)}</li>)}</ul>:
    <p>No pending offers.</p>}</section>
}

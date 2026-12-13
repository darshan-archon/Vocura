import {Appointments} from './Appointments'
import {FormEvent, useEffect, useState} from 'react'

type Mode='lookup'|'register'
type Ticket={id:string,token:string,mode:Mode,state:string,patient?:number,bound?:string}
type CallAccess={call:string,secret:string}
const storage='vocura.registry'
export function registryTicket():Ticket|null {
  try{return JSON.parse(sessionStorage.getItem(storage)||'null')}catch{return null}
}
function save(t:Ticket|null){
  if(t)sessionStorage.setItem(storage,JSON.stringify(t))
  else sessionStorage.removeItem(storage)
}
export function releaseRegistry(call:string){
  if(registryTicket()?.bound===call)save(null)
}
export function admissionIdentity(){
  const t=registryTicket()
  if(!t||t.bound||t.state==='closed')return {}
  return t.state==='verified'?{registry_ref:t.id,registry_token:t.token}:{registry_mode:t.mode}
}
export function markLinked(call:string){
  const t=registryTicket()
  if(t?.state==='verified')save({...t,bound:call})
}
async function request(t:Ticket, suffix='', body?:unknown){
  const response=await fetch('/api/registry/requests/'+t.id+suffix,{method:body?'POST':'GET',cache:'no-store',
    headers:{'X-Registry-Token':t.token,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
  if(!response.ok)throw Error(response.status===404?'Request unavailable or expired. Start again.':
    response.status===429?'Too many requests. Please contact reception or try later.':
    response.status===409?'This call already has a patient workflow. Start a new call to continue.':'Check the details and try again.')
  return response.json()
}
export default function PatientRegistry({callAccess,voiceMode}:{callAccess:CallAccess|null,voiceMode:Mode|null}){
  const [ticket,setTicket]=useState<Ticket|null>(registryTicket)
  const [mode,setMode]=useState<Mode>('lookup')
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [delivery,setDelivery]=useState('')
  useEffect(()=>{void fetch('/api/registry/delivery').then(r=>r.json()).then(v=>setDelivery(v.channel)).catch(()=>{})},[])
  function update(t:Ticket|null){save(t);setTicket(t)}
  useEffect(()=>{
    const current=registryTicket()
    if(!callAccess && current?.bound){update(null);return}
    setTicket(current)
  },[callAccess])
  useEffect(()=>{if(voiceMode){setMode(voiceMode); document.getElementById('patient-identity')?.scrollIntoView({block:'nearest'})}},[voiceMode])
  useEffect(()=>{
    if(!ticket||ticket.bound||ticket.state==='closed')return
    let stopped=false
    const timer=setInterval(async()=>{
      try{
        const info=await request(ticket)
        if(!stopped && registryTicket()?.id===ticket.id && info.state!==ticket.state && registryTicket()?.state===ticket.state)
          update({...ticket,...info})
      }catch(err){
        if(!stopped && (err as Error).message.includes('expired') && registryTicket()?.id===ticket.id)
          update({...ticket,state:'closed'})
      }
    },3500)
    return ()=>{stopped=true;clearInterval(timer)}
  },[ticket])
  async function start(e:FormEvent<HTMLFormElement>){
    e.preventDefault();setError('');setBusy(true)
    const fields=Object.fromEntries(new FormData(e.currentTarget))
    const t:Ticket={id:crypto.randomUUID(),token:crypto.randomUUID().replaceAll('-','')+crypto.randomUUID().replaceAll('-',''),mode,state:'waiting'}
    try{
      const result=await request(t,'/start',{...fields,mode,patient_number:fields.patient_number||null,
        call:callAccess?.call,call_secret:callAccess?.secret})
      update({...t,...result})
    }catch(err){setError((err as Error).message)}finally{setBusy(false)}
  }
  async function connect(t:Ticket){
    if(callAccess && !t.bound){
      await request(t,'/bind',callAccess)
      update({...t,bound:callAccess.call})
    }
  }
  async function verify(e:FormEvent<HTMLFormElement>){
    e.preventDefault();if(!ticket)return
    setError('');setBusy(true)
    try{
      const result=await request(ticket,'/verify',{code:new FormData(e.currentTarget).get('code')})
      if(result.state==='invalid'){setError('Code could not be verified. Check the code or contact reception.');return}
      const t={...ticket,...result}
      update(t)
      if(t.state==='verified')await connect(t)
    }catch(err){setError((err as Error).message)}finally{setBusy(false)}
  }
  return <section id="patient-identity" className="card"><h2>Patient identification</h2>
    {!ticket?<form onSubmit={start}><label>Patient workflow <select value={mode} onChange={e=>setMode(e.target.value as Mode)}>
      <option value="lookup">Find my patient record</option><option value="register">Register as a new patient</option></select></label>
      <label>Full name <input name="full_name" autoComplete="name" required minLength={2} maxLength={100}/></label>
      <label>Date of birth <input name="birth_date" type="date" required/></label>
      {mode==='lookup'?<label>Patient number (optional) <input name="patient_number" inputMode="numeric" pattern="[0-9]{1,14}"/></label>:
        <label>Contact email <input name="email" type="email" required maxLength={254}/></label>}
      <button disabled={busy}>{mode==='lookup'?'Find my record':'Start registration'}</button></form>:<>
      <p>Request reference <code>{ticket.id}</code></p>
      {ticket.state==='review'?<p role="status">Reception is reviewing your registration. Keep this page open or return in this tab.</p>:
      ticket.state==='closed'?<p role="status">This request has closed. Contact reception or start again.</p>:
      ticket.state==='verified'?<><p role="status">Identity verified · Patient number <b>{ticket.patient}</b></p>
        {callAccess&&!ticket.bound?<button onClick={()=>connect(ticket).catch(err=>setError(err.message))}>Use this record on my call</button>:
        <p>{ticket.bound?'Your verified record is linked to this call.':'Start a voice call to book with this record.'}</p>}</>:
      <form onSubmit={verify}><p>{ticket.mode==='lookup'?'If your details match, a code goes to the contact on file.':'A code goes to the registration contact.'} {delivery==='demo'?'This installation delivers codes to the demo mailbox. Reception can assist.':'Check your email for the six-digit code.'}</p>
        <label>Verification code <input name="code" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required/></label>
        <button disabled={busy}>Verify identity</button></form>}
      {!ticket.bound&&<button type="button" onClick={()=>{update(null);setError('')}}>Start again</button>}</>}
    {ticket?.state==='verified'&&!ticket.bound&&!callAccess&&<Appointments key={ticket.id} id={ticket.id} token={ticket.token}/>}
    {error&&<p role="alert">{error}</p>}</section>
}

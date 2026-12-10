import {FormEvent,useEffect,useState} from 'react'

type Grant={id:string,reference:string,actor:string,scope:string}

export default function Access(){
  const [actor,setActor]=useState('patient')
  const [notice,setNotice]=useState('')
  const [grants,setGrants]=useState<Grant[]>([])
  async function refresh(){
    const response=await fetch('/api/staff/access')
    if(response.ok)setGrants(await response.json())
  }
  useEffect(()=>{void refresh().catch(()=>setNotice('Unable to load active permissions.'))},[])
  async function issue(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    const data=Object.fromEntries(new FormData(event.currentTarget))
    try{
      const response=await fetch('/api/staff/access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
      if(!response.ok)throw Error()
      const {patient,code}=await response.json()
      setNotice('Patient '+patient+' · One-time code '+code+' · Valid for ten minutes.')
      await refresh()
    }catch{setNotice('Issuance failed. Check the reference, scope and reviewed records.')}
  }
  async function revoke(id:string){
    const response=await fetch('/api/staff/access/'+id+'/revoke',{method:'POST'})
    setNotice(response.ok?'Access revoked.':'Revocation failed.')
    await refresh()
  }
  return <section><h2>Caller verification</h2>
    <p>Check the caller’s identity against the hospital record. For a proxy, review the patient’s recorded consent and select the permitted scope. Give the code through the verified contact channel.</p>
    <form onSubmit={issue}><p><label>Appointment reference or intake draft reference <input name="reference" required/></label></p>
    <p><label>Caller role <select name="actor" value={actor} onChange={e=>{setActor(e.target.value);setNotice('')}}><option value="patient">Patient</option><option value="proxy">Proxy</option></select></label></p>
    <p><label>Reviewed identity record ID <input name="identity_record" required maxLength={80}/></label></p>
    {actor==='proxy'&&<p><label>Reviewed consent record ID <input name="consent_record" required maxLength={80}/></label></p>}
    <p><label>Authorized scope <select key={actor} name="scope" defaultValue={actor==='proxy'?'view':'reschedule'}><option value="view">View appointment</option><option value="reschedule">View and reschedule</option>{actor==='patient'&&<><option value="intake">Resume intake and book first visit</option><option value="visit">Manage visit and follow-up</option><option value="status">Read billing and report status</option></>}</select></label></p>
    <button>Issue one-time code</button></form><p aria-live="polite" data-testid="access-notice">{notice}</p>
    {grants.map(g=><p key={g.id}>{g.reference} · {g.actor} · {g.scope} <button onClick={()=>void revoke(g.id)}>Revoke access</button></p>)}</section>
}

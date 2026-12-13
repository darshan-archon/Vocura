import {useEffect,useState} from 'react'

type Guide={clinic:string,department:string,visit_type:string,documents:string,preparation:string,location:string}
export default function ReminderGuides(){
  const [guides,setGuides]=useState<Guide[]>([])
  const [index,setIndex]=useState(0)
  const [status,setStatus]=useState('')
  const [busy,setBusy]=useState(false)
  const [open,setOpen]=useState(true)
  useEffect(()=>{fetch('/api/staff/reminder-guides').then(async r=>{
    if(!r.ok)throw Error()
    setGuides(await r.json())
  }).catch(()=>setStatus('Guides unavailable.'))},[])
  const guide=guides[index]
  return <details className="card" data-views="guides" open={open} onToggle={e=>setOpen(e.currentTarget.open)}><summary>Approved reminder guides</summary>{guide&&<form key={index} onSubmit={async e=>{
    e.preventDefault()
    const fields=Object.fromEntries(new FormData(e.currentTarget))
    setBusy(true)
    try{
      const response=await fetch('/api/staff/reminder-guides',{method:'PUT',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...guide,...fields})})
      if(!response.ok)throw Error()
      setGuides(guides.map((g,i)=>i===index?{...g,...fields}:g))
      setStatus('Approved guide saved.')
    }catch{setStatus('Could not save guide.')}finally{setBusy(false)}
  }}><fieldset disabled={busy}><label>Clinic and visit type <select value={index} onChange={e=>{setIndex(Number(e.target.value));setStatus('')}}>
    {guides.map((g,i)=><option key={i} value={i}>{g.department} · {g.visit_type}</option>)}</select></label>
    <label>Document checklist <textarea required maxLength={800} name="documents" defaultValue={guide.documents}/></label>
    <label>Approved preparation <textarea required maxLength={800} name="preparation" defaultValue={guide.preparation}/></label>
    <label>Check-in location <textarea required maxLength={800} name="location" defaultValue={guide.location}/></label>
    <button>Approve and save</button></fieldset></form>}<p role="status">{status}</p></details>
}

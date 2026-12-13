import {FormEvent,useEffect,useState} from 'react'

type Candidate={patient_no:number,full_name:string,birth_date:string|null,email:string|null}
type Review={id:string,mode:string,full_name:string,birth_date:string,email:string,supplied_number:number|null,candidates:Candidate[]}
async function api(path:string,body?:unknown){
  const r=await fetch('/api/staff/registry/'+path,{method:body?'POST':'GET',cache:'no-store',
    headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined})
  if(!r.ok){const data=await r.json();throw Error(typeof data.detail==='string'?data.detail:'Check the submitted details.')}
  return r.json()
}
export default function RegistryDesk({supervisor}:{supervisor:boolean}){
  const [rows,setRows]=useState<Review[]>([])
  const [notice,setNotice]=useState('')
  const [mail,setMail]=useState('')
  async function load(){try{setRows(await api('reviews'))}catch(e){setNotice((e as Error).message)}}
  useEffect(()=>{void load()},[])
  async function resolve(e:FormEvent<HTMLFormElement>,row:Review){
    e.preventDefault()
    const fields=new FormData(e.currentTarget)
    const choice=String(fields.get('choice'))
    try{
      await api('reviews/'+row.id,{action:choice.startsWith('use-')?'existing':choice,
        patient_number:choice.startsWith('use-')?Number(choice.slice(4)):null,note:fields.get('note'),
        candidates:row.candidates.map(c=>c.patient_no)})
      setNotice('Review decision saved.');await load()
    }catch(err){setNotice((err as Error).message)}
  }
  return <section data-views="registry"><h2>Patient registry desk</h2><h3>Possible duplicates</h3>
    <button onClick={()=>void load()}>Refresh review queue</button>
    {!rows.length&&<p>No requests awaiting review.</p>}
    {rows.map(row=><form key={row.id} data-request={row.id} onSubmit={e=>void resolve(e,row)}>
      <p><b>{row.full_name}</b> · {row.birth_date} · {row.mode} · {row.email}</p>
      <p>Request <code>{row.id}</code>{row.supplied_number&&' · Supplied patient number '+row.supplied_number}</p>
      <ul>{row.candidates.map(c=><li key={c.patient_no}>Patient {c.patient_no} · {c.full_name||'Name unavailable'} · {c.birth_date||'Birth date unavailable'} · {c.email||'Contact needs supervisor review'}</li>)}</ul>
      <label>Review decision <select name="choice" required defaultValue=""><option value="" disabled>Select a decision</option>
        {row.candidates.filter(c=>c.email).map(c=><option key={c.patient_no} value={'use-'+c.patient_no}>Use existing patient {c.patient_no}</option>)}
        {row.mode==='register'&&<option value="distinct">Confirmed distinct patient</option>}
        <option value="reject">Close without linking</option></select></label>
      <label>Review evidence <input name="note" required minLength={2} maxLength={240}/></label>
      <button>Save review decision</button></form>)}
    {supervisor&&<><details><summary>Add reviewed details to a legacy patient</summary>
      <form onSubmit={async e=>{
        e.preventDefault();const form=e.currentTarget
        try{await api('profiles',Object.fromEntries(new FormData(form)));setNotice('Legacy patient details recorded.');form.reset();await load()}
        catch(err){setNotice((err as Error).message)}
      }}><label>Existing patient number <input name="patient_number" type="number" required min={1}/></label>
        <label>Reviewed full name <input name="full_name" required/></label><label>Reviewed birth date <input name="birth_date" type="date" required/></label>
        <label>Contact email on file <input name="email" type="email" required/></label>
        <label>Source record reviewed <input name="source" required minLength={2}/></label><button>Save legacy details</button></form></details>
      <details onToggle={e=>{if(!e.currentTarget.open)setMail('')}}><summary>Demo verification mailbox</summary>
        <form onSubmit={async e=>{
          e.preventDefault();setMail('')
          try{const m=await api('demo-mail/'+encodeURIComponent(String(new FormData(e.currentTarget).get('ref')).trim()));setMail(m.recipient+' · '+m.code)}
          catch(err){setMail((err as Error).message)}
        }}><label>Verification request reference <input name="ref" required onChange={()=>setMail('')}/></label>
          <button>Read demo message</button></form><p aria-live="polite">{mail}</p></details></>}
    <p role="status">{notice}</p></section>
}

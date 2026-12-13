import {FormEvent, useState} from 'react'

const choices = {billing: ['Processing', 'Payment due', 'Settled'], report: ['Processing', 'Ready for collection']}

export default function RecordStatus(){
  const [kind,setKind]=useState<keyof typeof choices>('billing')
  const [notice,setNotice]=useState('')
  async function save(event:FormEvent<HTMLFormElement>){
    event.preventDefault()
    const data=new FormData(event.currentTarget)
    const ref=String(data.get('reference')).trim().toUpperCase()
    try{
      const response=await fetch('/api/staff/visits/'+encodeURIComponent(ref)+'/records',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,status:data.get('status')})})
      if(!response.ok)throw Error()
      setNotice('Recorded '+kind+' status for '+ref+'.')
    }catch{setNotice('Could not save the status. Check the appointment reference and retry.')}
  }
  return <section data-views="records"><h2>Hospital record status</h2>
    <form onSubmit={save}>
      <p><label>Visit reference <input required name="reference"/></label></p>
      <p><label>Record <select value={kind} onChange={e=>setKind(e.target.value as keyof typeof choices)}>
        <option value="billing">Billing</option><option value="report">Report</option></select></label></p>
      <p><label>Verified status <select key={kind} name="status">{choices[kind].map(value=>
        <option key={value}>{value}</option>)}</select></label></p>
      <button>Save status</button>
    </form><p role="status">{notice}</p>
  </section>
}

import {useEffect, useState} from 'react'

export default function DutyRoster(){
  const [nurses,setNurses]=useState<string[]>([])
  const [selected,setSelected]=useState('')
  const [ready,setReady]=useState(false)
  const [message,setMessage]=useState('')
  async function load(){
    setReady(false)
    try{
      const response=await fetch('/api/staff/triage-duty')
      if(!response.ok)throw Error()
      const roster=await response.json()
      setNurses(roster.nurses)
      setSelected(roster.assigned || '')
      setMessage('')
      setReady(true)
    }catch{setMessage('Could not load the duty roster.')}
  }
  useEffect(()=>{void load()},[])
  async function save(){
    setReady(false)
    try{
      const response=await fetch('/api/staff/triage-duty',{method:'PUT',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({nurse:selected || null})})
      if(!response.ok)throw Error()
      setMessage(selected?'New urgent calls will go to '+selected+'.':'New urgent calls will go directly to supervisors.')
    }catch{setMessage('Could not save the assignment. Reload the roster and retry.')}
    finally{setReady(true)}
  }
  return <section data-views="coverage"><h2>Triage coverage</h2>
    <label>On-duty nurse <select value={selected} disabled={!ready} onChange={e=>setSelected(e.target.value)}>
      <option value="">No nurse on duty</option>
      {nurses.map(name=><option key={name}>{name}</option>)}
    </select></label>
    <button disabled={!ready} onClick={()=>void save()}>Save assignment</button>
    <button onClick={()=>void load()}>Reload roster</button>
    {message&&<p role="status">{message}</p>}
  </section>
}

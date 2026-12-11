import {useState} from 'react'

type Result={source:string,status:string|null,updated_at:string|null,unavailable:boolean}

export default function PatientRecord({ticket,token,kind}:{ticket:string,token:string,kind:'report'|'billing'}){
  const [result,setResult]=useState<Result|null>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function check(){
    setBusy(true);setError('')
    try{
      const response=await fetch('/api/registry/requests/'+ticket+'/records/'+kind,{
        headers:{'X-Registry-Token':token},cache:'no-store'})
      if(!response.ok)throw Error()
      setResult(await response.json())
    }catch{setResult(null);setError('Unable to check this record. Verify your session and try again.')}
    finally{setBusy(false)}
  }
  return <div><button disabled={busy} onClick={check}>{busy?'Checking…':'Check '+kind+' status'}</button>
    {result&&<p role="status">{result.source}{result.unavailable?' unavailable · Last known status':''} · {result.status||'No verified status available'}
    {result.updated_at&&' · Last updated '+new Date(result.updated_at).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST'}</p>}
    {error&&<p role="alert">{error}</p>}</div>
}

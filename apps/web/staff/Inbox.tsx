import {useCallback,useEffect,useRef,useState} from 'react'
import {Icon} from '../ui/Icons'
import {useSetting} from './alerts'
type Feed={items:{id:string,at:string,urgent:boolean,read:boolean}[],linked:boolean,key:string|null}

async function request(path:string,method='GET',body?:unknown){
  const result=await fetch('/api/staff/'+path,{method,cache:'no-store',signal:AbortSignal.timeout(8000),
    ...(body?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})})
  if(!result.ok) throw Error()
  return result.json()
}

export function Inbox({revision}:{revision:string}){
  const dialog=useRef<HTMLDialogElement>(null)
  const seq=useRef(0)
  const [data,setData]=useState<Feed>()
  const [error,setError]=useState(false)
  const [feedback,setFeedback]=useState('')
  const [busy,setBusy]=useState(false)
  const load=useCallback(async()=>{
    const id=++seq.current
    try{
      const next=await request('notices')
      if(id===seq.current){setData(next);setError(false)}
    }catch{if(id===seq.current)setError(true)}
  },[])
  useEffect(()=>{
    void load()
    const refresh=()=>{if(!document.hidden)void load()}
    const timer=setInterval(refresh,12000)
    document.addEventListener('visibilitychange',refresh)
    return ()=>{seq.current++;clearInterval(timer);document.removeEventListener('visibilitychange',refresh)}
  },[load,revision])
  const [routine,setRoutine]=useSetting('vocura.notices.routine',true)
  const visible=data?.items?.filter(item=>routine||item.urgent)??[]
  const unread=visible.filter(item=>!item.read).length
  const available='serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
  async function update(id?:string){
    setBusy(true);setFeedback('')
    try{
      if(id==='all')await request('notices/read','POST',visible.filter(item=>!item.read).map(item=>item.id))
      else if(id)await request('notices/'+encodeURIComponent(id)+'/read','POST')
      else if(data?.linked){
        await request('device','DELETE')
        const reg=await navigator.serviceWorker.getRegistration()
        await (await reg?.pushManager.getSubscription())?.unsubscribe()
      }else if(data?.key){
        if(await Notification.requestPermission()!=='granted'){
          setFeedback('Allow notifications in browser settings to enable push.');return
        }
        const reg=await navigator.serviceWorker.getRegistration()
        if(!reg?.active)throw Error()
        const sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:data.key})
        await request('device','PUT',sub.toJSON())
      }
      await load()
    }catch{setFeedback('Update failed. Check the connection and browser settings.')}
    finally{setBusy(false)}
  }
  return <>
    <button className="v4-entry" aria-label={'Desk updates, '+unread+' unread'} onClick={()=>{dialog.current?.showModal();void load()}}>
      <Icon name="bell"/><span>Desk updates</span>{unread>0&&<b>{unread}</b>}
    </button>
    <dialog className="v4-panel" ref={dialog} aria-label="Desk updates">
      <div className="v4-head"><h2>Desk updates</h2><button aria-label="Close" onClick={()=>dialog.current?.close()}>×</button></div>
      <p>Reading an update won’t answer the call or silence urgent alerts.</p>
      {!error&&unread>0&&<button className="btn" disabled={busy} onClick={()=>void update('all')}>Mark all as read</button>}
      {error?<button className="btn" onClick={()=>void load()}>Updates unavailable · Retry</button>:
        !data?<p role="status">Checking the desk…</p>:!data.items.length?<p className="v4-empty">No calls waiting for staff</p>:
        !visible.length?<p className="v4-empty">No urgent calls waiting · Routine updates hidden</p>:
        visible.map(item=><article key={item.id}>
          <strong>{item.urgent?'Urgent caller waiting':'Staff requested'}</strong>
          <time dateTime={item.at}>{new Date(item.at).toLocaleTimeString()}</time>
          {item.read&&<span>Read</span>}
          {!item.read&&<button className="btn" disabled={busy} onClick={()=>void update(item.id)}>Mark read</button>}
        </article>)}
      <a className="btn primary" href="#live" onClick={()=>dialog.current?.close()}>Open live desk</a>
      <label className="v4-pref"><input type="checkbox" checked={routine} onChange={e=>setRoutine(e.target.checked)}/>Show routine requests in this inbox</label>
      <details><summary>Push to this device</summary>
        <p>All waiting calls for this staff session, including routine requests. Lock-screen alerts contain no caller details.</p>
        {!available?<p>Push unavailable. On iPhone, install from Safari and open from the Home Screen.</p>:
         data?.key||data?.linked?<button disabled={busy} className="btn" onClick={()=>void update()}>{data.linked?'Disable push':'Enable push'}</button>:
         <p>Push is not configured for this desk.</p>}
      </details>
      <span role="status">{feedback}</span>
    </dialog>
  </>
}

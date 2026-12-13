import {useEffect,useRef,useState} from 'react'
import {Room,RoomEvent,Track} from 'livekit-client'
import ActiveCalls,{type SupervisionMode} from './ActiveCalls'

export type HandoffEvent={kind:string,at:string,detail:Record<string,string|boolean>}
export type Handoff={call:string,reason:string,state:string,urgency:string,summary:string,owner:string|null,context:Record<string,string>,assignedNurse?:string,destination?:string,canAccept:boolean,canResolve:boolean,history:HandoffEvent[],ended?:boolean}

// Staff-facing stage of one call: the latest server event wins (so a supervisor picking up a fallback goes
// Accepted, Joining, Joined), plus this tab's own join attempt. Only the server marks "joined".
export const STAGES:Record<string,string>={requested:'Queued',alerted:'Alert delivered',accepted:'Accepted',joined:'Joined',connection_lost:'Connection lost',fallback:'Failed or timed out',failed:'Failed or timed out'}
export function takeoverStage(item:Handoff,joining:string|null,failed:string|undefined){
  if(item.ended)return item.history.some(event=>event.kind==='joined')?'Joined':'Failed or timed out'
  if(failed&&joining!==item.call)return 'Failed or timed out'
  const last=[...item.history].reverse().find(event=>event.kind in STAGES)
  const stage=last?STAGES[last.kind]:'Queued'
  if(joining===item.call&&stage!=='Joined')return 'Joining'
  if(stage==='Queued'&&item.state==='Staff microphone connected')return 'Joined'
  if(stage==='Queued'&&item.state.startsWith('Fallback'))return 'Failed or timed out'
  return stage
}
export function grantRoom(token:string){
  try{
    const part=token.split('.')[1].replace(/-/g,'+').replace(/_/g,'/')
    return JSON.parse(atob(part.padEnd(part.length+(4-part.length%4)%4,'='))).video?.room as string|undefined
  }catch{return undefined}
}

export default function Handoffs({nurse=false,supervisor=false}:{nurse?:boolean,supervisor?:boolean}){
  const [items,setItems]=useState<Handoff[]>([])
  const [microphone,setMicrophone]=useState<boolean|null>(null)
  const [connectionState,setConnectionState]=useState('')
  const [joined,setJoined]=useState(false)
  const [error,setError]=useState('')
  const [joining,setJoining]=useState<string|null>(null)
  const [failed,setFailed]=useState<Record<string,string>>({})
  const [held,setHeld]=useState<string[]|null>(null)
  const releaseTimer=useRef<number|undefined>(undefined)
  const room=useRef<Room|null>(null)
  const accepting=useRef(false)
  useEffect(()=>{
    let stopped=false
    let timer:ReturnType<typeof setTimeout>
    async function refresh(){
      try{
        const response=await fetch('/api/staff/handoffs')
        if(!response.ok)throw Error('Staff queue unavailable')
        const data=await response.json()
        if(!stopped)setItems(data)
      }catch{if(!stopped)setError('Staff queue unavailable')}
      finally{if(!stopped)timer=setTimeout(refresh,2000)}
    }
    void refresh()
    return ()=>{stopped=true;clearTimeout(timer);clearTimeout(releaseTimer.current);void room.current?.disconnect()}
  },[])
  // Keep row order while the pointer is over the queue so a new urgent call cannot move a row under a click.
  // The hold lifts when the pointer leaves or after three seconds; calls that arrive meanwhile are appended.
  function holdQueue(ids:string[]){
    setHeld(previous=>previous??ids)
    clearTimeout(releaseTimer.current)
    releaseTimer.current=window.setTimeout(()=>setHeld(null),3000)
  }
  function releaseQueue(){clearTimeout(releaseTimer.current);setHeld(null)}
  const rows=held?[...held.flatMap(id=>items.filter(item=>item.call===id)),...items.filter(item=>!held.includes(item.call))]:items
  async function accept(call:string,mode?:SupervisionMode){
    if(room.current||accepting.current)return
    accepting.current=true
    setJoining(call)
    setConnectionState('Connecting to call '+call.slice(0,8))
    setFailed(({[call]:_,...rest})=>rest)
    const connection=new Room()
    room.current=connection
    setError('')
    connection.on(RoomEvent.TrackSubscribed,(track,_publication,participant)=>{
      if(track.kind===Track.Kind.Audio){
        const element=track.attach()
        element.dataset.speaker=participant.identity
        document.body.appendChild(element)
      }
    })
    connection.on(RoomEvent.TrackUnsubscribed,track=>track.detach().forEach(el=>el.remove()))
    const ready=(mode==='listen'?'Listening':mode==='join'?'Joined conversation':'Connected for takeover')+' · '+call.slice(0,8)
    connection.on(RoomEvent.Reconnecting,()=>setConnectionState('Reconnecting · '+call.slice(0,8)))
    connection.on(RoomEvent.Reconnected,()=>setConnectionState(ready))
    connection.on(RoomEvent.Disconnected,()=>{if(room.current===connection){room.current=null;setJoined(false);setMicrophone(null);setConnectionState('Disconnected')}})
    try{
      const response=mode
        ?await fetch('/api/staff/calls/'+call+'/supervision',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode})})
        :await fetch('/api/staff/handoffs/'+call+'/accept',{method:'POST'})
      if(response.status===409){
        room.current=null
        const detail=(await response.json()).detail || 'This call is unavailable'
        setFailed(old=>({...old,[call]:detail}))
        setConnectionState('')
        setError(detail)
        return
      }
      if(!response.ok)throw Error('Could not accept call')
      const {token,rtc_url,call:granted}=await response.json()
      if(granted!==call||grantRoom(token)!==call){
        room.current=null
        setFailed(old=>({...old,[call]:'This grant does not match the selected call'}))
        setConnectionState('')
        setError('This grant does not match the selected call')
        return
      }
      await connection.connect(rtc_url || (location.protocol==='https:'?'wss://'+location.host+'/media':'ws://'+location.hostname+':7880'),token)
      await connection.startAudio()
      if(mode!=='listen'){
        await connection.localParticipant.setMicrophoneEnabled(true)
        setMicrophone(connection.localParticipant.isMicrophoneEnabled)
      }else setMicrophone(null)
      setConnectionState(ready)
      setJoined(true)
    }catch{
      await connection.disconnect()
      room.current=null
      setFailed(old=>({...old,[call]:'Could not connect'}))
      setConnectionState('Connection failed')
      setError('Could not connect to the caller. Check microphone access and retry.')
    }finally{accepting.current=false;setJoining(null)}
  }
  async function toggleMicrophone(){
    const connection=room.current
    if(!connection || microphone===null)return
    try{
      await connection.localParticipant.setMicrophoneEnabled(!microphone)
      if(room.current===connection)setMicrophone(connection.localParticipant.isMicrophoneEnabled)
    }catch{setError('Could not change the staff microphone. Check device access.')}
  }
  async function handback(call:string){
    const response=await fetch('/api/staff/calls/'+call+'/handback',{method:'POST'}).catch(()=>null)
    if(!response?.ok)setError('Hand-back failed. Check the handoff outcome and retry.')
    else {setError('');setConnectionState('Returned to AI · '+call.slice(0,8))}
  }
  return <section>{supervisor&&<ActiveCalls busy={joined||joining!==null} connect={accept} handback={handback}/>}
    {connectionState&&<p role="status">{connectionState}</p>}<h2>{nurse?'My triage queue':'Staff handoffs'}</h2>{error&&<p role="alert">{error}</p>}
    {joined&&microphone!==null&&<button onClick={()=>void toggleMicrophone()}>{microphone?'Mute staff microphone':'Enable staff microphone'}</button>}
    {joined&&<button onClick={()=>void room.current?.disconnect()}>Leave staff call</button>}
    {items.length===0?<p>No handoff requests.</p>:<ul data-held={held?'true':undefined} onPointerMove={()=>holdQueue(items.map(item=>item.call))} onPointerLeave={releaseQueue}>{rows.map(item=>
      <li key={item.call} data-call={item.call} data-stage={takeoverStage(item,joining,failed[item.call])}><p><strong>{item.urgency}</strong> · {item.reason} · {item.state} {item.owner&&' · '+item.owner}</p>
        <p role="status">{takeoverStage(item,joining,failed[item.call])}{failed[item.call]&&' · '+failed[item.call]}</p>
        {item.destination&&<p>Routed to {item.destination}{item.assignedNurse&&' · Assigned nurse: '+item.assignedNurse}</p>}
        <p>{item.summary}</p>
        {Object.entries(item.context).map(([label,value])=><p key={label}>{label}: {value}</p>)}
        {item.canResolve&&<form onSubmit={async e=>{
          e.preventDefault()
          const note=new FormData(e.currentTarget).get('note')
          try{
            const res=await fetch('/api/staff/handoffs/'+item.call+'/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note})})
            if(!res.ok)throw Error()
            setItems(old=>old.filter(i=>i.call!==item.call))
          }catch{setError('Resolution failed. Refresh the queue and retry.')}
        }}><strong role="alert">{item.destination==='Triage nurse'?'Record the handoff outcome':'Supervisor follow-up required'}</strong><label>Outcome <input name="note" required maxLength={500}/></label><button>{item.destination==='Triage nurse'?'Complete handoff':'Resolve fallback'}</button></form>}
        {item.canAccept&&<button disabled={joined||joining!==null} onClick={()=>void accept(item.call)}>Accept and join</button>}</li>)}</ul>}
  </section>
}


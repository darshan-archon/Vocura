import {Fragment,useEffect,useRef,useState} from 'react'
import {Room,RoomEvent,Track} from 'livekit-client'
import {createPortal} from 'react-dom'
import ActiveCalls,{type SupervisionMode} from './ActiveCalls'
import {Icon} from './Icons'
import NurseQueue from './NurseQueue'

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

// Optional callbacks let the dashboard summary reuse this component's own data; they add no fetches.
type HandoffsProps={nurse?:boolean,username?:string,supervisor?:boolean,onCounts?:(counts:{open:number,urgent:number})=>void,onCalls?:(count:number)=>void,onTimeline?:(call:string)=>void}

// Time since the first history event, m:ss, ticking each second. Shows nothing without a timestamp.
function Waiting({since}:{since?:string}){
  const [now,setNow]=useState(Date.now())
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),1000);return()=>clearInterval(timer)},[])
  const start=since?Date.parse(since):NaN
  if(Number.isNaN(start))return null
  const seconds=Math.max(0,Math.floor((now-start)/1000))
  return <span className="t num">{Math.floor(seconds/60)}:{String(seconds%60).padStart(2,'0')} waiting</span>
}

const STEPS=['Queued','Alert delivered','Accepted','Joining','Joined']
const FAILED=['Failed or timed out','Connection lost']
const REACHED:Record<string,string>={requested:'Queued',alerted:'Alert delivered',accepted:'Accepted',joined:'Joined'}
// The stage chain from takeoverStage as a stepper: done, current, pending; a failed stage ends the chain in red.
function Stepper({item,stage}:{item:Handoff,stage:string}){
  const steps=STEPS.filter(step=>step!=='Alert delivered'||item.destination||stage==='Alert delivered')
  const failed=FAILED.includes(stage)
  const reached=Math.max(0,...item.history.map(event=>steps.indexOf(REACHED[event.kind])))
  const current=failed?steps.length:stage==='Joined'?steps.length:Math.max(0,steps.indexOf(stage))
  const shown=failed?steps.slice(0,reached+1):steps
  const parts=shown.map((step,i)=>{
    const state=i<current&&(!failed||i<=reached)?'done':i===current?'now':''
    return {step,state}
  })
  if(failed)parts.push({step:stage,state:'bad'})
  const prefix:Record<string,string>={done:'Completed: ',now:'Current: ',bad:'Problem: ',pending:'Pending: '}
  return <div className="stepper" role="status" aria-label="Takeover progress">{parts.map((part,i)=>
    <Fragment key={part.step}>{i>0&&<i aria-hidden="true"></i>}
      <span className={part.state||undefined} aria-current={part.state==='now'?'step':undefined}><span className="sr">{prefix[part.state||'pending']}</span>{part.step}</span></Fragment>)}</div>
}

export default function Handoffs({nurse=false,username,supervisor=false,onCounts,onCalls,onTimeline}:HandoffsProps){
  const [items,setItems]=useState<Handoff[]>([])
  const [loaded,setLoaded]=useState(false)
  const [microphone,setMicrophone]=useState<boolean|null>(null)
  const [connectionState,setConnectionState]=useState('')
  const [joined,setJoined]=useState(false)
  const [activeCall,setActiveCall]=useState<string|null>(null)  // the call this tab has joined; the nurse bar reads its stage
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
        if(!stopped){setItems(data);setLoaded(true)}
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
    connection.on(RoomEvent.Disconnected,()=>{if(room.current===connection){room.current=null;setJoined(false);setActiveCall(null);setMicrophone(null);setConnectionState('Disconnected')}})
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
      setActiveCall(call)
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
  async function resolve(call:string,note:FormDataEntryValue|null){
    try{
      const res=await fetch('/api/staff/handoffs/'+call+'/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note})})
      if(!res.ok)throw Error()
      setItems(old=>old.filter(i=>i.call!==call))
    }catch{setError('Resolution failed. Refresh the queue and retry.')}
  }
  const urgentCount=items.filter(item=>item.urgency==='Urgent').length
  useEffect(()=>{if(loaded)onCounts?.({open:items.length,urgent:urgentCount})},[loaded,items.length,urgentCount])
  // Announce handoffs that were not in the previous poll, so a new urgent caller is heard on every dashboard view.
  const seen=useRef<Set<string>|null>(null)
  const [announce,setAnnounce]=useState({urgent:'',polite:''})
  const [urgentTick,setUrgentTick]=useState(0)  // bumps for each poll that brings a new urgent call; drives the nurse banner
  useEffect(()=>{
    if(!loaded)return
    const known=seen.current
    seen.current=new Set(items.map(item=>item.call))
    if(!known)return
    const fresh=items.filter(item=>!known.has(item.call))
    const say=(list:Handoff[])=>list.map(item=>'New '+(item.urgency==='Urgent'?'urgent ':'')+'handoff: '+item.reason+' (call '+item.call.slice(0,8)+')').join('. ')
    const urgent=fresh.filter(item=>item.urgency==='Urgent'),other=fresh.filter(item=>item.urgency!=='Urgent')
    if(urgent.length)setUrgentTick(tick=>tick+1)
    if(urgent.length||other.length)setAnnounce(old=>({urgent:urgent.length?say(urgent):old.urgent,polite:other.length?say(other):old.polite}))
  },[items,loaded])
  // The dock (bar and alert) is fixed above the page; publish its height so the timeline drawer and page padding stop above it.
  const dock=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const element=dock.current
    if(!element)return
    const publish=()=>document.documentElement.style.setProperty('--dock-h',element.offsetHeight?element.offsetHeight+28+'px':'0px')
    const observer=new ResizeObserver(publish)
    observer.observe(element)
    publish()
    return ()=>{observer.disconnect();document.documentElement.style.removeProperty('--dock-h')}
  },[])
  const showBar=Boolean(connectionState)||joined
  const settled=!joined&&joining===null
  const orb=connectionState.startsWith('Listening')?' listen':' staff'
  const trouble=/^(Disconnected|Connection failed)/.test(connectionState)
  const spinning=/^(Connecting|Reconnecting)/.test(connectionState)
  // The nurse's bar also turns red, and says so in text, when the call this tab joined reports Connection lost.
  const lostStage=nurse&&activeCall!==null&&items.some(item=>item.call===activeCall&&takeoverStage(item,joining,failed[item.call])==='Connection lost')
  return <>
    {nurse?<NurseQueue items={items} rows={rows} loaded={loaded} held={Boolean(held)} joined={joined} joining={joining} failed={failed} username={username}
      stageOf={item=>takeoverStage(item,joining,failed[item.call])} urgentTick={urgentTick} onHold={()=>holdQueue(items.map(item=>item.call))} onRelease={releaseQueue}
      onAccept={call=>void accept(call)} onResolve={resolve}/>:
    <section className="panel" data-views="overview handoffs" aria-labelledby="handoff-queue-title">
      <div className="panel-h"><h2 id="handoff-queue-title">{nurse?'My triage queue':'Staff handoffs'}</h2><p>Urgent first. Order holds while you point at the list.</p></div>
      {items.length===0?<p className="empty">No handoff requests.</p>:<ul className="q" data-held={held?'true':undefined} onPointerMove={()=>holdQueue(items.map(item=>item.call))} onPointerLeave={releaseQueue}>{rows.map(item=>{
        const stage=takeoverStage(item,joining,failed[item.call])
        const urgent=item.urgency==='Urgent'
        return <li key={item.call} className={urgent?'urgent':item.urgency==='Needs review'?'warn':undefined} data-call={item.call} data-stage={stage}>
          <span className="band" aria-hidden="true"></span>
          <div className="qb">
            <div className="row1">
              <span className={'pill '+(urgent?'urgent plain':item.urgency==='Needs review'?'warn':'')}>{urgent&&<Icon name="alert"/>}{item.urgency}</span>
              <strong>{item.reason}</strong>
              <span className="pill plain">{item.state}</span>{item.owner&&<span className="owner">{item.owner}</span>}
              {!item.ended&&stage!=='Joined'&&<Waiting since={item.history?.[0]?.at}/>}
            </div>
            <p className="sum">{item.summary}</p>
            <Stepper item={item} stage={stage}/>
            {failed[item.call]&&<p className="why">Last attempt: {failed[item.call]}</p>}
            {(item.destination||Object.keys(item.context).length>0)&&<dl>
              {item.destination&&<><dt>Routed to</dt><dd>{item.destination}{item.assignedNurse&&' · Assigned nurse: '+item.assignedNurse}</dd></>}
              {Object.entries(item.context).map(([label,value])=><Fragment key={label}><dt>{label}</dt><dd>{value}</dd></Fragment>)}
            </dl>}
            {item.canResolve&&<form className="acts" onSubmit={e=>{
              e.preventDefault()
              void resolve(item.call,new FormData(e.currentTarget).get('note'))
            }}><strong role="alert" className="notice">{item.destination==='Triage nurse'?'Record the handoff outcome':'Supervisor follow-up required'}</strong><label className="field">Outcome <input name="note" required maxLength={500}/></label><button className="btn btn-sm hit">{item.destination==='Triage nurse'?'Complete handoff':'Resolve fallback'}</button></form>}
            <div className="acts">
              {item.canAccept&&<button className="btn btn-primary btn-sm hit" disabled={joined||joining!==null} onClick={()=>void accept(item.call)}>Accept and join</button>}
              {onTimeline&&<button className="btn btn-sm" aria-label={'Open timeline for '+item.call.slice(0,8)} onClick={()=>onTimeline(item.call)}>Timeline</button>}
            </div>
          </div></li>})}</ul>}
    </section>}
    {supervisor&&<ActiveCalls busy={joined||joining!==null} connect={accept} handback={handback} onSnapshot={calls=>onCalls?.(calls.length)} onTimeline={onTimeline}/>}
    {/* Connection bar and alerts are portalled out of the hidden panels so they stay on screen across every view. */}
    {createPortal(<>
    {!nurse&&<div className="sr" aria-live="assertive" aria-atomic="true">{announce.urgent}</div>}  {/* the nurse banner is the single urgent announcement */}
    <div className="sr" aria-live="polite" aria-atomic="true">{announce.polite}</div>
    <div ref={dock} className={'dockwrap'+(nurse?' nurse':'')}>
      {error&&<div className="conn-alert"><Icon name="alert"/><p role="alert">{error}</p><button className="btn btn-sm hit" onClick={()=>setError('')}>Dismiss</button></div>}
      {showBar&&<div className={'connbar'+(trouble||lostStage?' lost':'')} role="region" aria-label="Your call connection">
        <span className={'mini-orb'+orb+(spinning?' spin':'')} aria-hidden="true"></span>
        <div className="what"><b>Staff call</b><small role="status">{lostStage?<><Icon name="alert"/>{'Caller connection lost · '+(activeCall??'').slice(0,8)}</>:connectionState}</small></div>
        {joined&&microphone!==null&&<button className="btn btn-sm hit" onClick={()=>void toggleMicrophone()}><Icon name={microphone?'mic':'micoff'}/>{microphone?'Mute staff microphone':'Enable staff microphone'}</button>}
        {joined&&<button className="btn btn-sm btn-danger hit" onClick={()=>void room.current?.disconnect()}><Icon name="end"/>Leave staff call</button>}
        {settled&&<button className="btn btn-sm hit" onClick={()=>setConnectionState('')}>Clear status</button>}
      </div>}
    </div></>,document.body)}
  </>
}

import ReminderGuides from './ReminderGuides'
import {StaffOffers} from './Appointments'
import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {createPortal} from 'react-dom'
import {Room, RoomEvent, Track} from 'livekit-client'
import './tokens.css'
import './style.css'
import './patient.css'
import {PatientShell,StaffShell,NurseShell,NotFound} from './Shell'
import Access from './Access'
import RecordStatus from './RecordStatus'
import ActiveCalls,{type SupervisionMode} from './ActiveCalls'
import PatientRegistry,{admissionIdentity,markLinked,releaseRegistry} from './PatientRegistry'
import RegistryDesk from './RegistryDesk'
import MicrophoneInput from './MicrophoneInput'
import VoiceOrb from './VoiceOrb'
import {useOrbState} from './useOrbState'
import {Icon} from './Icons'
import {orbText,staffChipText,identityChipText,recordChipText,STAFF_ON,STAFF_WAIT,STATUS_HI,SCREEN_TEXT,type Lang} from './orbState'
import DutyRoster from './DutyRoster'
import VisitDesk from './VisitDesk'
import CallTimeline,{CallEvent} from './CallTimeline'

function Patient(){
  const intakeForm=useRef<HTMLFormElement>(null)
  const [clinics,setClinics]=useState<{id:string,label:string}[]>([])
  useEffect(()=>{fetch('/api/clinics').then(r=>r.ok?r.json():[]).then(setClinics).catch(()=>{})},[])
  const current=useRef<Room|null>(null)
  const [status,setStatus]=useState('Ready to call')
  const [callAccess,setCallAccess]=useState<{call:string,secret:string}|null>(null)
  const [identityMode,setIdentityMode]=useState<'lookup'|'register'|null>(null)
  const [observed,setObserved]=useState(false)
  const [transfer,setTransfer]=useState('')
  useEffect(()=>{
    if(!callAccess)return
    let stopped=false
    let timer:ReturnType<typeof setTimeout>
    async function refresh(){
      try{
        const response=await fetch('/api/calls/'+callAccess!.call+'/transfer',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify({secret:callAccess!.secret})})
        if(!response.ok)throw Error()
        const data=await response.json()
        if(!stopped){setTransfer(data.status || '');setIdentityMode(data.registry_mode||null)}
      }catch{if(!stopped)setTransfer(previous=>previous?'Transfer status unavailable':'')}
      finally{if(!stopped)timer=setTimeout(refresh,2000)}
    }
    void refresh()
    return ()=>{stopped=true;clearTimeout(timer)}
  },[callAccess])
  const [active,setActive]=useState(false)
  const [history,setHistory]=useState<Record<string,string>>({})
  const [caption,setCaption]=useState('')
  const [language,setLanguage]=useState('en-IN')
  const hindi=language==='hi-IN'
  useEffect(()=>()=>{void current.current?.disconnect()},[])
  async function start(){
    if(current.current)return
    const room=new Room()
    current.current=room
    const syncObservers=()=>setObserved([...room.remoteParticipants.values()].some(p=>
      (p.identity.startsWith('listen-')||p.identity.startsWith('join-')) && p.identity.endsWith('-'+room.name)))
    room.on(RoomEvent.ParticipantConnected,syncObservers)
    room.on(RoomEvent.ParticipantDisconnected,syncObservers)
    room.on(RoomEvent.Reconnected,syncObservers)
    setObserved(false)
    setActive(true);setTransfer('');setHistory({});setCaption('');setStatus('Joining reception…')
    room.on(RoomEvent.TrackSubscribed,(track,_publication,participant)=>{
      if(track.kind===Track.Kind.Audio){
        const element=track.attach()
        element.dataset.speaker=participant.identity
        document.body.appendChild(element)
      }
    })
    room.on(RoomEvent.TrackUnsubscribed,track=>track.detach().forEach(el=>el.remove()))
    room.on(RoomEvent.TranscriptionReceived,segments=>{
      if(current.current!==room)return
      setCaption(segments.map(s=>s.text).join(' '))
      setHistory(prev=>({...prev,...Object.fromEntries(segments.filter(s=>s.final).map(s=>[s.id,s.text]))}))
    })
    room.on(RoomEvent.Disconnected,()=>{if(current.current===room){current.current=null;setActive(false);setCallAccess(null);setIdentityMode(null);setTransfer('');setStatus('Call ended')}})
    try{
      const fields=Object.fromEntries(new FormData(intakeForm.current!))
      const res=await fetch('/api/calls',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...fields,...admissionIdentity(),language,preferred_date:fields.preferred_date||null})})
      if(!res.ok)throw Error(res.status===429?'Reception is at capacity. Please try again in a minute.':'Reception is unavailable')
      const {token,rtc_url,call,close_secret}=await res.json()
      const release=()=>{releaseRegistry(call);void fetch('/api/calls/'+call+'/end',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({secret:close_secret})}).catch(()=>{})}
      if(current.current!==room){release();return}
      room.once(RoomEvent.Disconnected,release)
      if(current.current!==room)return
      await room.connect(rtc_url || (location.protocol==='https:'?'wss://'+location.host+'/media':'ws://'+location.hostname+':7880'),token)
      if(current.current!==room){await room.disconnect();return}
      await room.startAudio()
      if(current.current!==room){await room.disconnect();return}
      await room.localParticipant.setMicrophoneEnabled(true)
      if(current.current!==room){await room.disconnect();return}
      syncObservers()
      markLinked(call)
      setCallAccess({call,secret:close_secret})
      setStatus('Microphone on · connected to room')
    }catch(e){if(current.current===room){current.current=null;setActive(false);setCallAccess(null);setIdentityMode(null);setTransfer('');setStatus(String(e))}await room.disconnect()}
  }
  async function end(){const room=current.current;current.current=null;await room?.disconnect();setActive(false);setCallAccess(null);setIdentityMode(null);setTransfer('');setStatus('Call ended')}
  const lang:Lang=hindi?'hi':'en'
  const t=SCREEN_TEXT[lang]
  const {state:orb,failed,getLevel}=useOrbState(active?current.current:null,active,status,transfer)
  const orbCopy=orbText(lang,orb,transfer,failed)
  const [slot,setSlot]=useState<HTMLElement|null>(null)
  useEffect(()=>setSlot(document.getElementById('p-top-actions')),[])
  const [sheet,setSheet]=useState(false)
  const opener=useRef<HTMLElement|null>(null)
  const closeButton=useRef<HTMLButtonElement>(null)
  useEffect(()=>{
    if(!sheet)return
    closeButton.current?.focus()
    const onKey=(e:KeyboardEvent)=>{if(e.key==='Escape')setSheet(false)}
    document.addEventListener('keydown',onKey)
    return ()=>{document.removeEventListener('keydown',onKey);opener.current?.focus()}
  },[sheet])
  function openSheet(e:React.MouseEvent<HTMLElement>){opener.current=e.currentTarget;setSheet(true)}
  const lines=Object.entries(history)
  const staffTone=STAFF_ON.has(transfer)?' ok':STAFF_WAIT.has(transfer)?' wait':''
  const canStart=orb==='idle'||orb==='ended'
  return <PatientShell lang={lang}>
    {slot&&createPortal(<label className="lang-pill"><span className="lang-text">Call language / <span lang="hi">कॉल की भाषा</span></span><select value={language} disabled={active}
      onChange={e=>{setLanguage(e.target.value);setCaption('')}}>
      <option value="en-IN">English</option><option value="hi-IN" lang="hi">हिन्दी</option>
    </select></label>,slot)}
    <section className={'p-stage'+(canStart?'':' incall')} aria-label={t.stage}>
      <h1 className="p-head">{t.head}</h1>
      <p className="p-sub">{t.sub}</p>
      <VoiceOrb state={orb} getLevel={getLevel} onActivate={()=>{if(!active)void start()}}/>
      <div className="orb-state" role="status" aria-live="polite">{orbCopy.label}</div>
      <p className="orb-hint">{orbCopy.hint}</p>
      {failed&&<p className="p-error" role="alert"><Icon name="alert"/>{hindi?STATUS_HI[status]??status:status}</p>}
      {active&&observed&&<div className="observer" role="status"><Icon name="ear"/><span>{t.observer}</span></div>}
      <div className="chips" role="group" aria-label={hindi?'कॉल की प्रगति':'Call progress'}>
        <div className={'chip'+(identityMode?' wait':'')}><span className="dot"><Icon name="shield"/></span><span>{t.cId} <small>{identityChipText(lang,identityMode)}</small></span></div>
        <div className="chip"><span className="dot"><Icon name="file"/></span><span>{t.cReg} <small>{recordChipText(lang,identityMode)}</small></span></div>
        <div className={'chip'+staffTone}><span className="dot"><Icon name="person"/></span><span>{t.cStaff} <small aria-live="polite">{staffChipText(lang,active,transfer)}</small></span></div>
      </div>
      {caption&&<div className="caption">
        <div className="who">{t.live}</div>
        <blockquote aria-live="polite">{caption}</blockquote>
        <button type="button" className="more" onClick={openSheet}>{t.full}</button>
      </div>}
      {!active&&<><div className="say"><span>{t.say1a} <q>{t.say1}</q></span><span><q>{t.say2}</q></span><span><q>{t.say3}</q></span></div>
        <p className="p-help">{t.help}</p></>}
    </section>
    <aside className="side">
      <form ref={intakeForm} onSubmit={e=>e.preventDefault()}><details className="card"><summary>{t.before}</summary><p>{t.beforeP}</p>
      <fieldset disabled={active}><label className="field">Synthetic name <input name="alias" maxLength={80}/></label>
      <label className="field">Visit type <select name="reason"><option value="">Select</option><option>New visit</option><option>Follow-up</option></select></label>
      <label className="field">Clinic and doctor <select name="clinic" defaultValue="general">{clinics.length?clinics.map(c=><option key={c.id} value={c.id}>{c.label}</option>):<option value="general">General medicine</option>}</select></label>
      <label className="field">Preferred date <input type="date" name="preferred_date"/></label>
      <label className="field">Time of day <select name="period"><option value="any">Any time</option><option value="morning">Morning</option><option value="afternoon">Afternoon</option></select></label></fieldset></details></form>
      <PatientRegistry callAccess={callAccess} voiceMode={identityMode}/>
      <p className="consent">{t.consent}</p>
    </aside>
    <div className="callbar" role="group" aria-label={t.controls}>
      {active&&current.current&&status.startsWith('Microphone on')&&<MicrophoneInput room={current.current}/>}
      <button className={'btn call-main '+(active?'btn-danger':'btn-primary')} onClick={active?end:start}><Icon name={active?'end':'phone'}/><span>{active?t.end:t.start}</span></button>
      {lines.length>0&&<button type="button" className="icon-btn" aria-label={t.txBtn} onClick={openSheet}><Icon name="text"/></button>}
    </div>
    <div className={'sheet'+(sheet?' open':'')} role="dialog" aria-label={t.tx} aria-hidden={!sheet}>
      <h2><span>{t.tx}</span><button type="button" ref={closeButton} className="icon-btn" aria-label={t.close} onClick={()=>setSheet(false)}><Icon name="x"/></button></h2>
      {lines.length?lines.map(([id,line])=><p className="line" key={id}>{line}</p>):<p className="empty">{t.none}</p>}
    </div>
  </PatientShell>
}
type Booking={reference:string,slot:string,visitType:string|null,arrivalSupport:boolean|null,visitStatus:string|null,followUp:string|null}
type HandoffEvent={kind:string,at:string,detail:Record<string,string|boolean>}
type Handoff={call:string,reason:string,state:string,urgency:string,summary:string,owner:string|null,context:Record<string,string>,assignedNurse?:string,destination?:string,canAccept:boolean,canResolve:boolean,history:HandoffEvent[],ended?:boolean}

// Staff-facing stage of one call: the latest server event wins (so a supervisor picking up a fallback goes
// Accepted, Joining, Joined), plus this tab's own join attempt. Only the server marks "joined".
const STAGES:Record<string,string>={requested:'Queued',alerted:'Alert delivered',accepted:'Accepted',joined:'Joined',connection_lost:'Connection lost',fallback:'Failed or timed out',failed:'Failed or timed out'}
function takeoverStage(item:Handoff,joining:string|null,failed:string|undefined){
  if(item.ended)return item.history.some(event=>event.kind==='joined')?'Joined':'Failed or timed out'
  if(failed&&joining!==item.call)return 'Failed or timed out'
  const last=[...item.history].reverse().find(event=>event.kind in STAGES)
  const stage=last?STAGES[last.kind]:'Queued'
  if(joining===item.call&&stage!=='Joined')return 'Joining'
  if(stage==='Queued'&&item.state==='Staff microphone connected')return 'Joined'
  if(stage==='Queued'&&item.state.startsWith('Fallback'))return 'Failed or timed out'
  return stage
}
function grantRoom(token:string){
  try{
    const part=token.split('.')[1].replace(/-/g,'+').replace(/_/g,'/')
    return JSON.parse(atob(part.padEnd(part.length+(4-part.length%4)%4,'='))).video?.room as string|undefined
  }catch{return undefined}
}

function Handoffs({nurse=false,supervisor=false}:{nurse?:boolean,supervisor?:boolean}){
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

function Staff(){
  const [visitError,setVisitError]=useState('')
  async function advanceVisit(ref:string,status:string){
    try{
      const response=await fetch('/api/staff/visits/'+encodeURIComponent(ref)+'/status',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status})})
      if(!response.ok)throw Error()
      setVisitError('')
    }catch{setVisitError('Could not update the visit. Check its current status and retry.')}
  }
  const [user,setUser]=useState({username:'',role:''})
  const [history,setHistory]=useState('')
  const [rows,setRows]=useState<Booking[]>([])
  const [status,setStatus]=useState('Connecting…')
  const [callEvents,setCallEvents]=useState<CallEvent[]>([])
  const [revision,setRevision]=useState(0)
  const lastId=useRef('')
  useEffect(()=>{
    let stream:EventSource|undefined,closed=false,retry:ReturnType<typeof setTimeout>|undefined
    // The browser resends Last-Event-ID on its own reconnects. After it gives up (stream CLOSED) a new EventSource is
    // opened with ?after=<last id seen>; stream.reset drops the cursor so the next stream starts from a fresh snapshot.
    function open(after:string){
      stream=new EventSource('/api/staff/events'+(after?'?after='+encodeURIComponent(after):''))
      const source=stream
      const remember=(e:MessageEvent)=>{if(e.lastEventId)lastId.current=e.lastEventId}
      source.onopen=()=>setStatus('Live')
      source.onmessage=e=>{remember(e);setRows(JSON.parse(e.data));setStatus('Live')}
      source.addEventListener('changes',event=>{
        remember(event as MessageEvent)
        const updates:Booking[]=JSON.parse((event as MessageEvent).data)
        setRows(old=>{
          const updated=new Map(old.map(row=>[row.reference,row]))
          for(const row of updates)updated.set(row.reference,row)
          const fresh=updates.filter(row=>!old.some(previous=>previous.reference===row.reference))
          return [...new Set([...fresh.map(row=>row.reference).reverse(),...old.map(row=>row.reference)])]
            .slice(0,100).map(ref=>updated.get(ref)!)
        })
      })
      source.addEventListener('call',event=>{
        remember(event as MessageEvent)
        const item:CallEvent=JSON.parse((event as MessageEvent).data)
        setCallEvents(old=>old.some(previous=>previous.seq===item.seq)?old:[...old,item].sort((a,b)=>a.seq-b.seq).slice(-50))
      })
      source.addEventListener('stream.reset',()=>{
        source.close()
        lastId.current=''
        setStatus('Refreshing…')
        if(!closed)setRevision(previous=>previous+1)
      })
      source.onerror=()=>{
        if(closed)return
        setStatus('Reconnecting…')
        if(source.readyState!==EventSource.CLOSED)return  // the browser is retrying with Last-Event-ID
        void fetch('/api/staff/session').then(response=>{
          if(closed)return
          if(response.status===401)setStatus('Sign-in required')
          else retry=setTimeout(()=>{if(!closed)open(lastId.current)},3000)
        }).catch(()=>{if(!closed)retry=setTimeout(()=>{if(!closed)open(lastId.current)},3000)})
      }
    }
    void (async()=>{try{
      const auth=await fetch('/api/staff/session')
      if(auth.status===401){if(!closed)setStatus('Sign-in required');return}
      if(!auth.ok)throw Error('Staff session unavailable. Reload to retry.')
      if(closed)return
      const operator=await auth.json()
      setUser(operator)
      if(operator.role==='triage_nurse')return
      open('')
    }catch(e){if(!closed)setStatus(String(e))}})()
    return ()=>{closed=true;clearTimeout(retry);stream?.close()}
  },[revision])
if(user.role==='triage_nurse')return <NurseShell><h1>Triage nurse dashboard</h1><p>{user.username}</p><Handoffs nurse/></NurseShell>
return <StaffShell username={user.username} role={user.role} signedOut={status==='Sign-in required'}><h1>Staff dashboard</h1>{visitError&&<p role="alert">{visitError}</p>}<p>{user.username} · {user.role} · Synthetic patient bookings</p>{user.role==='supervisor'&&<><DutyRoster/><ReminderGuides/></>}{user.username&&<><Handoffs supervisor={user.role==='supervisor'}/><RegistryDesk supervisor={user.role==='supervisor'}/></>}{user.role==='receptionist'&&<ActiveCalls/>}{user.username&&user.role!=='triage_nurse'&&<CallTimeline events={callEvents}/>}{user.username&&user.role!=='triage_nurse'&&<StaffOffers/>}<section><h2>Confirmed visits</h2><strong role="status">{status}</strong>{rows.length?<table><thead><tr><th>Reference</th><th>Appointment</th><th>Visit type</th><th>Arrival assistance</th><th>Visit status</th><th>Callback</th><th>Changes</th></tr></thead><tbody>{rows.map(r=><tr key={r.reference}><td>{r.reference}</td><td>{r.slot}</td><td>{r.visitType ?? 'Unrecorded'}</td><td>{r.arrivalSupport == null ? 'Unrecorded' : r.arrivalSupport ? 'Requested' : 'Not requested'}</td><td>{r.visitStatus ?? 'Scheduled'}
  {r.visitStatus==='Waiting'&&<button onClick={()=>void advanceVisit(r.reference,'In progress')}>Start visit</button>}
  {r.visitStatus==='In progress'&&<button onClick={()=>void advanceVisit(r.reference,'Completed')}>Complete visit</button>}
  </td><td>{r.followUp ?? '—'}
  {r.followUp==='Requested'&&<a href="#callback-desk">Open callback desk</a>}
  </td><td><button onClick={async()=>{
      try{
        const response=await fetch('/api/staff/bookings/'+encodeURIComponent(r.reference)+'/history')
        if(!response.ok)throw Error()
        const entries:{previous:string,current:string}[]=await response.json()
        setHistory(r.reference+' · '+(entries.map(e=>e.previous+' → '+e.current+' IST').join(', ')||'No appointment changes'))
      }catch{setHistory('History unavailable')}
    }}>View history</button></td></tr>)}</tbody></table>:<p>{status==='Live'?'No confirmed appointments yet.':'Waiting for booking records.'}</p>}{history&&<p aria-live="polite">{history}</p>}</section>{status==='Live'&&<><Access supervisor={user.role==='supervisor'}/><VisitDesk user={user}/><RecordStatus/></>}</StaffShell>
}
function App(){return location.pathname==='/staff'?<Staff/>:location.pathname==='/'?<Patient/>:<NotFound/>}
createRoot(document.getElementById('root')!).render(<App/>)

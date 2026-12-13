import ReminderGuides from './ReminderGuides'
import {StaffOffers} from './Appointments'
import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Room, RoomEvent, Track} from 'livekit-client'
import './tokens.css'
import './style.css'
import './staff.css'
import {PatientShell,StaffShell,NurseShell,NotFound} from './Shell'
import Access from './Access'
import RecordStatus from './RecordStatus'
import ActiveCalls from './ActiveCalls'
import Handoffs from './Handoffs'
import StaffNav,{resolveView} from './StaffNav'
import {Icon} from './Icons'
import PatientRegistry,{admissionIdentity,markLinked,releaseRegistry} from './PatientRegistry'
import RegistryDesk from './RegistryDesk'
import MicrophoneInput from './MicrophoneInput'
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
  return <PatientShell lang={hindi?'hi':'en'}><small>{hindi?'ओपीडी रिसेप्शन':'OUTPATIENT RECEPTION'}</small>
    <h1>{hindi?'फ़ोन पर अपॉइंटमेंट लें।':'Book a visit by voice.'}</h1>
    <form ref={intakeForm} onSubmit={e=>e.preventDefault()}><details><summary>Visit preferences and synthetic intake</summary>
    <fieldset disabled={active}><label>Synthetic name <input name="alias" maxLength={80}/></label>
    <label>Visit type <select name="reason"><option value="">Select</option><option>New visit</option><option>Follow-up</option></select></label>
    <label>Clinic and doctor <select name="clinic" defaultValue="general">{clinics.length?clinics.map(c=><option key={c.id} value={c.id}>{c.label}</option>):<option value="general">General medicine</option>}</select></label>
    <label>Preferred date <input type="date" name="preferred_date"/></label>
    <label>Time of day <select name="period"><option value="any">Any time</option><option value="morning">Morning</option><option value="afternoon">Afternoon</option></select></label></fieldset></details></form>
    <section><label>Call language / कॉल की भाषा <select value={language} disabled={active}
      onChange={e=>{setLanguage(e.target.value);setCaption('')}}>
      <option value="en-IN">English</option><option value="hi-IN">हिन्दी</option>
    </select></label>
    <p>{hindi?'नई डेमो बुकिंग के लिए कहें “मैं नया मरीज हूँ”। अधूरा पंजीकरण जारी रखने के लिए कहें “मेरा पंजीकरण जारी रखें”। कर्मचारी से बात करने के लिए कहें “स्टाफ से बात कराएँ”।':"Say “I am a new patient” for guided registration, ask for the next available slot, or say “Reschedule my appointment.” To continue a saved draft, say “Resume my intake.” You can also ask for appointment messages, check-in, or queue status. Have your demo patient number and the code for that request ready. Confirm only after hearing the proposed time. Say “Speak to staff” at any time."}</p>
    <p>{hindi?'अधिकृत सुपरवाइज़र इस डेमो कॉल को सुन सकते हैं या बातचीत में शामिल हो सकते हैं।':'An authorized supervisor may listen to or join this demo call.'}</p>
    <strong role="status">{hindi?({'Ready to call':'कॉल के लिए तैयार','Joining reception…':'रिसेप्शन से जुड़ रहे हैं…','Microphone on · connected to room':'माइक्रोफ़ोन चालू है','Call ended':'कॉल समाप्त'} as Record<string,string>)[status] ?? status:status}</strong>
    {active&&observed&&<p role="status">{hindi?'एक सुपरवाइज़र कॉल पर हैं।':'A supervisor is on this call.'}</p>}
    {active&&transfer&&<p aria-live="polite">{hindi?({
      'Queued':'कर्मचारी को बुलाया गया है।','Accepted':'कर्मचारी ने अनुरोध स्वीकार किया है।','Staff microphone connected':'कर्मचारी का माइक्रोफ़ोन जुड़ा है।','Connection lost':'कर्मचारी से संपर्क टूट गया है। कॉल पर बने रहें।','Waiting for triage nurse':'ट्रायाज नर्स को बुलाया गया है।','Nurse accepted':'नर्स ने अनुरोध स्वीकार किया है। माइक्रोफ़ोन की प्रतीक्षा है।',
      'Triage nurse joined':'ट्रायाज नर्स कॉल पर जुड़ गई हैं।','Fallback open':'अनुरोध सुपरवाइज़र के पास है। कॉल पर बने रहें।',
      'Supervisor accepted':'सुपरवाइज़र ने अनुरोध स्वीकार किया है।','Supervisor joined':'सुपरवाइज़र कॉल पर जुड़ गए हैं।','Resolved':'हैंडऑफ़ पूरा हुआ।','Transfer status unavailable':'ट्रांसफ़र की स्थिति उपलब्ध नहीं है।'
    } as Record<string,string>)[transfer]:transfer==='Fallback open'?'Waiting for the supervisor to join':transfer}</p>}
    {active&&current.current&&status.startsWith('Microphone on')&&<MicrophoneInput room={current.current}/>}
    <button onClick={active?end:start}>{hindi?(active?'कॉल समाप्त करें':'कॉल शुरू करें'):(active?'End call':'Start voice call')}</button>
    {Object.keys(history).length>0&&<details><summary>Call transcript</summary>{Object.entries(history).map(([id,line])=><p key={id}>{line}</p>)}</details>}{caption&&<blockquote aria-live="polite">{caption}</blockquote>}</section><PatientRegistry callAccess={callAccess} voiceMode={identityMode}/></PatientShell>
}
type Booking={reference:string,slot:string,visitType:string|null,arrivalSupport:boolean|null,visitStatus:string|null,followUp:string|null}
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
  const supervisor=user.role==='supervisor'
  const titleRef=useRef<HTMLHeadingElement>(null)  // focus moves here when the view changes, so the new view is announced
  const [hash,setHash]=useState(location.hash.slice(1))
  const moveFocus=useRef(false)  // set by a hash change, consumed after the new title has rendered
  useEffect(()=>{
    const onHash=()=>{moveFocus.current=true;setHash(location.hash.slice(1))}
    addEventListener('hashchange',onHash)
    return ()=>removeEventListener('hashchange',onHash)
  },[])
  const current=resolveView(hash,supervisor)
  // "Open callback desk" links to #callback-desk, which sits inside a view that was hidden until now: show it, scroll to
  // it and focus it. Any other hash change focuses the page title (already updated by this render).
  useEffect(()=>{
    const target=hash==='callback-desk'?document.getElementById(hash):null
    if(target)target.scrollIntoView()
    if(!moveFocus.current)return
    moveFocus.current=false
    if(target){target.tabIndex=-1;target.focus({preventScroll:true})}
    else titleRef.current?.focus({preventScroll:true})
  },[hash,current.id])
  const [timelineCall,setTimelineCall]=useState('')
  const [activeCalls,setActiveCalls]=useState<number|null>(null)
  const [handoffCounts,setHandoffCounts]=useState<{open:number,urgent:number}|null>(null)
  const plural=(n:number,one:string,many:string)=>n===1?one:many
  const visitTone:Record<string,string>={'Waiting':'warn','In progress':'ai','Completed':'ok'}
  const live=status==='Live'
  if(user.role==='triage_nurse')return <NurseShell><Handoffs nurse username={user.username}/></NurseShell>
  return <StaffShell username={user.username} role={user.role} signedOut={status==='Sign-in required'} view={current.id}
    nav={user.username?<StaffNav view={current.id} supervisor={supervisor} counts={{calls:activeCalls,urgent:handoffCounts?.urgent??null}}/>:undefined}
    top={<><h1 ref={titleRef} tabIndex={-1}>{current.title}</h1>
      {handoffCounts&&handoffCounts.urgent>0&&current.id!=='overview'&&current.id!=='handoffs'&&<span className="urgent-notice"><span className="pill urgent plain"><Icon name="alert"/>{handoffCounts.urgent} {plural(handoffCounts.urgent,'urgent handoff','urgent handoffs')}</span><button className="btn btn-sm hit" aria-label="View urgent handoffs" onClick={()=>{location.hash='#handoffs'}}>View</button></span>}<span className={'pill '+(live?'ok':'warn')} role="status">{!live&&<Icon name="alert"/>}{status}</span></>}>
    {user.username&&<div className="summary" role="group" aria-label="Right now" data-views="overview">
      {activeCalls!==null&&<span><b className="num">{activeCalls}</b>{" "}{plural(activeCalls,'active call','active calls')}</span>}
      {handoffCounts&&<span className={handoffCounts.urgent?'urgentn':undefined}><b className="num">{handoffCounts.urgent}</b>{" "}{plural(handoffCounts.urgent,'urgent handoff','urgent handoffs')}</span>}
      {handoffCounts&&<span><b className="num">{handoffCounts.open}</b>{" "}{plural(handoffCounts.open,'handoff open','handoffs open')}</span>}
      <span><b className="num">{rows.length}</b>{" "}{plural(rows.length,'confirmed visit loaded','confirmed visits loaded')}</span>
    </div>}
    {user.username&&<div className="cols" data-views="overview calls handoffs">
      <Handoffs supervisor={supervisor} onCounts={setHandoffCounts} onCalls={setActiveCalls} onTimeline={setTimelineCall}/>
      {user.role==='receptionist'&&<ActiveCalls onSnapshot={calls=>setActiveCalls(calls.length)} onTimeline={setTimelineCall}/>}
    </div>}
    {user.username&&user.role!=='triage_nurse'&&<CallTimeline events={callEvents} selected={timelineCall} onSelect={setTimelineCall}/>}
    {user.username&&user.role!=='triage_nurse'&&<StaffOffers/>}
    <section className="panel" data-views="overview appointments" aria-labelledby="confirmed-visits-title">
      <div className="panel-h"><h2 id="confirmed-visits-title">Confirmed visits</h2><p>{rows.length} loaded · Synthetic patient bookings</p></div>
      {visitError&&<p className="notice" role="alert">{visitError}</p>}
      {rows.length?<div className="tablewrap"><table><thead><tr><th>Reference</th><th>Appointment</th><th>Visit type</th><th>Arrival assistance</th><th>Visit status</th><th>Callback</th><th>Changes</th></tr></thead><tbody>{rows.map(r=><tr key={r.reference}><td className="num">{r.reference}</td><td className="num">{r.slot}</td><td>{r.visitType ?? 'Unrecorded'}</td><td>{r.arrivalSupport == null ? 'Unrecorded' : r.arrivalSupport ? 'Requested' : 'Not requested'}</td><td><span className={'pill plain '+(visitTone[r.visitStatus??'']??'')}>{r.visitStatus ?? 'Scheduled'}</span>
  {r.visitStatus==='Waiting'&&<> <button className="btn btn-sm" onClick={()=>void advanceVisit(r.reference,'In progress')}>Start visit</button></>}
  {r.visitStatus==='In progress'&&<> <button className="btn btn-sm" onClick={()=>void advanceVisit(r.reference,'Completed')}>Complete visit</button></>}
  </td><td>{r.followUp ?? '—'}
  {r.followUp==='Requested'&&<> <a href="#callback-desk">Open callback desk</a></>}
  </td><td><button className="btn btn-sm" onClick={async()=>{
      try{
        const response=await fetch('/api/staff/bookings/'+encodeURIComponent(r.reference)+'/history')
        if(!response.ok)throw Error()
        const entries:{previous:string,current:string}[]=await response.json()
        setHistory(r.reference+' · '+(entries.map(e=>e.previous+' → '+e.current+' IST').join(', ')||'No appointment changes'))
      }catch{setHistory('History unavailable')}
    }}>View history</button></td></tr>)}</tbody></table></div>:<p className="empty">{live?'No confirmed appointments yet.':'Waiting for booking records.'}</p>}{history&&<p className="note" aria-live="polite">{history}</p>}</section>
    {supervisor&&<><DutyRoster/><ReminderGuides/></>}
    {user.username&&<RegistryDesk supervisor={supervisor}/>}
    {live&&<><Access supervisor={supervisor}/><VisitDesk user={user}/><RecordStatus/></>}</StaffShell>
}
function App(){return location.pathname==='/staff'?<Staff/>:location.pathname==='/'?<Patient/>:<NotFound/>}
createRoot(document.getElementById('root')!).render(<App/>)

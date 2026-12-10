import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Room, RoomEvent, Track} from 'livekit-client'
import './style.css'
import Access from './Access'
import RecordStatus from './RecordStatus'
import ActiveCalls from './ActiveCalls'
import VisitDesk from './VisitDesk'

function Patient(){
  const intakeForm=useRef<HTMLFormElement>(null)
  const [clinics,setClinics]=useState<{id:string,label:string}[]>([])
  useEffect(()=>{fetch('/api/clinics').then(r=>r.ok?r.json():[]).then(setClinics).catch(()=>{})},[])
  const current=useRef<Room|null>(null)
  const [status,setStatus]=useState('Ready to call')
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
    setActive(true);setHistory({});setCaption('');setStatus('Joining reception…')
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
    room.on(RoomEvent.Disconnected,()=>{if(current.current===room){current.current=null;setActive(false);setStatus('Call ended')}})
    try{
      const fields=Object.fromEntries(new FormData(intakeForm.current!))
      const res=await fetch('/api/calls',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...fields,language,preferred_date:fields.preferred_date||null})})
      if(!res.ok)throw Error(res.status===429?'Reception is at capacity. Please try again in a minute.':'Reception is unavailable')
      const {token,rtc_url,call,close_secret}=await res.json()
      const release=()=>{void fetch('/api/calls/'+call+'/end',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({secret:close_secret})}).catch(()=>{})}
      if(current.current!==room){release();return}
      room.once(RoomEvent.Disconnected,release)
      if(current.current!==room)return
      await room.connect(rtc_url || (location.protocol==='https:'?'wss://'+location.host+'/media':'ws://'+location.hostname+':7880'),token)
      if(current.current!==room){await room.disconnect();return}
      await room.startAudio()
      if(current.current!==room){await room.disconnect();return}
      await room.localParticipant.setMicrophoneEnabled(true)
      if(current.current!==room){await room.disconnect();return}
      setStatus('Microphone on · connected to room')
    }catch(e){if(current.current===room){current.current=null;setActive(false);setStatus(String(e))}await room.disconnect()}
  }
  async function end(){const room=current.current;current.current=null;await room?.disconnect();setActive(false);setStatus('Call ended')}
  return <main lang={hindi?'hi':'en'}><small>{hindi?'ओपीडी रिसेप्शन':'OUTPATIENT RECEPTION'}</small>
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
    <strong role="status">{hindi?({'Ready to call':'कॉल के लिए तैयार','Joining reception…':'रिसेप्शन से जुड़ रहे हैं…','Microphone on · connected to room':'माइक्रोफ़ोन चालू है','Call ended':'कॉल समाप्त'} as Record<string,string>)[status] ?? status:status}</strong>
    <button onClick={active?end:start}>{hindi?(active?'कॉल समाप्त करें':'कॉल शुरू करें'):(active?'End call':'Start voice call')}</button>
    {Object.keys(history).length>0&&<details><summary>Call transcript</summary>{Object.entries(history).map(([id,line])=><p key={id}>{line}</p>)}</details>}{caption&&<blockquote aria-live="polite">{caption}</blockquote>}</section></main>
}
type Booking={reference:string,slot:string,visitType:string|null,arrivalSupport:boolean|null,visitStatus:string|null,followUp:string|null}
type Handoff={call:string,reason:string,state:string,urgency:string,summary:string,owner:string|null,context:Record<string,string>}

function Handoffs({supervisor}:{supervisor:boolean}){
  const [items,setItems]=useState<Handoff[]>([])
  const [joined,setJoined]=useState(false)
  const [error,setError]=useState('')
  const room=useRef<Room|null>(null)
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
    return ()=>{stopped=true;clearTimeout(timer);void room.current?.disconnect()}
  },[])
  async function accept(call:string){
    if(room.current)return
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
    connection.on(RoomEvent.Disconnected,()=>{room.current=null;setJoined(false)})
    try{
      const response=await fetch('/api/staff/handoffs/'+call+'/accept',{method:'POST'})
      if(!response.ok)throw Error('Could not accept call')
      const {token,rtc_url}=await response.json()
      await connection.connect(rtc_url || (location.protocol==='https:'?'wss://'+location.host+'/media':'ws://'+location.hostname+':7880'),token)
      await connection.startAudio()
      await connection.localParticipant.setMicrophoneEnabled(true)
      setJoined(true)
    }catch{
      await connection.disconnect()
      room.current=null
      setError('Could not connect to the caller. Check microphone access and retry.')
    }
  }
  return <section><h2>Staff handoffs</h2>{error&&<p role="alert">{error}</p>}
    {joined&&<button onClick={()=>void room.current?.disconnect()}>Leave staff call</button>}
    {items.length===0?<p>No handoff requests.</p>:<ul>{items.map(item=>
      <li key={item.call}><p><strong>{item.urgency}</strong> · {item.reason} · {item.state} {item.owner&&' · '+item.owner}</p>
        <p>{item.summary}</p>
        {Object.entries(item.context).map(([label,value])=><p key={label}>{label}: {value}</p>)}
        {supervisor&&item.state==='Fallback open'&&<form onSubmit={async e=>{
          e.preventDefault()
          const note=new FormData(e.currentTarget).get('note')
          try{
            const res=await fetch('/api/staff/handoffs/'+item.call+'/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note})})
            if(!res.ok)throw Error()
            setItems(old=>old.filter(i=>i.call!==item.call))
          }catch{setError('Resolution failed. Refresh the queue and retry.')}
        }}><strong role="alert">Supervisor follow-up required</strong><label>Outcome <input name="note" required maxLength={500}/></label><button>Resolve fallback</button></form>}
        <button disabled={joined} onClick={()=>void accept(item.call)}>Accept and join</button></li>)}</ul>}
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
  async function finishCallback(ref:string){
    try{
      const response=await fetch('/api/staff/visits/'+encodeURIComponent(ref)+'/callback/close',{method:'POST'})
      if(!response.ok)throw Error()
      setVisitError('')
    }catch{setVisitError('Could not close the callback. Check the request and retry.')}
  }
  const [user,setUser]=useState({username:'',role:''})
  const [history,setHistory]=useState('')
  const [rows,setRows]=useState<Booking[]>([])
  const [status,setStatus]=useState('Connecting…')
  useEffect(()=>{
    let stream:EventSource|undefined,closed=false
    void (async()=>{try{
      const auth=await fetch('/api/staff/session')
      if(!auth.ok)throw Error('Staff sign-in required. Reload to retry.')
      if(closed)return
      setUser(await auth.json())
      stream=new EventSource('/api/staff/events')
      stream.onmessage=e=>{setRows(JSON.parse(e.data));setStatus('Live')}
      stream.addEventListener('changes',event=>{
        const updates:Booking[]=JSON.parse(event.data)
        setRows(old=>{
          const updated=new Map(old.map(row=>[row.reference,row]))
          for(const row of updates)updated.set(row.reference,row)
          const fresh=updates.filter(row=>!old.some(previous=>previous.reference===row.reference))
          return [...new Set([...fresh.map(row=>row.reference).reverse(),...old.map(row=>row.reference)])]
            .slice(0,100).map(ref=>updated.get(ref)!)
        })
      })
      stream.onerror=()=>setStatus('Reconnecting…')
    }catch(e){if(!closed)setStatus(String(e))}})()
    return ()=>{closed=true;stream?.close()}
  },[])
return <main><h1>Staff dashboard</h1>{visitError&&<p role="alert">{visitError}</p>}<p>{user.username} · {user.role} · Synthetic patient bookings</p>{user.username&&<ActiveCalls/>}<section><h2>Confirmed visits</h2><strong role="status">{status}</strong>{rows.length?<table><thead><tr><th>Reference</th><th>Appointment</th><th>Visit type</th><th>Arrival assistance</th><th>Visit status</th><th>Callback</th><th>Changes</th></tr></thead><tbody>{rows.map(r=><tr key={r.reference}><td>{r.reference}</td><td>{r.slot}</td><td>{r.visitType ?? 'Unrecorded'}</td><td>{r.arrivalSupport == null ? 'Unrecorded' : r.arrivalSupport ? 'Requested' : 'Not requested'}</td><td>{r.visitStatus ?? 'Scheduled'}
  {r.visitStatus==='Waiting'&&<button onClick={()=>void advanceVisit(r.reference,'In progress')}>Start visit</button>}
  {r.visitStatus==='In progress'&&<button onClick={()=>void advanceVisit(r.reference,'Completed')}>Complete visit</button>}
  </td><td>{r.followUp ?? '—'}
  {r.followUp==='Requested'&&<button onClick={()=>void finishCallback(r.reference)}>Mark callback handled</button>}
  </td><td><button onClick={async()=>{
      try{
        const response=await fetch('/api/staff/bookings/'+encodeURIComponent(r.reference)+'/history')
        if(!response.ok)throw Error()
        const entries:{previous:string,current:string}[]=await response.json()
        setHistory(r.reference+' · '+(entries.map(e=>e.previous+' → '+e.current+' IST').join(', ')||'No appointment changes'))
      }catch{setHistory('History unavailable')}
    }}>View history</button></td></tr>)}</tbody></table>:<p>{status==='Live'?'No confirmed appointments yet.':'Waiting for booking records.'}</p>}{history&&<p aria-live="polite">{history}</p>}</section>{status==='Live'&&<><Handoffs supervisor={user.role==='supervisor'}/><Access supervisor={user.role==='supervisor'}/><VisitDesk/><RecordStatus/></>}</main>
}
function App(){return <><header><b>Vocura</b><nav><a href="/">Patient reception</a><a href="/staff">Staff dashboard</a></nav></header>{location.pathname==='/staff'?<Staff/>:location.pathname==='/'?<Patient/>:<main><h1>Page not found</h1><a href='/'>Return to reception</a></main>}</>}
createRoot(document.getElementById('root')!).render(<App/>)

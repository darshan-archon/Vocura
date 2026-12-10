import React, {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Room, RoomEvent, Track} from 'livekit-client'
import './style.css'
import Access from './Access'
import RecordStatus from './RecordStatus'
import ActiveCalls from './ActiveCalls'

function Patient(){
  const current=useRef<Room|null>(null)
  const [status,setStatus]=useState('Ready to call')
  const [active,setActive]=useState(false)
  const [caption,setCaption]=useState('')
  const [language,setLanguage]=useState('en-IN')
  const hindi=language==='hi-IN'
  useEffect(()=>()=>{void current.current?.disconnect()},[])
  async function start(){
    if(current.current)return
    const room=new Room()
    current.current=room
    setActive(true);setCaption('');setStatus('Joining reception…')
    room.on(RoomEvent.TrackSubscribed,track=>{
      if(track.kind===Track.Kind.Audio)document.body.appendChild(track.attach())
    })
    room.on(RoomEvent.TrackUnsubscribed,track=>track.detach().forEach(el=>el.remove()))
    room.on(RoomEvent.TranscriptionReceived,segments=>setCaption(segments.map(s=>s.text).join(' ')))
    room.on(RoomEvent.Disconnected,()=>{if(current.current===room){current.current=null;setActive(false);setStatus('Call ended')}})
    try{
      const res=await fetch('/api/calls?language='+encodeURIComponent(language),{method:'POST'})
      if(!res.ok)throw Error('Reception is unavailable')
      const {token}=await res.json()
      if(current.current!==room)return
      await room.connect('ws://127.0.0.1:7880',token)
      await room.startAudio()
      await room.localParticipant.setMicrophoneEnabled(true)
      setStatus('Microphone on · connected to room')
    }catch(e){await room.disconnect();current.current=null;setActive(false);setStatus(String(e))}
  }
  async function end(){const room=current.current;current.current=null;await room?.disconnect();setActive(false);setStatus('Call ended')}
  return <main lang={hindi?'hi':'en'}><small>{hindi?'ओपीडी रिसेप्शन':'OUTPATIENT RECEPTION'}</small>
    <h1>{hindi?'फ़ोन पर अपॉइंटमेंट लें।':'Book a visit by voice.'}</h1>
    <section><label>Call language / कॉल की भाषा <select value={language} disabled={active}
      onChange={e=>{setLanguage(e.target.value);setCaption('')}}>
      <option value="en-IN">English</option><option value="hi-IN">हिन्दी</option>
    </select></label>
    <p>{hindi?'नई डेमो बुकिंग के लिए कहें “मैं नया मरीज हूँ”। अधूरा पंजीकरण जारी रखने के लिए कहें “मेरा पंजीकरण जारी रखें”। कर्मचारी से बात करने के लिए कहें “स्टाफ से बात कराएँ”।':"Say “I am a new patient” for guided registration, ask for the next available slot, or say “Reschedule my appointment.” To continue a saved draft, say “Resume my intake.” You can also ask for appointment messages, check-in, or queue status. Have your demo patient number and the code for that request ready. Confirm only after hearing the proposed time. Say “Speak to staff” at any time."}</p>
    <strong role="status">{hindi?({'Ready to call':'कॉल के लिए तैयार','Joining reception…':'रिसेप्शन से जुड़ रहे हैं…','Microphone on · connected to room':'माइक्रोफ़ोन चालू है','Call ended':'कॉल समाप्त'} as Record<string,string>)[status] ?? status:status}</strong>
    <button onClick={active?end:start}>{hindi?(active?'कॉल समाप्त करें':'कॉल शुरू करें'):(active?'End call':'Start voice call')}</button>
    {caption&&<blockquote aria-live="polite">{caption}</blockquote>}</section></main>
}
type Booking={reference:string,slot:string,visitType:string|null,arrivalSupport:boolean|null,visitStatus:string|null,followUp:string|null}
type Handoff={call:string,reason:string,state:string,urgency:string,summary:string,context:Record<string,string>}

function Handoffs(){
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
    connection.on(RoomEvent.TrackSubscribed,track=>{
      if(track.kind===Track.Kind.Audio)document.body.appendChild(track.attach())
    })
    connection.on(RoomEvent.TrackUnsubscribed,track=>track.detach().forEach(el=>el.remove()))
    connection.on(RoomEvent.Disconnected,()=>{room.current=null;setJoined(false)})
    try{
      const response=await fetch('/api/staff/handoffs/'+call+'/accept',{method:'POST'})
      if(!response.ok)throw Error('Could not accept call')
      const {token}=await response.json()
      await connection.connect('ws://127.0.0.1:7880',token)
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
      <li key={item.call}><p><strong>{item.urgency}</strong> · {item.reason} · {item.state}</p>
        <p>{item.summary}</p>
        {Object.entries(item.context).map(([label,value])=><p key={label}>{label}: {value}</p>)}
        <button disabled={joined} onClick={()=>void accept(item.call)}>Accept and join</button></li>)}</ul>}
  </section>
}

function Staff(){
  const [signedIn,setSignedIn]=useState(false)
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
  const [rows,setRows]=useState<Booking[]>([])
  const [status,setStatus]=useState('Connecting…')
  useEffect(()=>{
    let stream:EventSource|undefined,closed=false
    void (async()=>{try{
      const auth=await fetch('/api/staff/session')
      if(!auth.ok)throw Error('Staff sign-in required. Reload to retry.')
      if(closed)return
      setSignedIn(true)
      stream=new EventSource('/api/staff/events')
      stream.onmessage=e=>{setRows(JSON.parse(e.data));setStatus('Live')}
      stream.onerror=()=>setStatus('Reconnecting…')
    }catch(e){if(!closed)setStatus(String(e))}})()
    return ()=>{closed=true;stream?.close()}
  },[])
return <main><h1>Staff dashboard</h1>{visitError&&<p role="alert">{visitError}</p>}<p>General medicine · Synthetic patient bookings</p>{signedIn&&<ActiveCalls/>}<section><h2>Confirmed visits</h2><strong role="status">{status}</strong>{rows.length?<table><thead><tr><th>Reference</th><th>Appointment</th><th>Visit type</th><th>Arrival assistance</th><th>Visit status</th><th>Callback</th></tr></thead><tbody>{rows.map(r=><tr key={r.reference}><td>{r.reference}</td><td>{r.slot}</td><td>{r.visitType ?? 'Unrecorded'}</td><td>{r.arrivalSupport == null ? 'Unrecorded' : r.arrivalSupport ? 'Requested' : 'Not requested'}</td><td>{r.visitStatus ?? 'Scheduled'}
  {r.visitStatus==='Waiting'&&<button onClick={()=>void advanceVisit(r.reference,'In progress')}>Start visit</button>}
  {r.visitStatus==='In progress'&&<button onClick={()=>void advanceVisit(r.reference,'Completed')}>Complete visit</button>}
  </td><td>{r.followUp ?? '—'}
  {r.followUp==='Requested'&&<button onClick={()=>void finishCallback(r.reference)}>Mark callback handled</button>}
  </td></tr>)}</tbody></table>:<p>{status==='Live'?'No confirmed appointments yet.':'Waiting for booking records.'}</p>}</section>{status==='Live'&&<><Handoffs/><Access/><RecordStatus/></>}</main>
}
function App(){return <><header><b>Vocura</b><nav><a href="/">Patient reception</a><a href="/staff">Staff dashboard</a></nav></header>{location.pathname==='/staff'?<Staff/>:<Patient/>}</>}
createRoot(document.getElementById('root')!).render(<App/>)

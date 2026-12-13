import {Fragment,useEffect,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {Icon,type IconName} from './Icons'
import type {Handoff} from './Handoffs'
import './nurse.css'

// Triage nurse presentation of the handoff queue. Handoffs owns the data, the poll, the LiveKit room and the
// callbacks; this component only renders cards, the alert banner and the Flash/Sound settings.

const FLASH_KEY='vocura.nurse.flash'
const SOUND_KEY='vocura.nurse.sound'
const ALERT_TITLE='● Urgent caller waiting'
const TITLE_FLASH_MS=6000
const TITLE_STEP_MS=700

function readSetting(key:string,fallback:boolean){
  try{const value=localStorage.getItem(key);return value===null?fallback:value==='true'}catch{return fallback}
}
function useSetting(key:string,fallback:boolean):[boolean,(value:boolean)=>void]{
  const [value,setValue]=useState(()=>readSetting(key,fallback))
  function update(next:boolean){
    setValue(next)
    try{localStorage.setItem(key,String(next))}catch{/* private mode: keep the in-memory value */}
  }
  return [value,update]
}

// Time since the first history event as m:ss, ticking each second. Shows nothing without a timestamp.
function Timer({since}:{since?:string}){
  const [now,setNow]=useState(Date.now())
  useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),1000);return()=>clearInterval(timer)},[])
  const start=since?Date.parse(since):NaN
  if(Number.isNaN(start))return null
  const seconds=Math.max(0,Math.floor((now-start)/1000))
  return <span className="t num" role="timer" aria-label="Waiting time">{Math.floor(seconds/60)}:{String(seconds%60).padStart(2,'0')}</span>
}

const STEPS=['Queued','Alert delivered','Accepted','Joining','Joined']
const REACHED:Record<string,number>={requested:0,alerted:1,accepted:2,joined:4}
// All five steps always show. Done before the current one, pending after it. A failed or lost stage replaces the
// step it interrupted and turns red: Connection lost interrupts Joined, a failure the first step not yet reached.
function Steps({item,stage}:{item:Handoff,stage:string}){
  const bad=stage==='Failed or timed out'||stage==='Connection lost'
  const reached=Math.max(-1,...item.history.map(event=>REACHED[event.kind]??-1))
  const at=bad?(stage==='Connection lost'?4:Math.min(reached+1,4)):Math.max(0,STEPS.indexOf(stage))
  const parts=STEPS.map((step,i)=>({
    label:bad&&i===at?stage:step,
    state:bad&&i===at?'bad':i<at||(!bad&&stage==='Joined')?'done':i===at&&!bad?'now':''
  }))
  const prefix:Record<string,string>={done:'Completed: ',now:'Current: ',bad:'Problem: '}
  return <div className="stepper" role="status" aria-label="Takeover progress">{parts.map((part,i)=>
    <Fragment key={i}>{i>0&&<i aria-hidden="true"></i>}
      <span className={part.state||undefined} aria-current={part.state==='now'?'step':undefined}>{part.state&&<span className="sr">{prefix[part.state]}</span>}{part.label}</span></Fragment>)}</div>
}

type Props={
  items:Handoff[]            // the polled list, for new-call detection
  rows:Handoff[]             // the same list in display order (queue hold applied)
  loaded:boolean
  held:boolean
  joined:boolean
  joining:string|null
  failed:Record<string,string>
  stageOf:(item:Handoff)=>string
  onHold:()=>void
  onRelease:()=>void
  onAccept:(call:string)=>void
  onResolved:(call:string)=>void
  onError:(message:string)=>void
}

export default function NurseQueue({items,rows,loaded,held,joined,joining,failed,stageOf,onHold,onRelease,onAccept,onResolved,onError}:Props){
  const [flash,setFlash]=useSetting(FLASH_KEY,true)
  const [sound,setSound]=useSetting(SOUND_KEY,false)
  const [alertId,setAlertId]=useState(0)   // bumps on each new urgent caller; remounts the banner so it re-announces
  const [dismissed,setDismissed]=useState(true)
  const [pulse,setPulse]=useState(false)
  const [header,setHeader]=useState<Element|null>(null)
  const seen=useRef<Set<string>|null>(null)
  const audio=useRef<AudioContext|null>(null)
  const titleTimer=useRef<number|undefined>(undefined)
  const baseTitle=useRef('')

  // The Flash/Sound toggles belong in the page header, which NurseShell renders around this component.
  useEffect(()=>{setHeader(document.querySelector('.n-top'))},[])

  function stopTitleFlash(){
    if(titleTimer.current===undefined)return
    clearInterval(titleTimer.current)
    titleTimer.current=undefined
    document.title=baseTitle.current
  }
  function flashTitle(){
    stopTitleFlash()
    baseTitle.current=document.title
    document.title=ALERT_TITLE
    let step=0
    titleTimer.current=window.setInterval(()=>{
      step++
      if(step*TITLE_STEP_MS>=TITLE_FLASH_MS)stopTitleFlash()
      else document.title=step%2?baseTitle.current:ALERT_TITLE
    },TITLE_STEP_MS)
  }
  useEffect(()=>stopTitleFlash,[])

  // Created lazily and resumed from the toggle click, which is the user gesture browsers require.
  function audioContext(){
    if(!audio.current){
      const Context=window.AudioContext??(window as unknown as {webkitAudioContext?:typeof AudioContext}).webkitAudioContext
      if(!Context)return null
      audio.current=new Context()
    }
    return audio.current
  }
  function chime(){
    try{
      const context=audioContext()
      if(!context)return
      context.resume?.().catch(()=>undefined)
      const oscillator=context.createOscillator(),gain=context.createGain(),now=context.currentTime
      oscillator.frequency.value=880
      gain.gain.setValueAtTime(.0001,now)
      gain.gain.exponentialRampToValueAtTime(.2,now+.02)
      gain.gain.exponentialRampToValueAtTime(.0001,now+.5)
      oscillator.connect(gain).connect(context.destination)
      oscillator.start()
      oscillator.stop(now+.55)
    }catch{/* sound is a courtesy; the banner is the alert */}
  }
  function toggleSound(on:boolean){
    setSound(on)
    if(on)try{audioContext()?.resume?.().catch(()=>undefined)}catch{/* fail silently */}
  }

  // A new urgent caller is an Urgent call id missing from the previous poll. The first load only records the list.
  useEffect(()=>{
    if(!loaded)return
    const previous=seen.current
    seen.current=new Set(items.map(item=>item.call))
    if(!previous||!items.some(item=>item.urgency==='Urgent'&&!previous.has(item.call)))return
    setAlertId(id=>id+1)
    setDismissed(false)
    setPulse(flash)
    if(flash)flashTitle()
    if(sound)chime()
  },[items,loaded])

  const urgentWaiting=items.some(item=>item.urgency==='Urgent')
  const banner=!dismissed&&urgentWaiting

  const toggles=<div className="n-toggles">
    <label className="toggle"><input type="checkbox" checked={flash} onChange={e=>setFlash(e.target.checked)}/>Flash alerts</label>
    <label className="toggle"><input type="checkbox" checked={sound} onChange={e=>toggleSound(e.target.checked)}/>Sound alerts</label>
  </div>

  return <section className="nq" aria-labelledby="handoff-queue-title">
    {header?createPortal(toggles,header):toggles}
    <h2 id="handoff-queue-title">My triage queue</h2>
    <p className="lead">Urgent callers appear here first and stay in order while you point at the list.</p>
    {banner&&<div key={alertId} className={'alert-banner'+(pulse?' flash':'')}>
      <Icon name="alert"/><p role="alert">New urgent caller waiting</p>
      <button className="btn" onClick={()=>{setDismissed(true);stopTitleFlash()}}>Dismiss</button>
    </div>}
    {rows.length===0?<p className="empty">{loaded?'No handoff requests.':'Loading the queue.'}</p>:
    <ul className="nlist" data-held={held?'true':undefined} onPointerMove={onHold} onPointerLeave={onRelease}>{rows.map(item=>{
      const stage=stageOf(item)
      const urgent=item.urgency==='Urgent'
      const review=item.urgency==='Needs review'
      const icon:IconName=urgent||review?'alert':'bell'
      const outcomeFor=item.destination==='Triage nurse'
      return <li key={item.call} className={'ncard'+(urgent?' urgent':review?' warn':' routine')} data-call={item.call} data-stage={stage}>
        <div className="nband"><Icon name={icon}/><span>{item.urgency}</span>{!item.ended&&<Timer since={item.history?.[0]?.at}/>}</div>
        <div className="nbody">
          <p className="reason">{item.reason}</p>
          <p className="sum">{item.summary}</p>
          <dl>
            <div><dt>Status</dt><dd>{item.state}</dd></div>
            {item.owner&&<div><dt>Owner</dt><dd>{item.owner}</dd></div>}
            {item.destination&&<div><dt>Routed to</dt><dd>{item.destination}{item.assignedNurse&&' · Assigned nurse: '+item.assignedNurse}</dd></div>}
            {Object.entries(item.context).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
            <div><dt>Call</dt><dd className="num">{item.call.slice(0,8)}</dd></div>
          </dl>
          <Steps item={item} stage={stage}/>
          {failed[item.call]&&<p className="why">{failed[item.call]}</p>}
          {item.canResolve&&<form className="resolve" onSubmit={async e=>{
            e.preventDefault()
            const note=new FormData(e.currentTarget).get('note')
            try{
              const res=await fetch('/api/staff/handoffs/'+item.call+'/resolve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note})})
              if(!res.ok)throw Error()
              onResolved(item.call)
            }catch{onError('Resolution failed. Refresh the queue and retry.')}
          }}><strong role="alert" className="notice">{outcomeFor?'Record the handoff outcome':'Supervisor follow-up required'}</strong><label className="field">Outcome <input name="note" required maxLength={500}/></label><button className="btn">{outcomeFor?'Complete handoff':'Resolve fallback'}</button></form>}
          {item.canAccept&&<div className="go">
            <button className="btn btn-primary" disabled={joined||joining!==null} onClick={()=>onAccept(item.call)}>Accept and join</button>
            <span className="hint">Joins with your microphone on.</span>
          </div>}
        </div>
      </li>})}</ul>}
  </section>
}

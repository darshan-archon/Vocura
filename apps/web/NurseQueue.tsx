import {Fragment,useContext,useEffect,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {Icon,type IconName} from './Icons'
import {NurseHeaderSlot} from './Shell'
import type {Handoff} from './Handoffs'
import './nurse.css'

// Triage nurse presentation of the handoff queue. Handoffs owns the data, the poll, the LiveKit room and the
// callbacks (including the one new-call detector, as `urgentTick`); this component only renders cards, the alert
// banner and the Flash/Sound settings.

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
  return <span className="t num"><span className="sr">Waiting </span>{Math.floor(seconds/60)}:{String(seconds%60).padStart(2,'0')}</span>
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
  const prefix:Record<string,string>={done:'Completed: ',now:'Current: ',bad:'Problem: ',pending:'Pending: '}
  return <div className="stepper" role="status" aria-label="Takeover progress">{parts.map((part,i)=>
    <Fragment key={i}>{i>0&&<i aria-hidden="true"></i>}
      <span className={part.state||undefined} aria-current={part.state==='now'?'step':undefined}><span className="sr">{prefix[part.state||'pending']}</span>{part.label}</span></Fragment>)}</div>
}

type Props={
  items:Handoff[]            // the polled list, for new-call detection
  rows:Handoff[]             // the same list in display order (queue hold applied)
  loaded:boolean
  held:boolean
  joined:boolean
  joining:string|null
  failed:Record<string,string>
  username?:string
  urgentTick:number          // bumped by Handoffs' detector for each poll that brings a new urgent call
  stageOf:(item:Handoff)=>string
  onHold:()=>void
  onRelease:()=>void
  onAccept:(call:string)=>void
  onResolve:(call:string,note:FormDataEntryValue|null)=>void
}

export default function NurseQueue({items,rows,loaded,held,joined,joining,failed,username,urgentTick,stageOf,onHold,onRelease,onAccept,onResolve}:Props){
  const [flash,setFlash]=useSetting(FLASH_KEY,true)
  const [sound,setSound]=useSetting(SOUND_KEY,false)
  const [alertId,setAlertId]=useState(0)   // bumps on each new urgent caller; remounts the banner so it re-announces
  const [dismissed,setDismissed]=useState(true)
  const [pulse,setPulse]=useState(false)
  const [soundReady,setSoundReady]=useState(false)  // the AudioContext is running (a gesture has unlocked it)
  const slot=useContext(NurseHeaderSlot)
  const audio=useRef<AudioContext|null>(null)
  const titleTimer=useRef<number|undefined>(undefined)
  const baseTitle=useRef('')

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

  function audioContext(){
    if(!audio.current){
      const Context=window.AudioContext??(window as unknown as {webkitAudioContext?:typeof AudioContext}).webkitAudioContext
      if(!Context)return null
      audio.current=new Context()
    }
    return audio.current
  }
  // Create and resume the context from a user gesture (the toggle click, or the first click or key press after a
  // reload with Sound already on). Until it runs, no tone is scheduled, so nothing fires late.
  function unlockSound(){
    try{
      const context=audioContext()
      context?.resume().then(()=>setSoundReady(context.state==='running'),()=>undefined)
    }catch{/* fail silently */}
  }
  useEffect(()=>{
    if(!sound||soundReady)return
    window.addEventListener('pointerdown',unlockSound,true)
    window.addEventListener('keydown',unlockSound,true)
    return()=>{window.removeEventListener('pointerdown',unlockSound,true);window.removeEventListener('keydown',unlockSound,true)}
  },[sound,soundReady])
  function chime(){
    try{
      const context=audio.current
      if(!context||context.state!=='running')return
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
    if(on)unlockSound()
  }
  function toggleFlash(on:boolean){
    setFlash(on)
    if(!on){stopTitleFlash();setPulse(false)}
  }

  // Handoffs detects new urgent callers (first load skipped) and bumps urgentTick. Flash and sound are read from this
  // render's closure, which is current whenever the tick changes.
  useEffect(()=>{
    if(!urgentTick)return
    setAlertId(id=>id+1)
    setDismissed(false)
    setPulse(flash)
    if(flash)flashTitle()
    if(sound)chime()
  },[urgentTick])

  const urgentWaiting=items.some(item=>item.urgency==='Urgent'&&item.canAccept)  // the banner ends once nobody is waiting
  const banner=!dismissed&&urgentWaiting

  const toggles=<div className="n-toggles">
    <label className="toggle"><input type="checkbox" checked={flash} onChange={e=>toggleFlash(e.target.checked)}/>Flash alerts</label>
    <label className="toggle"><input type="checkbox" checked={sound} onChange={e=>toggleSound(e.target.checked)}/>Sound alerts</label>
    {sound&&!soundReady&&<span className="n-hint">Click anywhere to enable sound</span>}
  </div>

  return <section className="nq" aria-labelledby="handoff-queue-title">
    {slot&&createPortal(toggles,slot)}
    <h1 id="handoff-queue-title">My triage queue</h1>
    <p className="lead">{username?username+'. ':''}Urgent callers appear here first and stay in order while you work.</p>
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
      const tiles=[...Object.entries(item.context),...(item.owner?[['Owner',item.owner]]:[])].slice(0,4)  // at most four, so the grid never orphans a tile
      const outcomeFor=item.destination==='Triage nurse'
      return <li key={item.call} className={'ncard'+(urgent?' urgent':review?' warn':' routine')} data-call={item.call} data-stage={stage}>
        <div className="nband"><Icon name={icon}/><span>{item.urgency}</span><span className="cid num">{item.call.slice(0,8)}</span>{!item.ended&&stage!=='Joined'&&<Timer since={item.history?.[0]?.at}/>}</div>
        <div className="nbody">
          <p className="reason">{item.reason}</p>
          <p className="sum">{item.summary}</p>
          {tiles.length>0&&<dl>{tiles.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
          <Steps item={item} stage={stage}/>
          {failed[item.call]&&<p className="why">Last attempt: {failed[item.call]}</p>}
          {item.canResolve&&<form className="resolve" onSubmit={e=>{
            e.preventDefault()
            onResolve(item.call,new FormData(e.currentTarget).get('note'))
          }}><strong role="alert" className="notice">{outcomeFor?'Record the handoff outcome':'Supervisor follow-up required'}</strong><label className="field">Outcome <input name="note" required maxLength={500}/></label><button className="btn">{outcomeFor?'Complete handoff':'Resolve fallback'}</button></form>}
          {item.canAccept&&<div className="go">
            <button className="btn btn-primary" disabled={joined||joining!==null} onClick={()=>onAccept(item.call)}>Accept and join</button>
            <span className="hint">Joins with your microphone on.</span>
          </div>}
        </div>
      </li>})}</ul>}
  </section>
}

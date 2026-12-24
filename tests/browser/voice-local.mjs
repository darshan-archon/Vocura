// Chrome sends actual PCM through LiveKit. No mock responses or paid providers.
import {chromium} from 'playwright-core'
import {readFileSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
const base=process.env.VOCURA_ISOLATED_URL
const container={'http://127.0.0.1:15173':'vocura-free18-voice-1','http://127.0.0.1:6173':'vocura-v2s-voice-1'}[base]
assert.ok(container,'Use an isolated test stack')
const browser=await chromium.launch({channel:'chrome',headless:true,args:[
  '--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--autoplay-policy=no-user-gesture-required']})
const desk=await browser.newPage()
desk.setDefaultTimeout(16000)
const audio=file=>readFileSync(new URL(file,import.meta.url)).toString('base64')
// On Windows, Docker lives in WSL.
const docker=args=>process.platform==='win32'
  ?execFileSync('wsl',['-d','VocuraLocal','-u','root','--','docker',...args],{encoding:'utf8',maxBuffer:4096000})
  :execFileSync('docker',args,{encoding:'utf8',maxBuffer:4096000})
const synth=(phrase,voice='hi_IN-pratham-medium')=>docker(['exec',container,'python','-c',`
import sys,io,wave,base64
from piper_tts import PiperVoice
v=PiperVoice.load('/models/'+sys.argv[2]+'.onnx')
buf=io.BytesIO()
with wave.open(buf,'wb') as w:
 w.setparams((1,2,v.config.sample_rate,0,'NONE',''))
 for s in v.synthesize(sys.argv[1]):w.writeframes(s.audio_int16_bytes)
print(base64.b64encode(buf.getvalue()).decode())
`,phrase,voice]).trim()

let patient,call,secret,seen=0
async function start(hi=false){
  patient=await browser.newPage()
  patient.setDefaultTimeout(65000)
  await patient.addInitScript(()=>{
    window.links=[]
    const Link=window.RTCPeerConnection
    window.RTCPeerConnection=class extends Link{constructor(...args){super(...args);window.links.push(this)}}
    // Report every media link as failed: LiveKit cannot resume it, so the browser leaves the room and joins again.
    window.drop=()=>{
      for(const link of window.links){
        Object.defineProperty(link,'connectionState',{get:()=>'failed'})
        link.dispatchEvent(new Event('connectionstatechange'))
      }
      return window.links.length
    }
    navigator.mediaDevices.getUserMedia=async()=>{
      const ctx=new AudioContext()
      await ctx.resume()
      const dest=ctx.createMediaStreamDestination()
      window.play=async base64=>{
        const sound=ctx.createBufferSource()
        sound.buffer=await ctx.decodeAudioData(Uint8Array.from(atob(base64),c=>c.charCodeAt(0)).buffer)
        sound.connect(dest)
        sound.start()
        await new Promise(resolve=>sound.onended=resolve)
        return performance.now()
      }
      // When reception is audible: [start, last loud sample]. A pause over 250 ms starts a new entry.
      window.heard=[]
      const taps=new Map(), samples=new Float32Array(1024)
      setInterval(()=>{
        for(const {srcObject} of document.querySelectorAll('audio[data-speaker]')){
          if(!srcObject)continue
          if(!taps.has(srcObject)){
            const tap=ctx.createAnalyser()
            tap.fftSize=1024
            ctx.createMediaStreamSource(srcObject).connect(tap)
            taps.set(srcObject,tap)
          }
          taps.get(srcObject).getFloatTimeDomainData(samples)
          if(Math.sqrt(samples.reduce((sum,x)=>sum+x*x,0)/samples.length)<0.01)continue
          const now=performance.now(), last=window.heard.at(-1)
          if(last&&now-last[1]<250)last[1]=now
          else window.heard.push([now,now])
        }
      },10)
      return dest.stream
    }
  })
  await patient.goto(base+'/')
  if(hi)await patient.locator('.lang label').last().click()
  else await patient.locator('.lang label').first().click()
  const response=patient.waitForResponse(r=>r.url()===base+'/api/calls'&&r.request().method()==='POST')
  await patient.locator('.call-start').click()
  ;({call,close_secret:secret}=await (await response).json())
  assert.ok(call&&secret)
  await hear(hi?/कैसे मदद/:/help you today/i,25000)
  await finished(0)
}
// The caption shows the whole reply early, so only silence proves that it has been spoken to the end.
async function finished(since){
  await patient.waitForFunction(since=>window.heard.some(([start])=>start>since)&&
    performance.now()-window.heard.at(-1)[1]>1500,since)
}
const spoken='.talk li.said.w-reception:not(.now)'
// Only lines added since the last step count: the page keeps the whole conversation.
async function hear(pattern,timeout=65000){
  await patient.waitForFunction(([spoken,seen,source,flags])=>[...document.querySelectorAll(spoken)].slice(seen)
    .some(line=>new RegExp(source,flags).test(line.textContent)),[spoken,seen,pattern.source,pattern.flags],{timeout})
  await patient.waitForFunction(()=>[...document.querySelectorAll('audio[data-speaker]')].some(a=>
    !a.paused&&a.currentTime>0.3&&a.srcObject?.getAudioTracks().some(t=>t.readyState==='live')))
}
const lastReply=()=>patient.locator(spoken).last().textContent()
const mark=async()=>{seen=await patient.locator(spoken).count()}
async function say(data,reply){
  await mark()
  const ended=await patient.evaluate(src=>window.play(src),data)
  await hear(reply)
  await finished(ended)
}
async function progress(){
  const result=await patient.request.post(base+'/api/calls/'+call+'/transfer',{data:{secret}})
  assert.ok(result.ok())
  return (await result.json()).progress??{}
}
async function close(){
  if (patient && !patient.isClosed()) {
    if(call)await patient.request.post(base+'/api/calls/'+call+'/end',{data:{secret}}).catch(()=>{})
    await patient.close()
  }
  call=undefined
}
// The lab is linked to the stand-in hospital, which books only for a patient on record. Typed, so that only
// the offer and the answer to it are spoken.
const phone='9'+String(Date.now()).slice(-9)
async function turn(text){
  const response=await desk.request.post(base+'/api/calls/'+call+'/text',{data:{text,secret,turn_id:randomUUID()}})
  assert.ok(response.ok(),'typed turn '+response.status())
  return (await response.json()).reply
}
async function register(hi=false){
  const lines=hi?['Book an appointment with Dr Anil Rao',phone,'हाँ','मेरा नाम रोहन शर्मा है','हाँ','14 April 1985','नहीं']
    :['Book an appointment with Dr Anil Rao',phone,'yes','Rohan Sharma','yes','14 April 1985','no']
  for(const line of lines)await turn(line)
  assert.ok(!(await progress()).offer,'The typed offer should have been declined')
}
// Bookings the hospital itself holds for this patient.
const held=()=>Number(docker(['exec','vocura-v2s-hospital-1','python','-c',`
import os,sys,psycopg
with psycopg.connect(dbname=os.environ.get('HOSPITAL_DB','hospital')) as db:
 print(db.execute("SELECT count(*) FROM appointments a JOIN patients p ON p.id=a.patient_id WHERE p.phone=%s",(sys.argv[1],)).fetchone()[0])
`,phone]).trim())
async function offered(){
  const deadline=Date.now()+45000
  while(!(await progress()).offer){
    assert.ok(Date.now()<deadline,'No offer was made')
    await patient.waitForTimeout(50)
  }
}
const mode=process.argv[2]??'book'
try{
  if(mode==='mixed'){
    await desk.goto(base+'/staff')
    await desk.locator('button.desk, input[name="username"]').first().waitFor()
    if(await desk.locator('button.desk').count())await desk.locator('button.desk').first().click()
    else{
      await desk.locator('input[name="username"]').fill(process.env.TEST_LOGIN)
      await desk.locator('input[name="password"]').fill(process.env.TEST_PASSWORD)
      await desk.getByRole('button',{name:'Sign in'}).click()
    }
    await desk.locator('#staff-nav').waitFor({state:'attached'})
    const mixed=synth('मेरे सीने में दर्द है। प्लीज हेल्प मी।')
    await start(true)
    await say(mixed,/112/)
    const pending=await desk.evaluate(()=>fetch('/api/staff/handoffs').then(r=>r.json()))
    assert.ok(pending.some(item=>item.call===call && item.urgency==='Urgent'))
    console.log('PASS V-03 mixed-language distress reached urgent queue and Hindi audio')
  }else{
    const hi=mode==='hindi'
    const ask=hi?synth('अगला अपॉइंटमेंट बुक करें।'):audio('ask.wav')
    const yes=hi?synth('जी हाँ पुष्टि करें।'):audio('yes.wav')
    await start(hi)
    await register(hi)
    await finished(0)
    assert.equal(held(),0)
    if(mode==='drop'){
      const before=await patient.evaluate(()=>window.drop())
      await patient.waitForFunction(before=>window.links.slice(before).some(link=>link.connectionState==='connected'),before)
      await patient.waitForTimeout(3000)
      console.log('the browser left the room and joined again')
    }
    if(mode==='back'){
      const back=synth('Cancel the staff request.','en_US-lessac-medium')
      await mark()
      await turn('speak to staff')
      await patient.waitForTimeout(4000)
      await say(back,/back with reception/i)
      const pending=await patient.request.post(base+'/api/calls/'+call+'/transfer',{data:{secret}})
      assert.equal((await pending.json()).status??null,null,'The staff request should be gone')
      console.log('the caller took back the staff request by voice')
    }
    if(mode==='early'){
      await patient.evaluate(src=>window.play(src),ask)
      await offered()
      const since=await patient.evaluate(()=>performance.now())
      await patient.waitForFunction(since=>window.heard.at(-1)?.[1]>since,since)
      await mark()
      const {began,ended}=await patient.evaluate(async src=>{
        const began=performance.now()
        return {began,ended:await window.play(src)}
      },yes)
      await finished(ended)
      const heard=await patient.evaluate(()=>window.heard)
      const stopped=heard.findLast(([start])=>start<=began)[1]-began
      assert.ok(stopped>=0,'The readback had already paused when the caller spoke')
      assert.ok(stopped<1500,'Readback went on for '+Math.round(stopped)+' ms after the caller spoke')
      // The turn ends 1.1 s after the yes, so nothing can be audible again before that.
      assert.deepEqual(heard.filter(([start,last])=>last>began+1500&&start<ended+1100),[],'Stopped speech came back')
      await hear(/confirm to book/i)
      const state=await progress()
      assert.ok(state.offer&&!state.booking,'An early yes must repeat the offer, not book it')
      assert.equal(held(),0)
      console.log('early yes repeated the offer. Silent after',Math.round(stopped),'ms')
    }else await say(ask,hi?/पुष्टि करें/:/confirm to book/i)
    const {offer}=await progress()
    await say(yes,hi?/पुष्टि हो गई/:/confirmed/i)
    const {booking}=await progress()
    assert.ok(booking?.reference&&!booking.cancelled)
    assert.equal(booking.slot,offer)
    assert.equal(held(),1)
    console.log('PASS',mode,'one booking, at the offered time, in both systems')
  }
}catch(e){
  // Do not print caller transcript or credentials.
  console.error(e.message.slice(0,220),e.stack?.split('\n').filter(l=>l.includes('voice-local')).join(' '))
  process.exitCode=1
}finally{await close();await browser.close()}

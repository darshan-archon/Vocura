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
const desk=await (await browser.newContext()).newPage()  // staff sign in apart from the caller
await desk.addInitScript(()=>{
  navigator.mediaDevices.getUserMedia=async()=>{
    const ctx=new AudioContext();await ctx.resume()
    const out=ctx.createMediaStreamDestination(), osc=ctx.createOscillator(), gain=ctx.createGain()
    osc.frequency.value=440;gain.gain.value=0;osc.connect(gain).connect(out);osc.start()
    window.tone=on=>{gain.gain.value=on?.3:0}
    return out.stream
  }
})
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
  seen=0
  patient=await browser.newPage()
  patient.setDefaultTimeout(65000)
  // Why the page left and rejoined: connection states and LiveKit's own warnings only, never what was said.
  if(process.env.LINK_LOG){
    const began=Date.now(), at=()=>((Date.now()-began)/1000).toFixed(1).padStart(6)
    patient.on('console',m=>/livekit|ICE|signal|reconnect|peer ?connection|abort|websocket|LINK/i.test(m.text())&&
      console.log(at(),'browser',m.type(),m.text().replace(/eyJ[\w.-]+/g,'<token>').slice(0,260)))
    patient.on('websocket',ws=>{console.log(at(),'socket open');ws.on('close',()=>console.log(at(),'socket closed'));ws.on('socketerror',e=>console.log(at(),'socket error',String(e).slice(0,120)))})
  }
  await patient.addInitScript(()=>{
    window.links=[]
    const Link=window.RTCPeerConnection
    window.RTCPeerConnection=class extends Link{constructor(...args){super(...args);window.links.push(this)
      const n=window.links.length
      for(const kind of ['connectionState','iceConnectionState'])
        this.addEventListener(kind.toLowerCase()+'change',()=>console.log('LINK '+n+' '+kind+' '+this[kind]))}}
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
      // Faint room noise, as from a real microphone. Without it Chrome sends no packets at all between sentences.
      const room=ctx.createBufferSource(), hiss=ctx.createBuffer(1,ctx.sampleRate*2,ctx.sampleRate), data=hiss.getChannelData(0)
      for(let i=0;i<data.length;i++)data[i]=(Math.random()-.5)*.004
      room.buffer=hiss;room.loop=true;room.connect(dest);room.start()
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
  const lines=hi?['Book an appointment with Dr Anil Rao',phone,'हाँ','मेरा नाम रोहन शर्मा है','हाँ','14 April 1985','हाँ','नहीं']
    :['Book an appointment with Dr Anil Rao',phone,'yes','Rohan Sharma','yes','14 April 1985','yes','no']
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
// Gives back the time that this run booked, for its own invented patient only.
const release=()=>{
  // The desk keeps its own row and does not learn of a cancellation made by the front office. A cancelled row keeps its time from being offered, so clear the time too.
  docker(['exec','vocura-v2s-api-1','python','-c',`
import sys,psycopg
with psycopg.connect() as db:
 db.execute("UPDATE bookings SET starts=NULL,cancelled_at=now() WHERE call_id=%s AND cancelled_at IS NULL",(sys.argv[1],))
`,call])
  docker(['exec','vocura-v2s-hospital-1','python','-c',`
import sys,app
with app.connect() as db:
 for (i,) in db.execute("SELECT a.id FROM appointments a JOIN patients p ON p.id=a.patient_id WHERE p.phone=%s AND a.status='booked'",(sys.argv[1],)).fetchall():
  app.cancel(db,i,'front desk')
`,phone])
}
async function signIn(){
  await desk.goto(base+'/staff')
  await desk.locator('button.desk, input[name="username"]').first().waitFor()
  if(await desk.locator('button.desk').count())await desk.locator('button.desk').first().click()
  else{
    await desk.locator('input[name="username"]').fill(process.env.TEST_LOGIN)
    await desk.locator('input[name="password"]').fill(process.env.TEST_PASSWORD)
    await desk.getByRole('button',{name:'Sign in'}).click()
  }
  await desk.locator('#staff-nav').waitFor({state:'attached'})
}
// How loud the other side is right now on this page, 0 for silence.
const level=(page,who)=>page.evaluate(async who=>{
  const el=[...document.querySelectorAll('audio[data-speaker]')].filter(a=>a.dataset.speaker.startsWith(who)&&a.srcObject?.getAudioTracks().some(t=>t.readyState==='live')).at(-1)
  if(!el||el.paused||el.muted)return 0
  const ctx=new AudioContext();await ctx.resume()
  const tap=ctx.createAnalyser();ctx.createMediaStreamSource(el.srcObject).connect(tap)
  const samples=new Float32Array(tap.fftSize);let top=0
  for(let i=0;i<20;i++){await new Promise(r=>setTimeout(r,50));tap.getFloatTimeDomainData(samples);top=Math.max(top,...samples.map(Math.abs))}
  await ctx.close();return top
},who)
async function until(what,check,ms=15000){
  const end=Date.now()+ms
  while(!await check()){assert.ok(Date.now()<end,what);await desk.waitForTimeout(200)}
}
// Staff take the call in a second browser: both hear each other, reception stays silent, and hanging up clears the card.
async function takeover(question){
  const card=desk.locator('.hcard[data-call="'+call+'"]')
  await card.waitFor()
  const asked=performance.now()
  await card.getByRole('button',{name:'Accept and talk',exact:true}).click()
  await patient.locator('.headline').filter({hasText:/Checking audio|आवाज़|ऑडियो/}).waitFor()
  await until('the caller should hear staff',async()=>{await desk.evaluate(()=>window.tone(true));return await level(patient,'staff-')>.05})
  await desk.evaluate(()=>window.tone(false))
  await until('staff should hear the caller',async()=>{const talk=patient.evaluate(src=>window.play(src),question);const loud=await level(desk,'demo-'+call);await talk;return loud>.05})
  console.log('staff and caller hear each other',Math.round(performance.now()-asked),'ms after accepting')
  await desk.getByRole('button',{name:'We can hear each other',exact:true}).click()
  const lines=await patient.locator(spoken).count()
  await patient.evaluate(src=>window.play(src),question)
  await patient.waitForTimeout(8000)
  assert.equal(await patient.locator(spoken).count(),lines,'Reception must stay silent while staff talk')
  assert.ok(await level(patient,'')<.02,'Nothing but staff may be heard')
  const ended=performance.now()
  await patient.locator('button').filter({hasText:/End call|कॉल समाप्त|कॉल खत्म/}).first().click()
  await until('the card should clear after the caller hangs up',async()=>!await desk.locator('.hcard[data-call="'+call+'"]:not(.ended)').count(),30000)
  console.log('staff card cleared',Math.round(performance.now()-ended),'ms after the caller hung up')
}
const mode=process.argv[2]??'book'
try{
  if(mode==='demo'){
    // The hackathon call. The patient is put on record in a first call. The identity answers are typed unless DEMO_SPOKEN=1.
    const en='en_US-lessac-medium'
    const [day,date]=(process.env.DEMO_FIRST??'Wednesday the thirtieth of December|December 30').split('|')
    const [other,slot]=(process.env.DEMO_SECOND??'Monday the fourth of January|2027-01-04').split('|')
    const ask=synth(`I need an eye appointment for my mother after five on ${day}. Is parking free?`,en)
    const change=process.env.DEMO_CHANGE?[synth(process.env.DEMO_CHANGE)]:[synth(`Actually, ${other}.`,en),synth('हिंदी में बताइए।')]
    const yes=synth('जी हाँ पुष्टि करें।'), person=synth('मुझे किसी इंसान से बात करनी है।')
    const digits=synth(phone.split('').join(', ')+'.',en), right=synth('Yes, that is right.',en), agreed=synth('Yes, I have her permission.',en), born=synth('Fourteenth of April, nineteen eighty five.',en)
    const lines=()=>patient.locator('.talk li.said').allTextContents()
    const question=process.env.DEMO_STAFF==='1'&&synth('पार्किंग कहाँ है?')
    if(question)await signIn()
    await start()
    await register()
    await close()
    seen=0
    await start()
    const reply=async(data,pattern)=>{
      const from=await patient.evaluate(()=>performance.now())
      await say(data,pattern)
      const first=await patient.evaluate(from=>window.heard.find(([at])=>at>from)?.[0],from)
      return first
    }
    try{
      await reply(ask,new RegExp(date+" after 5[^]*your mother's permission",'i'))
      await reply(agreed,/mobile number/i)
      if(process.env.DEMO_SPOKEN==='1'){
        await reply(digits,/is that right/i)
        await reply(right,/date of birth/i)
        await patient.evaluate(src=>window.play(src),born)
      }else{
        await turn(phone);await turn('yes');await turn('14 April 1985')
      }
      await offered()
      const since=await patient.evaluate(()=>performance.now())
      await patient.waitForFunction(since=>window.heard.at(-1)?.[1]>since+1500,since)
      await mark()
      const {began,ended}=await patient.evaluate(async parts=>{
        const began=performance.now()
        let ended
        for(const part of parts)ended=await window.play(part)
        return {began,ended}
      },change)
      const heard=await patient.evaluate(()=>window.heard)
      console.log('silent',Math.round(heard.findLast(([at])=>at<=began)[1]-began),'ms after the caller interrupted')
      await hear(/4 जनवरी/)
      await finished(ended)
      const next=await patient.evaluate(ended=>window.heard.find(([at])=>at>ended)?.[0]-ended,ended)
      console.log('first sound',Math.round(next),'ms after the correction ended')
      assert.equal(held(),0,'Nothing may be booked before the yes')
      await reply(yes,/पुष्टि हो गई/)
      const {booking}=await progress()
      assert.ok(booking?.slot?.startsWith(slot),'booked '+booking?.slot)
      assert.equal(held(),1)
      await reply(person,/स्टाफ/)
      const state=await (await patient.request.post(base+'/api/calls/'+call+'/transfer',{data:{secret}})).json()
      assert.ok(state.status,'Staff should have been asked')
      if(question){
        await takeover(question)
        assert.equal(held(),1,'Still one booking after the whole call')
      }
      console.log('PASS demo: one booking on',booking.slot,question?'and staff took the call over':'and staff asked')
    }finally{
      for(const line of await lines())console.log('  |',line.replaceAll(phone,'<number>'))
      release()
    }
  }else if(mode==='newperson'){
    // Somebody the hospital has never seen. All is spoken but the name, which a computer voice does not say well.
    const en=text=>synth(text,'en_US-lessac-medium')
    const lines=[['I need to book an eye appointment.',/mobile number/i],[phone.split('').join(', ')+'.',/is that right/i],
      ['Yes, that is right.',/full name/i],['Fourteenth of April, nineteen eighty five.',/14 April 1985[^]*right/i],['Yes, that is right.',/which day/i],['Which days are free?',/next days? with/i],
      ['Tuesday, please.',/Tuesday[^]*confirm to book/i],['No, no, can we make it Wednesday?',/Wednesday[^]*confirm to book/i],
      ['Yes, book it.',/is confirmed/i]].map(([text,want])=>[en(text),want])
    await start()
    try{
      for(const [i,[line,want]] of lines.entries()){
        assert.equal(held(),0,'Nothing may be booked before the last yes')
        await say(line,want)
        if(i===2){await turn('Rohan Verma');await turn('yes');await finished(0)}
      }
      const {booking}=await progress()
      assert.equal(new Date(booking.slot).getDay(),3,'booked '+booking.slot)
      assert.equal(held(),1)
      console.log('PASS newperson: registered, and one booking on',booking.slot)
    }finally{
      for(const line of await patient.locator('.talk li.said').allTextContents())console.log('  |',line.replaceAll(phone,'<number>'))
      release()
    }
  }else if(mode==='blood'){
    // One word that may be misheard: a no goes on, a yes and 20 seconds of silence reach the urgent queue.
    await signIn()
    const en=text=>synth(text,'en_US-lessac-medium'), question=/Is this an emergency/i
    const [blood,no,yes]=['Blood.','No.','Yes.'].map(en)
    const urgent=()=>desk.evaluate(call=>fetch('/api/staff/handoffs').then(r=>r.json())
      .then(all=>all.some(item=>item.call===call&&item.urgency==='Urgent')),call)
    for(const answer of ['no','yes','silence']){
      await start()
      await say(blood,question)
      const asked=performance.now()
      assert.ok(!await urgent(),'Staff are not called by the word alone')
      if(answer==='no'){await say(no,/All right[^]*help you/i);assert.ok(!await urgent())}
      else{
        if(answer==='yes')await say(yes,/112/)
        await until('staff should get an urgent card',urgent,30000)
        if(answer==='silence')await hear(/requested a staff member[^]*112/,15000)
      }
      console.log('ok',answer,Math.round(performance.now()-asked),'ms; last heard:',await lastReply())
      await close()
    }
    console.log('PASS blood: asked once, and only a no goes on without staff')
  }else if(mode==='move'){
    // Journey 2: a returning patient moves a visit and asks how to prepare. Number, birth date and code are typed.
    const en=text=>synth(text,'en_US-lessac-medium')
    const [ask,day,yes,bring]=['I need to move my appointment.','Tuesday, please.','Yes, move it.','What should I bring for the visit?'].map(en)
    const code=()=>docker(['exec','vocura-v2s-hospital-1','python','-c',`
import os,sys,re,psycopg
with psycopg.connect(dbname=os.environ.get('HOSPITAL_DB','hospital')) as db:
 found=[re.search(r"\\b\\d{6}\\b",b) for (b,) in db.execute("SELECT body FROM messages WHERE phone=%s ORDER BY id DESC",(sys.argv[1],))]
 print(next((m[0] for m in found if m),''))
`,phone]).trim()
    await start()
    for(const line of ['I need an eye appointment on Wednesday',phone,'yes','Rohan Verma','yes','14 April 1985','yes','yes confirm'])await turn(line)
    await finished(0)
    try{
      assert.equal(held(),1,'The visit to move should be there: '+await lastReply())
      const before=(await progress()).booking.slot
      await close()
      await start()
      await say(ask,/mobile number/i)
      let reply
      for(const line of [phone,'yes','14 April 1985'])reply=await turn(line)
      if(/code/i.test(reply))reply=await turn(code())
      assert.ok(!/code|staff/i.test(reply),'after the identity check: '+reply)
      await finished(0)
      const from=await patient.evaluate(()=>performance.now())
      await patient.waitForFunction(from=>performance.now()>from+3000&&performance.now()-window.heard.at(-1)[1]>1500,from)
      await say(day,/Tuesday/i)
      assert.equal(held(),1)
      await say(yes,/moved|rescheduled|changed/i)
      const after=(await progress()).booking?.slot
      assert.equal(held(),1,'Still one visit')
      assert.ok(after&&after!==before,'moved to '+after)
      await say(bring,/glasses|drops|bring/i)
      console.log('PASS move: from',before,'to',after)
    }finally{
      for(const line of await patient.locator('.talk li.said').allTextContents())console.log('  |',line.replaceAll(phone,'<number>').replace(/\b\d{6}\b/g,'<code>'))
      release()
    }
  }else if(mode==='urgent'){
    // Journey 3: in the middle of a booking the caller names an emergency. Nothing is booked, and staff take the call over.
    await signIn()
    const en=text=>synth(text,'en_US-lessac-medium')
    const [ask,pain,talk]=['I need an appointment in general medicine.','I have chest pain and I am sweating a lot.','The blue door is on my left.'].map(en)
    await start()
    await say(ask,/mobile number/i)
    const said=performance.now()
    await say(pain,/112/)
    await until('staff should get an urgent card',()=>desk.evaluate(call=>fetch('/api/staff/handoffs').then(r=>r.json())
      .then(all=>all.some(item=>item.call===call&&item.urgency==='Urgent')),call))
    console.log('urgent card and safety message',Math.round(performance.now()-said),'ms after the caller began to speak, with the whole safety message read out')
    assert.ok(!(await progress()).booking&&held()===0,'Nothing may be booked')
    await takeover(talk)
    console.log('PASS urgent: booking stopped, staff took over')
  }else if(mode==='mixed'){
    await signIn()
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

// Chrome sends actual PCM through LiveKit. No mock responses or paid providers.
import {chromium} from 'playwright-core'
import {readFileSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
const base=process.env.VOCURA_ISOLATED_URL
assert.equal(base,'http://127.0.0.1:15173')
const browser=await chromium.launch({channel:'chrome',headless:true,args:[
  '--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--autoplay-policy=no-user-gesture-required']})
const desk=await browser.newPage()
desk.setDefaultTimeout(16000)
const audio=file=>readFileSync(new URL(file,import.meta.url)).toString('base64')
const synth=phrase=>execFileSync('docker',['exec','vocura-free18-voice-1','python','-c',`
import sys,io,wave,base64
from piper_tts import PiperVoice
v=PiperVoice.load('/models/hi_IN-pratham-medium.onnx')
buf=io.BytesIO()
with wave.open(buf,'wb') as w:
 w.setparams((1,2,v.config.sample_rate,0,'NONE',''))
 for s in v.synthesize(sys.argv[1]):w.writeframes(s.audio_int16_bytes)
print(base64.b64encode(buf.getvalue()).decode())
`,phrase],{encoding:'utf8',maxBuffer:4096000}).trim()

let patient,call,secret
async function start(hi=false){
  patient=await browser.newPage()
  patient.setDefaultTimeout(65000)
  await patient.addInitScript(()=>{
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
      }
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
  await hear(hi?/कैसे मदद/:/help you today/i)
  await patient.waitForTimeout(500)
}
async function hear(pattern){
  await patient.locator('.caption blockquote').filter({hasText:pattern}).waitFor()
  await patient.waitForFunction(()=>[...document.querySelectorAll('audio[data-speaker]')].some(a=>
    !a.paused&&a.currentTime>0.3&&a.srcObject?.getAudioTracks().some(t=>t.readyState==='live')))
}
async function say(data,reply){
  await patient.evaluate(src=>window.play(src),data)
  await hear(reply)
}
async function close(){
  if (patient && !patient.isClosed()) {
    if(call)await patient.request.post(base+'/api/calls/'+call+'/end',{data:{secret}}).catch(()=>{})
    await patient.close()
  }
  call=undefined
}
async function post(path,data){
  const result=await desk.request.post(base+'/api/staff/'+path,{data})
  assert.ok(result.ok(),path+' '+result.status())
  return result.json()
}
try{
  await desk.goto(base+'/staff')
  await desk.locator('button.desk').first().click()
  await desk.locator('#staff-nav a[href="#appointments"]').click()
  if(process.argv[2]==='mixed'){
    const mixed=synth('मेरे सीने में दर्द है। प्लीज हेल्प मी।')
    await start(true)
    await say(mixed,/112/)
    const pending=await (await desk.request.get(base+'/api/staff/handoffs')).json()
    assert.ok(pending.some(item=>item.call===call && item.urgency==='Urgent'))
    console.log('PASS V-03 mixed-language distress reached urgent queue and Hindi audio')
  }else{
    let ref
    if(process.argv[2]==='hindi'){
      const adm=await (await desk.request.post(base+'/api/calls',{data:{}})).json()
      const turn=async text=>(await (await desk.request.post(base+'/api/calls/'+adm.call+'/text',
        {data:{text,secret:adm.close_secret,turn_id:randomUUID()}})).json()).reply
      try{
        assert.match(await turn('Book an appointment'),/confirm to book/i)
        ref=(await turn('Yes confirm')).match(/V-[0-9A-F]{10}/)[0]
      }finally{
        await desk.request.post(base+'/api/calls/'+adm.call+'/end',{data:{secret:adm.close_secret}})
      }
    } else {
      await start()
      await say(audio('ask.wav'),/confirm to book/i)
      await patient.waitForTimeout(1450)
      await say(audio('yes.wav'),/V-[0-9A-F]{10}/i)
      ref=(await patient.locator('.caption blockquote').textContent()).match(/V-[0-9A-F]{10}/i)[0]
      await desk.locator('td code.ref').filter({hasText:ref}).waitFor()
      console.log('PASS V-01 spoken English booking visible in staff appointments')
      await close()
    }
    if(['return','hindi'].includes(process.argv[2])){
      const identity_record='synthetic-'+randomUUID()
      await post('identities',{reference:ref,identity_record})
      const grant=await post('access',{reference:ref,identity_record,actor:'patient',scope:'reschedule'})
      const request=synth('समय बदलें।')
      const rephrase=synth('मेरा अपॉइंटमेंट बदलना है।')
      const yes=synth('जी हाँ पुष्टि करें।')
      await start(true)
      await say(request,/अलग बोलें|जानना चाहते हैं या बदलना/)
      if(await patient.locator('.caption blockquote').filter({hasText:/जानना चाहते हैं या बदलना/}).isVisible()){
        console.log('Hindi time request ambiguous, caller restating the change out loud')
        await say(rephrase,/अलग बोलें/)
      }
      await hear(/अलग बोलें/)
      await patient.getByRole('button',{name:/लिख/}).first().click()
      await patient.locator('.assistance input').fill(grant.patient+' '+grant.code)
      await patient.locator('.assistance input').press('Enter')
      await hear(/पुष्टि करें/)
      await say(yes,/आपका नया अपॉइंटमेंट/)
      const history=await desk.request.get(base+'/api/staff/bookings/'+ref+'/history')
      assert.ok(history.ok())
      const changes=await history.json()
      assert.equal(changes.length,1)
      assert.notEqual(changes[0].current, changes[0].previous)
      console.log('PASS V-02 Hindi spoken return and confirmation, typed verification digits, persisted change')
    }
  }
}catch(e){
  // Do not print caller transcript or credentials.
  console.error(e.message.slice(0,220),e.stack?.split('\n').filter(l=>l.includes('voice-local')).join(' '))
  process.exitCode=1
}finally{await close();await browser.close()}

// Run on a disposable stack with two staff logins (TEST_SUPERVISOR_* and TEST_NURSE_* are just the first and second
// desk). The urgent disclosure enters as text.
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {randomUUID} from 'node:crypto'
import {performance} from 'node:perf_hooks'
import {chromium} from 'playwright-core'

const web = process.env.TEST_WEB_URL || 'http://localhost:5173'
const api = process.env.TEST_API_URL
// A container of the 2.0+S lab, whose Docker runs inside WSL. Never the demo.
const lab = process.env.TEST_LAB_API
if (lab) assert.match(lab, /^vocura-v2s-/)
if (api) assert.ok(process.env.SERVICE_TOKEN, 'Set SERVICE_TOKEN for a native API')
// Compose deliberately keeps the internal endpoint off the public network.
const inject = `import json,os,sys,urllib.request
req=urllib.request.Request("http://127.0.0.1:8000/internal/turn",data=sys.stdin.buffer.read(),
  headers={"Content-Type":"application/json","X-Service-Token":os.environ["SERVICE_TOKEN"]})
with urllib.request.urlopen(req, timeout=45) as res:
    print(json.dumps(json.load(res)["reply"]))`
for (const key of ['TEST_SUPERVISOR_LOGIN','TEST_SUPERVISOR_PASSWORD','TEST_NURSE_LOGIN','TEST_NURSE_PASSWORD']) {
  assert.ok(process.env[key], 'Set '+key)
}
const browser = await chromium.launch({channel:'chrome',headless:true,args:['--autoplay-policy=no-user-gesture-required',
  '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']})
const results = []
const status = (label,ms) => {results.push({label,ms:Math.round(ms)}); console.log(label, Math.round(ms),'ms')}
async function device(role,hz){
  const context = await browser.newContext(role ? {httpCredentials:{origin:web,username:process.env['TEST_'+role+'_LOGIN'],
    password:process.env['TEST_'+role+'_PASSWORD']}} : {})
  await context.addInitScript(frequency=>{
    window.micGains=[]
    navigator.mediaDevices.getUserMedia=async ()=>{
      const ac=new AudioContext()
      await ac.resume()
      const dest=ac.createMediaStreamDestination(), osc=ac.createOscillator(), gain=ac.createGain()
      osc.frequency.value=frequency
      gain.gain.value=0
      osc.connect(gain).connect(dest)
      osc.start()
      window.micGains.push(gain)
      return dest.stream
    }
  },hz)
  const page=await context.newPage()
  page.setDefaultTimeout(18000)
  await page.goto(web+(role?'/staff':'/'))
  if (role) {
    await page.locator('button.desk, input[name="username"]').first().waitFor()
    const login = process.env['TEST_'+role+'_LOGIN']
    if (await page.locator('button.desk').count()) {
      await page.locator('button.desk').filter({hasText:login}).click()
    } else {
      await page.locator('input[name="username"]').fill(login)
      await page.locator('input[name="password"]').fill(process.env['TEST_'+role+'_PASSWORD'])
      await page.getByRole('button',{name:'Sign in'}).click()
    }
    await page.locator('#staff-nav').waitFor()
  }
  return page
}
async function tone(sender,receiver,identity,hz,label){
  const audio=receiver.locator('audio[data-speaker^="'+identity+'"]').last()
  await audio.waitFor({state:'attached'})
  await audio.evaluate(async el=>{
    const ac=new AudioContext()
    await ac.resume()
    const analyser=ac.createAnalyser()
    analyser.fftSize=2048
    analyser.smoothingTimeConstant=0
    ac.createMediaStreamSource(el.srcObject).connect(analyser)
    window.meter={ac,analyser}
  })
  const detect=({hz,loud})=>{
    const {ac,analyser}=window.meter
    const bins=new Float32Array(analyser.frequencyBinCount)
    analyser.getFloatFrequencyData(bins)
    const i=Math.round(hz*analyser.fftSize/ac.sampleRate)
    return (Math.max(...bins.slice(i-1,i+2)) > -45)===loud
  }
  try {
    await receiver.waitForFunction(detect,{hz,loud:false})
    const start=performance.now()
    await sender.evaluate(()=>{for(const g of window.micGains)g.gain.value=.2})
    await receiver.waitForFunction(detect,{hz,loud:true},{timeout:8000})
    status(label,performance.now()-start)
  } finally {
    await sender.evaluate(()=>{for(const g of window.micGains)g.gain.value=0})
    await receiver.evaluate(()=>window.meter.ac.close())
  }
}
const click=(page,name)=>page.getByRole('button',{name,exact:true}).click()
try {
  const caller=await device(null,990), lead=await device('SUPERVISOR',770), other=await device('NURSE',660)
  const admission=caller.waitForResponse(r=>r.url()===web+'/api/calls' && r.request().method()==='POST')
  await click(caller,'Call reception')
  const {call}=await (await admission).json()
  await caller.waitForFunction(() => [...document.querySelectorAll('audio')].some(
    el => el.srcObject?.getAudioTracks().some(track => track.readyState === 'live')))
  const active=lead.locator('.calllist li[data-call="'+call+'"]')
  // The caller page shows the handoff state as a status line.
  const progress=caller
  const state=async text=>progress.locator('.headline').filter({hasText:text}).waitFor()
  const turn=async text=>{
    const body=JSON.stringify({call_id:call,turn_id:randomUUID(),text})
    if (lab) return JSON.parse(execFileSync('wsl',['-d','VocuraLocal','-u','root','--exec','docker','exec','-i',lab,'python','-c',inject],
      {input:body,encoding:'utf8',timeout:55000}))
    if (!api) return JSON.parse(execFileSync('docker',['compose','exec','-T','api','python','-c',inject],
      {cwd:new URL('../../',import.meta.url),input:body,encoding:'utf8',timeout:55000}))
    const res=await fetch(api+'/internal/turn',{method:'POST',headers:{'Content-Type':'application/json',
      'X-Service-Token':process.env.SERVICE_TOKEN},body})
    assert.equal(res.status,200)
    return (await res.json()).reply
  }
  await click(active,'Listen')
  await caller.locator('.tag.staff').filter({hasText:'A staff member is listening to this call.'}).waitFor()
  await tone(caller,lead,'demo-',990,'listen patient to staff')
  assert.equal(await lead.evaluate(()=>window.micGains.length),0)
  await click(lead,'Leave the call')
  await caller.locator('.tag.staff').filter({hasText:'A staff member is listening to this call.'}).waitFor({state:'hidden'})
  await click(active,'Join in')
  await tone(lead,caller,'join-',770,'consult staff to patient')
  await tone(caller,lead,'demo-',990,'consult patient to staff')
  await click(lead,'Leave the call')
  const ack=await turn('Mujhe saans nahi aa rahi')
  assert.match(ack,/urgent/i)
  const row=other.locator('.hcard[data-call="'+call+'"]')
  await click(row,'Accept and talk')
  await state('Checking audio')
  assert.equal(await turn('Book a general medicine appointment'),'')
  await tone(other,caller,'staff-',660,'takeover second desk to patient')
  await tone(caller,other,'demo-',990,'takeover patient to second desk')
  let start=performance.now()
  await click(other,'Mute my microphone')
  await state('Staff connection lost')
  status('mute to caller loss indicator',performance.now()-start)
  start=performance.now()
  await click(other,'Unmute my microphone')
  await state('Checking audio')
  status('unmute to caller reconnection indicator',performance.now()-start)
  start=performance.now()
  await click(other,'Leave the call')
  // Explicit release can return directly to the queue between two browser polls.
  await state('Getting a person for you')
  status('leave to caller fallback indicator',performance.now()-start)
  await click(lead.locator('.hcard[data-call="'+call+'"]'),'Accept and talk')
  await state('Checking audio')
  await tone(lead,caller,'staff-',770,'fallback staff to patient')
  await tone(caller,lead,'demo-',990,'fallback patient to staff')
  const item=lead.locator('.hcard[data-call="'+call+'"]')
  const remote = lead.locator('audio[data-speaker="demo-'+call+'"]')
  assert.equal(await remote.count(),1,'one live track after listening, leaving and accepting the same call')
  await lead.waitForFunction(id => [...document.querySelectorAll('audio[data-speaker]')].some(el =>
    el.dataset.speaker === 'demo-' + id && !el.paused && !el.muted && el.currentTime > 0),call)
  await click(lead,'We can hear each other')
  await state('talking to hospital staff')
  await click(item,'Sorted out on the call')
  await state('Staff request completed')
  assert.equal(await turn('book an appointment'),'')
  await click(lead,'Leave the call')
  await click(active,'Hand back to the receptionist')
  await progress.locator('.headline').filter({hasText:'Staff request completed'}).waitFor({state:'hidden'})
  assert.match(await turn('book an appointment'),/confirm to book|mobile number/i)
  await click(caller,'End call')
  console.log('PASS live WebRTC with synthetic tones and API text turns',JSON.stringify(results))
} finally {await browser.close()}

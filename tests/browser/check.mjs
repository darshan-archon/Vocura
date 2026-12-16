import {chromium} from 'playwright-core'
import fs from 'node:fs'
import assert from 'node:assert/strict'
const files = name => new URL(name, import.meta.url)
const config=Object.fromEntries(fs.readFileSync(files('../../.env'),'utf8').trim().split(/\r?\n/).filter(line=>line.includes('=')).map(line=>[line.slice(0,line.indexOf('=')),line.slice(line.indexOf('=')+1)]))
const pass=config.RECEPTION_PASSWORD
const visible=process.env.VOCURA_VISIBLE==='1'
const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:!visible,args:['--autoplay-policy=no-user-gesture-required',...(visible?[]:['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream'])]})
try{
  const ctx = await browser.newContext({httpCredentials:{username:config.RECEPTION_LOGIN,password:pass,origin:'http://localhost:5173'}})
  const syntheticStaffMic=()=>{
    navigator.mediaDevices.getUserMedia=async()=>{
      const audio=new AudioContext()
      await audio.resume()
      const dest=audio.createMediaStreamDestination()
      window.playTone=()=>{
        const tone=audio.createOscillator()
        tone.frequency.value=770
        tone.connect(dest)
        tone.start()
        tone.stop(audio.currentTime+1)
      }
      return dest.stream
    }
  }
  await ctx.addInitScript(syntheticStaffMic)
  const staff = await ctx.newPage()
  await staff.goto('http://localhost:5173/staff')
  await staff.getByText('Live',{exact:true}).waitFor()
  const count=()=>staff.locator('tbody tr').count()
  const before=await count()
  const leadContext=await browser.newContext({httpCredentials:{username:config.SUPERVISOR_LOGIN,password:config.SUPERVISOR_PASSWORD,origin:'http://localhost:5173'}})
  await leadContext.addInitScript(syntheticStaffMic)
  const lead=await leadContext.newPage()
  await lead.goto('http://localhost:5173/staff')
  await lead.getByText('Live',{exact:true}).waitFor()
  assert.equal((await (await lead.request.get('http://localhost:5173/api/staff/session')).json()).role,'supervisor')
  assert.equal((await (await staff.request.get('http://localhost:5173/api/staff/session')).json()).username,config.RECEPTION_LOGIN)
  let nurse
  if(process.env.CHECK_URGENT==='1'){
    const username=process.env.TEST_NURSE_LOGIN,password=process.env.TEST_NURSE_PASSWORD
    assert.ok(username&&password,'Supply disposable TEST_NURSE_LOGIN and TEST_NURSE_PASSWORD')
    const duty=await (await lead.request.get('http://localhost:5173/api/staff/triage-duty')).json()
    assert.equal(duty.assigned,username,'Select the test nurse under Triage coverage')
    const nurseContext=await browser.newContext({httpCredentials:{username,password,origin:'http://localhost:5173'}})
    nurse=await nurseContext.newPage()
    await nurse.goto('http://localhost:5173/staff')
    await nurse.getByRole('heading',{name:'Needs a person'}).waitFor()
  }
  const callerContext=await browser.newContext()
  const patient=await callerContext.newPage()
  await callerContext.grantPermissions(['microphone','local-network-access'],{origin:'http://localhost:5173'})
  patient.on('console',msg=>{if(['error','warning'].includes(msg.type()))console.log(msg.type(),msg.text().replace(/eyJ[\w.-]+/g,'[redacted]').slice(0,220))})
  patient.on('pageerror',error=>console.log('Browser error:',error.message))
  await patient.addInitScript(()=>{
    const PC=window.RTCPeerConnection
    window.RTCPeerConnection=class extends PC {
      constructor(...args){super(...args);this.addEventListener('iceconnectionstatechange',()=>console.warn('media transport',this.iceConnectionState));setTimeout(async()=>{const stats=await this.getStats();for(const p of stats.values()){if(p.type==='candidate-pair')console.warn('ICE pair',p.state,stats.get(p.remoteCandidateId)?.address,stats.get(p.remoteCandidateId)?.protocol,p.requestsSent,p.responsesReceived)}},4500)}
    }
    window.heardAudio=false
    new MutationObserver(()=>{
      for(const el of document.querySelectorAll('audio')){
        if(el.dataset.observed||!el.srcObject)continue
        el.dataset.observed='1'
        const context=new AudioContext()
        const analyser=context.createAnalyser()
        context.createMediaStreamSource(el.srcObject).connect(analyser)
        void context.resume()
        const samples=new Float32Array(analyser.fftSize)
        const timer=setInterval(()=>{
          analyser.getFloatTimeDomainData(samples)
          if(samples.some(v=>Math.abs(v)>0.005))window.heardAudio=true
          if(!el.isConnected)clearInterval(timer)
        },60)
      }
    }).observe(document,{subtree:true,childList:true})
    navigator.mediaDevices.getUserMedia=async()=>{
      const audio=new AudioContext()
      await audio.resume()
      const dest=audio.createMediaStreamDestination()
      window.playTone=()=>{
        const tone=audio.createOscillator()
        tone.frequency.value=990
        tone.connect(dest)
        tone.start()
        tone.stop(audio.currentTime+1)
      }
      window.playVoice=async(encoded)=>{
        const buf=Uint8Array.from(atob(encoded),ch=>ch.charCodeAt(0))
        const source=audio.createBufferSource()
        source.buffer=await audio.decodeAudioData(buf.buffer)
        source.connect(dest)
        source.start()
      }
      return dest.stream
    }
  })
  await patient.goto('http://localhost:5173/')
  if(process.env.CHECK_HINDI==='1'){
    await patient.getByLabel('Call language').selectOption('hi-IN')
  }
  await patient.getByRole('button',{name:process.env.CHECK_HINDI==='1'?'कॉल शुरू करें':'Start voice call'}).click()
  setTimeout(async()=>{try{console.log('Patient status:',await patient.getByRole('status').textContent())}catch{}},18000).unref()
  const caption=patient.locator('blockquote')
  async function hear(pattern){
    await caption.filter({hasText:pattern}).waitFor({timeout:150000})
    console.log('Reception:',await caption.textContent())
    await patient.waitForTimeout(1600)
  }
  async function checkPreparation(){
    await patient.evaluate(()=>{window.heardAudio=false})
    await say('bring.wav')
    // Both approved general checklists are valid. Match each passage to its own source.
    const answer = /please bring your appointment confirmation and a photo ID[\s\S]*version 1, section:\s*what to bring|bring a photo ID and your appointment confirmation[\s\S]*version 2, section:\s*documents to bring/i
    await hear(/section:\s*(?:what|documents) to bring/i)
    const transcript = await patient.locator('details').filter({hasText:'Call transcript'}).locator('p').allTextContents()
    const lines = [...new Set([...transcript, await caption.textContent()])]
    assert.ok(answer.test(lines.join(' ')), 'Expected the approved general checklist and matching version and section')
    assert.ok(await patient.evaluate(()=>window.heardAudio),'Expected audible grounded answer')
  }
  async function say(file){await patient.evaluate(encoded=>window.playVoice(encoded),fs.readFileSync(files(file)).toString('base64'))}
  if(process.env.CHECK_HINDI==='1'){
    async function speakHindi(text){
      const response=await fetch('https://api.sarvam.ai/text-to-speech',{method:'POST',
        headers:{'Content-Type':'application/json','api-subscription-key':config.SARVAM_API_KEY},
        body:JSON.stringify({text,target_language_code:'hi-IN',model:'bulbul:v3',speaker:'shubh',output_audio_codec:'wav'})})
      assert.ok(response.ok)
      const audio=(await response.json()).audios[0]
      await patient.evaluate(encoded=>window.playVoice(encoded),audio)
    }
    await hear(/डेमो कॉल/)
    await speakHindi('मुझे अपॉइंटमेंट बुक करना है।')
    await hear(/स्लॉट है/)
    await speakHindi('मेरे सीने में दर्द है।')
    await hear(/कॉल पर जुड़ने के लिए बुलाया/)
    await staff.locator('li').filter({hasText:'Urgency or distress'}).first().getByText(/Waiting for triage nurse|Fallback open/).waitFor()
    assert.equal(await count(),before)
    console.log('PASS: Hindi synthetic voice reached booking offer and urgent staff queue.')
    await browser.close()
    process.exit(0)
  }
  await hear(/how can i help you today/i)
  assert.ok(await patient.evaluate(()=>window.heardAudio),'Remote voice must produce audible samples')
  if(process.env.CHECK_HANDOFF==='1'||process.env.CHECK_URGENT==='1'){
    const urgent=process.env.CHECK_URGENT==='1'
    if(urgent){
      await say('ask.wav')
      await hear(/confirm to book this slot/i)
    }
    // Match this patient's room even when other requests are already in the queue.
    const previousCalls=await (await staff.request.get('http://localhost:5173/api/staff/handoffs')).json()
    const existingCalls=new Set(previousCalls.map(item=>item.call))
    const sent=Date.now()
    await say(urgent?'urgent.wav':'handoff.wav')
    await hear(/if nobody joins/i)
    const responder=urgent?lead:staff
    const request=responder.locator('li').filter({hasText:urgent?'Urgency or distress':'Caller requested staff'}).first()
    let fallbackCall
    if(urgent){
      await request.getByText(/Waiting for triage nurse|Fallback open/).waitFor()
      const queue=await (await staff.request.get('http://localhost:5173/api/staff/handoffs')).json()
      const added=queue.filter(item=>!existingCalls.has(item.call)&&item.reason==='Urgency or distress')
      assert.equal(added.length,1)
      fallbackCall=added[0].call
      // Accept the request, then leave the issued room token unused to simulate failed transport.
      const accepted=await nurse.request.post('http://localhost:5173/api/staff/handoffs/'+added[0].call+'/accept')
      assert.ok(accepted.ok())
      await request.getByText(/Nurse accepted/).waitFor()
      await say('yes.wav')
      await request.getByText(/Fallback open/).waitFor({timeout:105000})
      const elapsed=Date.now()-sent
      assert.ok(elapsed>=90000)
      await hear(/your request is still open/i)
      assert.equal(await count(),before)
      console.log('Urgent booking interrupted. Accepted without transport. Fallback observed after',Math.round(elapsed/1000),'seconds from spoken request. Caller received the fallback message.')
    }
    await request.getByRole('button',{name:'Accept and join'}).click()
    await request.getByText(/Staff microphone connected|Supervisor joined/i).waitFor({timeout:35000})
    await patient.locator('audio').nth(1).waitFor({state:'attached'})
    await responder.locator('audio').first().waitFor({state:'attached'})
    async function verifyAudio(sender,receiver,peerPrefix,hz){
      const element=receiver.locator('audio[data-speaker^="'+peerPrefix+'"]').first()
      await element.waitFor({state:'attached'})
      await element.evaluate(async audioElement=>{
        const context=new AudioContext()
        await context.resume()
        const analyser=context.createAnalyser()
        analyser.fftSize=2048
        context.createMediaStreamSource(audioElement.srcObject).connect(analyser)
        window.testMeter={context,analyser}
      })
      await sender.evaluate(()=>window.playTone())
      await receiver.waitForFunction(hz=>{
        const {context,analyser}=window.testMeter
        const bins=new Float32Array(analyser.frequencyBinCount)
        analyser.getFloatFrequencyData(bins)
        const bin=Math.round(hz*analyser.fftSize/context.sampleRate)
        return Math.max(...bins.slice(bin-1,bin+2))>-45
      },hz,{timeout:5000})
      await receiver.evaluate(()=>window.testMeter.context.close())
    }
    await verifyAudio(responder,patient,'staff-',770)
    await verifyAudio(patient,responder,'demo-',990)
    console.log('PASS: named staff and caller each received the tone from the other microphone.')
    assert.equal(await count(),before)
    console.log('PASS: spoken staff request, authenticated acceptance, and audio tracks subscribed by both browsers.')
    await responder.getByText('Leave the call').click()
    await request.getByText(/Connection lost/i).first().waitFor({timeout:12000})
    if(fallbackCall){
      const endpoint='http://localhost:5173/api/staff/handoffs/'+fallbackCall+'/resolve'
      assert.equal((await staff.request.post(endpoint,{data:{note:'role check'}})).status(),403)
      const item=lead.locator('li').filter({hasText:'Urgency or distress'}).first()
      await item.getByLabel('Outcome').fill('Synthetic caller reached by staff after timeout')
      await item.getByRole('button',{name:'Resolve fallback'}).click()
      await lead.waitForFunction(async id=>(await (await fetch('/api/staff/handoffs')).json()).every(h=>h.call!==id),fallbackCall)
      console.log('PASS: supervisor saw the overdue alert and resolved it after pickup; receptionist resolution denied.')
    }
    process.exitCode=0
    await browser.close()
    process.exit(0)
  }
  if(process.env.CHECK_RETURN==='1'||process.env.CHECK_PROXY==='1'){
    const proxy=process.env.CHECK_PROXY==='1'
    const ref=process.env.VOCURA_TEST_REF
    assert.ok(ref,'Set VOCURA_TEST_REF to an upcoming synthetic appointment for the access checks.')
    // The dashboard shows one view at a time (hash nav); the access forms live under Verification.
    for(const p of [lead,staff])await p.evaluate(()=>{location.hash='#verify'})
    const row=staff.locator('tbody tr').filter({hasText:ref})
    const time=row.locator('td').nth(1)
    const original=await time.textContent()
    if(!proxy){
      await lead.getByText('Link reviewed patient identity').click()
      await lead.getByLabel('Patient booking or draft reference').fill(ref)
      await lead.getByLabel('Verified patient record ID').fill('TEST-PATIENT-42')
      await lead.getByRole('button',{name:'Link patient record'}).click()
      await lead.getByText('Patient identity linked.',{exact:true}).waitFor()
    }
    await staff.getByLabel('Appointment reference').fill(ref)
    await staff.getByLabel('Caller role').selectOption(proxy?'proxy':'patient')
    await staff.getByLabel('Reviewed identity record ID').fill(proxy?'TEST-PROXY-42':'TEST-PATIENT-42')
    const record='consent-'+Date.now()
    if(proxy){
      await lead.getByText('Manage recorded proxy consent').click()
      await lead.getByLabel('Booking reference').fill(ref)
      await lead.getByLabel('Reviewed proxy identity').fill('TEST-PROXY-42')
      await lead.getByLabel('Signed consent record').fill(record)
      await lead.getByText('Record reviewed consent').click()
      await lead.getByText('Consent recorded.',{exact:true}).waitFor()
      await staff.getByLabel('Reviewed consent record ID').fill(record)
    }
    await staff.getByRole('button',{name:'Issue one-time code'}).click()
    const notice=staff.getByTestId('access-notice')
    await notice.filter({hasText:'One-time code'}).waitFor()
    const match=(await notice.textContent()).match(/Patient (\d+) · One-time code (\d+)/)
    assert.ok(match)
    const digits='zero one two three four five six seven eight nine'.split(' ')
    const speakDigits=s=>Array.from(s,n=>digits[Number(n)]).join(' ')
    const key=fs.readFileSync(files('../../.env'),'utf8').match(/^SARVAM_API_KEY=(\S+)/m)[1]
    const speech=await fetch('https://api.sarvam.ai/text-to-speech',{method:'POST',headers:{'Content-Type':'application/json','api-subscription-key':key},body:JSON.stringify({text:'My patient number is '+speakDigits(match[1])+'. My return code is '+speakDigits(match[2])+'.',target_language_code:'en-IN',model:'bulbul:v3',speaker:'shubh',output_audio_codec:'wav'})})
    assert.ok(speech.ok)
    const audio=(await speech.json()).audios[0]
    await say('returnstart.wav')
    await hear(/one digit at a time/i)
    await say('returnwrong.wav')
    await hear(/could not verify.*one digit at a time/i)
    assert.equal(await time.textContent(),original)
    await patient.evaluate(encoded=>window.playVoice(encoded),audio)
    if(proxy){
      await hear(/proxy verified.*view only access/i)
      await say('returnstart.wav')
      await hear(/appointment viewing only/i)
      assert.equal(await time.textContent(),original)
      await lead.getByLabel('Consent record to withdraw').fill(record)
      await lead.getByText('Withdraw consent',{exact:true}).click()
      await lead.getByText('Consent withdrawn.',{exact:true}).waitFor()
      await say('returnstart.wav')
      await hear(/could not verify.*one digit at a time/i)
      assert.equal(await count(),before)
      console.log('PASS: staff-issued proxy grant verified, authorized slot read, reschedule denied, revocation effective during call.')
      await browser.close()
      process.exit(0)
    }
    await hear(/say yes confirm to reschedule/i)
    assert.equal(await time.textContent(),original)
    await say('yes.wav')
    await hear(new RegExp(ref,'i'))
    const updated=await time.textContent()
    assert.notEqual(updated,original)
    await checkPreparation()
    await staff.evaluate(()=>{location.hash='#overview'})
    await staff.reload()
    await staff.getByText('Live',{exact:true}).waitFor()
    assert.equal(await count(),before)
    assert.equal(await row.count(),1)
    assert.equal(await time.textContent(),updated)
    console.log('PASS:',ref,original,'=>',updated)
    await browser.close()
    process.exit(0)
  }
  if(process.env.CHECK_RAG==='1'){
    await checkPreparation()
    assert.equal(await count(),before)
    console.log('PASS: voice answer with source and no booking mutation.')
    await browser.close()
    process.exit(0)
  }
  await say('ask.wav')
  if(process.env.CHECK_AUDIO_ONLY==='1'){
    await hear(/could not process|confirm to book/i)
    console.log('PASS: synthetic caller audio traversed WebRTC, ASR, backend and receptionist response.')
    await browser.close()
    process.exit(0)
  }
  await hear(/confirm to book this slot/i)
  assert.equal(await count(),before)
  await say('yes.wav')
  await hear(/your reference is/i)
  await staff.locator('tbody tr').nth(before).waitFor()
  assert.equal(await count(),before+1)
  const ref=await staff.locator('tbody tr').first().locator('td').first().textContent()
  await caption.filter({hasText:ref}).waitFor({timeout:30000})
  await staff.reload()
  await staff.getByText('Live',{exact:true}).waitFor()
  assert.equal(await count(),before+1)
  const row=staff.locator('tbody tr').filter({hasText:ref})
  assert.equal(await row.count(),1)
  console.log('Verified after refresh:',await row.innerText())
  console.log('PASS: browser voice booking appeared once in staff dashboard. Reference',ref)
  if(visible){
    await patient.getByText('End call').click()
    const ready=await ctx.newPage()
    await ready.goto('http://localhost:5173/')
    await patient.close()
    await staff.bringToFront()
    console.log('Staff dashboard and fresh patient tab are open.')
    await new Promise(resolve=>browser.once('disconnected',resolve))
  }
}finally{await browser.close()}

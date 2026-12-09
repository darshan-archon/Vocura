import {chromium} from 'playwright-core'
import fs from 'node:fs'
import assert from 'node:assert/strict'
const files = name => new URL(name, import.meta.url)
const pass = fs.readFileSync(files('../../.env'),'utf8').match(/^STAFF_PASSWORD=(\S+)/m)[1]
const visible=process.env.VOCURA_VISIBLE==='1'
const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:!visible,args:['--autoplay-policy=no-user-gesture-required',...(visible?[]:['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream'])]})
try{
  const ctx = await browser.newContext({httpCredentials:{username:'staff',password:pass,origin:'http://localhost:5173'}})
  const staff = await ctx.newPage()
  await staff.goto('http://localhost:5173/staff')
  await staff.getByText('Live',{exact:true}).waitFor()
  const count=()=>staff.locator('tbody tr').count()
  const before=await count()
  const patient=await ctx.newPage()
  await ctx.grantPermissions(['microphone','local-network-access'],{origin:'http://localhost:5173'})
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
  await patient.getByText('Start voice call').click()
  setTimeout(async()=>{try{console.log('Patient status:',await patient.getByRole('status').textContent())}catch{}},18000).unref()
  const caption=patient.locator('blockquote')
  async function hear(pattern){
    await caption.filter({hasText:pattern}).waitFor({timeout:150000})
    console.log('Reception:',await caption.textContent())
    await patient.waitForTimeout(1600)
  }
  async function say(file){await patient.evaluate(encoded=>window.playVoice(encoded),fs.readFileSync(files(file)).toString('base64'))}
  await hear(/general medicine appointment/i)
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
    const request=staff.locator('li').filter({hasText:urgent?'Urgency or distress':'Caller requested staff'}).first()
    if(urgent){
      await request.getByText(/Queued/).waitFor()
      const queue=await (await staff.request.get('http://localhost:5173/api/staff/handoffs')).json()
      const added=queue.filter(item=>!existingCalls.has(item.call)&&item.reason==='Urgency or distress')
      assert.equal(added.length,1)
      // Accept the request, then leave the issued room token unused to simulate failed transport.
      const accepted=await staff.request.post('http://localhost:5173/api/staff/handoffs/'+added[0].call+'/accept')
      assert.ok(accepted.ok())
      await request.getByText(/Accepted/).waitFor()
      await say('yes.wav')
      await request.getByText(/Fallback open/).waitFor({timeout:105000})
      const elapsed=Date.now()-sent
      assert.ok(elapsed>=90000)
      await hear(/your request is still open/i)
      assert.equal(await count(),before)
      console.log('Urgent booking interrupted. Accepted without transport. Fallback observed after',Math.round(elapsed/1000),'seconds from spoken request. Caller received the fallback message.')
    }
    await request.getByRole('button',{name:'Accept and join'}).click()
    await request.getByText(/Staff microphone connected/i).waitFor({timeout:35000})
    await patient.locator('audio').nth(1).waitFor({state:'attached'})
    await staff.locator('audio').first().waitFor({state:'attached'})
    assert.equal(await count(),before)
    console.log('PASS: spoken staff request, authenticated acceptance, and audio tracks subscribed by both browsers.')
    await staff.getByText('Leave staff call').click()
    await request.getByText(/Accepted|Fallback open/i).waitFor()
    process.exitCode=0
    await browser.close()
    process.exit(0)
  }
  if(process.env.CHECK_RETURN==='1'||process.env.CHECK_PROXY==='1'){
    const proxy=process.env.CHECK_PROXY==='1'
    const ref=process.env.VOCURA_TEST_REF
    assert.ok(ref,'Set VOCURA_TEST_REF to an upcoming synthetic appointment for the access checks.')
    const row=staff.locator('tbody tr').filter({hasText:ref})
    const time=row.locator('td').nth(1)
    const original=await time.textContent()
    await staff.getByLabel('Appointment reference').fill(ref)
    await staff.getByLabel('Caller role').selectOption(proxy?'proxy':'patient')
    await staff.getByLabel('Reviewed identity record ID').fill(proxy?'TEST-PROXY-42':'TEST-PATIENT-42')
    if(proxy)await staff.getByLabel('Reviewed consent record ID').fill('TEST-CONSENT-VIEW-42')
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
      await staff.locator('p').filter({hasText:ref+' · proxy · view'}).first().getByRole('button').click()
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
    await say('bring.wav')
    await hear(/section:\s*what to bring/i)
    assert.match(await caption.textContent(),/appointment confirmation and a photo ID/i)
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
    await say('bring.wav')
    await caption.filter({hasText:/please bring your appointment confirmation/i}).waitFor({timeout:120000})
    await patient.evaluate(()=>{window.heardAudio=false})
    await hear(/section:\s*what to bring/i)
    assert.ok(await patient.evaluate(()=>window.heardAudio),'Expected audible grounded answer')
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

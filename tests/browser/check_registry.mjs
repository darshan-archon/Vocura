import assert from 'node:assert/strict'
import fs from 'node:fs'
import {randomUUID} from 'node:crypto'
import {chromium} from 'playwright-core'

const url='http://localhost:5173'
const env=Object.fromEntries(fs.readFileSync(new URL('../../.env',import.meta.url),'utf8').split(/\r?\n/)
  .filter(line=>line.includes('=')).map(line=>[line.slice(0,line.indexOf('=')),line.slice(line.indexOf('=')+1)]))
const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,
  args:['--autoplay-policy=no-user-gesture-required','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']})
const tag=randomUUID().slice(0,8)
const fullName='Registry Demo '+tag
const dob='1994-'+String(1+parseInt(tag.slice(0,2),16)%12).padStart(2,'0')+'-'+String(1+parseInt(tag.slice(2,4),16)%27).padStart(2,'0')
const email=tag+'@example.test'
const other='second-'+email
let caller,admission
try{
  async function page(prefix){
    const ctx=await browser.newContext({httpCredentials:prefix?{username:env[prefix+'_LOGIN'],password:env[prefix+'_PASSWORD'],origin:url}:undefined})
    await ctx.grantPermissions(['microphone','local-network-access'],{origin:url})
    if(!prefix)await ctx.addInitScript(()=>{
      navigator.mediaDevices.getUserMedia=async()=>{
        const ctx=new AudioContext();await ctx.resume()
        const dest=ctx.createMediaStreamDestination()
        window.playRegistryClip=async data=>{
          const sound=ctx.createBufferSource()
          sound.buffer=await ctx.decodeAudioData(Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer)
          sound.connect(dest);sound.start()
        }
        return dest.stream
      }
    })
    const p=await ctx.newPage();await p.goto(url+(prefix?'/staff':'/'));return p
  }
  async function speak(p,file){await p.evaluate(data=>window.playRegistryClip(data),fs.readFileSync(new URL(file,import.meta.url)).toString('base64'))}
  async function hear(p,pattern){
    await p.waitForFunction(pattern=>new RegExp(pattern,'i').test([...document.querySelectorAll('blockquote,details p')].map(x=>x.textContent).join(' ')),pattern,{timeout:65000})
    await p.waitForTimeout(800)
  }
  const lead=await page('SUPERVISOR'),staff=await page('RECEPTION')
  await lead.getByText('Demo verification mailbox',{exact:true}).click()
  async function proof(ref,to){
    const field=lead.getByLabel('Verification request reference')
    await field.fill(ref)
    await lead.getByRole('button',{name:'Read demo message'}).click()
    const line=lead.locator('details').filter({has:field}).locator('p')
    await line.filter({hasText:to+' · '}).waitFor()
    const code=(await line.textContent()).match(/[0-9]{6}$/)?.[0];assert.ok(code)
    return code
  }
  async function submit(p,mode,address){
    await p.getByLabel('Patient workflow').selectOption(mode)
    await p.getByLabel('Full name',{exact:true}).fill(fullName)
    await p.getByLabel('Date of birth',{exact:true}).fill(dob)
    if(mode==='register')await p.getByLabel('Contact email',{exact:true}).fill(address)
    await p.getByRole('button',{name:mode==='register'?'Start registration':'Find my record',exact:true}).click()
    const ref=p.locator('#patient-identity code');await ref.waitFor();return ref.textContent()
  }
  async function verified(p,code){
    await p.getByLabel('Verification code',{exact:true}).fill(code)
    await p.getByRole('button',{name:'Verify identity'}).click()
    const number=p.locator('#patient-identity p[role=status] b')
    await number.waitFor()
    return Number(await number.textContent())
  }
  caller=await page()
  const joined=caller.waitForResponse(r=>r.url()===url+'/api/calls'&&r.request().method()==='POST')
  await caller.getByRole('button',{name:'Start voice call'}).click()
  admission=await (await joined).json()
  await hear(caller,'synthetic patient session')
  await speak(caller,'register.wav');await hear(caller,'complete Patient identification')
  await caller.waitForFunction(()=>document.querySelector('#patient-identity select')?.value==='register')
  const fresh=await submit(caller,'register',email)
  const number=await verified(caller,await proof(fresh,email))
  await caller.getByText('Your verified record is linked to this call.').waitFor()
  await speak(caller,'ask.wav');await hear(caller,'confirm to book this slot')
  await caller.getByRole('button',{name:'End call'}).click()
  console.log('PASS Spoken new-patient request, registration code, same-call identity binding and booking offer. Patient',number)
  const existing=await page()
  const find=await submit(existing,'lookup')
  const code=await proof(find,email)
  await existing.getByLabel('Verification code',{exact:true}).fill(code==='111111'?'222222':'111111')
  await existing.getByRole('button',{name:'Verify identity'}).click()
  await existing.getByRole('alert').filter({hasText:'could not be verified'}).waitFor()
  assert.equal(await verified(existing,code),number)
  console.log('PASS Existing-patient lookup rejected wrong code and verified the original number.')
  for(const action of ['existing','distinct']){
    const candidate=await page()
    const ref=await submit(candidate,'register',other)
    await candidate.getByText(/Reception is reviewing/).waitFor()
    await staff.getByRole('button',{name:'Refresh review queue'}).click()
    const review=staff.locator('form[data-request="'+ref+'"]')
    await review.getByLabel('Review decision').selectOption(action==='existing'?'use-'+number:'distinct')
    await review.getByLabel('Review evidence').fill('Synthetic registry test: '+action+' decision')
    await review.getByRole('button',{name:'Save review decision'}).click()
    await review.waitFor({state:'detached'})
    const id=await verified(candidate,await proof(ref,action==='existing'?email:other))
    if(action==='existing')assert.equal(id,number);else assert.notEqual(id,number)
    console.log('PASS Reviewed '+action+' decision and verified the selected contact. Patient',id)
  }
}finally{
  if(admission?.call&&caller)await caller.request.post(url+'/api/calls/'+admission.call+'/end',{data:{secret:admission.close_secret}}).catch(()=>{})
  await browser.close()
}

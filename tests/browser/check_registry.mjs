import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {chromium} from 'playwright-core'

const url=process.env.VOCURA_ISOLATED_URL
assert.match(url || '', /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/)
const browser=await chromium.launch({channel:'chrome',headless:true,
  args:['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']})
const tag=randomUUID().slice(0,8)
const fullName='Registry Demo '+tag
const dob='1994-'+String(1+parseInt(tag.slice(0,2),16)%12).padStart(2,'0')+'-'+String(1+parseInt(tag.slice(2,4),16)%27).padStart(2,'0')
const email=tag+'@example.test'
const other='second-'+email
let caller,admission
try{
  async function page(staff=false){
    const p=await browser.newPage()
    p.setDefaultTimeout(10000)
    await p.goto(url+(staff?'/staff':'/'))
    if(staff){
      await p.locator('button.desk').first().click()
      await p.locator('#staff-nav a[href="#patients"]').click()
      await p.getByRole('tab',{name:'Duplicate checks'}).click()
    } else await p.locator('.identify-toggle').click()
    return p
  }
  const lead=await page(true),staff=lead
  async function proof(ref,to){
    const field=lead.getByLabel('Verification request reference')
    await field.fill(ref)
    await lead.getByRole('button',{name:'Show code'}).click()
    const line=lead.locator('.notice[aria-live=polite]')
    await line.filter({hasText:to+': '}).waitFor()
    const code=(await line.textContent()).match(/[0-9]{6}$/)?.[0];assert.ok(code)
    return code
  }
  async function submit(p,mode,address){
    if(mode==='register')await p.getByRole('radio',{name:'Register as new'}).check()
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
  const fresh=await submit(caller,'register',email)
  const number=await verified(caller,await proof(fresh,email))
  const joined=caller.waitForResponse(r=>r.url()===url+'/api/calls'&&r.request().method()==='POST')
  await caller.locator('.call-start').click()
  admission=await (await joined).json()
  assert.equal(admission.registry_ref,undefined) // never echoed to the browser in admission
  await caller.getByText('Your verified record is linked to this call.').waitFor()
  const turn=await caller.request.post(url+'/api/calls/'+admission.call+'/text',{data:{
    secret:admission.close_secret,turn_id:randomUUID(),text:'Book an appointment'}})
  assert.match((await turn.json()).reply,/confirm to book/i)
  await caller.locator('.controls .danger').click()
  console.log('PASS registration, mailbox verification and linked booking offer')
  const existing=await page()
  const find=await submit(existing,'lookup')
  const code=await proof(find,email)
  await existing.getByLabel('Verification code',{exact:true}).fill(code==='111111'?'222222':'111111')
  await existing.getByRole('button',{name:'Verify identity'}).click()
  await existing.locator('.notice').filter({hasText:'That code did not match'}).waitFor()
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
    console.log('PASS reviewed '+action+' and verified the selected contact')
  }
}finally{
  if(admission?.call&&caller)await caller.request.post(url+'/api/calls/'+admission.call+'/end',{data:{secret:admission.close_secret}}).catch(()=>{})
  await browser.close()
}

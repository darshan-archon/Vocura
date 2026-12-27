import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'chrome',headless:true})
try{
  const p=await browser.newPage({baseURL:'http://127.0.0.1:15173'})
  p.setDefaultTimeout(9000)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.name))
  await p.goto('/')
  await p.evaluate(()=>navigator.serviceWorker.ready.then(()=>true))
  async function check(label){
    const width=await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth)
    assert.ok(width<=1,label+' overflow '+width)
    console.log('fits',label)
  }
  for(const width of [320,390,768,1440]){
    await p.setViewportSize({width,height:800})
    await p.getByRole('button',{name:'My account'}).click()
    await p.getByText('Google sign-in is unavailable.').waitFor()
    await check('patient '+width)
    await p.keyboard.press('Escape')
  }
  await p.route('**/api/account/config',route=>route.fulfill({json:{
    google:{url:'https://example.supabase.co',publishable:'sb_publishable_synthetic_test_only'}
  }}))
  // OAuth is deliberately stopped before any provider traffic.
  await p.route('https://example.supabase.co/**',route=>route.abort())
  await p.goto('/?error=access_denied')
  await p.getByText('Sign-in failed. Please try again.').waitFor()
  await p.getByRole('button',{name:'Continue with Google'}).waitFor()
  assert.equal(new URL(p.url()).search,'')
  await p.getByRole('button',{name:'Return to reception'}).click()
  await p.goto('/staff')
  await p.locator('input[name=username]').fill('trial1')
  await p.locator('input[type=password]').fill(process.env.VOCURA_TEST_SECRET)
  await p.locator('button.primary').first().click()
  await p.getByRole('button',{name:/Desk updates/}).waitFor()
  await p.reload()
  for(const width of [1440,768,390,320]){
    await p.setViewportSize({width,height:820})
    await p.getByRole('button',{name:/Desk updates/}).click()
    await p.getByText('No calls waiting for staff').waitFor()
    await check('staff '+width)
    await p.keyboard.press('Escape')
    for(const hash of ['calls','appointments','departments','patients','messages','settings','live']){
      await p.evaluate(id=>{location.hash=id},hash)
      await p.locator('nav a[aria-current=page][href="#'+hash+'"]').waitFor({state:'attached'})
      await p.evaluate(()=>document.fonts.ready.then(()=>true))
      await check(hash+' '+width)
    }
  }
  // Keep the authenticated API checks above. Exercise the unread UI with
  // a controlled pair of notices, without contacting a real patient.
  let marked=[]
  await p.route('**/api/staff/notices**',async route=>{
    if(route.request().method()==='POST'){
      marked=route.request().postDataJSON()
      return route.fulfill({json:{ok:true}})
    }
    await route.fulfill({json:{linked:false,key:null,items:['urgent','desk'].map(id=>({
      id,urgent:id==='urgent',at:new Date().toISOString(),read:marked.includes(id)
    }))}})
  })
  await p.getByRole('button',{name:/Desk updates/}).click()
  await p.getByText('Urgent caller waiting',{exact:true}).waitFor()
  const routine=p.getByRole('checkbox',{name:'Show routine requests in this inbox'})
  await routine.uncheck()
  await p.getByRole('button',{name:'Mark all as read'}).click()
  await p.getByText('Read',{exact:true}).waitFor()
  assert.deepEqual(marked,['urgent'])
  await routine.check()
  await p.getByRole('button',{name:'Mark read',exact:true}).waitFor()
  await p.keyboard.press('Escape')
  await p.unroute('**/api/staff/notices**')
  assert.deepEqual(errors,[])
  assert.deepEqual(await p.evaluate(()=>caches.keys()),[])
  await p.context().setOffline(true)
  await p.goto('/')
  await p.getByText('Vocura is offline').waitFor()
  console.log('offline fallback rendered')
}finally{await browser.close()}

// Run only with disposable, synthetic data. Also see docs/INTERFACE.md.
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {chromium} from 'playwright-core'

const base = process.env.VOCURA_ISOLATED_URL
const hospital = process.env.VOCURA_ISOLATED_HOSPITAL
for (const url of [base, hospital]) {
  assert.ok(/^http:\/\/(127\.0\.0\.1|localhost):\d+$/.test(url ?? ''), 'Supply both isolated loopback URLs')
  assert.ok(!['5173','8100'].includes(new URL(url).port), 'Do not use the normal demo ports')
}
const browser = await chromium.launch({channel:'chrome',headless:true})
const page = await browser.newPage({viewport:{width:1280,height:800}, reducedMotion:'reduce'})
page.setDefaultTimeout(12000)
const errors = []
page.on('pageerror', e => errors.push(e.message))
const axe = createRequire(import.meta.url).resolve('axe-core/axe.min.js')
async function check(name) {
  for (const width of [320,390,768,1024,1440]) {
    await page.setViewportSize({width,height:width===320?568:860})
    await page.evaluate(async () => {await document.fonts.ready; await new Promise(resolve => requestAnimationFrame(resolve))})
    const over = await page.evaluate(() => [document.documentElement,...document.querySelectorAll('.console .stage, .appbar, .pt-main, .shell, .daynav, .visit-list, .dock, .list-wrap, .drawer-body, .can, .shift-head')]
      .filter(el=>el.scrollWidth > el.clientWidth+1 && el.clientWidth>0)
      .map(el=>[el.className,el.scrollWidth-el.clientWidth]))
    if(over.length) errors.push({name,width,over})
    if (![390,1440].includes(width)) continue
    if(!await page.evaluate(()=>!!window.axe)) await page.addScriptTag({path:axe})
    const issues = await page.evaluate(async () => {
      const result = await window.axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}})
      return result.violations.map(v=>[v.id,v.nodes.length,v.nodes.slice(0,2).map(n=>[n.target,n.failureSummary?.slice(0,185)])])
    })
    if(issues.length) errors.push({name,width,issues})
    console.log(name,width,'checked',issues.length,'axe violation types')
  }
}
try {
  await page.goto(base)
  await page.locator('.call-start').waitFor()
  await check('patient')
  await page.getByRole('radio',{name:'हिन्दी'}).check()
  await check('Hindi')
  await page.route('**/api/staff/sign-in-options', route=>route.fulfill({json:{passwordRequired:true,accounts:[]}}),{times:1})
  await page.goto(base+'/staff')
  const password = page.locator('#desk-password')
  await password.waitFor()
  assert.equal(await password.getAttribute('type'),'password')
  await password.fill('synthetic-input')
  await page.getByRole('button',{name:'Show',exact:true}).click()
  assert.equal(await password.getAttribute('type'),'text')
  await page.getByRole('button',{name:'Hide',exact:true}).click()
  assert.equal(await password.getAttribute('type'),'password')
  await check('password form fixture')
  await page.reload()
  await page.locator('button.desk').filter({hasText:'trial1'}).waitFor()
  await check('sign-in')
  await page.locator('button.desk').filter({hasText:'trial1'}).click()
  await page.locator('#staff-nav').waitFor()
  const navigate = async (name,ready) => {
    await page.locator('#staff-nav a[href="#'+name+'"]').click()
    await page.locator(ready).first().waitFor()
  }
  await page.locator('.ring-row').waitFor()
  await check('live')
  await page.locator('.account-btn').click()
  await page.getByText('Sign out',{exact:true}).waitFor()
  await page.keyboard.press('Escape')
  await page.locator('.account-menu').waitFor({state:'hidden'})
  assert.equal(await page.evaluate(()=>document.activeElement.matches('.account-btn')),true)
  await navigate('calls','.calls-split')
  await check('calls')
  await navigate('appointments','.book-wrap, .visit-list, .view .empty')
  const grid = page.locator('.book-wrap')
  // Closed days are normal. Find a real seeded clinic day, never silently skip all three checks.
  for (let i=0; i<8 && !await grid.count(); i++) {
    const response = page.waitForResponse(r=>r.url().includes('/api/staff/desk/day?'))
    await page.getByRole('button',{name:'Next day'}).click()
    await (await response).finished()
    await page.locator('.book-wrap, .view .empty').first().waitFor()
  }
  await grid.waitFor()
  await check('book')
  await page.setViewportSize({width:390,height:844})
  await page.getByRole('button',{name:'More doctors'}).click()
  await page.waitForFunction(()=>document.querySelector('.book-wrap').scrollLeft > 1)
  await page.getByRole('button',{name:'Previous doctors'}).click()
  await page.waitForFunction(()=>document.querySelector('.book-wrap').scrollLeft < 1)
  await page.getByRole('radio',{name:'List',exact:true}).check()
  const trigger=page.locator('.visit-list button.rowlink').first()
  await trigger.waitFor()
  await check('list')
  await trigger.click()
  await page.locator('.patient-drawer .record').first().waitFor()
  await check('patient drawer')
  for (let i=0; i<6; i++) {
    await page.keyboard.press('Tab')
    assert.ok(await page.evaluate(()=>document.activeElement===document.body || !!document.activeElement.closest('.patient-drawer')), 'focus escaped into the underlying desk')
  }
  await page.keyboard.press('Escape')
  await page.locator('.patient-drawer').waitFor({state:'hidden'})
  assert.ok(await trigger.evaluate(el=>el===document.activeElement))
  await navigate('departments','.dept-history .seg')
  await page.locator('.dept-card').first().waitFor()
  await page.getByRole('radio',{name:'7 days',exact:true}).check()
  await page.locator('.dh-table').waitFor()
  await check('departments')
  await navigate('patients','.people-find')
  await page.locator('.people-find input').fill('Rao')
  await page.locator('.people-list button').first().click()
  await page.locator('.record').first().waitFor()
  await check('patient record')
  await navigate('messages','.tabs')
  await page.getByRole('tab',{name:'Sent'}).click()
  for (const [key, label] of [['ArrowLeft','Going out'],['End','Sent'],['ArrowRight','Going out'],['Home','Going out'],['ArrowLeft','Sent']]) {
    await page.keyboard.press(key)
    const tab = page.getByRole('tab',{name:label, selected:true})
    await tab.waitFor()
    assert.ok(await tab.evaluate(el=>el===document.activeElement))
  }
  await check('messages')
  await navigate('settings','.settings-list')
  await check('settings')
  await page.goto(base+'/wall')
  const wallSignIn=page.locator('button.desk').filter({hasText:'trial1'})
  await page.locator('button.desk,.wall').first().waitFor()
  if (await wallSignIn.count()) await wallSignIn.click()
  await page.locator('.wall-main h1').waitFor()
  await check('wall')
  await page.goto(base+'/missing-screen')
  await page.locator('.missing').waitFor()
  await check('unknown route')
  await page.goto(hospital)
  await page.locator('.sign-in').waitFor()
  await check('hospital sign-in')
  await page.locator('input[name=username]').fill('trial1')
  await page.locator('button.primary').click()
  for (const path of ['book','queue','patients','billing','messages','integrations']) {
    await page.locator('nav.side a[href="/'+path+'"]').click()
    await page.locator('.bar').waitFor()
    await check('hospital '+path)
  }
  await page.locator('nav.side a[href="/patients"]').click()
  await page.locator('input[name=q]').fill('Rao')
  await page.locator('.tools button').first().click()
  await page.locator('a[href^="/patients/"]').first().click()
  await page.locator('.facts').waitFor()
  await check('hospital patient')
  await page.locator('nav.side a[href="/book"]').click()
  const open = page.locator('.grid td.open a')
  for (let i=0;i<8 && !(await open.count());i++) await page.locator('[aria-label="Next day"]').click()
  await open.first().click()
  await page.locator('.form-grid').waitFor()
  await check('hospital new appointment')
  await page.locator('.who button').click()
  await page.locator('.sign-in').waitFor()
} finally {
  await browser.close()
  for (const error of errors) console.error(JSON.stringify(error))
}
assert.equal(errors.length,0, 'Unexpected overflow, page errors or accessibility violations')

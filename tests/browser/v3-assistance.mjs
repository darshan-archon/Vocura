// Run with node tests/browser/v3-assistance.mjs. No application host or actual caller.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'
import {build} from '../../apps/web/node_modules/esbuild/lib/main.js'
import {fileURLToPath} from 'node:url'

const {outputFiles} = await build({
  stdin: {
    resolveDir: fileURLToPath(new URL('../../apps/web/',import.meta.url)),loader:'tsx',
    contents: `
      import {createRoot} from 'react-dom/client'
      import Assistance from './patient/Assistance'
      import {takeoverStage} from './staff/data'
      const line = (_,who,text) => {
        const p = document.createElement('p')
        p.textContent = text
        document.querySelector('main').appendChild(p)
      }
      document.querySelector('aside').textContent = [false,true].map(confirmed =>
        takeoverStage({ended:true,confirmed,history:[{kind:'joined'}]}, null)).join(' | ')
      createRoot(document.querySelector('section')).render(
        <Assistance access={{call:"example",secret:"fixture"}} room={{localParticipant:{isMicrophoneEnabled:true}}}
        hi={location.search==="?hi"} queued={false} transfer="" activity="ready"
        onLine={line} onUrgent={(_,msg) => line("", "",msg)} onCallback={()=>{}} onMuted={()=>{}} />)
    `
  },bundle:true,jsx:'automatic',write:false,define:{'process.env.NODE_ENV':'"production"'}
})

const browser = await chromium.launch({channel:'chrome',headless:true})
try {
  for (const [width,lang] of [[390,'hi'],[1280,'en']]) {
    const page = await browser.newPage({viewport:{width,height:810},serviceWorkers:'block'})
    page.setDefaultTimeout(15000)
    const texts = [], errors = []
    let alerted = 0
    page.on('pageerror',e=>errors.push(e.message))
    await page.route('**/*',async route=>{
      const r = route.request(), url = new URL(r.url())
      if (url.origin !== 'https://vocura.test') return route.abort()
      if (url.pathname === '/') return route.fulfill({contentType:'text/html',body:'<meta charset="UTF-8"><main></main><aside></aside><section></section><script src="/fixture.js"></script>'})
      if (url.pathname==='/fixture.js') return route.fulfill({contentType:'text/javascript',body:outputFiles[0].text})
      if (url.pathname.endsWith('/text')) {
        texts.push(r.postDataJSON())
        if (texts.length === 2) return route.abort()
        return route.fulfill({json:{reply:texts.length===1?'Test review':'Confirmed once'}})
      }
      if (url.pathname.endsWith('/assist') && r.postDataJSON().action==='urgent') {
        alerted++
        return route.fulfill({json:{urgentRecorded:true,attempt:'test',phase:'requested'}})
      }
      return route.abort()
    })
    await page.goto('https://vocura.test/?'+lang,{waitUntil:'domcontentloaded'})
    assert.deepEqual(errors,[])
    await page.getByText('Audio unconfirmed | Contact confirmed').waitFor()
    const field = page.getByRole('textbox')
    await field.fill(lang==='hi'?'नेत्र विभाग':'Eye clinic')
    await field.press('Enter')
    await page.getByText('Test review').waitFor()
    await field.fill(lang==='hi'?'हाँ':'Yes confirm')
    await field.press('Enter')
    await page.getByRole('status').waitFor()
    await field.press('Enter')
    await page.getByText('Confirmed once').waitFor()
    assert.equal(texts[0].displayed_turn,undefined)
    assert.equal(texts[1].displayed_turn,texts[0].turn_id)
    assert.deepEqual(texts[1],texts[2])
    const help = page.waitForResponse(r=>r.url().endsWith('/assist'))
    await page.getByRole('button',{name:lang==='hi'?'ज़रूरी है':'It’s urgent'}).click()
    await help
    assert.equal(alerted,1)
    assert.deepEqual(errors,[])
    console.log(width,lang,'displayed offer, dropped response, idempotent retry, help, staff states OK')
    await page.close()
  }
} finally {
  await browser.close()
}

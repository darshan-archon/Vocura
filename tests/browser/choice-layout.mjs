// In-memory layout fixture with real components. No network or patient data.
import { chromium } from "playwright-core"
import {createRequire} from 'node:module'
import assert from 'node:assert/strict'
import {fileURLToPath} from 'node:url'
const root=fileURLToPath(new URL('../../apps/web/',import.meta.url))
const {buildSync}=createRequire(root+'package.json')('esbuild')
const bundle=buildSync({stdin:{loader:'tsx',resolveDir:root,contents:`
import React from 'react'
import {createRoot} from 'react-dom/client'
import FreeTimes from './patient/FreeTimes'
import Assistance from './patient/Assistance'
const slots=['29T09:30','29T10:15','29T11:00','28T09:30','28T09:45','28T10:00'].map(s=>'2026-12-'+s+':00')
const times={slots,options:slots.slice(0,3),offer:slots[0],doctor:'Dr Anil Rao',department:'General Medicine',location:'Ground floor, Block A'}
function Fixture(){
 const [picker,place]=React.useState(null)
 const lang=window.lang
 return <div className="pt on-call"><main className="pt-main">
 <section className="call"><div className="orb"/><div className="line-state"><p className="headline">Reception</p><p>Listening</p></div>
 <div className="call-picker" ref={place}/>
 {!window.doctors&&<FreeTimes times={times} lang={lang} onPick={v=>window.picked=v}/>}
 <button>End call</button></section>
 <div className="talkbox">{picker&&window.doctors&&<Assistance onMuted={()=>{}} access={{call:'fixture'}} room={{localParticipant:{}}} picker={picker}
 hi={lang==='hi'} selection={{kind:'doctor',names:['Dr Anil Rao','Dr Neha Shah']}}/>}</div>
 </main></div>
}
createRoot(document.body).render(<Fixture/>)
`},bundle:true,write:false,define:{'process.env.NODE_ENV':'"production"'}}).outputFiles[0].text
const browser=await chromium.launch({channel:'chrome',headless:true})
try {
 for(const width of [360,390,1280]) for(const lang of ['en','hi']) for(const doctors of [true,false]){
  const page=await browser.newPage({viewport:{width,height:720}})
  page.setDefaultTimeout(4000)
  page.on('pageerror',e=>console.error(e.message))
  await page.route('**/*',r=>r.abort())
  for(const css of ['tokens','base','patient','staff','desk']) await page.addStyleTag({path:root+'styles/'+css+'.css'})
  await page.evaluate(data=>Object.assign(window,data)&&null,{lang,doctors})
  await page.addScriptTag({content:bundle})
  const buttons=page.locator(doctors?'.call .choice-strip button':'.call .times-day button')
  await buttons.first().waitFor()
  assert.equal(await buttons.count(),3)
  for(const el of await buttons.all()){
    const b=await el.boundingBox()
    assert(b.y>=0 && b.y+b.height<=720 && b.x>=0 && b.x+b.width<=width,JSON.stringify(b))
  }
  if(!doctors){
    await buttons.nth(2).click()
    assert(await page.evaluate(()=>Boolean(window.picked)))
    await page.locator('.more-times').click()
    assert.equal(await buttons.count(),6)
  }
  console.log(width,lang,doctors?'doctor':'time','ok')
  await page.close()
 }
}finally{await browser.close()}

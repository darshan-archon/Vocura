// Production Patient component, real rendering, denied media and isolated HTTP fixtures.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'
import {build} from '../../apps/web/node_modules/esbuild/lib/main.js'
import {fileURLToPath} from 'node:url'
const {outputFiles}=await build({
  stdin:{resolveDir:fileURLToPath(new URL('../../apps/web/',import.meta.url)),loader:'tsx',
    contents:"import React from 'react';import {createRoot} from 'react-dom/client';import Patient from './patient/Patient'; createRoot(document.querySelector('#app')).render(<Patient/>)"},
  plugins:[{name:'media-denial',setup(b){
    b.onResolve({filter:/^livekit-client$/},()=>({path:'room',namespace:'lab'}))
    b.onLoad({filter:/.*/,namespace:'lab'},()=>({contents:
      "export const RoomEvent={},Track={Source:{Microphone:1}},ConnectionState={}; export class Room { remoteParticipants=new Map();localParticipant={isMicrophoneEnabled:false,getTrackPublication:()=>undefined, audioTrackPublications:new Map(), setMicrophoneEnabled:async()=>{window.denied=true;throw new DOMException('denied','NotAllowedError')}};on(){return this} once(){return this} off(){return this} async connect(){} async disconnect(){} async startAudio(){} }"}))
  }}],bundle:true,write:false,jsx:'automatic',define:{'process.env.NODE_ENV':'"production"'}
})
const browser=await chromium.launch({channel:'chrome',headless:true})
try{
  for(const [width,locale] of [[390,'hi-IN'],[1280,'en-IN']]){
    const page=await browser.newPage({viewport:{width,height:820},locale,serviceWorkers:'block'})
    page.setDefaultTimeout(6000)
    let submitted=0, admitted=0
    const errors=[]
    page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
    await page.route('**/*',async route=>{
      const r=route.request(),u=new URL(r.url())
      if(u.origin!=='https://vocura.test')return route.abort()
      if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:'<meta charset="UTF-8"><div id="app"></div><script src="/run.js"></script>'})
      if(u.pathname==='/run.js')return route.fulfill({contentType:'text/javascript',body:outputFiles[0].text})
      if(u.pathname==='/api/hospital')return route.fulfill({json:{name:'Fixture',name_hi:'परीक्षण'}})
      if(u.pathname==='/api/calls'){admitted++;return route.fulfill({json:{call:'synthetic',token:'test',close_secret:'fixture'}})}
      if(u.pathname.endsWith('/transfer'))return route.fulfill({json:{status:null,confirmed:false}})
      if(u.pathname.endsWith('/text')){submitted++;return route.fulfill({json:{reply:'Fixture reply'}})}
      return route.abort()
    })
    await page.goto('https://vocura.test/')
    await page.locator('#start-voice').click()
    await page.waitForFunction(()=>window.denied)
    await page.getByText(/Microphone unavailable|माइक उपलब्ध नहीं/).first().waitFor()
    const input=page.locator('input[type=text]').last()
    await input.fill(locale==='en-IN'?'Is there parking?':'पार्किंग कहाँ है?')
    await input.press('Enter')
    await page.getByText('Fixture reply',{exact:false}).first().waitFor()
    assert.deepEqual([admitted,submitted,errors],[1,1,[]])
    console.log('PASS denied mic + typed recovery',width,locale)
    await page.close()
  }
} finally {await browser.close()}

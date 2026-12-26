// Does a call survive a caller who makes a sound and then goes quiet? One call per microphone kind, side by side, against an isolated stack.
import {chromium} from 'playwright-core'
const base=process.env.VOCURA_ISOLATED_URL
if(!['http://127.0.0.1:15173','http://127.0.0.1:6173'].includes(base))throw Error('Use an isolated test stack')
const seconds=Number(process.env.SECONDS??150), kinds=(process.argv[2]??'silent,noise,no-dtx').split(',')
const browser=await chromium.launch({channel:'chrome',headless:true,args:[
  '--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--autoplay-policy=no-user-gesture-required']})
const run=async kind=>{
  const page=await browser.newPage(), lost=[]
  let began
  page.on('console',m=>/quality lost/.test(m.text())&&lost.push(Math.round((Date.now()-began)/1000)))
  await page.addInitScript(kind=>{
    if(kind==='no-dtx')for(const name of ['setLocalDescription','setRemoteDescription']){
      const own=RTCPeerConnection.prototype[name]
      RTCPeerConnection.prototype[name]=function(d){return own.call(this,d&&{type:d.type,sdp:d.sdp?.replaceAll('usedtx=1','usedtx=0')})}
    }
    navigator.mediaDevices.getUserMedia=async()=>{
      const ctx=new AudioContext(), dest=ctx.createMediaStreamDestination()
      await ctx.resume()
      if(kind==='noise'){
        const sound=ctx.createBufferSource(), buffer=ctx.createBuffer(1,ctx.sampleRate*2,ctx.sampleRate), data=buffer.getChannelData(0)
        for(let i=0;i<data.length;i++)data[i]=(Math.random()-.5)*.004
        sound.buffer=buffer;sound.loop=true;sound.connect(dest);sound.start()
      }
      window.burst=()=>{
        const tone=ctx.createOscillator(), level=ctx.createGain()
        level.gain.value=.2;tone.frequency.value=300;tone.connect(level).connect(dest);tone.start();tone.stop(ctx.currentTime+4)
      }
      return dest.stream
    }
  },kind)
  await page.goto(base+'/')
  await page.locator('.lang label').first().click()
  const response=page.waitForResponse(r=>r.url()===base+'/api/calls'&&r.request().method()==='POST')
  await page.locator('.call-start').click()
  const {call,close_secret:secret}=await (await response).json()
  began=Date.now()
  for(const wait of [20,40]){
    await page.waitForTimeout(wait*1000)
    await page.evaluate(()=>window.burst())
  }
  await page.waitForTimeout((seconds-60)*1000)
  await page.request.post(base+'/api/calls/'+call+'/end',{data:{secret}}).catch(()=>{})
  console.log(lost.length?'DROPPED':'held   ',kind.padEnd(8),lost.length?'at '+lost.join(', ')+' s':seconds+' s')
  return !lost.length
}
const held=await Promise.all(kinds.map(run))
await browser.close()
process.exitCode=held.every(Boolean)?0:1

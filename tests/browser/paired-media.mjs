// Local proxy for the hardware test. Each peer runs in a separate Chrome process.
// Distinct tones must be decoded from the correct remote track at both receivers.
import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'
const base = process.env.VOCURA_ISOLATED_URL
assert.match(base || '', /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/)
const processes = []
async function peer(path, frequency) {
  const browser = await chromium.launch({channel:'chrome',headless:true,
    args:['--autoplay-policy=no-user-gesture-required','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']})
  processes.push(browser)
  const page = await browser.newPage()
  page.setDefaultTimeout(18000)
  await page.addInitScript(hz=>{
    navigator.mediaDevices.getUserMedia = async()=>{
      const context=new AudioContext()
      await context.resume()
      const dest=context.createMediaStreamDestination()
      window.tone=()=>{
        const osc=context.createOscillator()
        const gain=context.createGain()
        osc.frequency.value=hz
        gain.gain.value=0.22
        osc.connect(gain).connect(dest)
        osc.start()
        osc.stop(context.currentTime+2)
      }
      return dest.stream
    }
  },frequency)
  await page.goto(base+path)
  return page
}

async function verify(sender, receiver, selector, frequency){
  const track=receiver.locator(selector).first()
  await track.waitFor({state:'attached'})
  await track.evaluate(async el=>{
    const ctx=new AudioContext()
    await ctx.resume()
    const meter=ctx.createAnalyser()
    meter.fftSize=4096
    ctx.createMediaStreamSource(el.srcObject).connect(meter)
    window.level=hz=>{
      const bins=new Float32Array(meter.frequencyBinCount)
      meter.getFloatFrequencyData(bins)
      const bin=Math.round(hz*meter.fftSize/ctx.sampleRate)
      return Math.max(...bins.slice(bin-1,bin+2))
    }
  })
  assert.ok(await receiver.evaluate(hz=>window.level(hz)<-50,frequency))
  await sender.evaluate(()=>window.tone())
  await receiver.waitForFunction(hz=>window.level(hz)>-41,frequency,{timeout:6000})
}
try {
  const desk=await peer('/staff',770)
  await desk.locator('button.desk').first().click()
  await desk.locator('#staff-nav').waitFor()
  const patient=await peer('/',990)
  await patient.locator('.call-start').click()
  await patient.locator('.help-urgent').click()
  await desk.locator('.hlist .hcard.urgent .btn.danger').first().click()
  await verify(patient,desk,'audio[data-speaker^="demo-"]',990)
  await verify(desk,patient,'audio[data-speaker^="staff-"]',770)
  await desk.getByRole('button',{name:'We can hear each other'}).click()
  await desk.getByText('Two-way communication confirmed').waitFor()
  await patient.locator('.controls .danger').click()
  console.log('PASS two independent Chrome processes decoded different caller and desk tones')
} finally {
  await Promise.all(processes.map(browser=>browser.close()))
}

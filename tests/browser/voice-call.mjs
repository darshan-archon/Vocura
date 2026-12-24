// A whole call by voice, in real Chrome: recorded caller lines go in as the microphone, and the receptionist's real
// audio is measured coming out. Prints what the page showed and the silence a caller hears before each reply.
//   VOCURA_VOICE_URL=http://localhost:5173 node voice-call.mjs <en|hi> <folder of 01.wav, 02.wav ...>
// It makes a real call on that stack (fictional data only) and uses speech credits.
import assert from 'node:assert/strict'
import {readFileSync, readdirSync, mkdirSync} from 'node:fs'
import {join} from 'node:path'
import {chromium} from 'playwright-core'

const base = process.env.VOCURA_VOICE_URL
assert.match(base || '', /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/)
const [lang, folder] = process.argv.slice(2)
const lines = readdirSync(folder).filter(f => f.endsWith('.wav')).sort().map(f => [f, readFileSync(join(folder, f)).toString('base64')])
const shots = process.env.VOCURA_SHOTS
if (shots) mkdirSync(shots, {recursive: true})

const browser = await chromium.launch({channel: 'chrome', headless: true,
  args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']})
const page = await browser.newPage({viewport: {width: 1440, height: 900}})
const errors = []
page.on('pageerror', e => errors.push(String(e)))
await page.addInitScript(() => {
  let mic
  const ready = (async () => { mic = new AudioContext({sampleRate: 48000}); await mic.resume(); mic.out = mic.createMediaStreamDestination() })()
  navigator.mediaDevices.getUserMedia = async () => { await ready; return mic.out.stream.clone() }
  // resolves when the last word has been said
  window.sayLine = async b64 => {
    await ready
    const data = Uint8Array.from(atob(b64), c => c.charCodeAt(0)).buffer
    const node = mic.createBufferSource()
    node.buffer = await mic.decodeAudioData(data)
    const pcm = node.buffer.getChannelData(0)
    let last = pcm.length - 1
    while (last > 0 && Math.abs(pcm[last]) < 0.02) last--
    node.connect(mic.out); node.start()
    await new Promise(r => setTimeout(r, last / node.buffer.sampleRate * 1000))
    window.lineEnd = performance.now()
  }
  // when the receptionist is audible
  window.heard = {loud: 0, first: 0, starts: []}
  const meters = new Map()
  setInterval(() => {
    for (const el of document.querySelectorAll('audio')) {
      if (!el.srcObject?.getAudioTracks().length || meters.has(el.srcObject.id)) continue
      const ctx = new AudioContext(), meter = ctx.createAnalyser()
      meter.fftSize = 1024
      ctx.createMediaStreamSource(el.srcObject).connect(meter)
      meters.set(el.srcObject.id, meter)
    }
    let level = 0
    for (const meter of meters.values()) {
      const wave = new Float32Array(meter.fftSize)
      meter.getFloatTimeDomainData(wave)
      level = Math.max(level, Math.sqrt(wave.reduce((a, x) => a + x * x, 0) / wave.length))
    }
    const now = performance.now()
    if (level > 0.01) {
      if (now - window.heard.loud > 700) { window.heard.first = now; window.heard.starts.push(now) }
      window.heard.loud = now
    }
  }, 20)
})
const quiet = (after, timeout = 30000) => page.waitForFunction(t => window.heard.first > t && performance.now() - window.heard.loud > 1300, after, {timeout})
const waits = []
const over = Number(process.env.VOCURA_TALK_OVER || 0)   // milliseconds after the first line ends
try {
  await page.goto(base)
  if (lang === 'hi') await page.locator('.lang input[value="hi-IN"]').check({force: true})
  const pressed = await page.evaluate(() => performance.now())
  await page.locator('#start-voice').click()
  await quiet(0)
  console.log(`greeting after ${((await page.evaluate(() => window.heard.first) - pressed) / 1000).toFixed(1)}s`)
  for (const [name, wav] of lines) {
    await page.evaluate(b => window.sayLine(b), wav)
    const end = await page.evaluate(() => window.lineEnd)
    if (over && name === lines[0][0]) {      // start the next question before the first has been answered
      await page.waitForFunction(t => performance.now() > t, end + over)
      console.log(`${name}: talked over after ${over / 1000}s`)
      continue
    }
    try { await quiet(end) } catch { console.log(`${name}: no reply in 30s`); if (shots) await page.screenshot({path: join(shots, name + '.png')}); break }
    // the first sound after the line; a short "one moment" counts as an answer to the silence, and shows in the transcript
    const first = await page.evaluate(t => window.heard.starts.find(s => s > t), end)
    waits.push((first - end) / 1000)
    console.log(`${name}: ${waits.at(-1).toFixed(1)}s`)
    if (shots) await page.screenshot({path: join(shots, name.replace('.wav', '.png'))})
  }
  for (const text of await page.locator('.talk .said').allInnerTexts()) console.log('  ' + text.replace(/\s*\n\s*/g, ': '))
  waits.sort((a, b) => a - b)
  console.log(`silence before a reply: middle ${waits[Math.floor(waits.length / 2)]?.toFixed(1)}s, longest ${waits.at(-1)?.toFixed(1)}s`)
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}

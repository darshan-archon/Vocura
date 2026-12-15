// The three journeys from the brief, spoken into the real patient page: microphone audio in, LiveKit, the voice
// worker (Sarvam speech recognition and synthesis), the API, the hospital system, and the reply audio back out.
//
// For every caller line it measures the voice latency a caller feels: from the end of the caller's audio to the first
// sound of the receptionist's reply (taken from the reply's audio itself, not from captions). Each line is played only
// after the receptionist has gone quiet, like a caller waiting for the receptionist to finish.
//
//   node voice_journeys.mjs <journeys.json> <audio dir> [out.json]       (BASE defaults to http://localhost:5173)
//
// journeys.json: [{"name", "lang": "en"|"hi", "lines": [{"key", "text"}]}]; <audio dir>/<key>.wav from speech.py.
import {createRequire} from 'node:module'
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const require = createRequire(path.join(here, '..', 'browser', 'package.json'))
const {chromium} = require('playwright-core')
const BASE = process.env.BASE || 'http://localhost:5173'
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const [journeysFile, audioDir, outFile = 'voice-journeys.json'] = process.argv.slice(2)
const journeys = JSON.parse(fs.readFileSync(journeysFile, 'utf8'))
const QUIET_MS = 1500        // the receptionist has finished when its audio has been silent this long
const REPLY_TIMEOUT = 45000

const browser = await chromium.launch({executablePath: CHROME, headless: true,
  args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-ui-for-media-stream']})
const results = []
for (const journey of journeys) {
  const context = await browser.newContext({viewport: {width: 1280, height: 860}})
  await context.grantPermissions(['microphone'], {origin: BASE})
  const page = await context.newPage()
  await page.addInitScript(() => {
    const audio = new AudioContext()
    const mic = audio.createMediaStreamDestination()
    navigator.mediaDevices.getUserMedia = async () => { await audio.resume(); return mic.stream }
    // Caller audio: decode a WAV and play it into the microphone; resolves with the time the audio ends.
    window.speak = async encoded => {
      const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0))
      const buffer = await audio.decodeAudioData(bytes.buffer)
      const source = audio.createBufferSource()
      source.buffer = buffer
      source.connect(mic)
      return await new Promise(done => { source.onended = () => done(performance.now()); source.start() })
    }
    // Receptionist audio: tap every remote audio track and record when sound starts and stops.
    window.sound = []          // [start ms, end ms or null]
    const Original = window.RTCPeerConnection
    window.RTCPeerConnection = function (...args) {
      const pc = new Original(...args)
      pc.addEventListener('track', event => {
        if (event.track.kind !== 'audio') return
        const element = new Audio(); element.muted = true; element.srcObject = new MediaStream([event.track])
        element.play().catch(() => {})  // Chrome only feeds remote WebRTC audio to Web Audio while it is attached
        const analyser = audio.createAnalyser(); analyser.fftSize = 1024
        audio.createMediaStreamSource(new MediaStream([event.track])).connect(analyser)
        const data = new Float32Array(analyser.fftSize)
        let loud = false, lastLoud = 0
        setInterval(() => {
          analyser.getFloatTimeDomainData(data)
          const rms = Math.sqrt(data.reduce((sum, x) => sum + x * x, 0) / data.length)
          const now = performance.now()
          if (rms > 0.01) {
            lastLoud = now
            if (!loud) { loud = true; window.sound.push([now, null]) }
          } else if (loud && now - lastLoud > 250) {
            loud = false; window.sound.at(-1)[1] = lastLoud
          }
        }, 10)
      })
      return pc
    }
    window.RTCPeerConnection.prototype = Original.prototype
    window.captions = []
    setInterval(() => {
      const who = document.querySelector('figure figcaption')?.textContent?.trim()
      const text = document.querySelector('figure blockquote')?.textContent?.trim()
      const last = window.captions.at(-1)
      if (who && text && (!last || last[1] !== who || last[2] !== text)) window.captions.push([performance.now(), who, text])
    }, 100)
  })
  // Wait until the receptionist has spoken after `since` and then been quiet for QUIET_MS.
  const quietAfter = since => page.waitForFunction(([since, quiet]) => {
    const after = window.sound.filter(s => s[0] > since)
    const last = window.sound.at(-1)
    return after.length && last[1] !== null && performance.now() - last[1] > quiet
  }, [since, QUIET_MS], {timeout: REPLY_TIMEOUT, polling: 100})
  const turns = []
  try {
    await page.goto(BASE + '/')
    if (journey.lang === 'hi') await page.locator('.lang label').filter({hasText: 'हिन्दी'}).click()
    await page.locator('button.btn', {hasText: journey.lang === 'hi' ? /कॉल शुरू/ : /Start voice call/}).first().click()
    await quietAfter(0)                                    // the greeting
    for (const line of journey.lines) {
      const wav = fs.readFileSync(path.join(audioDir, line.key + '.wav')).toString('base64')
      const ended = await page.evaluate(encoded => window.speak(encoded), wav)
      let latency = null
      try {
        await quietAfter(ended)
        latency = await page.evaluate(ended => window.sound.find(s => s[0] > ended)[0] - ended, ended)
      } catch { /* no reply in time */ }
      const reply = await page.evaluate(ended => window.captions.filter(c => c[0] > ended && !/^(You|आप)$/.test(c[1]))
        .map(c => c[2]).at(-1) || '', ended)
      const heard = await page.evaluate(ended => window.captions.filter(c => c[0] > ended - 15000 && /^(You|आप)$/.test(c[1]))
        .map(c => c[2]).at(-1) || '', ended)
      turns.push({said: line.text, heard, reply, latency_ms: latency && Math.round(latency)})
      console.log(`${journey.name}  ${latency ? Math.round(latency) + ' ms' : 'no reply'}  "${line.text}" -> ${reply.slice(0, 140)}`)
    }
  } catch (error) {
    turns.push({error: String(error).slice(0, 300)})
    console.log(`${journey.name}  ERROR ${String(error).slice(0, 200)}`)
  }
  await page.screenshot({path: path.join(path.dirname(outFile), `${journey.name}.png`)}).catch(() => {})
  await page.getByRole('button', {name: /End call|कॉल समाप्त/}).click().catch(() => {})
  await page.waitForTimeout(800)
  results.push({name: journey.name, lang: journey.lang, turns})
  await context.close()
}
await browser.close()
fs.writeFileSync(outFile, JSON.stringify(results, null, 1))
const all = results.flatMap(r => r.turns).map(t => t.latency_ms).filter(Boolean).sort((a, b) => a - b)
if (all.length) console.log(`voice latency over ${all.length} turns: median ${all[Math.floor(all.length / 2)]} ms, max ${all.at(-1)} ms`)

// Whole bookings by voice, in real Chrome. A recorded caller listens to each question and gives the matching answer, so
// the call can take its own course. Optional: people talking in the background, telephone-quality sound, talking over
// the receptionist, and several calls at the same time.
//   VOCURA_VOICE_URL=http://localhost:5173 node voice-booking.mjs <folder with one sub-folder per caller> <caller>...
//   STAY=80 keeps an sos_ caller on the line that many seconds, silent, to hear what they are told when nobody joins.
//   NOISE=15 (dB above the background, which is there from the first second; SUDDEN=1: it starts with the first words)  PHONE=1  OVER=1 (interrupts the reply once)
// Each caller's folder holds open.wav, number.wav, name.wav … (see ANSWERS). A caller is "en_…" or anything else for
// Hindi. It makes real calls on that stack (fictional patients only) and uses speech credits.
import assert from 'node:assert/strict'
import {readFileSync, readdirSync, writeFileSync, existsSync} from 'node:fs'
import {join} from 'node:path'
import {chromium} from 'playwright-core'

const base = process.env.VOCURA_VOICE_URL
assert.match(base || '', /^http:\/\/(localhost|127\.0\.0\.1):[0-9]+$/)
const [folder, ...callers] = process.argv.slice(2)
const noise = process.env.NOISE ? Number(process.env.NOISE) : null, phone = Boolean(process.env.PHONE), over = Boolean(process.env.OVER)
const LIMIT = Number(process.env.LIMIT || 100) * 1000

// The first rule that fits what was just asked, and whose recording this caller has not used up, is the answer.
const ANSWERS = [
  [/patient to you|relat(?:ed|ion)|आपके क्या लगते|आपके कौन|रिश्त/i, ['relation']],
  [/which doctor|one of them|whoever is free|कौन[- ]?से डॉक्टर|किस डॉक्टर|जो (?:भी )?(?:सबसे )?पहले|इनमें से/i, ['any']],
  [/which department|किस विभाग/i, ['open']],
  [/(?:is|are) (?:now )?(?:confirmed|booked)|you(?:'re| are) booked|booking is confirmed|पुष्टि हो गई|बुक हो ग|पक्का हो ग/i, ['next', 'no_more']],
  [/yes confirm|has an appointment|can see you|offered time|shall i book|like me to book|want me to book|बुक कर|बुक करूँ|समय .*(?:है|हैं).*(?:ठीक|चुनें|कहें)/i, ['who', 'aside', 'change', 'book', 'yes']],
  [/i heard [\d ,]{9,}|number correct|number right|मैंने [\d ,]{9,}|नंबर सही|[\d ,]{12,}[^?]*सही/i, ['no', 'yes']],
  [/(?:have|heard) the name|name as|is that (?:right|correct)|नाम .*(?:सही|ठीक) (?:है|हैं)/i, ['yes']],
  [/date of birth|birth|जन्म/i, ['dob']],
  [/name|नाम/i, ['name']],
  [/number|नंबर|अंक/i, ['wrong', 'number', 'no']],
]
const OFTEN = {open: 2, yes: 9, dob: 2, name: 2, number: 2, book: 2}        // how many times a caller repeats an answer when asked again

const browser = await chromium.launch({channel: 'chrome', headless: true,
  args: ['--autoplay-policy=no-user-gesture-required', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']})

function microphone({noise, phone, babble, sudden}) {
  const level = 1 / Math.sqrt(Math.max(1, babble.length)) / Math.pow(10, noise / 20)
  let mic, line
  const decode = async b64 => mic.decodeAudioData(Uint8Array.from(atob(b64), c => c.charCodeAt(0)).buffer)
  const loudness = b => { const d = b.getChannelData(0); let s = 0, n = 0; for (const x of d) if (Math.abs(x) > 0.006) { s += x * x; n++ } return Math.sqrt(s / Math.max(1, n)) }
  let background
  const ready = (async () => {
    mic = new AudioContext({sampleRate: 48000}); await mic.resume()
    mic.out = mic.createMediaStreamDestination()
    line = mic.createGain()
    if (phone) {                        // a telephone passes 300 to 3400 Hz
      let last = line
      for (const [type, hz] of [['highpass', 300], ['highpass', 300], ['lowpass', 3400], ['lowpass', 3400]]) {
        const f = mic.createBiquadFilter(); f.type = type; f.frequency.value = hz; last.connect(f); last = f
      }
      last.connect(mic.out)
    } else line.connect(mic.out)
    if (noise !== null) {               // several people talking at once, all the time
      background = mic.createGain(); background.gain.value = sudden ? 0 : level; background.connect(line)
      for (const b64 of babble) {
        const node = mic.createBufferSource(); node.buffer = await decode(b64); node.loop = true
        node.connect(background); node.start(0, Math.random() * node.buffer.duration)
      }
    }
  })()
  navigator.mediaDevices.getUserMedia = async () => { await ready; return mic.out.stream.clone() }
  window.sayLine = async b64 => {
    await ready
    const node = mic.createBufferSource(); node.buffer = await decode(b64)
    if (background) background.gain.value = level
    const pcm = node.buffer.getChannelData(0)
    let last = pcm.length - 1
    while (last > 0 && Math.abs(pcm[last]) < 0.02) last--
    node.connect(line); node.start()
    await new Promise(r => setTimeout(r, last / node.buffer.sampleRate * 1000))
    window.lineEnd = performance.now()
  }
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
}

async function call(name, index) {
  const own = join(folder, name), clips = Object.fromEntries(readdirSync(own).filter(f => f.endsWith('.wav')).map(f => [f.slice(0, -4), readFileSync(join(own, f)).toString('base64')]))
  const others = readdirSync(folder).filter(f => f !== name && existsSync(join(folder, f, 'open.wav')))
  const babble = others.flatMap(f => ['open', 'no_more'].map(k => join(folder, f, k + '.wav')).filter(existsSync).map(f => readFileSync(f).toString('base64'))).slice(0, 6)
  const context = await browser.newContext({viewport: {width: 1200, height: 900}}), page = await context.newPage()
  await page.addInitScript(microphone, {noise, phone, babble, sudden: Boolean(process.env.SUDDEN)})
  const quiet = (after, timeout = 25000) => page.waitForFunction(t => window.heard.first > t && performance.now() - window.heard.loud > 1300, after, {timeout, polling: 50})
  const said = async () => (await page.locator('.talk .said').evaluateAll(all => all.map(e => [e.className.match(/w-(\w+)/)?.[1], e.innerText.replace(/\s*\n\s*/g, ' ')])))
  const used = {}, waits = [], stalls = [], began = Date.now()
  let end = 0, how = 'ran out of time', interrupted = false
  try {
    await page.goto(base)
    if (!name.startsWith('en_') && !name.startsWith('sos_')) await page.locator('.lang input[value="hi-IN"]').check({force: true})
    await page.locator('#start-voice').click()
    await quiet(0, 150000)          // every line may be busy: a caller then waits in line first
    let next = 'open'
    while (Date.now() - began < LIMIT) {
      used[next] = (used[next] || 0) + 1
      await page.evaluate(b => window.sayLine(b), clips[next])
      end = await page.evaluate(() => window.lineEnd)
      if (over && !interrupted && next === 'number') {       // answers again while the read-back is being spoken
        interrupted = true
        await page.waitForFunction(t => window.heard.starts.some(s => s > t), end, {timeout: 25000})
        await page.waitForTimeout(700)
        continue
      }
      try { await quiet(end) } catch { how = `no reply to "${next}"`; break }
      const first = await page.evaluate(t => window.heard.starts.find(s => s > t), end)
      waits.push([next, (first - end) / 1000])
      if (next === 'no_more') { how = 'booked, and said goodbye'; break }
      // what was said since the caller's last words; if only the greeting was answered so far, the rest is on its way
      let asked = ''
      for (let tries = 0; tries < 24; tries++) {
        const lines = await said(), last = lines.length - 1 - [...lines].reverse().findIndex(([who]) => who === 'you')
        asked = lines.slice(last + 1).map(l => l[1]).join(' ')
        if (asked && !/^\S+ (?:one moment|just a moment|एक (?:मिनट|पल|क्षण)[^।]*)[.।]?$/i.test(asked)) break
        await page.waitForTimeout(500)
      }
      // a reply is over when its last sentence is: a pause in the middle of one is the voice faltering, and is counted
      for (let tries = 0; tries < 8; tries++) {
        await page.waitForFunction(() => performance.now() - window.heard.loud > 1300, null, {timeout: 25000, polling: 50}).catch(() => {})
        const text = ((await said()).at(-1) || [])[1] || ''
        if (/[.?!।]\s*$/.test(text)) break
        const paused = await page.evaluate(() => window.heard.loud)
        await page.waitForFunction(t => window.heard.loud > t, paused, {timeout: 12000, polling: 50}).catch(() => {})
        stalls.push([next, (await page.evaluate(t => window.heard.starts.find(s => s > t) ?? performance.now(), paused) - paused) / 1000])
      }
      { const lines = await said(), last = lines.length - 1 - [...lines].reverse().findIndex(([who]) => who === 'you'); asked = lines.slice(last + 1).map(l => l[1]).join(' ') || asked }
      if (/112|staff member has been|urgent/i.test(asked) && name.startsWith('sos_')) { how = 'reached staff'; if (used.hello || !clips.hello) { await page.waitForTimeout(1000 * (process.env.STAY || 0)); break } next = 'hello'; continue }
      // next.wav asks for a visit for somebody else; from then on number2.wav, name2.wav … answer for that person
      const left = keys => (used.next ? keys.map(k => clips[k + '2'] ? k + '2' : k) : keys).find(k => clips[k] && (used[k] || 0) < (OFTEN[k.replace('2', '')] || 1))
      const rule = ANSWERS.find(([rx, keys]) => rx.test(asked) && left(keys))
      if (!rule) { how = `had no answer for: ${asked.slice(-160)}`; break }
      next = left(rule[1])
    }
  } catch (error) { how = 'broke: ' + String(error).slice(0, 160) }
  const lines = await said().catch(() => [])
  await page.locator('button.danger').first().click({timeout: 2000}).catch(() => {})
  await page.waitForTimeout(600)
  await context.close()
  return {name, how, seconds: Math.round((Date.now() - began) / 1000), waits, stalls, lines}
}

const results = await Promise.all(callers.map((name, i) => new Promise(r => setTimeout(r, i * 1500)).then(() => call(name, i))))
await browser.close()
for (const r of results) {
  console.log(`\n=== ${r.name}: ${r.how}, ${r.seconds}s`)
  for (const [who, text] of r.lines) console.log(`  ${who}: ${text}`)
  const w = r.waits.map(x => x[1]).sort((a, b) => a - b)
  console.log(`  silence before a reply: middle ${w[Math.floor(w.length / 2)]?.toFixed(1)}s, longest ${w.at(-1)?.toFixed(1)}s   ${r.waits.map(([k, s]) => k + ' ' + s.toFixed(1)).join(', ')}`)
  if (r.stalls.length) console.log(`  pauses inside a reply: ${r.stalls.map(([k, s]) => k + ' ' + s.toFixed(1)).join(', ')}`)
}
if (process.env.OUT) writeFileSync(process.env.OUT, JSON.stringify({noise, phone, over, together: callers.length, results}, null, 1))

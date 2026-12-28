import {ReactNode, useState} from 'react'
import {Icon} from '../../ui/Icons'
import type {Lang} from '../copy'
import {device, isApp, useInstall, type Device} from './install'

// The pictures are the buttons people have to look for.
const Share = () => <svg className="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15V3M8 6.500L12 3l4 3.500M7 10H5v11h14V10h-2"/></svg>
const Dots = () => <svg className="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v.1M12 12v.1M12 19v.1" strokeWidth="3"/></svg>
const AddBox = () => <svg className="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="4"/><path d="M12 8v8M8 12h8"/></svg>
const Bar = () => <svg className="i" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M12 7v6M9.500 10.500L12 13l2.500-2.500M8 21h8"/></svg>

const STEPS: Record<Lang, Record<Device, [ReactNode, string][]>> = {
  en: {
    iphone: [[<Share/>, 'In Safari, tap the Share button'], [<AddBox/>, 'Choose “Add to Home Screen”'], [<Icon name="check"/>, 'Tap “Add”. Vocura is now with your apps']],
    android: [[<Dots/>, 'Open your browser’s menu'], [<AddBox/>, 'Choose “Install app” or “Add to Home screen”'], [<Icon name="check"/>, 'Tap “Install”. Vocura is now with your apps']],
    computer: [[<Bar/>, 'Look for the install icon at the end of the address bar'], [<Icon name="check"/>, 'Press “Install”. Vocura opens in its own window']],
    'mac-safari': [[<Share/>, 'Open the File menu, or press Share'], [<AddBox/>, 'Choose “Add to Dock”'], [<Icon name="check"/>, 'Press “Add”. Vocura is now in your Dock']],
    other: [[<Icon name="globe"/>, 'Open this page in Chrome, Edge or Safari'], [<Icon name="take"/>, 'Come back here and we’ll show you the steps']],
  },
  hi: {
    iphone: [[<Share/>, 'Safari में शेयर बटन दबाएँ'], [<AddBox/>, '“होम स्क्रीन में जोड़ें” चुनें'], [<Icon name="check"/>, '“जोड़ें” दबाएँ। Vocura आपके ऐप्स में आ जाएगा']],
    android: [[<Dots/>, 'ब्राउज़र का मेन्यू खोलें'], [<AddBox/>, '“ऐप्लिकेशन इंस्टॉल करें” या “होम स्क्रीन पर जोड़ें” चुनें'], [<Icon name="check"/>, '“इंस्टॉल करें” दबाएँ। Vocura आपके ऐप्स में आ जाएगा']],
    computer: [[<Bar/>, 'पता लिखने वाली पट्टी के आखिर में इंस्टॉल का निशान खोजें'], [<Icon name="check"/>, '“इंस्टॉल करें” दबाएँ। Vocura अपनी अलग विंडो में खुलेगा']],
    'mac-safari': [[<Share/>, 'File मेन्यू खोलें, या शेयर दबाएँ'], [<AddBox/>, '“Add to Dock” चुनें'], [<Icon name="check"/>, '“Add” दबाएँ। Vocura आपके Dock में आ जाएगा']],
    other: [[<Icon name="globe"/>, 'यह पेज Chrome, Edge या Safari में खोलें'], [<Icon name="take"/>, 'फिर यहाँ आएँ, हम आगे का तरीका बताएँगे']],
  },
}
const W = {
  en: {title: 'Keep Vocura on your phone', computer: 'Keep Vocura on this computer', why: 'Open reception with one tap. No app store needed.', whyComputer: 'Open reception in one click. Nothing to download.',
    button: 'Install Vocura', then: 'Your browser asks once. Choose “Install”.', hide: 'Not now', how: 'Install Vocura', done: 'Vocura is installed. Look for it with your other apps.'},
  hi: {title: 'Vocura को फ़ोन में रखें', computer: 'Vocura को इस कंप्यूटर में रखें', why: 'एक बार दबाते ही रिसेप्शन खुलेगा। ऐप स्टोर की ज़रूरत नहीं।', whyComputer: 'एक क्लिक में रिसेप्शन खुलेगा। कुछ डाउनलोड नहीं करना।',
    button: 'Vocura इंस्टॉल करें', then: 'ब्राउज़र एक बार पूछेगा। “इंस्टॉल करें” चुनें।', hide: 'अभी नहीं', how: 'Vocura इंस्टॉल करें', done: 'Vocura इंस्टॉल हो गया। अपने बाकी ऐप्स के साथ देखें।'},
}
const KEY = 'vocura.install.later'

// Open for somebody who has not seen it, one quiet line for somebody who has said "Not now", and nothing in the app itself.
export function InstallGuide({lang}: {lang: Lang}) {
  const {ready, installed, install} = useInstall()
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(KEY) !== '1' } catch { return true } })
  const w = W[lang], here = device(), phone = here === 'iphone' || here === 'android'
  if (installed) return <p className="notice ok" role="status"><Icon name="check"/>{w.done}</p>
  if (isApp()) return null
  const show = (next: boolean) => {
    setOpen(next)
    try { localStorage.setItem(KEY, next ? '0' : '1') } catch { /* this visit only */ }
  }
  if (!open) return <button type="button" className="ac-row" onClick={() => show(true)}>
    <span className="ac-icon"><Icon name="take"/></span><b>{w.how}</b><Icon name="right"/></button>
  return <section className="ac-install" aria-labelledby="ac-install">
    <header><img src="/icon192.png" alt="" width="48" height="48"/>
      <div><h3 id="ac-install">{phone ? w.title : w.computer}</h3><p>{phone ? w.why : w.whyComputer}</p></div></header>
    {ready ? <><button type="button" className="btn primary" onClick={() => void install()}><Icon name="take"/>{w.button}</button><p className="ac-small">{w.then}</p></> :
      <ol>{STEPS[lang][here].map(([picture, text], i) => <li key={text}><span className="ac-num" aria-hidden="true">{i + 1}</span><span>{text}</span><span className="ac-sign">{picture}</span></li>)}</ol>}
    <button type="button" className="ac-link" onClick={() => show(false)}>{w.hide}</button>
  </section>
}

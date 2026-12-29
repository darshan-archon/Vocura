import {useEffect, useState} from 'react'
import {DEPT_ICON, Icon, type IconName} from '../ui/Icons'
import {shiftDay, slotDate, slotDay, slotSaid, slotTime, todayIST} from '../lib/time'
import {PLAIN, T, type Lang} from './copy'

export type Guide = {
  facts: {key: string, title: string, text: string}[],
  departments: {code: string | null, name: string, location: string | null, doctors: {name: string, next: string | null}[]}[],
}
type Ask = (text: string) => void

const FACT_ICON: Record<string, IconName> = {opd_hours: 'clock', visiting_hours: 'people', pharmacy: 'pill', consultation_fee: 'rupee', documents: 'file', parking: 'car'}

// Things to say, shown on the call until the caller has said something: buttons, or plain text without onAsk.
export function Asks({title, lines, onAsk, disabled}: {title: string, lines: string[], onAsk?: Ask, disabled?: boolean}) {
  return <section className="asks" aria-labelledby="asks-title">
    <h2 id="asks-title">{title}</h2>
    <ul>{lines.map(line => <li key={line}>{onAsk ? <button type="button" className="ask" disabled={disabled} onClick={() => onAsk(line)}>{line}</button> : <span className="ask">{line}</span>}</li>)}</ul>
  </section>
}

// Under the call button: the four things people call for, then the doctors, then what people look up before they come.
// Everything here is what the receptionist would answer too.
export default function Welcome({lang, guide, onAsk}: {lang: Lang, guide: Guide | null, onAsk: Ask}) {
  const t = T[lang]
  const [today, setToday] = useState(todayIST)
  useEffect(() => { const timer = setInterval(() => setToday(todayIST()), 60000); return () => clearInterval(timer) }, [])
  // General medicine first: it is where people go when they don't know where to go.
  const departments = [...guide?.departments ?? []].sort((a, b) => Number(b.code === 'general') - Number(a.code === 'general'))
  const when = (slot: string) => {
    const day = slotDate(slot)
    return (day === today ? t.today : day === shiftDay(today, 1) ? t.tomorrow : slotDay(slot, lang)) + ', ' + slotTime(slot, lang)
  }
  function book(doctor: string, slot: string | null) {
    if (!slot) return onAsk(t.bookSay(doctor))
    // The slot on the card is a preference. Reception checks availability and asks for confirmation.
    const time = slotSaid(slot, lang, false)
    onAsk(lang === 'hi' ? `मुझे ${time} ${doctor} से मिलना है` : `Book an appointment with ${doctor} on ${time}`)
  }
  return <>
    <section className="choose" aria-labelledby="needs-title">
      <h2 id="needs-title">{t.needsTitle}</h2>
      <p>{t.needsHint}</p>
      <ul>{t.needs.map(need => <li key={need.title}><button type="button" className={'need n-' + need.icon} onClick={() => onAsk(need.say)}>
        <span className="need-icon"><Icon name={need.icon as IconName}/></span><b>{need.title}</b><small>{need.text}</small></button></li>)}</ul>
      <p className="ready"><Icon name="info"/>{t.ready}</p>
    </section>
    {departments.length > 0 && <section className="meet" aria-labelledby="doctors-title">
      <h2 id="doctors-title">{t.doctorsTitle}</h2>
      <p>{t.doctorsHint}</p>
      <ul>{departments.map(d => <li key={d.name} className={'dept d-' + d.code}>
        <header><span className="dept-icon"><Icon name={DEPT_ICON[d.code ?? ''] ?? 'stetho'}/></span>
          <div><h3>{(d.code && PLAIN[lang][d.code]) || d.name}</h3>{d.location && <p>{d.location}</p>}</div></header>
        <ul>{d.doctors.map(doctor => <li key={doctor.name} className={doctor.next ? '' : 'is-full'}>
          <div><b>{doctor.name}</b><span className="num">{doctor.next ? when(doctor.next) : t.full}</span></div>
          <button type="button" className="btn sm" aria-label={t.bookLabel(doctor.name) + (doctor.next ? ', ' + when(doctor.next) : '')} onClick={() => book(doctor.name, doctor.next)}>{t.book}</button>
        </li>)}</ul>
      </li>)}</ul>
    </section>}
    {guide && guide.facts.length > 0 && <section className="toknow" aria-labelledby="facts-title">
      <h2 id="facts-title">{t.factsTitle}</h2>
      <dl>{guide.facts.map(f => <div key={f.key}><dt><Icon name={FACT_ICON[f.key] ?? 'info'}/>{f.title}</dt><dd>{f.text}</dd></div>)}</dl>
    </section>}
  </>
}

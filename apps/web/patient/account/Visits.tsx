import {ReactNode, useState} from 'react'
import {DEPT_ICON, Icon} from '../../ui/Icons'
import {shiftDay, slotDate, slotDay, slotTime, todayIST} from '../../lib/time'
import {PLAIN, type Lang} from '../copy'
import type {Patient, Visit} from './api'
import {A, said, type Words} from './copy'

const local = (hi: boolean, english: string | null, hindi: string | null) => (hi && hindi) || english || ''
const department = (visit: Visit, lang: Lang) => PLAIN[lang][visit.department_code ?? ''] || local(lang === 'hi', visit.department, visit.department_hi)
const rupees = (amount: string | number) => '₹' + Number(amount).toLocaleString('en-IN', {maximumFractionDigits: 0})
const FEW = 3

function day(visit: Visit, lang: Lang, t: Words) {
  const date = slotDate(visit.starts), today = todayIST()
  return date === today ? t.today : date === shiftDay(today, 1) ? t.tomorrow : slotDay(visit.starts, lang)
}

function State({state, lang}: {state: string, lang: Lang}) {
  const [words, tone] = said(state, lang)
  return <span className={'tag noDot ' + tone}>{words}</span>
}

function Next({visit, lang, onAsk}: {visit: Visit, lang: Lang, onAsk: (text: string) => void}) {
  const t = A[lang], hi = lang === 'hi'
  const place = [local(hi, visit.location, visit.location_hi), visit.room && t.room + ' ' + visit.room].filter(Boolean).join(', ')
  const prepare = local(hi, visit.preparation, visit.preparation_hi)
  return <article className={'ac-next d-' + visit.department_code}>
    <header><h3>{t.next}</h3><p className="ac-when"><b>{day(visit, lang, t)}</b> <span className="num">{slotTime(visit.starts, lang)}</span></p></header>
    <div className="ac-who"><span className="dept-icon"><Icon name={DEPT_ICON[visit.department_code ?? ''] ?? 'stetho'}/></span>
      <div><b>{local(hi, visit.doctor, visit.doctor_hi)}</b><span>{department(visit, lang)}</span>{place && <span>{place}</span>}</div>
      {visit.token != null && <div className="ac-token"><span>{t.token}</span><b className="num">{visit.token}</b></div>}</div>
    {prepare && <p className="ac-prepare"><b>{t.prepare}</b>{prepare}</p>}
    <footer><span>{t.ref} <span className="ref">{visit.reference}</span></span>
      <button type="button" className="btn sm" onClick={() => onAsk(t.changeSay)}><Icon name="phone"/>{t.change}</button></footer>
  </article>
}

function Row({visit, lang, time}: {visit: Visit, lang: Lang, time?: boolean}) {
  const t = A[lang]
  return <li className={'d-' + visit.department_code}>
    <span className="dept-icon"><Icon name={DEPT_ICON[visit.department_code ?? ''] ?? 'stetho'}/></span>
    <div><b>{department(visit, lang)}</b><span>{local(lang === 'hi', visit.doctor, visit.doctor_hi)}</span>
      <time dateTime={visit.starts}>{day(visit, lang, t)}{time ? ', ' + slotTime(visit.starts, lang) : ''}</time>
      {visit.bill && <span className="ac-extra">{t.bill} {rupees(visit.bill.amount)}<State state={visit.bill.status} lang={lang}/></span>}
      {visit.reports.map(report => <span className="ac-extra" key={report.test}>{t.report}: {report.test}<State state={report.status} lang={lang}/></span>)}</div>
    {!time && <State state={visit.status} lang={lang}/>}
  </li>
}

export function Visits({patient, upcoming, past, lang, onAsk, children}: {children: ReactNode, patient: Patient, upcoming: Visit[], past: Visit[], lang: Lang, onAsk: (text: string) => void}) {
  const t = A[lang]
  const [all, setAll] = useState(false)
  const [next, ...later] = upcoming
  const visits = [...past].sort((a, b) => b.starts.localeCompare(a.starts))
  return <>
    <p className="ac-for">{t.visitsOf} <b>{patient.name}</b><span>{t.mrn} <span className="ref">{patient.mrn}</span></span></p>
    {next ? <Next visit={next} lang={lang} onAsk={onAsk}/> :
      <section className="ac-none"><div><h3>{t.noNext}</h3><p>{t.noNextText}</p></div>
        <button type="button" className="btn primary" onClick={() => onAsk(t.bookSay)}><Icon name="phone"/>{t.book}</button></section>}
    {children}
    {later.length > 0 && <section aria-labelledby="ac-later"><h3 id="ac-later">{t.later}</h3>
      <ul className="ac-list">{later.map(visit => <Row key={visit.id} visit={visit} lang={lang} time/>)}</ul></section>}
    <section aria-labelledby="ac-past"><h3 id="ac-past">{t.past}</h3>
      {visits.length ? <ul className="ac-list">{(all ? visits : visits.slice(0, FEW)).map(visit => <Row key={visit.id} visit={visit} lang={lang}/>)}</ul> : <p className="ac-quiet">{t.noPast}</p>}
      {visits.length > FEW && <button type="button" className="ac-link" aria-expanded={all} onClick={() => setAll(!all)}>{all ? t.fewer : t.all(visits.length)}</button>}
    </section>
  </>
}

const SEX: Record<Lang, Record<string, string>> = {en: {F: 'Female', M: 'Male'}, hi: {F: 'महिला', M: 'पुरुष'}}

export function Details({patient, lang, onUnlink}: {patient: Patient, lang: Lang, onUnlink: () => Promise<void>}) {
  const t = A[lang]
  const [sure, setSure] = useState(false)
  const [busy, setBusy] = useState(false)
  const rows = [[t.name, patient.name], [t.mrn, patient.mrn], [t.age, patient.age != null && t.years(patient.age)],
    [t.sex, patient.sex && (SEX[lang][patient.sex] ?? patient.sex)], [t.mobile, patient.phone],
    [t.registered, patient.registered_via && (/voice/i.test(patient.registered_via) ? t.byVoice : t.atHospital)]].filter(([, value]) => value)
  return <section aria-labelledby="ac-details"><h3 id="ac-details">{t.details}</h3>
    <dl className="ac-details">{rows.map(([label, value]) => <div key={String(label)}><dt>{label}</dt><dd className="num">{value}</dd></div>)}</dl>
    <p className="ac-small">{t.wrongDetails}</p>
    {sure ? <div className="ac-sure" role="group" aria-label={t.unlink}><p>{t.unlinkSure}</p>
      <button type="button" className="btn sm" disabled={busy} onClick={() => { setBusy(true); void onUnlink().finally(() => { setBusy(false); setSure(false) }) }}>{t.unlinkYes}</button>
      <button type="button" className="btn sm" autoFocus onClick={() => setSure(false)}>{t.keep}</button></div> :
      <button type="button" className="ac-link" onClick={() => setSure(true)}>{t.unlink}</button>}
  </section>
}

import {Icon} from '../ui/Icons'
import {slotDay, slotTime, todayIST, slotDate} from '../lib/time'
import {PLAIN, T, type Lang} from './copy'

export type Guide = {
  facts: {key: string, title: string, text: string}[],
  departments: {code: string | null, name: string, location: string | null, doctors: {name: string, next: string | null}[]}[],
}
type Ask = (text: string) => void

// A short example of a call, in the same bubbles the real call uses.
export function SampleCall({lang, guide}: {lang: Lang, guide: Guide | null}) {
  const t = T[lang]
  const doctor = guide?.departments.find(d => d.code === 'eye')?.doctors[0]?.name ?? t.sampleDoctor
  return <section className="sample" aria-labelledby="sample-title">
    <h2 id="sample-title">{t.sampleTitle}</h2>
    <ol className="talk">{t.sample(doctor).map(([who, text], i) => <li key={i} className={'said w-' + who} style={{animationDelay: i * 0.35 + 's'}}>
      <b>{who === 'you' ? t.you : t.reception}</b><p>{text}</p></li>)}</ol>
  </section>
}

export function Asks({title, hint, lines, onAsk, disabled}: {title: string, hint?: string, lines: string[], onAsk: Ask, disabled?: boolean}) {
  return <section className="asks" aria-labelledby="asks-title">
    <h2 id="asks-title">{title}</h2>
    {hint && <p>{hint}</p>}
    <ul>{lines.map(line => <li key={line}><button type="button" className="ask" disabled={disabled} onClick={() => onAsk(line)}>{line}</button></li>)}</ul>
  </section>
}

// What people look up before they call. Everything here is what the receptionist would answer.
export default function Welcome({lang, guide, onAsk}: {lang: Lang, guide: Guide | null, onAsk: Ask}) {
  const t = T[lang]
  const today = todayIST()
  // General medicine first: it is where people go when they don't know where to go.
  const departments = [...guide?.departments ?? []].sort((a, b) => Number(b.code === 'general') - Number(a.code === 'general'))
  const when = (slot: string) => (slotDate(slot) === today ? (lang === 'hi' ? 'आज' : 'Today') : slotDay(slot, lang)) + ', ' + slotTime(slot, lang)
  return <>
    <Asks title={t.asksTitle} hint={t.asksHint} lines={t.asks} onAsk={onAsk}/>
    <div className="know">
      <div className="know-side">
        <section aria-labelledby="ready-title">
          <h2 id="ready-title">{t.readyTitle}</h2>
          <ul className="ready">{t.ready.map(line => <li key={line}><Icon name="check"/>{line}</li>)}</ul>
        </section>
        {guide && guide.facts.length > 0 && <section aria-labelledby="facts-title">
          <h2 id="facts-title">{t.factsTitle}</h2>
          <dl className="know-facts">{guide.facts.map(f => <div key={f.key}><dt>{f.title}</dt><dd>{f.text}</dd></div>)}</dl>
        </section>}
      </div>
      {departments.length > 0 && <section className="doctors" aria-labelledby="doctors-title">
        <h2 id="doctors-title">{t.doctorsTitle}</h2>
        <table>
          <thead><tr><th scope="col">{t.doctor}</th><th scope="col">{t.next}</th><td><span className="sr">{t.book}</span></td></tr></thead>
          {departments.map(d => <tbody key={d.name}>
            <tr className="dept"><th colSpan={3} scope="rowgroup">
              <b>{(d.code && PLAIN[lang][d.code]) || d.name}</b>
              <span>{[d.code && PLAIN[lang][d.code] && PLAIN[lang][d.code] !== d.name ? d.name : '', d.location].filter(Boolean).join(', ')}</span></th></tr>
            {d.doctors.map(doctor => <tr key={doctor.name}>
              <th scope="row">{doctor.name}</th>
              <td className="num">{doctor.next ? when(doctor.next) : t.full}</td>
              <td><button type="button" className="btn sm" aria-label={t.bookLabel(doctor.name)} onClick={() => onAsk(t.bookSay(doctor.name))}><Icon name="phone"/>{t.book}</button></td>
            </tr>)}
          </tbody>)}
        </table>
      </section>}
    </div>
  </>
}

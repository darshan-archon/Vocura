import {Icon} from '../ui/Icons'
import {T, type Lang} from './copy'

// Before the call: what this line can do, with something to say for each, and what to have ready. It answers the
// questions a first-time caller has, and gives way to the visit slip once the call starts.
export default function Prepare({lang, connected}: {lang: Lang, connected: boolean}) {
  const t = T[lang]
  return <section className="prepare" aria-labelledby="prepare-title">
    <h2 id="prepare-title">{t.canTitle}</h2>
    <ul className="can">
      {t.can.map(([icon, title, say], i) => <li key={title} className={['t-appts', 't-depts', 't-live', 't-calls'][i]}>
        <span className="can-icon" aria-hidden="true"><Icon name={icon}/></span>
        <div><b>{title}</b><q lang={lang}>{say}</q></div>
      </li>)}
    </ul>
    {connected && <p className="ready"><Icon name="info"/><span>{t.ready}</span></p>}
  </section>
}

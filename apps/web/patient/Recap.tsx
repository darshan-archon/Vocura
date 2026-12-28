import {useId, useState} from 'react'
import {Icon} from '../ui/Icons'
import Conversation, {type Line} from './Conversation'
import VisitSlip, {type Progress} from './VisitSlip'
import {T, type Lang} from './copy'
import {Mark, WhatsAppLink} from './account/WhatsApp'

export type CallRecap = {asked: string[], staff: 'spoke' | 'done' | 'asked' | null, unclear?: boolean, whatsapp?: string | null}

// The call that just ended, on the home page: what was agreed, what was asked and the words themselves. It says a visit
// was booked, moved or cancelled only from the hospital's own record of the call, never from the conversation.
export default function Recap({lang, progress, recap, lines, headline, helper, settled, onClear}: {
  lang: Lang, progress: Progress | null, recap: CallRecap | null, lines: Line[], headline: string, helper: string,
  settled: boolean, onClear: () => void,
}) {
  const t = T[lang].recap
  const [open, setOpen] = useState(false)
  const id = useId()
  const booking = progress?.booking
  const earlier = progress?.earlier ?? []
  const visit = Boolean(booking || earlier.length || progress?.change?.changedTo)
  const kept = booking && !booking.cancelled || earlier.length > 0
  const title = booking?.cancelled && !earlier.length ? t.cancelled : progress?.change?.changedTo ? t.moved : kept ? t.booked : t.done
  return <section className={'recap' + (visit ? ' has-visit' : '')} aria-labelledby={id}>
    <div className="recap-text">
      <p className="headline">{headline}{helper && <span className="helper"> {helper}</span>}</p>
      <h2 id={id} tabIndex={-1}>{title}</h2>
      {!visit && settled && <p>{!progress || recap?.unclear ? t.unclear : t.none}</p>}
      {recap && recap.asked.length > 0 && <div className="recap-asked"><span>{t.asked}</span><ul>{recap.asked.map(a => <li key={a}>{a}</li>)}</ul></div>}
      {(recap?.staff === 'asked' || recap?.staff === 'spoke') && <p className="recap-staff"><Icon name="person"/>{recap.staff === 'asked' ? t.staffAsked : t.staffSpoke}</p>}
      {recap?.whatsapp && <p className="recap-staff"><Mark/>{t.whatsapp.replace('{n}', recap.whatsapp)}</p>}
      <div className="recap-actions">
        {kept && <WhatsAppLink lang={lang}/>}
        {lines.length > 0 && <button type="button" className="btn" aria-expanded={open} onClick={() => setOpen(!open)}><Icon name="text"/>{t.read}</button>}
        <button type="button" className="btn quiet" onClick={onClear}><Icon name="x"/>{t.hide}</button>
      </div>
      <small>{t.clears}</small>
    </div>
    {visit && <VisitSlip lang={lang} active={false} progress={progress} staff=""/>}
    {open && <Conversation lines={lines} lang={lang}/>}
  </section>
}

import React from 'react'
import {Icon} from '../ui/Icons'
import {SLIP, type Lang} from './copy'
import {slotDay, slotTime} from '../lib/time'

export type Progress = {
  clinic: string | null
  intake: {stage: string, name: string | null, visitType: string | null, arrivalSupport: boolean | null, draft: string} | null
  offer: string | null
  booking: {reference: string, slot: string | null, cancelled: boolean, visitType: string | null, clinic: string | null, patient: number | null} | null
  change: {reference: string, proposed: string | null, changedTo: string | null} | null
}
export type Prefs = {alias?: string, reason?: string, clinic?: string, preferred_date?: string, period?: string}

type Props = {
  lang: Lang, active: boolean, progress: Progress | null, prefs: Prefs | null, staff: string,
  clinics: {id: string, label: string}[], form: React.Ref<HTMLFormElement>,
}

function When({value, lang, big}: {value: string, lang: Lang, big?: boolean}) {
  return <span className={'when' + (big ? ' big' : '')}><b className="num">{slotTime(value, lang)}</b><span>{slotDay(value, lang)}</span></span>
}

// The patient's visit slip. Before a call it holds the optional preferences (the same fields the API's call intake
// takes). During and after a call it shows only what the receptionist has said on this call, from the API's progress
// report: clinic, registration answers, a time on offer, and the booking with its reference.
export default function VisitSlip({lang, active, progress, prefs, staff, clinics, form}: Props) {
  const t = SLIP[lang]
  const booking = progress?.booking
  const booked = booking && !booking.cancelled && booking.slot
  const status = booking ? (booking.cancelled ? t.cancelled : t.booked) : active ? t.onCall : progress ? t.ended : t.draft
  const tone = booking ? (booking.cancelled ? 'alert' : 'live') : active ? 'ai' : ''
  const clinicLabel = (id?: string) => clinics.find(c => c.id === id)?.label
  const name = progress?.intake?.name || prefs?.alias
  const visit = booking?.visitType || (progress?.intake?.visitType && t.visitTypes[progress.intake.visitType]) || prefs?.reason
  const editing = !active && !progress

  return <section className={'slip' + (booked ? ' is-booked' : booking?.cancelled ? ' is-cancelled' : '')} aria-labelledby="slip-title">
    <div className="slip-perf" aria-hidden="true"></div>
    <header className="slip-head">
      <h2 id="slip-title">{t.title}</h2>
      <span className={'tag ' + tone} role="status">{status}</span>
    </header>

    {editing ? <form ref={form} className="slip-form" onSubmit={e => e.preventDefault()}>
      <p className="slip-hint">{t.prefsHint}</p>
      <fieldset className="pick">
        <legend>{t.clinic}</legend>
        <div className="pick-tiles">
          {(clinics.length ? clinics : [{id: 'general', label: 'General medicine · Dr Rao'}, {id: 'eye', label: 'Eye clinic · Dr Shah'}]).map((c, i) => {
            const [dept, doctor] = c.label.split(' · ')
            return <label key={c.id} className="tile">
              <input type="radio" name="clinic" value={c.id} defaultChecked={i === 0}/>
              <Icon name={c.id === 'eye' ? 'eye' : 'stetho'}/>
              <span><b>{dept}</b>{doctor && <small>{doctor}</small>}</span>
            </label>
          })}
        </div>
      </fieldset>
      <fieldset className="pick">
        <legend>{t.time}</legend>
        <div className="chips">
          {([['any', t.any], ['morning', t.morning], ['afternoon', t.afternoon]] as const).map(([value, label]) =>
            <label key={value} className="chip"><input type="radio" name="period" value={value} defaultChecked={value === 'any'}/>{label}</label>)}
        </div>
      </fieldset>
      <details className="more">
        <summary><Icon name="plus"/>{t.more}</summary>
        <div className="more-body">
          <label className="field"><span>{t.name}</span><input name="alias" maxLength={80} placeholder={t.namePh} autoComplete="off"/></label>
          <div className="pair">
            <label className="field"><span>{t.visit}</span><select name="reason" defaultValue=""><option value="">{t.select}</option><option value="New visit">{t.newVisit}</option><option value="Follow-up">{t.followUp}</option></select></label>
            <label className="field"><span>{t.day}</span><input type="date" name="preferred_date"/></label>
          </div>
        </div>
      </details>
    </form> : <dl className="slip-rows">
      <div><dt>{t.clinic}</dt><dd>{booking?.clinic || progress?.clinic || clinicLabel(prefs?.clinic) || '—'}</dd></div>
      {name && <div><dt>{t.name}</dt><dd>{name}</dd></div>}
      {visit && <div><dt>{t.visit}</dt><dd>{visit}</dd></div>}
      {progress?.intake && progress.intake.stage !== 'complete' && <div><dt>{t.draftRef}</dt><dd><span className="ref">{progress.intake.draft}</span> <small>{t.stages[progress.intake.stage]}</small></dd></div>}
      {progress?.intake?.arrivalSupport != null && <div><dt>{t.arrival}</dt><dd>{progress.intake.arrivalSupport ? t.yes : t.no}</dd></div>}
      {progress?.offer && !booking && <div className="slip-offer"><dt>{t.offered}</dt><dd><When value={progress.offer} lang={lang} big/><small>{t.offeredHint}</small></dd></div>}
      {progress?.change?.proposed && !progress.change.changedTo && <div className="slip-offer"><dt>{t.proposed}</dt><dd><When value={progress.change.proposed} lang={lang} big/><small>{t.offeredHint}</small></dd></div>}
      {booked && <div className="slip-appt"><dt>{t.appointment}</dt><dd><When value={booking.slot!} lang={lang} big/></dd></div>}
      {progress?.change?.changedTo && <div className="slip-appt"><dt>{t.change}</dt><dd><When value={progress.change.changedTo} lang={lang} big/></dd></div>}
      {(booking || progress?.change) && <div><dt>{t.reference}</dt><dd className="ref big">{booking?.reference ?? progress?.change?.reference}</dd></div>}
      {booking?.patient && <div><dt>{t.patient}</dt><dd className="ref">{booking.patient}</dd></div>}
      {staff && <div className="slip-staff"><dt>{t.staff}</dt><dd><Icon name="person"/>{staff}</dd></div>}
      {!active && !booking && !progress?.change && <div className="slip-empty"><dd>{lang === 'hi' ? 'इस कॉल पर कोई बुकिंग नहीं हुई।' : 'No booking was made on this call.'}</dd></div>}
    </dl>}

    {booking && <div className={'stamp' + (booking.cancelled ? ' void' : '')} aria-hidden="true"><span>{booking.cancelled ? t.stampCancel : t.stampOk}</span><small className="num">{booking.reference}</small></div>}
    {booked && <p className="slip-keep"><Icon name="flag"/>{t.keep}</p>}
  </section>
}

import React from 'react'
import {Icon} from '../ui/Icons'
import {SLIP, WAITLIST, type Lang} from './copy'
import type {Times} from './FreeTimes'
import {slotDay, slotTime} from '../lib/time'

export type Progress = {
  clinic: string | null
  intake: {stage: string, name: string | null, visitType: string | null, arrivalSupport: boolean | null, draft: string} | null
  offer: string | null
  booking: {reference: string, slot: string | null, cancelled: boolean, visitType: string | null, clinic: string | null, patient: number | null, place?: string | null, name?: string | null} | null
  // Other visits booked on the same call, oldest first. While the next one is being arranged, booking is null.
  earlier?: {reference: string, slot: string | null, clinic: string | null, name: string | null}[]
  change: {reference: string, proposed: string | null, changedTo: string | null} | null
  selection?: {kind: "department" | "doctor", names: string[], labels?: string[]} | null
  times?: Times | null
  waiting?: {day: string, status: 'waiting' | 'moved' | 'ended' | 'expired', movedTo: string | null} | null
}

type Props = {lang: Lang, active: boolean, progress: Progress | null, staff: string}

function When({value, lang, big}: {value: string, lang: Lang, big?: boolean}) {
  return <span className={'when' + (big ? ' big' : '')}><b className="num">{slotTime(value, lang)}</b><span>{slotDay(value, lang)}</span></span>
}

// The patient's visit slip: only what the receptionist has said on this call, from the API's progress report (clinic,
// registration answers, a time on offer, the booking with its reference). Nothing agreed yet, nothing shown.
export default function VisitSlip({lang, active, progress, staff}: Props) {
  const t = SLIP[lang]
  const booking = progress?.booking
  const booked = booking && !booking.cancelled && booking.slot
  const status = booking ? (booking.cancelled ? t.cancelled : t.booked) : active ? t.onCall : progress ? t.ended : t.draft
  const tone = booking ? (booking.cancelled ? 'alert' : 'live') : active ? 'ai' : ''
  const name = booking?.name || progress?.intake?.name
  const visit = booking?.visitType || (progress?.intake?.visitType && t.visitTypes[progress.intake.visitType])
  // A new call carries a default clinic before the caller has asked for anything: show a clinic only once a time is
  // on offer or booked, so the slip never names a doctor nobody chose.
  const clinic = booking?.clinic || (progress?.offer || progress?.change ? progress?.clinic : null)
  const earlier = progress?.earlier ?? []
  const facts = Boolean(earlier.length || clinic || name || visit || progress?.intake || progress?.offer || progress?.change || booking || progress?.waiting || staff)
  if (!facts) return null

  return <section className={'slip' + (booked ? ' is-booked' : booking?.cancelled ? ' is-cancelled' : '')} aria-labelledby="slip-title">
    <header className="slip-head">
      <h2 id="slip-title">{t.title}</h2>
      <span className={'tag ' + tone} role="status">{status}</span>
    </header>

    <dl className="slip-rows">
      {clinic && <div><dt>{t.clinic}</dt><dd>{clinic.split(' · ').at(-1)}{clinic.includes(' · ') && <small>{[clinic.split(' · ')[0], booking?.place].filter(Boolean).join(', ')}</small>}</dd></div>}
      {name && <div><dt>{t.name}</dt><dd>{name}</dd></div>}
      {visit && <div><dt>{t.visit}</dt><dd>{visit}</dd></div>}
      {progress?.intake && progress.intake.stage !== 'complete' && <div><dt>{t.draftRef}</dt><dd><span className="ref">{progress.intake.draft}</span> <small>{t.stages[progress.intake.stage]}</small></dd></div>}
      {progress?.intake?.arrivalSupport != null && <div><dt>{t.arrival}</dt><dd>{progress.intake.arrivalSupport ? t.yes : t.no}</dd></div>}
      {active && progress?.offer && !booking && <div className="slip-offer"><dt>{t.offered}</dt><dd><When value={progress.offer} lang={lang} big/><small>{t.offeredHint}</small></dd></div>}
      {active && progress?.change?.proposed && !progress.change.changedTo && <div className="slip-offer"><dt>{t.proposed}</dt><dd><When value={progress.change.proposed} lang={lang} big/><small>{t.offeredHint}</small></dd></div>}
      {booked && <div className="slip-appt"><dt>{t.appointment}</dt><dd><When value={booking.slot!} lang={lang} big/></dd></div>}
      {progress?.change?.changedTo && <div className="slip-appt"><dt>{t.change}</dt><dd><When value={progress.change.changedTo} lang={lang} big/></dd></div>}
      {progress?.waiting && <div className={'slip-wait is-' + progress.waiting.status}><dt>{WAITLIST[lang].label}</dt><dd>{
        progress.waiting.status === 'waiting' ? WAITLIST[lang].waiting(slotDay(progress.waiting.day + 'T00:00', lang)) : WAITLIST[lang][progress.waiting.status]}</dd></div>}
      {(booking || progress?.change) && <div><dt>{t.reference}</dt><dd className="ref big">{booking?.reference ?? progress?.change?.reference}</dd></div>}
      {booking?.patient && <div><dt>{t.patient}</dt><dd className="ref">{booking.patient}</dd></div>}
      {staff && <div className="slip-staff"><dt>{t.staff}</dt><dd><Icon name="person"/>{staff}</dd></div>}
      {!active && !booking && !earlier.length && !progress?.change && <div className="slip-empty"><dd>{lang === 'hi' ? 'बुकिंग की पुष्टि यहाँ उपलब्ध नहीं है। दोबारा बुक करने से पहले स्टाफ से पूछें।' : 'No booking confirmation here. Check with staff before booking again.'}</dd></div>}
    </dl>

    {earlier.length > 0 && <div className="slip-earlier">
      <h3>{booking ? t.alsoBooked : t.alreadyBooked}</h3>
      <ul>{earlier.map(visit => <li key={visit.reference}>
        <span>{visit.name}</span>
        <div><b>{visit.clinic?.split(' · ').at(-1)}</b>{visit.slot && <span>{slotDay(visit.slot, lang)}, {slotTime(visit.slot, lang)}</span>}
          <span className="ref">{visit.reference}</span></div>
      </li>)}</ul>
    </div>}

    {(booked || earlier.length > 0) && <p className="slip-keep"><Icon name="flag"/>{earlier.length > (booking ? 0 : 1) ? t.keepAll : t.keep}</p>}
  </section>
}

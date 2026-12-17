import React from 'react'
import {Icon} from '../ui/Icons'
import {TIMES, type Lang} from './copy'
import {slotDate, slotDay, slotTime} from '../lib/time'

export type Times = {
  department: string, doctor: string, location: string | null, day: string | null, full: boolean,
  slots: string[], offer: string | null, options: string[], waitingFor: string | null,
}

// The free times the caller is choosing from, shown while the receptionist offers them: the same public facts the
// hospital's own booking page shows (doctor, department, times), never anything about other patients.
export default function FreeTimes({times, lang}: {times: Times, lang: Lang}) {
  const t = TIMES[lang]
  const days = [...new Set(times.slots.map(slotDate))]
  const wanted = times.day ? slotDay(times.day + 'T00:00', lang) : ''
  return <section className="times" aria-labelledby="times-title">
    <header className="times-head">
      <h2 id="times-title"><Icon name="cal"/>{t.title}</h2>
      <p>{times.doctor} · {times.department}{times.location ? ' · ' + times.location : ''}</p>
    </header>
    {times.full && <p className="times-full" role="status"><Icon name="clock"/>{t.full(wanted)}</p>}
    {times.slots.length ? <div className="times-days">
      {days.map(day => <div className="times-day" key={day}>
        <h3>{slotDay(day + 'T00:00', lang)}</h3>
        <ul>{times.slots.filter(s => slotDate(s) === day).map(slot => {
          const option = times.options.indexOf(slot)
          const offered = slot === times.offer
          return <li key={slot} className={offered ? 'on' : option >= 0 ? 'opt' : ''}>
            <b className="num">{slotTime(slot, lang)}</b>
            {offered ? <small>{t.onOffer}</small> : option >= 0 ? <small>{t.option(option)}</small> : null}
          </li>
        })}</ul>
      </div>)}
    </div> : <p className="times-none">{t.none}</p>}
    {times.slots.length > 0 && <p className="times-hint"><Icon name="info"/>{times.offer ? (times.options.length > 1 ? t.hint : t.hintOne) : t.browse}</p>}
  </section>
}

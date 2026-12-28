import React from 'react'
import {Icon} from '../ui/Icons'
import {TIMES, type Lang} from './copy'
import {slotDate, slotDay, slotSaid, slotTime} from '../lib/time'

export type Times = {
  department: string, doctor: string, location: string | null, day: string | null, full: boolean,
  slots: string[], offer: string | null, options: string[], noted?: string | null, waitingFor: string | null,
}

// The free times the caller is choosing from, shown while the receptionist offers them: the same public facts the
// hospital's own booking page shows (doctor, department, times), never anything about other patients.
// Without onPick, reception cannot take a tap, so the times are plain text to read and say.
// Pressing a time says it to the receptionist. It never books: the receptionist still asks, and the caller still says yes.
export default function FreeTimes({times, lang, onPick, disabled}: {times: Times, lang: Lang, onPick?: (text: string) => void, disabled?: boolean}) {
  const t = TIMES[lang]
  const [expanded, setExpanded] = React.useState(false)
  // The time the caller picked while reception still takes their details: marked here until reception offers it.
  const noted = times.offer ? null : times.noted ?? null
  const first = times.slots.slice(0, 3)
  const main = times.options.length ? times.options : noted && !first.includes(noted) ? [...first.slice(0, 2), noted] : first
  const visible = expanded ? times.slots : main
  const days = [...new Set(visible.map(slotDate))]
  const wanted = times.day ? slotDay(times.day + 'T00:00', lang) : ''
  return <section className="times" aria-labelledby="times-title">
    <header className="times-head">
      <h2 id="times-title"><Icon name="cal"/>{t.title}</h2>
      <p>{[times.doctor, times.department, times.location].filter(Boolean).join(', ')}</p>
    </header>
    {times.full && <p className="times-full" role="status"><Icon name="clock"/>{t.full(wanted)}</p>}
    {times.slots.length ? <div className="times-days">
      {days.map(day => <div className="times-day" key={day}>
        <h3>{slotDay(day + 'T00:00', lang)}</h3>
        <ul>{visible.filter(s => slotDate(s) === day).map(slot => {
          const option = times.options.indexOf(slot)
          const offered = slot === times.offer
          const picked = slot === noted
          const look = offered || picked ? 'on' : option >= 0 ? 'opt' : ''
          const words = <><b className="num">{slotTime(slot, lang)}</b>{offered ? <small>{t.onOffer}</small> : picked && <small>{t.picked}</small>}</>
          return <li key={slot}>{onPick
            ? <button type="button" className={look} aria-pressed={picked || undefined} disabled={disabled || picked} onClick={() => onPick(slotSaid(slot, lang))}>{words}</button>
            : <span className={'slot ' + look}>{words}</span>}</li>
        })}</ul>
      </div>)}
    </div> : <p className="times-none">{t.none}</p>}
    {times.slots.length > main.length && <button type="button" className="btn sm more-times"
      aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
      {expanded ? (lang === 'hi' ? 'कम दिखाएँ' : 'Show fewer') :
        (lang === 'hi' ? 'और समय देखें' : 'More times') + ' (+' + (times.slots.length - main.length) + ')'}
    </button>}
    {times.slots.length > 0 && <p className="times-hint"><Icon name="info"/>{times.offer ? (times.options.length > 1 ? (onPick ? t.hint : t.hintSay) : t.hintOne) : noted ? t.noted : onPick ? t.browse : t.browseSay}</p>}
  </section>
}

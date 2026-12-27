import {useRef,useState} from 'react'
import type {Progress} from './VisitSlip'
import {Icon} from '../ui/Icons'
import {slotTime,slotDay} from '../lib/time'

// Only the current call's authorized progress. Never use email as a record lookup.
export function VisitUpdates({progress,hi}:{progress:Progress,hi:boolean}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [seen,setSeen]=useState<string[]>([])
  const lang=hi?'hi':'en'
  const rows=[]
  const moved=progress.change?.changedTo
  if(progress.booking?.cancelled)rows.push([hi?'अपॉइंटमेंट रद्द':'Appointment cancelled',progress.booking.slot])
  else if(moved)rows.push([hi?'समय बदला गया':'Appointment moved',moved])
  else if(progress.booking?.slot)rows.push([hi?'अपॉइंटमेंट बुक हुआ':'Appointment booked',progress.booking.slot])
  if(!progress.booking?.cancelled && progress.waiting?.status==='moved'&&progress.waiting.movedTo && progress.waiting.movedTo!==moved)
    rows.push([hi?'पहले का समय मिला':'Earlier slot confirmed',progress.waiting.movedTo])
  if(!rows.length)return null
  const ids=rows.map(row=>row.join('|'))
  const unread=ids.filter(id=>!seen.includes(id)).length
  const title=hi?'इस कॉल के अपडेट':'Visit updates'
  return <>
    <button className="v4-entry" onClick={()=>dialog.current?.showModal()} aria-label={title+' · '+unread+(hi?' नए':' unread')}>
      <Icon name="bell"/>{unread>0&&<b>{unread}</b>}
    </button>
    <dialog className="v4-panel" ref={dialog} aria-label={title}>
      <div className="v4-head"><h2>{title}</h2><button aria-label={hi?'बंद करें':'Close'} onClick={()=>dialog.current?.close()}>×</button></div>
      <p>{hi?'इस कॉल में पुष्टि किए गए बदलाव':'Confirmed changes from this call'}</p>
      {rows.map(([label,slot],index)=><article key={ids[index]}>
        <strong>{label}</strong>
        {seen.includes(ids[index])?<span>{hi?'पढ़ लिया':'Read'}</span>:
          <button className="btn" onClick={()=>setSeen(old=>[...old,ids[index]])}>{hi?'पढ़ लिया':'Mark read'}</button>}{slot&&<time>{slotDay(slot,lang)} · {slotTime(slot,lang)}</time>}
      </article>)}
      {!!unread&&<button className="btn" onClick={()=>setSeen(ids)}>{hi?'सभी पढ़े गए':'Mark all as read'}</button>}
    </dialog>
  </>
}

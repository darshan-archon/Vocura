import React, {useEffect, useRef, useState} from 'react'
import {createPortal} from 'react-dom'
import {PatientShell} from './Shell'
import {Icon} from './Icons'
import VoiceOrb from './VoiceOrb'
import LanguagePill from './LanguagePill'
import PatientRegistry from './PatientRegistry'
import {orbText, staffChipText, identityChipText, recordChipText, STAFF_ON, STAFF_WAIT, STATUS_HI, SCREEN_TEXT, type OrbState} from './orbState'

export type PatientScreenProps = {
  hindi: boolean, language: string, onLanguage: (value: string) => void,
  active: boolean, orb: OrbState, failed: boolean, status: string, getLevel: () => number,
  observed: boolean, transfer: string, identityMode: 'lookup' | 'register' | null,
  caption: string, history: Record<string, string>,
  clinics: {id: string, label: string}[], intakeForm: React.Ref<HTMLFormElement>,
  callAccess: {call: string, secret: string} | null,
  onStart: () => void, onEnd: () => void,
  mic?: React.ReactNode,   // the call bar's microphone selector and meter, present while connected
}

// Presentation of the patient voice screen. All call logic stays in Patient (app.tsx); this only renders its state.
export default function PatientScreen(p: PatientScreenProps) {
  const lang = p.hindi ? 'hi' : 'en'
  const t = SCREEN_TEXT[lang]
  const orbCopy = orbText(lang, p.orb, p.transfer, p.failed)
  const [slot, setSlot] = useState<HTMLElement | null>(null)
  useEffect(() => setSlot(document.getElementById('p-top-actions')), [])
  const [sheet, setSheet] = useState(false)
  const opener = useRef<HTMLElement | null>(null)
  const closeButton = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!sheet) return
    closeButton.current?.focus()
    // Escape closes the sheet, but not a native select that is open inside it.
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && !(e.target instanceof HTMLSelectElement)) setSheet(false) }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      if (opener.current?.isConnected) opener.current.focus()
    }
  }, [sheet])
  function openSheet(e: React.MouseEvent<HTMLElement>) { opener.current = e.currentTarget; setSheet(true) }
  const lines = Object.entries(p.history)
  const staffTone = STAFF_ON.has(p.transfer) ? ' ok' : STAFF_WAIT.has(p.transfer) ? ' wait' : ''
  const idleOrEnded = p.orb === 'idle' || p.orb === 'ended'
  return <PatientShell lang={lang}>
    {slot && createPortal(<div style={{display: 'contents'}} inert={sheet}><LanguagePill value={p.language} disabled={p.active} onChange={p.onLanguage}/></div>, slot)}
    <section className={'p-stage' + (idleOrEnded ? '' : ' incall')} aria-label={t.stage} inert={sheet}>
      <h1 className="p-head">{t.head}</h1>
      <p className="p-sub">{t.sub}</p>
      <VoiceOrb state={p.orb} getLevel={p.getLevel} onActivate={() => { if (!p.active) p.onStart() }}/>
      <div className="orb-state" role="status" aria-live="polite">{orbCopy.label}</div>
      <p className="orb-hint">{orbCopy.hint}</p>
      {p.failed && <p className="p-error" role="alert"><Icon name="alert"/>{p.hindi ? STATUS_HI[p.status] ?? p.status : p.status}</p>}
      {p.active && p.observed && <div className="observer" role="status"><Icon name="ear"/><span>{t.observer}</span></div>}
      <div className="chips" role="group" aria-label={p.hindi ? 'कॉल की प्रगति' : 'Call progress'}>
        <div className={'chip' + (p.identityMode ? ' wait' : '')}><span className="dot"><Icon name="shield"/></span><span>{t.cId} <small>{identityChipText(lang, p.identityMode)}</small></span></div>
        <div className="chip"><span className="dot"><Icon name="file"/></span><span>{t.cReg} <small>{recordChipText(lang, p.identityMode)}</small></span></div>
        <div className={'chip' + staffTone}><span className="dot"><Icon name="person"/></span><span>{t.cStaff} <small aria-live="polite">{staffChipText(lang, p.active, p.transfer)}</small></span></div>
      </div>
      {p.caption && <div className="caption">
        <div className="who">{t.live}</div>
        <blockquote aria-live="polite">{p.caption}</blockquote>
        <button type="button" className="more" onClick={openSheet}>{t.full}</button>
      </div>}
      {!p.active && <>
        <div className="say"><span>{t.say1a} <q>{t.say1}</q></span><span><q>{t.say2}</q></span><span><q>{t.say3}</q></span></div>
        <p className="p-help">{t.help}</p></>}
    </section>
    <aside className="side" inert={sheet}>
      <form ref={p.intakeForm} onSubmit={e => e.preventDefault()}><details className="card"><summary>{t.before}</summary><p>{t.beforeP}</p>
      <fieldset disabled={p.active}><label className="field">Synthetic name <input name="alias" maxLength={80}/></label>
      <label className="field">Visit type <select name="reason"><option value="">Select</option><option>New visit</option><option>Follow-up</option></select></label>
      <label className="field">Clinic and doctor <select name="clinic" defaultValue="general">{p.clinics.length ? p.clinics.map(c => <option key={c.id} value={c.id}>{c.label}</option>) : <option value="general">General medicine</option>}</select></label>
      <label className="field">Preferred date <input type="date" name="preferred_date"/></label>
      <label className="field">Time of day <select name="period"><option value="any">Any time</option><option value="morning">Morning</option><option value="afternoon">Afternoon</option></select></label></fieldset></details></form>
      <PatientRegistry callAccess={p.callAccess} voiceMode={p.identityMode}/>
      <p className="consent">{t.consent}</p>
    </aside>
    <div className={'callbar' + (p.mic ? ' with-mic' : '')} role="group" aria-label={t.controls} inert={sheet}>
      {p.mic}
      <button className={'btn call-main ' + (p.active ? 'btn-danger' : 'btn-primary')} onClick={p.active ? p.onEnd : p.onStart}><Icon name={p.active ? 'end' : 'phone'}/><span>{p.active ? t.end : t.start}</span></button>
      {lines.length > 0 && <button type="button" className="icon-btn" aria-label={t.txBtn} onClick={openSheet}><Icon name="text"/></button>}
    </div>
    <div className={'sheet' + (sheet ? ' open' : '')} role="dialog" aria-modal="true" aria-label={t.tx} aria-hidden={!sheet}>
      <h2><span>{t.tx}</span><button type="button" ref={closeButton} className="icon-btn" aria-label={t.close} onClick={() => setSheet(false)}><Icon name="x"/></button></h2>
      {lines.length ? lines.map(([id, line]) => <p className="line" key={id}>{line}</p>) : <p className="empty">{t.none}</p>}
    </div>
  </PatientShell>
}

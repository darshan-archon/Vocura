import {FormEvent, useRef, useState} from 'react'
import {Icon} from '../../ui/Icons'
import {todayIST} from '../../lib/time'
import type {Lang} from '../copy'
import {Failed, type Send} from './api'
import {A} from './copy'

// Once per account: which patient is this? The same two details the receptionist asks for, then a code to their phone.
// `open` is the same form for somebody who is not signed in at all: these two details are then the sign-in.
export function LinkRecord({send, lang, demo, onLinked, onAsk, open}: {send: Send, lang: Lang, demo: boolean, onLinked: () => void, onAsk?: (text: string) => void, open?: boolean}) {
  const t = A[lang]
  const [phone, setPhone] = useState('')
  const [born, setBorn] = useState('')
  const [code, setCode] = useState('')
  const [step, setStep] = useState<'details' | 'code'>('details')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const form = useRef<HTMLFormElement>(null)
  async function submit(event: FormEvent) {
    event.preventDefault()
    const digits = phone.replace(/\D/g, '').replace(/^(0|91)(?=\d{10}$)/, '')
    if (step === 'details' && digits.length !== 10) { setProblem(t.badPhone); form.current?.querySelector('input')?.focus(); return }
    if (step === 'details' && !born) { setProblem(t.badBorn); form.current?.querySelectorAll('input')[1]?.focus(); return }
    setBusy(true); setProblem('')
    try {
      const {state} = step === 'details'
        ? await send<{state: string}>('record', 'POST', {phone: digits, date_of_birth: born, language: lang})
        : await send<{state: string}>('record/code', 'POST', {code})
      if (state === 'linked') { onLinked(); return }
      if (state === 'code') { setStep('code'); setCode('') }
      else if (state === 'expired') { setStep('details'); setProblem(t.expired) }
      else setProblem(state === 'wrong' ? t.wrong : t.noMatch)
    } catch (error) {
      const status = error instanceof Failed ? error.status : 0
      setProblem(status === 429 ? t.many : status === 422 ? t.badPhone : status === 401 ? t.failed : t.loadFailed)
    } finally { setBusy(false) }
  }
  return <>
    <form ref={form} className="ac-link-form" onSubmit={event => void submit(event)} noValidate>
      {(!open || step === 'code') && <div className="ac-link-head"><h3>{step === 'code' ? t.code : t.link}</h3><p>{step === 'code' ? t.codeText : t.linkText}</p></div>}
      {step === 'details' ? <>
        <label className="field"><span>{t.phone}</span>
          <input type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={16} placeholder={t.phoneHint} value={phone} onChange={e => setPhone(e.target.value)}/></label>
        <label className="field"><span>{t.born}</span>
          <input type="date" autoComplete="bday" min="1900-01-01" max={todayIST()} value={born} onChange={e => setBorn(e.target.value)}/></label>
      </> : <label className="field"><span>{t.code}</span>
        <input className="code-input" autoFocus inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ''))}/></label>}
      {problem && <p className="notice bad" role="alert"><Icon name="alert"/>{problem}</p>}
      <button className="btn primary" disabled={busy || (step === 'code' && code.length !== 6)}>{busy ? t.finding : step === 'code' ? t.confirm : t.find}</button>
      {step === 'code' && <button type="button" className="ac-link" onClick={() => { setStep('details'); setProblem('') }}>{t.back}</button>}
      {demo && !open && step === 'details' && <p className="ac-small">{t.demo}</p>}
    </form>
    {onAsk && <div className="ac-new"><div><b>{t.newHere}</b><p>{t.newHereText}</p></div>
      <button type="button" className="btn sm" onClick={() => onAsk('')}><Icon name="phone"/>{t.call}</button></div>}
  </>
}

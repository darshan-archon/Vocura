import {useEffect, useState} from 'react'
import type {Lang} from '../copy'
import {accountConfig} from './api'
import {A} from './copy'

export const Mark = () => <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round">
  <path d="M3.500 20.500l1.200-4.300A8.600 8.600 0 1 1 8 19.400z"/><path d="M9 8.200c-.8 1.400.2 3.300 1.600 4.700s3.300 2.400 4.700 1.600c.6-.4.6-1.200.1-1.600l-1-.7c-.5-.3-.9-.1-1.300.4-1-.4-1.800-1.200-2.200-2.200.5-.4.7-.8.4-1.300l-.7-1c-.4-.5-1.200-.5-1.600.1z" fill="currentColor" stroke="none"/></svg>

const link = (number: string, lang: Lang) => `https://wa.me/${number}?text=${encodeURIComponent(A[lang].whatsappHi)}`

// The patient writes first; that is what lets the hospital answer there (services/api/whatsapp.py).
export function WhatsApp({number, lang}: {number: string, lang: Lang}) {
  const t = A[lang]
  return <section className="ac-alerts ac-whatsapp">
    <span className="ac-icon"><Mark/></span>
    <div><b>{t.whatsapp}</b><p>{t.whatsappText}</p></div>
    <a className="btn sm" href={link(number, lang)} target="_blank" rel="noopener noreferrer">{t.whatsappOpen}</a>
  </section>
}

// After a call that booked something. Shows nothing where WhatsApp is not set up.
export function WhatsAppLink({lang}: {lang: Lang}) {
  const [number, setNumber] = useState<string | null>(null)
  useEffect(() => { void accountConfig().then(found => setNumber(found.whatsapp)).catch(() => {}) }, [])
  return number ? <a className="btn ac-whatsapp-link" href={link(number, lang)} target="_blank" rel="noopener noreferrer"><Mark/>{A[lang].whatsapp}</a> : null
}

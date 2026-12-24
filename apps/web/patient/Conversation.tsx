import {useEffect, useRef} from 'react'
import {T, type Lang} from './copy'

export type Line = {id: string, text: string, who: string}

export const script = (text: string) => /[ऀ-ॿ]/.test(text) ? 'hi' : 'en'

// The call in writing, as it happens: the caller on the right, the hospital on the left. For anyone who hears badly, has
// a bad line, or wants to check a time that was just said. `live` is a sentence still being spoken.
export default function Conversation({lines, live, lang}: {lines: Line[], live?: {text: string, who: string} | null, lang: Lang}) {
  const t = T[lang]
  const box = useRef<HTMLOListElement>(null)
  const pinned = useRef(true)
  useEffect(() => {
    const el = box.current
    if (el && pinned.current) el.scrollTop = el.scrollHeight
  }, [lines.length, live?.text])
  const name = (who: string) => who === 'you' ? t.you : who === 'staff' ? t.person : t.reception
  if (!lines.length && !live) return <p className="talk-empty">{t.noTranscript}</p>
  return <ol ref={box} className="talk" tabIndex={0} role="log" aria-label={t.conversation}
    onScroll={e => { const el = e.currentTarget; pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60 }}>
    {lines.map((line, i) => <li key={line.id} className={'said w-' + line.who} lang={script(line.text)}>
      {lines[i - 1]?.who !== line.who && <b lang={lang}>{name(line.who)}</b>}<p>{line.text}</p></li>)}
    {live && <li className={'said now w-' + live.who} lang={script(live.text)} aria-hidden="true">
      {lines[lines.length - 1]?.who !== live.who && <b lang={lang}>{name(live.who)}</b>}<p>{live.text}</p></li>}
  </ol>
}

import {useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref} from 'react'
import {createPortal} from 'react-dom'
import type {SupabaseClient} from '@supabase/supabase-js'
import {Icon} from '../ui/Icons'
import type {Lang} from './copy'
import {accountConfig, Failed, phoneSender, phoneSession, sender, type Config, type RecordAnswer} from './account/api'
import {A} from './account/copy'
import {LinkRecord} from './account/LinkRecord'
import {Notices, silence} from './account/Notices'
import {Details, Visits} from './account/Visits'
import {WhatsApp} from './account/WhatsApp'

type Me = {email: string | null, name: string | null, picture: string | null}
const PHONE_USER: Me = {email: null, name: null, picture: null}
// Available to the start button only while this account panel is mounted.
export type ReceptionAccount = {token?: string, signOut?: () => Promise<boolean>}
// Until the hospital has answered, the page is laid out as it nearly always is, so that nothing moves under a finger.
const USUAL: Config = {google: null, phone: true, demo: false, whatsapp: null}

const GoogleMark = () => <svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
  <path fill="#EA4335" d="M24 9.500c3.540 0 6.710 1.220 9.210 3.600l6.850-6.850C35.900 2.380 30.470 0 24 0 14.620 0 6.510 5.380 2.560 13.220l7.980 6.190C12.430 13.720 17.740 9.500 24 9.500z"/>
  <path fill="#4285F4" d="M46.980 24.550c0-1.570-.15-3.090-.38-4.550H24v9.020h12.940c-.58 2.960-2.260 5.480-4.780 7.180l7.730 6c4.510-4.180 7.090-10.360 7.090-17.650z"/>
  <path fill="#FBBC05" d="M10.530 28.590c-.48-1.450-.76-2.990-.76-4.590s.27-3.140.76-4.590l-7.980-6.190C.92 16.460 0 20.120 0 24c0 3.880.92 7.540 2.560 10.780l7.970-6.190z"/>
  <path fill="#34A853" d="M24 48c6.480 0 11.930-2.130 15.890-5.810l-7.730-6c-2.150 1.450-4.920 2.300-8.160 2.300-6.260 0-11.570-4.220-13.470-9.910l-7.980 6.190C6.510 42.620 14.620 48 24 48z"/></svg>

// The Google picture, or the first letter when there is none or it does not load.
function Face({picture, name, size}: {picture: string | null, name: string, size: number}) {
  const [broken, setBroken] = useState(false)
  useEffect(() => setBroken(false), [picture])
  return <span className="ac-face" style={{width: size, height: size, fontSize: size * 0.44}}>
    {picture && !broken ? <img src={picture} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)}/> :
      name ? <span aria-hidden="true">{[...name][0].toUpperCase()}</span> : <Icon name="person"/>}</span>
}

// A patient's own visits, on the page under the call button. Two ways in: the mobile number and date of birth the hospital
// has, or Google. The button in the header (`header` is its place there) leads here.
export default function Account({lang, onAsk, header, reception, onSignedIn}: {
  lang: Lang, onAsk: (text: string, appointment?: number) => void, header: HTMLElement | null, reception?: Ref<ReceptionAccount>,
  onSignedIn?: (signedIn: boolean) => void
}) {
  const t = A[lang]
  const place = useRef<HTMLElement>(null)
  const [config, setConfig] = useState<Config>(USUAL)
  const [client, setClient] = useState<SupabaseClient>()
  const [google, setGoogle] = useState<Me & {token: string}>()
  const [phone, setPhone] = useState(phoneSession.get)
  const [record, setRecord] = useState<RecordAnswer>()
  const [lost, setLost] = useState(false)
  const [failure, setFailure] = useState<'' | 'in' | 'out'>('')
  const [left, setLeft] = useState(false)
  const [busy, setBusy] = useState(false)
  // On a phone the form waits behind one line, so that the page still opens with what people call for.
  const [open, setOpen] = useState(() => matchMedia('(min-width: 621px)').matches)
  const asked = useRef(0)
  const me = phone ? PHONE_USER : google
  useEffect(() => { onSignedIn?.(Boolean(me)) }, [me, onSignedIn])
  const send = useMemo(() => sender(async () => phone ?? (await client?.auth.getSession())?.data.session?.access_token), [client, phone])
  const signingIn = useMemo(() => phoneSender(token => { phoneSession.set(token); setFailure(''); setLeft(false); setPhone(token) }), [])
  const show = useCallback(() => {
    setOpen(true)
    requestAnimationFrame(() => {
      place.current?.scrollIntoView({block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'})
      place.current?.focus({preventScroll: true})
    })
  }, [])

  useEffect(() => {
    let live = true, version = 0, dispose = () => {}
    const fromNotice = (event: MessageEvent) => { if (event.data?.type === 'vocura-visit') show() }
    navigator.serviceWorker?.addEventListener('message', fromNotice)
    async function start() {
      const query = new URLSearchParams(location.search)
      const code = query.get('code')
      const returned = Boolean(code) || query.has('error') || query.has('account')
      if (returned) {
        history.replaceState(null, '', '/')
        if (query.has('error')) setFailure('in')
      }
      const found = await accountConfig()
      if (!live) return
      setConfig(found)
      if (returned) show()
      if (!found.google) return
      const {createClient} = await import('@supabase/supabase-js')
      if (!live) return
      const auth = createClient(found.google.url, found.google.publishable, {auth: {
        storage: sessionStorage, flowType: 'pkce', detectSessionInUrl: false, storageKey: 'vocura.google'}})
      if (code) {
        const {error} = await auth.auth.exchangeCodeForSession(code)
        if (error && live) setFailure('in')
      }
      if (!live) { void auth.auth.stopAutoRefresh(); return }
      setClient(auth)
      const {data} = auth.auth.onAuthStateChange((event, session) => {
        const mine = ++version
        if (!live) return
        if (!session) {
          setGoogle(undefined)
          if (event === 'SIGNED_OUT') setLeft(true)
          return
        }
        if (event === 'TOKEN_REFRESHED') {
          setGoogle(previous => previous && {...previous, token: session.access_token})
          return
        }
        void fetch('/api/account/me', {cache: 'no-store', signal: AbortSignal.timeout(8000), headers: {Authorization: 'Bearer ' + session.access_token}})
          .then(async answer => { if (!answer.ok) throw Error(); return answer.json() })
          .then(found => { if (live && mine === version) { setGoogle({...found, token: session.access_token}); setFailure(''); setLeft(false) } })
          .catch(() => { if (live && mine === version) { setGoogle(undefined); setFailure('in') } })
      })
      dispose = () => { data.subscription.unsubscribe(); void auth.auth.stopAutoRefresh() }
    }
    void start().catch(() => { /* without it the page is what it was: a call to reception */ })
    return () => { live = false; dispose(); navigator.serviceWorker?.removeEventListener('message', fromNotice) }
  }, [show])

  const load = useCallback(async () => {
    const mine = ++asked.current
    setLost(false)
    try {
      const answer = await send<RecordAnswer>('record')
      if (mine !== asked.current) return
      if (phone && answer.available && !answer.linked) { phoneSession.set(); setPhone(undefined); return }     // no longer counts
      setRecord(answer)
    } catch (error) {
      if (mine !== asked.current) return
      if (phone && error instanceof Failed && error.status === 401) { phoneSession.set(); setPhone(undefined) } else setLost(true)
    }
  }, [send, phone])
  const who = phone ?? google?.email
  useEffect(() => {
    if (who) void load()
    else { asked.current++; setRecord(undefined); setLost(false) }
  }, [who, load])

  async function signIn() {
    setBusy(true); setFailure(''); setLeft(false)
    try {
      const {error} = await client!.auth.signInWithOAuth({provider: 'google', options: {redirectTo: location.origin + '/'}})
      if (error) throw error
    } catch { setFailure('in') } finally { setBusy(false) }
  }
  async function logOut() {
    setBusy(true); setFailure('')
    try {
      await silence(send).catch(() => {})       // no news about this person on a device they have left
      await send('session', 'DELETE').catch(error => { if (!(error instanceof Failed && error.status === 401)) throw error })
      if (phone) {
        phoneSession.set(); setPhone(undefined); setLeft(true)
      } else {
        const {error} = await client!.auth.signOut({scope: 'local'})
        if (error) throw error
      }
      return true
    } catch { setFailure('out'); return false } finally { setBusy(false) }
  }
  async function unlink() {
    setBusy(true)
    try { await send('record', 'DELETE'); await load() } catch { setLost(true) } finally { setBusy(false) }
  }

  useImperativeHandle(reception, () => ({
    token: record?.linked && !busy && !lost ? phone ?? google?.token : undefined,
    signOut: me ? logOut : undefined,
  }))

  if (!config.google && !config.phone) return null
  const patient = record?.linked ? record.patient : undefined
  const name = patient?.name || me?.name || me?.email || ''
  const notices = [failure && <p key="bad" className="notice bad" role="alert"><Icon name="alert"/>{failure === 'in' ? t.failed : t.logOutFailed}</p>,
    left && !me && <p key="left" className="notice ok" role="status"><Icon name="check"/>{t.loggedOut}</p>]
  return <>
    {header && createPortal(<button type="button" className={'v4-entry v4-account' + (me ? ' is-in' : '')} aria-label={t.title} onClick={show}>
      {me ? <Face picture={me.picture} name={name} size={32}/> : <Icon name="person"/>}<span>{me && name ? name.split(' ')[0] : t.title}</span></button>, header)}
    <section className={'ac' + (me ? ' is-in' : '')} id="my-visits" ref={place} tabIndex={-1} aria-labelledby="ac-title">
      {me ? <>
        <header className="ac-top">
          <Face picture={me.picture} name={name} size={56}/>
          <div className="ac-me"><h2 id="ac-title">{patient ? patient.name : me.name || t.title}</h2>
            <p>{patient ? <>{t.mrn} <span className="ref">{patient.mrn}</span></> : me.email}</p></div>
          <button type="button" className="btn sm" disabled={busy} onClick={() => void logOut()}><Icon name="out"/>{t.logOut}</button>
        </header>
        {notices}
        {lost ? <div className="ac-none" role="alert"><p>{t.loadFailed}</p><button type="button" className="btn" onClick={() => void load()}><Icon name="refresh"/>{t.retry}</button></div> :
          !record ? <div className="ac-wait" role="status"><span className="sr">{t.loading}</span><i/><i/></div> :
          !record.available ? <p className="ac-quiet">{t.noHospital}</p> :
          !record.linked ? <LinkRecord send={send} lang={lang} demo={Boolean(record.demo)} onLinked={() => void load()} onAsk={onAsk}/> :
          <><Visits patient={record.patient} upcoming={record.upcoming} past={record.past} lang={lang} onAsk={onAsk}>
              {config.whatsapp && <WhatsApp number={config.whatsapp} lang={lang}/>}
              <Notices send={send} lang={lang} linked push={record.push}/></Visits>
            <Details patient={record.patient} lang={lang} onUnlink={phone ? undefined : unlink}/></>}
      </> : <>
        <div className="ac-intro"><span className="ac-icon"><Icon name="cal"/></span>
          <div><h2 id="ac-title">{t.welcome}</h2><p>{t.welcomeText}</p></div>
          {!open && <button type="button" className="btn primary ac-open" onClick={() => setOpen(true)}>{t.find}</button>}</div>
        {notices}
        {open && <div className="ac-ways">
          {config.phone && <LinkRecord open send={signingIn} lang={lang} demo={config.demo} onLinked={() => {}}/>}
          {config.google && <>{config.phone && <span className="ac-or">{t.or}</span>}
            <button type="button" className="ac-google" disabled={busy || !client} onClick={() => void signIn()}><GoogleMark/>{t.signIn}</button></>}
        </div>}
        {open && <p className="ac-small">{t.guest}{config.demo && config.phone ? ' ' + t.demo : ''}</p>}
      </>}
    </section>
  </>
}

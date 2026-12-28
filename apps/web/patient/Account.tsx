import {useCallback, useEffect, useMemo, useRef, useState} from 'react'
import type {SupabaseClient} from '@supabase/supabase-js'
import {Icon} from '../ui/Icons'
import type {Lang} from './copy'
import {sender, type RecordAnswer} from './account/api'
import {A} from './account/copy'
import {InstallGuide} from './account/InstallGuide'
import {LinkRecord} from './account/LinkRecord'
import {Notices, silence} from './account/Notices'
import {Details, Visits} from './account/Visits'

type Me = {email: string, name: string | null, picture: string | null}

const GoogleMark = () => <svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
  <path fill="#EA4335" d="M24 9.500c3.540 0 6.710 1.220 9.210 3.600l6.850-6.850C35.900 2.380 30.470 0 24 0 14.620 0 6.510 5.380 2.560 13.220l7.980 6.190C12.430 13.720 17.740 9.500 24 9.500z"/>
  <path fill="#4285F4" d="M46.980 24.550c0-1.570-.15-3.090-.38-4.550H24v9.020h12.940c-.58 2.960-2.260 5.480-4.780 7.180l7.730 6c4.510-4.180 7.090-10.360 7.090-17.650z"/>
  <path fill="#FBBC05" d="M10.530 28.590c-.48-1.450-.76-2.990-.76-4.590s.27-3.140.76-4.590l-7.980-6.190C.92 16.460 0 20.120 0 24c0 3.880.92 7.540 2.560 10.780l7.970-6.190z"/>
  <path fill="#34A853" d="M24 48c6.480 0 11.930-2.130 15.890-5.810l-7.730-6c-2.150 1.450-4.920 2.300-8.160 2.300-6.260 0-11.570-4.220-13.470-9.910l-7.980 6.190C6.510 42.620 14.620 48 24 48z"/></svg>

// The Google picture, or the first letter when there is none or it does not load.
function Face({me, size}: {me: Me, size: number}) {
  const [broken, setBroken] = useState(false)
  useEffect(() => setBroken(false), [me.picture])
  return <span className="ac-face" style={{width: size, height: size, fontSize: size * 0.44}}>
    {me.picture && !broken ? <img src={me.picture} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)}/> :
      <span aria-hidden="true">{[...(me.name || me.email)][0]?.toUpperCase()}</span>}</span>
}

// The visitor's own corner: who is signed in, their visits, and what helps them come back. Google says who holds the
// account; which patient they are is proved separately (LinkRecord). Changing a visit starts a call: `onAsk`.
export function Account({lang, onAsk}: {lang: Lang, onAsk: (text: string) => void}) {
  const t = A[lang]
  const dialog = useRef<HTMLDialogElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const [client, setClient] = useState<SupabaseClient>()
  const [me, setMe] = useState<Me>()
  const [stage, setStage] = useState<'checking' | 'off' | 'out' | 'in'>('checking')
  const [failure, setFailure] = useState<'' | 'in' | 'out'>('')
  const [left, setLeft] = useState(false)
  const [busy, setBusy] = useState(false)
  const [record, setRecord] = useState<RecordAnswer>()
  const [lost, setLost] = useState(false)
  const asked = useRef(0)
  const send = useMemo(() => sender(async () => (await client?.auth.getSession())?.data.session?.access_token), [client])

  useEffect(() => {
    let live = true, version = 0, dispose = () => {}
    const fromNotice = (event: MessageEvent) => { if (event.data?.type === 'vocura-visit') dialog.current?.showModal() }
    navigator.serviceWorker?.addEventListener('message', fromNotice)
    async function start() {
      const query = new URLSearchParams(location.search)
      const code = query.get('code')
      if (code || query.has('error') || query.has('account')) {
        history.replaceState(null, '', '/')
        dialog.current?.showModal()
        if (query.has('error')) setFailure('in')
      }
      const response = await fetch('/api/account/config', {cache: 'no-store', signal: AbortSignal.timeout(8000)})
      if (!response.ok) throw Error()
      const config = (await response.json()).google
      if (!live) return
      if (!config) { setStage('off'); return }
      const {createClient} = await import('@supabase/supabase-js')
      if (!live) return
      const auth = createClient(config.url, config.publishable, {auth: {
        storage: sessionStorage, flowType: 'pkce', detectSessionInUrl: false, storageKey: 'vocura.google'}})
      setClient(auth)
      if (code) {
        const {error} = await auth.auth.exchangeCodeForSession(code)
        if (error && live) setFailure('in')
      }
      if (!live) { void auth.auth.stopAutoRefresh(); return }
      const {data} = auth.auth.onAuthStateChange((event, session) => {
        const mine = ++version
        if (!live) return
        if (!session) {
          asked.current++
          setMe(undefined); setRecord(undefined); setLost(false); setStage('out')
          if (event === 'SIGNED_OUT') setLeft(true)
          return
        }
        if (event === 'TOKEN_REFRESHED') return
        void fetch('/api/account/me', {cache: 'no-store', signal: AbortSignal.timeout(8000), headers: {Authorization: 'Bearer ' + session.access_token}})
          .then(async answer => { if (!answer.ok) throw Error(); return answer.json() })
          .then(found => { if (live && mine === version) { setMe(found); setFailure(''); setLeft(false); setStage('in') } })
          .catch(() => { if (live && mine === version) { setMe(undefined); setRecord(undefined); setFailure('in'); setStage('out') } })
      })
      dispose = () => { data.subscription.unsubscribe(); void auth.auth.stopAutoRefresh() }
    }
    void start().catch(() => { if (live) { setFailure('in'); setStage('off') } })
    return () => { live = false; dispose(); navigator.serviceWorker?.removeEventListener('message', fromNotice) }
  }, [])

  const load = useCallback(async () => {
    const mine = ++asked.current
    setLost(false)
    try {
      const answer = await send<RecordAnswer>('record')
      if (mine === asked.current) setRecord(answer)
    } catch { if (mine === asked.current) setLost(true) }
  }, [send])
  useEffect(() => { if (me) void load() }, [me?.email, load])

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
      const {error} = await client!.auth.signOut({scope: 'local'})
      if (error) throw error
    } catch { setFailure('out') } finally { setBusy(false) }
  }
  async function unlink() {
    try { await send('record', 'DELETE'); await load() } catch { setLost(true) }
  }
  const close = () => dialog.current?.close()
  const call = (text: string) => { close(); onAsk(text) }

  return <>
    <button className={'v4-entry v4-account' + (me ? ' is-in' : '')} aria-label={t.title} aria-haspopup="dialog"
      onClick={() => { dialog.current?.showModal(); if (me) void load() }}>
      {me ? <Face me={me} size={32}/> : <Icon name="person"/>}<span>{me?.name?.split(' ')[0] || t.title}</span></button>
    <dialog ref={dialog} className="ac" aria-label={t.title} onClick={event => { if (event.target === dialog.current) close() }}>
      <button type="button" className="ac-close" onClick={close} aria-label={t.close}><Icon name="x"/></button>
      <div className="ac-in" ref={panel}>
        {stage === 'in' && me ? <header className="ac-top">
          <Face me={me} size={72}/>
          <div className="ac-me">{me.name && <h2>{me.name}</h2>}<p>{me.email}</p></div>
          <button type="button" className="btn sm" disabled={busy} onClick={() => void logOut()}><Icon name="out"/>{t.logOut}</button>
        </header> : <header className="ac-top is-out">
          <h2>{t.welcome}</h2><p>{t.welcomeText}</p>
        </header>}
        <div className="ac-body">
          {failure && <p className="notice bad" role="alert"><Icon name="alert"/>{failure === 'in' ? t.failed : t.logOutFailed}</p>}
          {left && stage === 'out' && <p className="notice ok" role="status"><Icon name="check"/>{t.loggedOut}</p>}
          {stage === 'in' ? <>
            {lost ? <div className="ac-none" role="alert"><p>{t.loadFailed}</p><button type="button" className="btn" onClick={() => void load()}><Icon name="refresh"/>{t.retry}</button></div> :
              !record ? <div className="ac-wait" role="status"><span className="sr">{t.loading}</span><i/><i/><i/></div> :
              !record.available ? <p className="ac-quiet">{t.noHospital}</p> :
              !record.linked ? <LinkRecord send={send} lang={lang} demo={Boolean(record.demo)} onLinked={() => { panel.current?.scrollTo(0, 0); void load() }} onAsk={call}/> : null}
            {record?.linked && !lost && <>
              <Visits patient={record.patient} upcoming={record.upcoming} past={record.past} lang={lang} onAsk={call}>
                <Notices send={send} lang={lang} linked push={record.push}/></Visits>
              <Details patient={record.patient} lang={lang} onUnlink={unlink}/></>}
            {record?.available && !record.linked && !lost && <Notices send={send} lang={lang} linked={false} push={null}/>}
          </> : <>
            <ul className="ac-gains">{t.gains.map(([icon, text]) => <li key={icon}><span className="ac-icon"><Icon name={icon}/></span>{text}</li>)}</ul>
            {stage === 'out' && client ? <button type="button" className="ac-google" disabled={busy} onClick={() => void signIn()}><GoogleMark/>{t.signIn}</button> :
              <p className="ac-quiet" role="status">{stage === 'checking' ? t.checking : t.unavailable}</p>}
            <p className="ac-small">{t.guest}</p>
          </>}
          <InstallGuide lang={lang}/>
        </div>
      </div>
    </dialog>
  </>
}

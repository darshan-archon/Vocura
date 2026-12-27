import {useEffect,useRef,useState} from 'react'
import type {SupabaseClient} from '@supabase/supabase-js'
import {Icon} from '../ui/Icons'

type Prompt=Event & {prompt:()=>Promise<void>}
export function Account({hi}:{hi:boolean}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [client,setClient]=useState<SupabaseClient>()
  const [email,setEmail]=useState('')
  const [hasSession,setSession]=useState(false)
  const [updates,setUpdates]=useState(()=>{
    try{return localStorage.getItem('vocura.account.updates')!=='off'}catch{return true}
  })
  const [notice,setNotice]=useState('')
  const [install,setInstall]=useState<Prompt>()
  const [failure,setFailure]=useState(false)
  const [busy,setBusy]=useState(true)
  const t=(en:string,hindi:string)=>hi?hindi:en
  useEffect(()=>{
    let live=true,version=0,dispose=()=>{}
    const offer=(event:Event)=>{event.preventDefault();setInstall(event as Prompt)}
    window.addEventListener('beforeinstallprompt',offer)
    async function start(){
      const query=new URLSearchParams(location.search)
      const code=query.get('code')
      if(code||query.has('error')){
        history.replaceState(null,'','/')
        dialog.current?.showModal()
        if(!code) setFailure(true)
      }
      const response=await fetch('/api/account/config',{cache:'no-store',signal:AbortSignal.timeout(8000)})
      if(!response.ok) throw Error()
      const config=(await response.json()).google
      if(!config || !live){if(live)setBusy(false);return}
      const {createClient}=await import('@supabase/supabase-js')
      if(!live)return
      const auth=createClient(config.url,config.publishable,{auth:{
        storage:sessionStorage,flowType:'pkce',detectSessionInUrl:false,storageKey:'vocura.google'
      }})
      setClient(auth)
      if(code){
        const {error}=await auth.auth.exchangeCodeForSession(code)
        if(error)setFailure(true)
      }
      if(!live){auth.auth.stopAutoRefresh();return}
      const {data}=auth.auth.onAuthStateChange((_event,session)=>{
        const generation=++version
        if(!live)return
        setSession(!!session)
        if(!session){
          setEmail('');setBusy(false)
          if(_event==='SIGNED_OUT')setNotice(t('Signed out on this device.','इस डिवाइस से साइन आउट हो गया।'))
          return
        }
        setBusy(true)
        void fetch('/api/account/me',{cache:'no-store',signal:AbortSignal.timeout(8000),headers:{Authorization:'Bearer '+session.access_token}})
          .then(async r=>{if(!r.ok) throw Error();return r.json()})
          .then(me=>{if(live&&generation===version){setEmail(me.email);setFailure(false);setNotice(t('Google account verified.','Google खाते की पुष्टि हुई।'))}})
          .catch(()=>{if(live&&generation===version){setEmail('');setFailure(true)}})
          .finally(()=>{if(live&&generation===version)setBusy(false)})
      })
      dispose=()=>{data.subscription.unsubscribe();auth.auth.stopAutoRefresh()}
    }
    void start().catch(()=>{if(live){setFailure(true);setBusy(false)}})
    return ()=>{live=false;dispose();window.removeEventListener('beforeinstallprompt',offer)}
  },[])
  async function sign(){
    if(!client)return
    setNotice('')
    setBusy(true);setFailure(false)
    try{
      const result=hasSession?await client.auth.signOut({scope:'local'}):
        await client.auth.signInWithOAuth({provider:'google',options:{redirectTo:location.origin+'/'}})
      if(result.error)throw result.error
    }catch{setFailure(true)}finally{setBusy(false)}
  }
  const title=t('My account','मेरा खाता')
  return <>
    <button className="v4-entry v4-account" aria-label={title} onClick={()=>dialog.current?.showModal()}><Icon name="person"/><span>{title}</span></button>
    <dialog ref={dialog} className="v4-panel" aria-label={title}>
      <div className="v4-head"><h2>{title}</h2><button onClick={()=>dialog.current?.close()} aria-label={t('Close','बंद करें')}>×</button></div>
      {email&&<strong>{email}</strong>}
      {updates&&!failure&&notice&&<p role="status">{notice}</p>}
      {client&&<label className="v4-pref"><input type="checkbox" checked={updates} onChange={event=>{
        const on=event.target.checked
        setUpdates(on)
        try{localStorage.setItem('vocura.account.updates',on?'on':'off')}catch{/* this tab only */}
      }}/>{t('Show account activity here','खाते की गतिविधि यहाँ दिखाएँ')}</label>}
      <p>{t('You can call as a guest. Hospital records always require separate verification.','बिना साइन इन किए कॉल करें। अस्पताल रिकॉर्ड के लिए अलग से पहचान की पुष्टि ज़रूरी है।')}</p>
      {failure&&<p role="alert">{t('Sign-in failed. Please try again.','साइन इन नहीं हुआ। फिर कोशिश करें।')}</p>}
      {client?<button className="btn primary" disabled={busy} onClick={()=>void sign()}>{hasSession?t('Sign out','साइन आउट'):t('Continue with Google','Google से जारी रखें')}</button>:
        <p role="status">{busy?t('Checking sign-in…','जाँच जारी है…'):t('Google sign-in is unavailable.','Google साइन इन उपलब्ध नहीं है।')}</p>}
      <button className="btn" onClick={()=>dialog.current?.close()}>{t('Return to reception','रिसेप्शन पर वापस जाएँ')}</button>
      {!matchMedia('(display-mode: standalone)').matches&&<details><summary>{t('Install Vocura','Vocura इंस्टॉल करें')}</summary>
        {install?<button className="btn" onClick={()=>{void install.prompt();setInstall(undefined)}}>{t('Install app','इंस्टॉल करें')}</button>:
          <p>{t('On iPhone, open Safari and choose Share → Add to Home Screen. On Android, look for Install app in the browser menu.','iPhone में Safari से शेयर → होम स्क्रीन पर जोड़ें चुनें। Android में ब्राउज़र मेनू से इंस्टॉल करें।')}</p>}</details>}
    </dialog>
  </>
}

import {createRoot} from 'react-dom/client'
import '@fontsource-variable/anek-latin/wdth.css'
import '@fontsource-variable/anek-devanagari/wdth.css'
import './styles/tokens.css'
import './styles/base.css'
import './styles/patient.css'
import './styles/staff.css'
import './styles/desk.css'
import Patient from './patient/Patient'
import {lazy, Suspense, useEffect} from 'react'
const STAFF_PAGES: Record<string, 'desk' | 'wall' | 'timing'> = {'/staff': 'desk', '/wall': 'wall', '/engineering': 'timing'}
const Staff = lazy(() => import('./staff/Console'))
import {Brand, Icon} from './ui/Icons'
import {applyTextSize, savedTextSize} from './ui/TextSize'

function NotFound() {
  useEffect(() => { document.title = 'Page not found · Vocura' }, [])
  return <main className="missing">
    <Brand/>
    <h1>This page does not exist</h1>
    <p>Patients start a call from the home page. Hospital staff sign in to the desk.</p>
    <div className="row"><a className="btn primary" href="/"><Icon name="phone"/>Call reception</a><a className="btn" href="/staff">Staff desk</a></div>
  </main>
}

function App() {
  const path = location.pathname.replace(/\/+$/, '') || '/'
  const page = Object.hasOwn(STAFF_PAGES, path) ? STAFF_PAGES[path] : null
  return page ? <Suspense fallback={<div className="boot" role="status"><Brand/>Opening desk…</div>}><Staff page={page}/></Suspense> : path === '/' ? <Patient/> : <NotFound/>
}
import './styles/mobile.css'
import './styles/account.css'
if ('serviceWorker' in navigator && window.isSecureContext)
  void navigator.serviceWorker.register('/sw.js',{updateViaCache:'none'}).catch(()=>console.warn('Push unavailable'))
navigator.serviceWorker?.addEventListener('message', event => {
  if(location.pathname==='/staff' && event.data?.type==='vocura-desk')location.hash='live'
})
applyTextSize(savedTextSize())
createRoot(document.getElementById('root')!).render(<App/>)

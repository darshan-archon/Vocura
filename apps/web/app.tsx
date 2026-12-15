import {createRoot} from 'react-dom/client'
import '@fontsource-variable/anek-latin/wdth.css'
import '@fontsource-variable/anek-devanagari/wdth.css'
import '@fontsource/mukta/400.css'
import '@fontsource/mukta/500.css'
import '@fontsource/mukta/600.css'
import '@fontsource/mukta/700.css'
import './styles/tokens.css'
import './styles/base.css'
import './styles/patient.css'
import './styles/staff.css'
import Patient from './patient/Patient'
import Staff from './staff/Console'
import {Brand, Icon} from './ui/Icons'

function NotFound() {
  return <main className="missing">
    <Brand/>
    <h1>This page does not exist</h1>
    <p>Patients start a call from the home page. Hospital staff sign in to the console.</p>
    <div className="row"><a className="btn primary" href="/"><Icon name="phone"/>Call reception</a><a className="btn" href="/staff">Staff console</a></div>
  </main>
}

function App() {
  const path = location.pathname.replace(/\/+$/, '') || '/'
  return path === '/staff' ? <Staff/> : path === '/' ? <Patient/> : <NotFound/>
}
createRoot(document.getElementById('root')!).render(<App/>)

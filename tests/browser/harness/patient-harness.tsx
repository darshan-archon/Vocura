// Test-only: renders the caller page's in-call pieces (free times, visit slip) with fixed props so patient-orb.mjs can
// check them without LiveKit. Served by a throwaway Vite dev server from the test; never part of the app build.
import {createRoot} from 'react-dom/client'
import '../../../apps/web/styles/tokens.css'
import '../../../apps/web/styles/base.css'
import '../../../apps/web/styles/patient.css'
import FreeTimes, {type Times} from '../../../apps/web/patient/FreeTimes'
import VisitSlip, {type Progress} from '../../../apps/web/patient/VisitSlip'

const root = createRoot(document.getElementById('root')!)
;(window as any).show = ({times, progress, lang = 'en'}: {times?: Times, progress?: Progress, lang?: 'en' | 'hi'}) => {
  root.render(<div className="pt" lang={lang}><main className="pt-main">
    <div className="call-col">{times && <FreeTimes times={times} lang={lang}/>}</div>
    <aside className="side"><VisitSlip lang={lang} active progress={progress ?? null} staff=""/></aside>
  </main></div>)
}

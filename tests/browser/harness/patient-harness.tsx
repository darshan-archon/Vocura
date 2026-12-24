// Test-only: renders the caller page's in-call pieces (free times, visit slip) with fixed props so patient-orb.mjs can
// check them without LiveKit. Served by a throwaway Vite dev server from the test; never part of the app build.
import {createRoot} from 'react-dom/client'
import '../../../apps/web/styles/tokens.css'
import '../../../apps/web/styles/base.css'
import '../../../apps/web/styles/patient.css'
import Assistance from '../../../apps/web/patient/Assistance'
import FreeTimes, {type Times} from '../../../apps/web/patient/FreeTimes'
import VisitSlip, {type Progress} from '../../../apps/web/patient/VisitSlip'

const root = createRoot(document.getElementById('root')!)
;(window as any).show = ({times, progress, lang = 'en', taps = true}: {times?: Times, progress?: Progress, lang?: 'en' | 'hi', taps?: boolean}) => {
  root.render(<div className="pt" lang={lang}><main className="pt-main">
    <div className="call-col">{progress?.selection && <Assistance
      access={{call: 'fixture', secret: 'synthetic'}} hi={lang === 'hi'} selection={progress.selection}
      room={{localParticipant:{isMicrophoneEnabled: true}} as any} queued={false} transfer="" activity=""
      onLine={() => {}} onCallback={() => {}} onUrgent={() => {}} onMuted={() => {}}/>}{times && <FreeTimes times={times} lang={lang} onPick={taps ? text => (window as any).picked = text : undefined}/>}</div>
    <aside className="side"><VisitSlip lang={lang} active progress={progress ?? null} staff=""/></aside>
  </main></div>)
}

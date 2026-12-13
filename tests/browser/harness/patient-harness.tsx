// Test-only: renders the real PatientScreen with fixed props so patient-orb.mjs can screenshot in-call states without
// LiveKit. Served by a throwaway Vite dev server from the test; never part of the app build.
import {createRoot} from 'react-dom/client'
import '../../../apps/web/tokens.css'
import '../../../apps/web/style.css'
import '../../../apps/web/patient.css'
import PatientScreen, {type PatientScreenProps} from '../../../apps/web/PatientScreen'
import {MicrophoneView} from '../../../apps/web/MicrophoneInput'

const root = createRoot(document.getElementById('root')!)
;(window as any).show = (props: Partial<PatientScreenProps> & {level?: number, silent?: boolean}) => {
  const {level = 0.6, silent = false, ...rest} = props
  root.render(<PatientScreen
    hindi={false} language="en-IN" onLanguage={() => {}} active orb="listening" failed={false} status="Microphone on · connected to room"
    getLevel={() => level} observed={false} transfer="" identityMode={null} caption="" history={{}} clinics={[]} intakeForm={null}
    callAccess={null} onStart={() => {}} onEnd={() => {}}
    mic={<MicrophoneView inputs={[{deviceId: 'a', label: 'Microphone array (Realtek)', kind: 'audioinput'} as MediaDeviceInfo]} selected="a" switching={false}
      level={0.55} silent={silent} error="" onSelect={() => {}}/>}
    {...rest}/>)
}

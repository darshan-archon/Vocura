// Pure mapping from real call signals to the orb state, plus the per-state copy (EN and HI).
// Nothing here touches the DOM or LiveKit, so it can be tested on its own.

export type OrbState = 'idle' | 'connecting' | 'listening' | 'processing' | 'speaking' | 'staff-wait' | 'staff-on' | 'ended'
export type CallPhase = 'idle' | 'connecting' | 'connected' | 'ended' | 'failed'

// Transfer statuses reported by /api/calls/<id>/transfer. Staff (transfer) takes precedence over the agent state;
// anything else, including 'Resolved', returns the orb to the agent state.
export const STAFF_WAIT = new Set(['Queued', 'Accepted', 'Waiting for triage nurse', 'Nurse accepted', 'Fallback open', 'Supervisor accepted', 'Connection lost'])
export const STAFF_ON = new Set(['Staff microphone connected', 'Triage nurse joined', 'Supervisor joined'])

// Patient status strings come from Patient's own state machine (see app.tsx). Any other text is a start-up error.
export function callPhase(active: boolean, status: string): CallPhase {
  if (active) return status.startsWith('Microphone on') ? 'connected' : 'connecting'
  if (status === 'Ready to call') return 'idle'
  if (status === 'Call ended') return 'ended'
  return 'failed'
}

// The `lk.agent.state` participant attribute written by the LiveKit agent worker.
export function agentStateFromAttribute(value: string | undefined): OrbState | null {
  switch (value) {
    case 'listening': return 'listening'
    case 'thinking': return 'processing'
    case 'speaking': return 'speaking'
    case 'initializing': return 'connecting'
    default: return null
  }
}

// agentPresent: an agent participant is in the room. Until it joins (or if the worker is down) nobody is listening,
// so the orb stays on connecting and does not invite the caller to speak.
export function deriveOrbState(input: {phase: CallPhase, transfer: string, agentPresent: boolean, agentAttribute?: string, agentSpeaking: boolean}): OrbState {
  const {phase, transfer, agentPresent, agentAttribute, agentSpeaking} = input
  if (phase === 'idle') return 'idle'
  if (phase === 'ended' || phase === 'failed') return 'ended'
  if (phase === 'connecting') return 'connecting'
  if (STAFF_ON.has(transfer)) return 'staff-on'
  if (STAFF_WAIT.has(transfer)) return 'staff-wait'
  if (!agentPresent) return 'connecting'
  return agentStateFromAttribute(agentAttribute) ?? (agentSpeaking ? 'speaking' : 'listening')
}

export type Lang = 'en' | 'hi'

// [label, hint] per state. Prototype strings, approved.
const TEXT: Record<Lang, Record<OrbState, [string, string]>> = {
  en: {
    idle: ['Ready when you are', 'Tap the circle or press Start voice call'],
    connecting: ['Connecting to reception', 'Allow microphone access if asked'],
    listening: ['Listening', 'Speak naturally. You can interrupt at any time.'],
    processing: ['Thinking', 'Checking with the hospital system'],
    speaking: ['Vocura is speaking', 'Interrupt any time by speaking'],
    'staff-wait': ['Connecting you to staff', 'A staff member has been requested. Stay on the call.'],
    'staff-on': ['Staff joined', 'You are speaking with hospital staff'],
    ended: ['Call ended', 'Start a new call when you are ready'],
  },
  hi: {
    idle: ['कॉल के लिए तैयार', 'गोले को छुएँ या कॉल शुरू करें'],
    connecting: ['रिसेप्शन से जुड़ रहे हैं', 'पूछे जाने पर माइक्रोफ़ोन की अनुमति दें'],
    listening: ['सुन रही हूँ', 'आराम से बोलें। आप कभी भी बीच में बोल सकते हैं।'],
    processing: ['जाँच रही हूँ', 'अस्पताल सिस्टम से जानकारी ले रही हूँ'],
    speaking: ['वोक्यूरा बोल रही है', 'बोलकर कभी भी रोकें'],
    'staff-wait': ['स्टाफ से जोड़ रहे हैं', 'स्टाफ को बुलाया गया है। कॉल पर बने रहें।'],
    'staff-on': ['स्टाफ कॉल पर जुड़ गए', 'आप अस्पताल स्टाफ से बात कर रहे हैं'],
    ended: ['कॉल समाप्त', 'तैयार हों तो नई कॉल शुरू करें'],
  },
}
const FAILED: Record<Lang, string> = {en: 'Could not start the call', hi: 'कॉल शुरू नहीं हो सका'}

// Existing patient-facing Hindi for the transfer statuses (unchanged wording).
export const TRANSFER_HI: Record<string, string> = {
  'Queued': 'कर्मचारी को बुलाया गया है।', 'Accepted': 'कर्मचारी ने अनुरोध स्वीकार किया है।', 'Staff microphone connected': 'कर्मचारी का माइक्रोफ़ोन जुड़ा है।',
  'Connection lost': 'कर्मचारी से संपर्क टूट गया है। कॉल पर बने रहें।', 'Waiting for triage nurse': 'ट्रायाज नर्स को बुलाया गया है।',
  'Nurse accepted': 'नर्स ने अनुरोध स्वीकार किया है। माइक्रोफ़ोन की प्रतीक्षा है।', 'Triage nurse joined': 'ट्रायाज नर्स कॉल पर जुड़ गई हैं।',
  'Fallback open': 'अनुरोध सुपरवाइज़र के पास है। कॉल पर बने रहें।', 'Supervisor accepted': 'सुपरवाइज़र ने अनुरोध स्वीकार किया है।',
  'Supervisor joined': 'सुपरवाइज़र कॉल पर जुड़ गए हैं।', 'Resolved': 'हैंडऑफ़ पूरा हुआ।', 'Transfer status unavailable': 'ट्रांसफ़र की स्थिति उपलब्ध नहीं है।',
}

export function transferText(lang: Lang, transfer: string): string {
  if (lang === 'hi') return TRANSFER_HI[transfer] ?? transfer
  return transfer === 'Fallback open' ? 'Waiting for the supervisor to join' : transfer
}

// Label and hint for the orb. Staff states use the precise transfer text as the hint, so a receptionist is never
// described as a nurse; the failed start-up case reuses the ended orb colour with its own label.
export function orbText(lang: Lang, state: OrbState, transfer = '', failed = false): {label: string, hint: string} {
  const [label, hint] = TEXT[lang][state]
  if (failed && state === 'ended') return {label: FAILED[lang], hint: TEXT[lang].idle[1]}
  if (state === 'staff-wait' && transfer === 'Connection lost')
    return {label: lang === 'hi' ? 'स्टाफ से संपर्क टूटा' : 'Staff connection lost', hint: transferText(lang, transfer)}
  if (state === 'staff-wait' && transfer) return {label, hint: transferText(lang, transfer)}
  if (state === 'staff-on') {
    if (transfer === 'Triage nurse joined') return {label: lang === 'hi' ? TRANSFER_HI[transfer].replace(/।$/, '') : 'Triage nurse joined', hint}
    if (transfer === 'Supervisor joined') return {label: lang === 'hi' ? TRANSFER_HI[transfer].replace(/।$/, '') : 'Supervisor joined', hint}
  }
  return {label, hint}
}

export function staffChipText(lang: Lang, active: boolean, transfer: string): string {
  if (!active || !transfer) return lang === 'hi' ? 'अनुरोध नहीं' : 'not requested'
  return transferText(lang, transfer)
}

// Identity and Record chips come only from the registry mode the API reports for this call.
export function identityChipText(lang: Lang, mode: 'lookup' | 'register' | null): string {
  if (mode === 'lookup') return lang === 'hi' ? 'रिकॉर्ड जाँच रहे हैं' : 'checking record'
  if (mode === 'register') return lang === 'hi' ? 'पंजीकरण हो रहा है' : 'registering'
  return lang === 'hi' ? 'जाँच नहीं हुई' : 'not checked'
}
export function recordChipText(lang: Lang, mode: 'lookup' | 'register' | null): string {
  if (mode === 'lookup') return lang === 'hi' ? 'मौजूदा रिकॉर्ड खोज रहे हैं' : 'looking up'
  if (mode === 'register') return lang === 'hi' ? 'नया रिकॉर्ड' : 'new record'
  return lang === 'hi' ? 'शुरू नहीं' : 'not started'
}

// Existing Hindi for the call status line; any other status (a start-up error) is shown as received.

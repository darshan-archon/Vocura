import type {OrbState} from '../orbState'

export type Lang = 'en' | 'hi'

// What the voice line says under the trace, per call state: [headline, helper].
export const STATE: Record<Lang, Record<OrbState, [string, string]>> = {
  en: {
    idle: ['Ready when you are', 'Press Start call. Your browser will ask to use the microphone.'],
    connecting: ['Connecting you to reception', 'Allow the microphone if your browser asks.'],
    listening: ['Listening', 'Speak normally. You can interrupt at any time.'],
    processing: ['Checking the hospital system', 'This takes a moment.'],
    speaking: ['Vocura is speaking', 'Speak any time to interrupt.'],
    'staff-wait': ['Getting a staff member', 'Stay on the line. Someone is being called now.'],
    'staff-on': ['You are with hospital staff', 'Speak normally.'],
    ended: ['Call ended', 'Your visit slip stays on this page.'],
  },
  hi: {
    idle: ['जब चाहें, शुरू करें', 'कॉल शुरू करें दबाएँ। ब्राउज़र माइक्रोफ़ोन की अनुमति माँगेगा।'],
    connecting: ['रिसेप्शन से जोड़ रहे हैं', 'ब्राउज़र पूछे तो माइक्रोफ़ोन की अनुमति दें।'],
    listening: ['सुन रही हूँ', 'आराम से बोलें। आप कभी भी बीच में बोल सकते हैं।'],
    processing: ['अस्पताल सिस्टम में देख रही हूँ', 'बस एक पल।'],
    speaking: ['वोक्यूरा बोल रही है', 'बीच में बोलकर रोक सकते हैं।'],
    'staff-wait': ['स्टाफ को बुला रहे हैं', 'कॉल पर बने रहें। किसी को अभी बुलाया जा रहा है।'],
    'staff-on': ['आप अस्पताल स्टाफ से बात कर रहे हैं', 'आराम से बोलें।'],
    ended: ['कॉल समाप्त', 'आपकी विज़िट पर्ची इस पेज पर बनी रहेगी।'],
  },
}

export const T = {
  en: {
    title: 'Book or change a hospital visit by talking',
    lede: 'Vocura answers the outpatient desk phone. Ask for an appointment, move one, check your queue or reach a nurse.',
    language: 'Call language',
    start: 'Start voice call', end: 'End call', mic: 'Microphone',
    steps: [['Pick a language', 'English or हिन्दी. It stays the same for the whole call.'],
      ['Start the call', 'Allow the microphone. Use headphones if you can.'],
      ['Say what you need', 'Vocura repeats the time. Say “Yes, confirm” only after you hear it.']],
    sayTitle: 'You can say',
    say: ['I am a new patient', 'Book the next available appointment', 'Reschedule my appointment', 'What should I bring?', 'Speak to staff'],
    caption: 'Live captions', transcript: 'Full transcript', closeTranscript: 'Close transcript', noTranscript: 'Nothing said yet.',
    observer: 'A supervisor is on this call.',
    failed: 'The call could not start',
    consent: 'Demo service. Use made-up details only. An authorised supervisor may listen to or join a call.',
    capacity: 'Reception is at capacity. Try again in a minute.',
    unavailable: 'Reception is not answering. Check that the service is running and try again.',
  },
  hi: {
    title: 'बात करके अस्पताल विज़िट बुक करें या बदलें',
    lede: 'वोक्यूरा ओपीडी डेस्क का फ़ोन उठाती है। अपॉइंटमेंट लें, बदलें, अपनी कतार जानें या नर्स से बात करें।',
    language: 'कॉल की भाषा',
    start: 'कॉल शुरू करें', end: 'कॉल समाप्त करें', mic: 'माइक्रोफ़ोन',
    steps: [['भाषा चुनें', 'English या हिन्दी। पूरी कॉल में यही रहेगी।'],
      ['कॉल शुरू करें', 'माइक्रोफ़ोन की अनुमति दें। हो सके तो हेडफ़ोन लगाएँ।'],
      ['अपनी बात कहें', 'वोक्यूरा समय दोहराएगी। सुनने के बाद ही “पुष्टि करें” कहें।']],
    sayTitle: 'आप कह सकते हैं',
    say: ['मैं नया मरीज हूँ', 'अगला उपलब्ध अपॉइंटमेंट बुक करें', 'मेरा अपॉइंटमेंट बदलें', 'मुझे क्या लाना है?', 'स्टाफ से बात कराएँ'],
    caption: 'लाइव कैप्शन', transcript: 'पूरा ट्रांसक्रिप्ट', closeTranscript: 'ट्रांसक्रिप्ट बंद करें', noTranscript: 'अभी कुछ नहीं कहा गया।',
    observer: 'एक सुपरवाइज़र इस कॉल पर हैं।',
    failed: 'कॉल शुरू नहीं हो सकी',
    consent: 'डेमो सेवा। केवल काल्पनिक विवरण दें। अधिकृत सुपरवाइज़र कॉल सुन सकते हैं या जुड़ सकते हैं।',
    capacity: 'रिसेप्शन अभी व्यस्त है। एक मिनट बाद फिर कोशिश करें।',
    unavailable: 'रिसेप्शन जवाब नहीं दे रहा। सेवा चालू है या नहीं देखें और फिर कोशिश करें।',
  },
}

export const SLIP = {
  en: {
    title: 'Visit slip', draft: 'Not started', onCall: 'On the call', booked: 'Booked', cancelled: 'Cancelled', ended: 'Call ended',
    prefsHint: 'Optional. Fill these in and reception starts with your choice.',
    name: 'Name', namePh: 'A made-up name', visit: 'Visit', clinic: 'Clinic and doctor', day: 'Preferred day', time: 'Time of day',
    any: 'Any time', morning: 'Morning', afternoon: 'Afternoon', select: 'Not sure yet', newVisit: 'New visit', followUp: 'Follow-up',
    offered: 'Time on offer', offeredHint: 'Say “Yes, confirm” to book it, or ask for another time.',
    appointment: 'Appointment', reference: 'Reference', patient: 'Patient number', draftRef: 'Registration draft',
    stampOk: 'Confirmed', stampCancel: 'Cancelled', arrival: 'Help on arrival', yes: 'Requested', no: 'Not needed',
    change: 'Moved to', proposed: 'New time on offer',
    staff: 'Staff', waiting: 'Waiting to hear', keep: 'Keep this reference. Reception asks for it when you call back.',
    stages: {name: 'Asking your name', visit: 'Asking the visit type', support: 'Asking about help on arrival', review: 'Reading details back', complete: 'Registered'} as Record<string, string>,
    visitTypes: {'first consultation': 'First consultation', referral: 'Referral'} as Record<string, string>,
  },
  hi: {
    title: 'विज़िट पर्ची', draft: 'शुरू नहीं', onCall: 'कॉल जारी', booked: 'बुक हो गया', cancelled: 'रद्द', ended: 'कॉल समाप्त',
    prefsHint: 'वैकल्पिक। ये भरें तो रिसेप्शन आपकी पसंद से शुरू करेगा।',
    name: 'नाम', namePh: 'काल्पनिक नाम', visit: 'विज़िट', clinic: 'क्लिनिक और डॉक्टर', day: 'पसंदीदा दिन', time: 'समय',
    any: 'कोई भी समय', morning: 'सुबह', afternoon: 'दोपहर', select: 'अभी तय नहीं', newVisit: 'नई विज़िट', followUp: 'फ़ॉलो-अप',
    offered: 'प्रस्तावित समय', offeredHint: 'बुक करने के लिए “पुष्टि करें” कहें, या दूसरा समय माँगें।',
    appointment: 'अपॉइंटमेंट', reference: 'संदर्भ', patient: 'मरीज नंबर', draftRef: 'पंजीकरण ड्राफ़्ट',
    stampOk: 'पुष्टि', stampCancel: 'रद्द', arrival: 'पहुँचने पर मदद', yes: 'चाहिए', no: 'नहीं चाहिए',
    change: 'नया समय', proposed: 'प्रस्तावित नया समय',
    staff: 'स्टाफ', waiting: 'प्रतीक्षा', keep: 'यह संदर्भ संभाल कर रखें। दोबारा कॉल करने पर रिसेप्शन इसे पूछेगा।',
    stages: {name: 'नाम पूछ रहे हैं', visit: 'विज़िट का प्रकार पूछ रहे हैं', support: 'पहुँचने पर मदद के बारे में', review: 'विवरण दोहरा रहे हैं', complete: 'पंजीकृत'} as Record<string, string>,
    visitTypes: {'first consultation': 'पहली सलाह', referral: 'रेफ़रल'} as Record<string, string>,
  },
}

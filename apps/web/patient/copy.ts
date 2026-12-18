import type {OrbState} from '../orbState'
import type {IconName} from '../ui/Icons'

export type Lang = 'en' | 'hi'

// What the voice line says under the trace, per call state: [headline, helper].
export const STATE: Record<Lang, Record<OrbState, [string, string]>> = {
  en: {
    idle: ['Ready when you are', 'Press Start call. Your browser will ask to use the microphone.'],
    connecting: ['Connecting you to reception', 'Allow the microphone if your browser asks.'],
    listening: ['Listening', 'Speak normally. You can interrupt at any time.'],
    processing: ['Checking the hospital system', 'This takes a moment.'],
    speaking: ['The receptionist is speaking', 'Speak any time to interrupt.'],
    'staff-wait': ['Getting a staff member', 'Stay on the line. Someone is being called now.'],
    'staff-on': ['You are with hospital staff', 'Speak normally.'],
    ended: ['Call ended', 'Your visit slip stays on this page.'],
  },
  hi: {
    idle: ['जब चाहें, शुरू करें', 'कॉल शुरू करें दबाएँ। ब्राउज़र माइक्रोफ़ोन की अनुमति माँगेगा।'],
    connecting: ['रिसेप्शन से जोड़ रहे हैं', 'ब्राउज़र पूछे तो माइक्रोफ़ोन की अनुमति दें।'],
    listening: ['सुन रही हूँ', 'आराम से बोलें। आप कभी भी बीच में बोल सकते हैं।'],
    processing: ['अस्पताल सिस्टम में देख रही हूँ', 'बस एक पल।'],
    speaking: ['रिसेप्शनिस्ट बोल रही हैं', 'बीच में बोलकर रोक सकते हैं।'],
    'staff-wait': ['स्टाफ को बुला रहे हैं', 'कॉल पर बने रहें। किसी को अभी बुलाया जा रहा है।'],
    'staff-on': ['आप अस्पताल स्टाफ से बात कर रहे हैं', 'आराम से बोलें।'],
    ended: ['कॉल समाप्त', 'आपकी विज़िट पर्ची इस पेज पर बनी रहेगी।'],
  },
}

export const T = {
  en: {
    title: 'Talk to the hospital',
    lede: 'Book, change or check an outpatient visit by voice. Speak the way you would to a receptionist.',
    language: 'Call language',
    start: 'Start voice call', end: 'End call', mic: 'Microphone',
    sayTitle: 'Try saying',
    disclosure: 'You will speak with the hospital’s automated receptionist. Say “staff” at any time to reach a person.',
    emergency999: 'Medical emergency? Do not use this line. Call 112 or come straight to the Emergency department.',
    canTitle: 'What you can do on this call',
    can: [
      ['cal', 'Book a visit', 'I need to see a skin doctor on Monday'],
      ['refresh', 'Move or cancel a visit', 'Move my appointment to next week'],
      ['info', 'Ask about the hospital', 'Is the pharmacy open on Sunday?'],
      ['person', 'Speak to a person', 'Staff, please'],
    ] as [IconName, string, string][],
    ready: 'Have a mobile number and date of birth ready. First visit? Say “new patient” to register on this call.',
    say: ['Book an eye appointment for tomorrow morning', 'Which doctor should I see?', 'I am a new patient', 'Reschedule my appointment', 'Where is the parking?', 'Speak to staff'],
    tip: 'Use headphones if you can. The receptionist reads the time back, then you say yes to book.',
    reception: 'Reception',
    caption: 'Live captions', transcript: 'Full transcript', closeTranscript: 'Close transcript', noTranscript: 'Nothing said yet.',
    observer: 'A staff member is listening to this call.',
    failed: 'The call could not start',
    consent: 'Hospital staff may listen to calls for your safety and to improve the service.',
    capacity: 'Reception is at capacity. Try again in a minute.',
    waitTitle: 'All lines are busy',
    waitLine: (position: number, minutes: number) => `You are number ${position} in line, about ${minutes} minute${minutes === 1 ? '' : 's'}. Keep this page open.`,
    emergency: 'In a medical emergency, do not wait: call 112.',
    waitEnded: 'The lines are still busy. Please try again in a few minutes.',
    leave: 'Leave the line',
    unavailable: 'Reception is not answering. Check that the service is running and try again.',
  },
  hi: {
    title: 'अस्पताल रिसेप्शन से बात करें',
    lede: 'आवाज़ से ओपीडी विज़िट बुक करें, बदलें या जानकारी लें। वैसे ही बोलें जैसे रिसेप्शन पर बोलते हैं।',
    language: 'कॉल की भाषा',
    start: 'कॉल शुरू करें', end: 'कॉल समाप्त करें', mic: 'माइक्रोफ़ोन',
    sayTitle: 'ऐसे कहकर देखें',
    disclosure: 'आप अस्पताल की स्वचालित रिसेप्शनिस्ट से बात करेंगे। किसी व्यक्ति से बात करने के लिए कभी भी “स्टाफ” कहें।',
    emergency999: 'आपात स्थिति है? इस लाइन का उपयोग न करें। 112 पर कॉल करें या सीधे इमरजेंसी विभाग आएँ।',
    canTitle: 'इस कॉल पर आप क्या कर सकते हैं',
    can: [
      ['cal', 'विज़िट बुक करें', 'सोमवार को त्वचा के डॉक्टर से मिलना है'],
      ['refresh', 'विज़िट बदलें या रद्द करें', 'मेरा अपॉइंटमेंट अगले हफ़्ते कर दें'],
      ['info', 'अस्पताल के बारे में पूछें', 'क्या रविवार को फार्मेसी खुली है?'],
      ['person', 'किसी व्यक्ति से बात करें', 'स्टाफ से बात कराएँ'],
    ] as [IconName, string, string][],
    ready: 'मोबाइल नंबर और जन्मतिथि तैयार रखें। पहली बार आ रहे हैं? इसी कॉल पर पंजीकरण के लिए “नया मरीज” कहें।',
    say: ['कल सुबह आँखों के डॉक्टर से मिलना है', 'मुझे किस डॉक्टर को दिखाना चाहिए?', 'मैं नया मरीज हूँ', 'मेरा अपॉइंटमेंट बदलें', 'पार्किंग कहाँ है', 'स्टाफ से बात कराएँ'],
    tip: 'हो सके तो हेडफ़ोन लगाएँ। रिसेप्शनिस्ट समय दोहराएँगी, फिर बुक करने के लिए हाँ कहें।',
    reception: 'रिसेप्शन',
    caption: 'लाइव कैप्शन', transcript: 'पूरा ट्रांसक्रिप्ट', closeTranscript: 'ट्रांसक्रिप्ट बंद करें', noTranscript: 'अभी कुछ नहीं कहा गया।',
    observer: 'स्टाफ का एक सदस्य यह कॉल सुन रहा है।',
    failed: 'कॉल शुरू नहीं हो सकी',
    consent: 'आपकी सुरक्षा और बेहतर सेवा के लिए अस्पताल स्टाफ कॉल सुन सकता है।',
    capacity: 'रिसेप्शन अभी व्यस्त है। एक मिनट बाद फिर कोशिश करें।',
    waitTitle: 'सभी लाइनें व्यस्त हैं',
    waitLine: (position: number, minutes: number) => `लाइन में आपका नंबर ${position} है, लगभग ${minutes} मिनट। यह पेज खुला रखें।`,
    emergency: 'आपात स्थिति में इंतज़ार न करें: 112 पर कॉल करें।',
    waitEnded: 'लाइनें अभी भी व्यस्त हैं। कुछ मिनट बाद फिर कोशिश करें।',
    leave: 'लाइन छोड़ें',
    unavailable: 'रिसेप्शन जवाब नहीं दे रहा। सेवा चालू है या नहीं देखें और फिर कोशिश करें।',
  },
}

export const SLIP = {
  en: {
    title: 'Visit slip', draft: 'Not started', onCall: 'On the call', booked: 'Booked', cancelled: 'Cancelled', ended: 'Call ended',
    prefsHint: 'The clinic, time and reference you agree on appear here during the call.',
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
    prefsHint: 'कॉल के दौरान तय हुआ क्लिनिक, समय और रेफ़रेंस यहाँ दिखेगा।',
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

// The free-times card: what the caller can choose from while Vocura offers times. Public facts only.
export const TIMES = {
  en: {
    title: 'Free times', onOffer: 'On offer', option: (n: number) => 'Option ' + ['one', 'two', 'three'][n],
    hint: 'Say “yes, confirm” to book the time on offer, or say “option two”.',
    hintOne: 'Say “yes, confirm” to book the time on offer, or ask for another day.',
    browse: 'Ask for any of these times by its day and time.',
    full: (day: string) => day + ' is full. These are the next free times. Book one and you stay on the waiting list for ' + day + ': if a time opens that day, you are moved automatically and get a text.',
    none: 'No free times in the next three weeks. Ask for staff and they will help.',
  },
  hi: {
    title: 'खाली समय', onOffer: 'प्रस्तावित', option: (n: number) => ['पहला', 'दूसरा', 'तीसरा'][n] + ' विकल्प',
    hint: 'प्रस्तावित समय बुक करने के लिए “पुष्टि करें” कहें, या “दूसरा विकल्प” कहें।',
    hintOne: 'प्रस्तावित समय बुक करने के लिए “पुष्टि करें” कहें, या कोई दूसरा दिन माँगें।',
    browse: 'इनमें से कोई भी समय उसका दिन और समय बोलकर माँगें।',
    full: (day: string) => day + ' को जगह नहीं है। ये उसके बाद के खाली समय हैं। इनमें से एक बुक करें, आप ' + day + ' की प्रतीक्षा सूची में रहेंगे: उस दिन समय खाली होते ही आपका अपॉइंटमेंट अपने आप बदल जाएगा और मैसेज आएगा।',
    none: 'अगले तीन हफ़्तों में कोई समय खाली नहीं है। स्टाफ से बात कराएँ, वे मदद करेंगे।',
  },
}

export const WAITLIST = {
  en: {label: 'Waiting list', waiting: (day: string) => 'For ' + day + '. If a time opens, you are moved automatically and get a text.',
    moved: 'A time opened on the day you wanted. You were moved and texted.', ended: 'No longer waiting.', expired: 'The day passed; your booking stays.'},
  hi: {label: 'प्रतीक्षा सूची', waiting: (day: string) => day + ' के लिए। समय खाली होते ही अपॉइंटमेंट अपने आप बदलेगा और मैसेज आएगा।',
    moved: 'आपके चाहे दिन पर समय खाली हुआ। अपॉइंटमेंट बदल दिया गया और मैसेज भेजा गया।', ended: 'अब प्रतीक्षा में नहीं।', expired: 'वह दिन बीत गया; आपकी बुकिंग बनी रहेगी।'},
}

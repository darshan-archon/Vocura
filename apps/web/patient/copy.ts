import type {OrbState} from '../orbState'

export type Lang = 'en' | 'hi'

// What the voice line says under the trace, per call state: [headline, helper].
export const STATE: Record<Lang, Record<OrbState, [string, string]>> = {
  en: {
    idle: ['Ready when you are', ''],
    connecting: ['Calling reception', 'If your browser asks for the microphone, press Allow.'],
    listening: ['Go ahead, we’re listening', 'Talk normally. Pauses are fine.'],
    processing: ['One moment', 'Looking that up for you.'],
    speaking: ['Reception is speaking', 'You can cut in whenever you like.'],
    'staff-wait': ['Getting a person for you', 'Stay on the line. The automated receptionist has stopped.'],
    'staff-on': ['You’re talking to hospital staff', 'Talk normally.'],
    ended: ['Call ended', ''],
  },
  hi: {
    idle: ['जब चाहें, शुरू करें', ''],
    connecting: ['रिसेप्शन को कॉल लगा रहे हैं', 'ब्राउज़र माइक्रोफ़ोन के लिए पूछे तो “अनुमति दें” दबाएँ।'],
    listening: ['बोलिए, हम सुन रहे हैं', 'आराम से बोलें। बीच में रुकना ठीक है।'],
    processing: ['एक पल', 'आपके लिए देख रहे हैं।'],
    speaking: ['रिसेप्शन बोल रहा है', 'आप कभी भी बीच में बोल सकते हैं।'],
    'staff-wait': ['आपके लिए किसी को बुला रहे हैं', 'लाइन पर रहें। वर्चुअल रिसेप्शनिस्ट अभी रुकी हुई है।'],
    'staff-on': ['आप अस्पताल के स्टाफ से बात कर रहे हैं', 'आराम से बोलें।'],
    ended: ['कॉल समाप्त', ''],
  },
}

export const T = {
  en: {
    title: (name: string) => 'Talk to ' + (name || 'the hospital'),
    lede: 'Book, move or cancel a visit, or ask us anything. Just speak, in English or Hindi.',
    start: 'Call reception', again: 'Call again', end: 'End call',
    disclosure: 'An automated receptionist answers. Say “staff” at any time for a person.',
    consent: 'Your browser will ask for the microphone, or you can type. Hospital staff may listen to calls, and we listen for sounds of an emergency.',
    emergency999: 'Medical emergency? Don’t wait on this line.', emergencyCall: 'Call 112',
    emergencyOr: 'or come straight to the Emergency department.',
    needsTitle: 'What do you need?', needsHint: 'Pick one. We start the call and say it for you.',
    needs: [
      {icon: 'cal', title: 'Book a visit', text: 'Pick a doctor and a day', say: 'I want to book a visit'},
      {icon: 'refresh', title: 'Move or cancel a visit', text: 'Change one you already have', say: 'I want to change my appointment'},
      {icon: 'info', title: 'Ask a question', text: 'Fees, timings, reports, parking', say: 'I have a question about the hospital'},
      {icon: 'person', title: 'Speak to a person', text: 'We pass you to hospital staff', say: 'I want to talk to a person'},
    ],
    sayTitle: 'You can say, or tap',
    say: ['I need an eye doctor tomorrow morning', 'Which doctor should I see?', 'Move my appointment', 'Where do I park?'],
    ready: 'Have the patient’s mobile number and date of birth ready. First visit? We register you on the call.',
    factsTitle: 'Good to know',
    doctorsTitle: 'Our doctors', doctorsHint: 'The next free time for each. Press Book and we call and ask for that doctor.',
    next: 'Next free', book: 'Book', today: 'Today', tomorrow: 'Tomorrow',
    full: 'Nothing free soon', bookLabel: (name: string) => 'Call to book ' + name, bookSay: (name: string) => 'I’d like to see ' + name,
    recap: {booked: 'Your visit is booked', moved: 'Your visit has moved', cancelled: 'Your visit is cancelled', done: 'Thanks for calling',
      none: 'No visit was booked or changed on this call.',
      unclear: 'We could not confirm a booking. Check with staff before you book again.',
      asked: 'You asked about', staffAsked: 'Hospital staff have your request.', staffSpoke: 'You spoke with hospital staff.',
      read: 'Read what was said', hide: 'Clear this', clears: 'This clears itself in two minutes, to keep it private.'},
    reception: 'Reception', you: 'You', person: 'Staff',
    conversation: 'What’s being said', noTranscript: 'Everything said on the call is written here.',
    muted: ['Your microphone is off', 'Turn it on to speak, or type instead.'],
    observer: 'A staff member is listening to this call.',
    failed: 'The call didn’t start',
    capacity: 'Every line is busy. Try again in a minute.',
    waitTitle: 'You’re in the queue',
    waitLine: (position: number, minutes: number) => `You’re number ${position} in line, about ${minutes} minute${minutes === 1 ? '' : 's'}. Keep this page open and we’ll connect you.`,
    waitEnded: 'The lines are still busy. Try again in a few minutes.',
    leave: 'Leave the queue',
    unavailable: 'Reception isn’t answering right now. Try again in a minute.',
    fresh: 'Someone else calling? Start fresh', freshDone: 'Ready for the next caller.',
    textSize: 'Text size', sizes: ['Normal', 'Large', 'Largest'],
  },
  hi: {
    title: (name: string) => (name || 'अस्पताल') + ' से बात करें',
    lede: 'अपॉइंटमेंट बुक करें, बदलें, रद्द करें या कुछ भी पूछें। हिन्दी या अंग्रेज़ी में बस बोलिए।',
    start: 'रिसेप्शन को कॉल करें', again: 'फिर से कॉल करें', end: 'कॉल समाप्त करें',
    disclosure: 'कॉल पर वर्चुअल रिसेप्शनिस्ट जवाब देती है। किसी व्यक्ति से बात करनी हो तो कभी भी “स्टाफ” कहें।',
    consent: 'ब्राउज़र माइक्रोफ़ोन की अनुमति माँगेगा, या आप लिख सकते हैं। अस्पताल का स्टाफ कॉल सुन सकता है, और हम आपात स्थिति की आवाज़ों पर ध्यान देते हैं।',
    emergency999: 'आपातकाल है? इस लाइन पर न रुकें।', emergencyCall: '112 पर कॉल करें',
    emergencyOr: 'या सीधे इमरजेंसी विभाग आएँ।',
    needsTitle: 'आपको क्या चाहिए?', needsHint: 'कोई एक चुनें। हम कॉल शुरू करके आपकी ओर से कह देंगे।',
    needs: [
      {icon: 'cal', title: 'अपॉइंटमेंट बुक करें', text: 'डॉक्टर और दिन चुनें', say: 'मुझे अपॉइंटमेंट बुक करना है'},
      {icon: 'refresh', title: 'अपॉइंटमेंट बदलें या रद्द करें', text: 'जो पहले से बुक है उसे बदलें', say: 'मुझे अपना अपॉइंटमेंट बदलना है'},
      {icon: 'info', title: 'कुछ पूछें', text: 'फ़ीस, समय, रिपोर्ट, पार्किंग', say: 'मुझे अस्पताल के बारे में कुछ पूछना है'},
      {icon: 'person', title: 'किसी व्यक्ति से बात करें', text: 'हम आपको स्टाफ से जोड़ देंगे', say: 'मुझे किसी व्यक्ति से बात करनी है'},
    ],
    sayTitle: 'आप यह बोल या दबा सकते हैं',
    say: ['कल सुबह आँखों के डॉक्टर से मिलना है', 'मुझे किस डॉक्टर को दिखाना चाहिए?', 'मेरा अपॉइंटमेंट बदलना है', 'पार्किंग कहाँ है?'],
    ready: 'मरीज का मोबाइल नंबर और जन्मतिथि पास रखें। पहली बार आ रहे हैं? पंजीकरण इसी कॉल पर हो जाएगा।',
    factsTitle: 'काम की जानकारी',
    doctorsTitle: 'हमारे डॉक्टर', doctorsHint: 'हर डॉक्टर का अगला खाली समय। “बुक करें” दबाएँ, हम कॉल करके उन्हीं के लिए पूछेंगे।',
    next: 'अगला समय', book: 'बुक करें', today: 'आज', tomorrow: 'कल',
    full: 'अभी समय खाली नहीं', bookLabel: (name: string) => name + ': बुक करें', bookSay: (name: string) => 'मुझे ' + name + ' से मिलना है',
    recap: {booked: 'आपका अपॉइंटमेंट बुक हो गया', moved: 'आपका अपॉइंटमेंट बदल गया', cancelled: 'आपका अपॉइंटमेंट रद्द हो गया', done: 'कॉल करने के लिए धन्यवाद',
      none: 'इस कॉल पर कुछ बुक या बदला नहीं गया।',
      unclear: 'बुकिंग की पुष्टि नहीं हो सकी। दोबारा बुक करने से पहले स्टाफ से पूछें।',
      asked: 'आपने पूछा', staffAsked: 'आपका अनुरोध अस्पताल के स्टाफ के पास है।', staffSpoke: 'आपकी अस्पताल के स्टाफ से बात हुई।',
      read: 'बातचीत पढ़ें', hide: 'इसे हटाएँ', clears: 'आपकी निजता के लिए यह दो मिनट में अपने आप हट जाएगा।'},
    reception: 'रिसेप्शन', you: 'आप', person: 'स्टाफ',
    conversation: 'बातचीत', noTranscript: 'कॉल पर कही गई हर बात यहाँ लिखी दिखेगी।',
    muted: ['आपका माइक्रोफ़ोन बंद है', 'बोलने के लिए चालू करें, या लिखें।'],
    observer: 'एक स्टाफ सदस्य यह कॉल सुन रहे हैं।',
    failed: 'कॉल शुरू नहीं हो सकी',
    capacity: 'सभी लाइनें व्यस्त हैं। एक मिनट बाद फिर कोशिश करें।',
    waitTitle: 'आप कतार में हैं',
    waitLine: (position: number, minutes: number) => `कतार में आपका नंबर ${position} है, लगभग ${minutes} मिनट। यह पेज खुला रखें, हम आपको जोड़ देंगे।`,
    waitEnded: 'लाइनें अब भी व्यस्त हैं। कुछ मिनट बाद फिर कोशिश करें।',
    leave: 'कतार छोड़ें',
    unavailable: 'रिसेप्शन से अभी जवाब नहीं मिल रहा। एक मिनट बाद फिर कोशिश करें।',
    fresh: 'कोई और कॉल कर रहा है? नई शुरुआत करें', freshDone: 'अगले कॉलर के लिए तैयार है।',
    textSize: 'अक्षरों का आकार', sizes: ['सामान्य', 'बड़ा', 'सबसे बड़ा'],
  },
}

export const SLIP = {
  en: {
    title: 'Your visit', draft: 'Not started', onCall: 'On the call', booked: 'Booked', cancelled: 'Cancelled', ended: 'Call ended',
    prefsHint: 'When you agree a doctor and time on the call, it shows up here so you can check it.',
    name: 'Name', namePh: 'A made-up name', visit: 'Visit', clinic: 'Clinic and doctor', day: 'Preferred day', time: 'Time of day',
    any: 'Any time', morning: 'Morning', afternoon: 'Afternoon', select: 'Not sure yet', newVisit: 'New visit', followUp: 'Follow-up',
    offered: 'Time on offer', offeredHint: 'Say yes to book it, or ask for another time.',
    appointment: 'Appointment', reference: 'Reference', patient: 'Patient number', draftRef: 'Registration draft',
    arrival: 'Help on arrival', yes: 'Requested', no: 'Not needed',
    change: 'Moved to', proposed: 'New time on offer',
    staff: 'Staff', waiting: 'Waiting to hear', keep: 'Keep this reference. Reception asks for it when you call back.',
    stages: {name: 'Asking your name', visit: 'Asking the visit type', support: 'Asking about help on arrival', review: 'Reading details back', complete: 'Registered'} as Record<string, string>,
    visitTypes: {'first consultation': 'First consultation', referral: 'Referral'} as Record<string, string>,
  },
  hi: {
    title: 'आपकी विज़िट', draft: 'शुरू नहीं', onCall: 'कॉल जारी', booked: 'बुक हो गया', cancelled: 'रद्द', ended: 'कॉल समाप्त',
    prefsHint: 'कॉल पर डॉक्टर और समय तय होते ही वह यहाँ दिखेगा, ताकि आप जाँच सकें।',
    name: 'नाम', namePh: 'काल्पनिक नाम', visit: 'विज़िट', clinic: 'क्लिनिक और डॉक्टर', day: 'पसंदीदा दिन', time: 'समय',
    any: 'कोई भी समय', morning: 'सुबह', afternoon: 'दोपहर', select: 'अभी तय नहीं', newVisit: 'नई विज़िट', followUp: 'फ़ॉलो-अप',
    offered: 'प्रस्तावित समय', offeredHint: 'बुक करने के लिए हाँ कहें, या दूसरा समय माँगें।',
    appointment: 'अपॉइंटमेंट', reference: 'संदर्भ', patient: 'मरीज नंबर', draftRef: 'पंजीकरण ड्राफ़्ट',
    arrival: 'पहुँचने पर मदद', yes: 'चाहिए', no: 'नहीं चाहिए',
    change: 'नया समय', proposed: 'प्रस्तावित नया समय',
    staff: 'स्टाफ', waiting: 'प्रतीक्षा', keep: 'यह संदर्भ संभाल कर रखें। दोबारा कॉल करने पर रिसेप्शन इसे पूछेगा।',
    stages: {name: 'नाम पूछ रहे हैं', visit: 'विज़िट का प्रकार पूछ रहे हैं', support: 'पहुँचने पर मदद के बारे में', review: 'विवरण दोहरा रहे हैं', complete: 'पंजीकृत'} as Record<string, string>,
    visitTypes: {'first consultation': 'पहली सलाह', referral: 'रेफ़रल'} as Record<string, string>,
  },
}

// The free-times card: what the caller can choose from while Vocura offers times. Public facts only.
export const TIMES = {
  en: {
    title: 'Free times', onOffer: 'On offer',
    hint: 'Say yes to book the first time. Or say, or tap, the one that suits you.',
    hintOne: 'Say yes to book the time on offer, or ask for another day.',
    browse: 'Say or tap the time that suits you.',
    full: (day: string) => day + ' is full. These are the next free times. Book one and you stay on the waiting list for ' + day + ': if a time opens that day, you are moved automatically and get a text.',
    none: 'No free times in the next three weeks. Ask for staff and they will help.',
  },
  hi: {
    title: 'खाली समय', onOffer: 'प्रस्तावित',
    hint: 'पहला समय बुक करने के लिए हाँ कहें। या जो समय ठीक लगे वह बोलें या दबाएँ।',
    hintOne: 'प्रस्तावित समय बुक करने के लिए हाँ कहें, या कोई दूसरा दिन माँगें।',
    browse: 'जो समय ठीक लगे वह बोलें या दबाएँ।',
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

// What people call each department, by its code. The hospital's own name is shown beside it.
export const PLAIN: Record<Lang, Record<string, string>> = {
  en: {general: 'General medicine', eye: 'Eyes', child: 'Children', bone: 'Bones and joints', ent: 'Ear, nose and throat', skin: 'Skin'},
  hi: {general: 'सामान्य बीमारी', eye: 'आँखें', child: 'बच्चे', bone: 'हड्डी और जोड़', ent: 'नाक, कान, गला', skin: 'त्वचा'},
}

"""Which guide page a question asks for, read from what its words mean: "washroom", "toilet" and "बाथरूम" are one idea, and so
are "where", "kahan" and "कहाँ". For wordings that no pattern of dialogue_tools knows. No model, no database.

Only for sentences that the emergency rules and the safety screen have already passed. It can do no more than choose an approved
page. A denial, a symptom or two words that it does not know leave the sentence to the model, as before."""
import re
import unicodedata

# idea: the words for it in English, Hindi and romanized Hindi. "_" joins words that belong together. "~": any ending.
WORDS = """
WHERE where whereabouts which_floor which_block location located address कहां किधर कहीं kahan kahaan kaha kidhar kahin somewhere place spot area जगह jagah पता किससे kisse whom who किसे
WHEN when what_time timing timings hours time until till कब कितने_बजे समय टाइम टाइमिंग kab kitne_baje samay baje बजे तक tak
OPEN open opens opened opening close closes closed closing shut खुल~ खु बंद khul~ band
COST cost costs price prices charge charges fee fees rate rates how_much expensive कीमत शुल्क चार्ज फीस कितने_का कितने_पैसे kitne_ka kitne_paise fees fis keemat kimat shulk rent
WAIT wait waiting इंतजार intezar intezaar intzar
LONG waiting_time waiting_times wait_time how_long_do_i_have_to_wait how_much_time how_long long duration कितनी_देर कितना_समय कितना_टाइम kitni_der kitna_time kitna_samay
EARLY early earlier पहले pehle pahle
LATE late delayed traffic stuck लेट देर der
BRING bring carry लाना लाऊं लाने लेकर laana lana laun lekar leke
NEED need needed require required चाहिए chahiye
GET send get obtain collect pick_up pick receive fetch मिल~ mil~ milegi leni lena lene लेना लेनी लेने
GIVE give submit deposit donate donating देना देनी देने dena deni dene daan दान
KEEP keep leave store park parked put hand_over safe रख~ rakh~ छोड़ छोड़ना chhodna खड़ी_कर~ khadi khadi_kar~ लगाऊं
LOST lost lose losing misplaced left left_my forgot forgotten missing left_behind खो~ खू गुम~ छूट~ भूल~ रह_गया रह_गई रह_गयी kho~ gum chhoot~ chhut~ chhut choot~ bhool~ bhul~ reh_gaya reh_gayi rah_gaya
COPY copy copies duplicate another second reprint print कॉपी कापी दूसरी दूसरा डुप्लीकेट dusri dusra doosri copy nakal नकल
MISS miss missed skipped मिस miss_ho
OLD old previous past पुरानी पुराना पुराने purani purana purane
STAY stay stays staying sleep overnight रुक~ रह_सकता रह_सकती रहने ruk~ rehna reh_sakta reh_sakti
NIGHT night nights रात raat
COME aaunga aaungi आऊंगा आऊंगी come comes coming enter visit_you आना आने आ आए आऊं aana aane aa aaye aau aaun aa_sakte
HOME home house घर ghar
WITHOUT without बिना bina
SEE see meet visit visiting visitor visitors मिलने मिलना milne milna मुलाकात
TALK सलाह salah talk speak consult consultation बात baat परामर्श consulting discuss
PAY pay paid paying payment payments भुगतान bhugtan paise_de पैसे_दे
MONEY money amount पैसे पैसा paise paisa rupees
BACK back refund refunds return returned वापस वापिस wapas wapis vapas रिफंड
PAIDTWICE paid_twice double_charged charged_twice billed_twice
TWICE twice extra दो_बार do_baar
ALLOWED allowed permitted permission can_i अनुमति इजाजत ijazat
SCHOOLWORD certificate certificates सर्टिफिकेट सर्टिफिकिट प्रमाणपत्र certificate
SICKLEAVE medical sick sick_leave fitness leave_certificate मेडिकल फिटनेस
LAB lab laboratory labs pathology लैब लेबोरेटरी पैथोलॉजी
SAMPLE sample samples specimen सैंपल नमूना namuna
TEST test tests testing जांच टेस्ट jaanch janch
BLOOD blood खून रक्त ब्लड khoon khun
URINE urine stool पेशाब यूरिन peshab
SCAN x_ray x_rays xray xrays ultrasound ultrasounds sonography radiology scan mri ct एक्सरे एक्स_रे अल्ट्रासाउंड सोनोग्राफी स्कैन रेडियोलॉजी
BANK bank बैंक
DONATE डोनेट donate donation donor donating रक्तदान raktdan raktadan
VACCINE vaccine vaccines vaccinated vaccination vaccinations immunisation immunization shot shots flu jab jabs टीका टीके टीकाकरण वैक्सीन tika teeka tikakaran vaccine lagwana_tika
CHECKUP checkup checkups check_up check_ups full_body health_checkup फुल_बॉडी_चेकअप चेकअप चेक_अप
PACKAGE package packages plan पैकेज
ROOM room rooms bed beds ward wards कमरा कमरे रूम बेड वार्ड kamra kamre
PRIVATE private single deluxe shared general प्राइवेट निजी सिंगल जनरल niji
FREE free available vacant empty खाली khali उपलब्ध
ADMIT admit admitted admission admissions भर्ती bharti bharthi एडमिट surgery operation सर्जरी ऑपरेशन
PAPERS papers paper documents document paperwork कागज कागजात दस्तावेज kagaz kagaj kagzat
DESK cashier desk counter office window काउंटर डेस्क दफ्तर
PASS pass passes पास
ATTENDANT attendant attendants अटेंडेंट
DISCHARGE discharge discharged डिस्चार्ज chhutti_mil~ chutti_mil~ छुट्टी_मिल~ approved
GOHOME go_home leave_the_hospital ghar_ja~ घर_जा~
BILL bill bills billing receipt receipts invoice रसीद बिल rasid raseed
SCHEME ayushman ayushmann cghs pmjay scheme schemes yojana bharat आयुष्मान योजना सरकारी sarkari government govt
CARD card cards कार्ड
RECORD record records file files history रिकॉर्ड फाइल
COMPLAIN complain complains complaint complaints complaining unhappy rude bad_behaviour bad_behavior bad_service feedback suggestion shikayat शिकायत बदतमीजी सुझाव नाराज
SERVICE service services सेवा staff nurse behaviour behavior
ONLINE online video telephone telemedicine teleconsultation virtual phone_consultation phone_consultations telephone_consultations ऑनलाइन वीडियो video_call
DOCTOR doctor doctors dr physician डॉक्टर डाक्टर daktar
BOOKING appointment appointments booking slot booked अपॉइंटमेंट apointment
HOLIDAY holiday holidays republic_day independence_day christmas diwali holi eid new_year january_26 26_january 26_जनवरी 15_अगस्त छुट्टी_के_दिन chhutti_ke_din chutti_ke_din त्योहार दिवाली होली ईद
SMOKE smoke smoking cigarette cigarettes tobacco धूम्रपान सिगरेट बीड़ी dhumrapan
PHOTO photo photos picture pictures selfie selfies photograph record_a_video take_a_video make_a_video फोटो तस्वीर tasveer सेल्फी वीडियो_बना~ video_bana~ वीडियो_ले~ video_le~
HELPDESK help_desk information_counter information_desk enquiry inquiry reception_desk हेल्प_डेस्क पूछताछ poochtaach ask_for_help
WIFI wifi wi_fi internet वाईफाई वाई_फाई इंटरनेट
PASSWORD password पासवर्ड
CAR car cars bike bikes scooter vehicle vehicles parking two_wheeler गाड़ी गाड़ियां पार्किंग बाइक कार स्कूटर gaadi gadi
TOILET toilet toilets washroom washrooms bathroom bathrooms restroom restrooms loo शौचालय बाथरूम टॉयलेट वॉशरूम shauchalay
WATER water पानी paani pani
DRINK drinking drink पीने peene
FOOD food eat eating meal meals breakfast lunch dinner snack snacks tea coffee canteen cafeteria cafe restaurant खाना खाने कैंटीन चाय नाश्ता khana khane chai nashta
CHEMIST pharmacy chemist medical_store medical_shop dawakhana फार्मेसी दवाखाना मेडिकल_स्टोर दवा_की_दुकान दवाई_की_दुकान dawai_ki_dukan dawa_ki_dukan
MEDICINE medicine medicines दवा दवाई दवाइयां dawai dawa dawaai
SHOP shop store दुकान dukan dukaan
BUY buy purchase खरीद~ kharid~
PATIENTWORD patient patients मरीज mareez mariz marij
CLINIC opd outpatient clinic clinics ओपीडी क्लिनिक क्लीनिक
HOSPITAL hospital hospital's अस्पताल aspatal haspatal
UPI upi google_pay gpay phonepe paytm यूपीआई गूगल_पे phone_pe
CASH cash नकद कैश nakad
CREDIT credit debit क्रेडिट डेबिट
INSURANCE कैशलेस insurance cashless mediclaim policy बीमा इंश्योरेंस इंश्योरेन्स bima beema
WORKS accept accepts take_health valid chalega chalta chalegi chalti चलता चलती चलेगा चलेगी hota होता
REPORT test_results test_result report reports result results रिपोर्ट रिपोर्टें
READY ready आएगी आयेगी तैयार taiyar tayyar aayegi ayegi
TRANSPORT get_to reach directions route taxi auto bus metro पहुंच~ pahunch~ रास्ता rasta
LIFT lift lifts elevator elevators लिफ्ट
STEPS steps stairs climb ramp ramps wheelchair wheelchairs सीढ़ी सीढ़ियां रैंप व्हीलचेयर seedhi
FAMILY mother father wife husband son daughter brother sister friend uncle aunt someone relative family anyone मां माता पिता पत्नी पति बेटा बेटी भाई बहन कोई kisi koi maa papa pati patni
WITHME with_me with_us with_him with_her with_my next_to मेरे_साथ के_साथ mere_saath mere_sath ke_saath ke_sath साथ पास_कौन
BABY baby babies infant newborn बच्चे बच्चा बच्ची शिशु bacche bachche baccha child children bache
FEEDING feed feeding breastfeed breastfeeding nurse_my दूध doodh dudh
DIAPER diaper diapers nappy nappies डायपर नैपी
CHANGE change changing बदल~ badal~
CHARGEPHONE charger charging charge_my charge_it charge_a चार्जिंग फोन_चार्ज मोबाइल_चार्ज phone_charge mobile_charge
PHONE phone mobile battery फोन मोबाइल
BAG bag bags suitcase luggage belongings stuff things सामान बैग सूटकेस saman samaan
THING umbrella wallet purse keys glasses spectacles jacket watch ring id_card photo_id पर्स छाता chhata चश्मा घड़ी चाबी अंगूठी बटुआ chashma chata parse chabi ghadi batua laptop
LOCKER locker lockers cloakroom cloak_room लॉकर
TURN my_turn turn called my_number बारी नंबर_कब baari number_kab token टोकन
WEEKDAY monday tuesday wednesday thursday friday saturday sunday weekend weekends सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार संडे somwar shanivar ravivar
MANYAHEAD ahead_of_me before_me in_the_queue waiting_time waiting_times wait_time
MINUTES minutes minute मिनट minat
ARRIVE arrive arrival पहुंचना
WHATIF अगर agar what_now what_if what_happens kya_hoga क्या_होगा if ab_kya अब_क्या
MUST do_i_have_to is_it_necessary जरूरी zaroori jaruri necessary compulsory
NOTCOME couldn't_come could_not_come नहीं_आ_पाया नहीं_आ_पाई don't_come don_t_come can't_come can_t_come do_not_come not_come नहीं_आ~ nahi_aa~
""".strip().splitlines()

# page: the ideas that together ask for it. The sentence may hold one more word that is not known (two with three ideas).
PAGES = """
lost_property LOST BAG; LOST THING; LOST PHONE; BAG LOST WHERE
luggage KEEP BAG; LOCKER; BAG WHERE KEEP; KEEP THING
phone_charging CHARGEPHONE PHONE; CHARGEPHONE WHERE; PHONE CHANGE COST WHERE
baby_room FEEDING BABY WHERE; FEEDING BABY ROOM; DIAPER; DIAPER BABY; BABY CHANGE ROOM; DIAPER CHANGE WHERE; DIAPER BABY WHERE CHANGE
lab_hours LAB WHEN; LAB WHERE; LAB OPEN; LAB OPEN WEEKDAY; LAB OPEN WHEN; WHERE SAMPLE; GIVE SAMPLE; WHERE URINE GIVE SAMPLE; WHERE BLOOD TEST; WHERE GIVE BLOOD SAMPLE; WHERE TEST; WHERE URINE TEST; BLOOD TEST OPEN
home_collection HOME SAMPLE; HOME BLOOD SAMPLE; HOME BLOOD TEST; HOME TEST; HOME SAMPLE COST
imaging SCAN WHERE; SCAN WHEN; SCAN OPEN; SCAN OPEN WHEN; SCAN ROOM; SCAN ROOM WHERE
blood_bank DONATE; DONATE BLOOD; DONATE BLOOD WHERE; GIVE BLOOD WHERE; BLOOD BANK; BLOOD BANK WHEN; BLOOD BANK WHERE; BLOOD BANK OPEN
vaccination VACCINE; VACCINE WHERE; VACCINE WHEN; VACCINE OPEN; VACCINE BABY; VACCINE BABY WHERE; VACCINE CLINIC WHEN; VACCINE GIVE
health_checkup CHECKUP PACKAGE; CHECKUP PACKAGE COST; PACKAGE COST; CHECKUP COST
room_types PRIVATE ROOM; PRIVATE ROOM COST; PRIVATE ROOM FREE; ROOM FREE; ROOM COST; ROOM FREE COST
admission ADMIT PAPERS; ADMIT FAMILY BRING; ADMIT PAPERS NEED; ADMIT PAPERS BRING; ADMIT BRING; ADMIT DESK; ADMIT DESK WHERE; ADMIT WHERE; ADMIT GET
attendant_stay STAY NIGHT; STAY NIGHT PATIENTWORD; STAY NIGHT ROOM; STAY PATIENTWORD WITHME; STAY FAMILY ADMIT; STAY FAMILY ROOM; ATTENDANT; ATTENDANT PASS; ATTENDANT PASS GET; NIGHT PATIENTWORD WITHME; STAY FAMILY ADMIT WITHME
discharge DISCHARGE LONG; DISCHARGE LONG GET; DISCHARGE WHEN; DISCHARGE GOHOME; DISCHARGE GOHOME WHEN; DISCHARGE HOME WHEN; DISCHARGE LONG WHEN
refunds MONEY BACK; MONEY BACK GET; BACK GET; BACK WHEN; MONEY BACK WHEN; MONEY BACK READY WHEN; MONEY BACK READY; PAIDTWICE; PAIDTWICE MONEY BACK; PAY TWICE; TWICE MONEY; PAY BACK
duplicate_receipt BILL COPY; BILL COPY GET; BILL LOST; BILL LOST COPY; BILL COPY NEED
government_schemes SCHEME CARD; SCHEME WORKS; SCHEME CARD WORKS; SCHEME
records_copy RECORD COPY; RECORD OLD; RECORD GET; RECORD PATIENTWORD GET; RECORD COPY GET; RECORD NEED; RECORD FAMILY GET; RECORD OLD COPY; RECORD SICKLEAVE GET; RECORD SICKLEAVE OLD; RECORD SICKLEAVE COPY; RECORD SICKLEAVE COPY GET
medical_certificate SCHOOLWORD SICKLEAVE; SCHOOLWORD SICKLEAVE PHONE; SCHOOLWORD SICKLEAVE PHONE GIVE; SCHOOLWORD
feedback COMPLAIN; COMPLAIN WHERE; COMPLAIN SERVICE; COMPLAIN SERVICE HOSPITAL; COMPLAIN TALK; COMPLAIN GIVE
online_consultation ONLINE DOCTOR; ONLINE TALK; ONLINE DOCTOR TALK; ONLINE DOCTOR SEE; ONLINE BOOKING; TALK PHONE DOCTOR GET; TALK PHONE DOCTOR
walk_in WITHOUT BOOKING; WITHOUT BOOKING COME; WITHOUT BOOKING DOCTOR; WITHOUT BOOKING SEE; WITHOUT COME; MUST BOOKING; MUST BOOKING COME; MUST BOOKING NEED
late_arrival LATE COME; LATE WHATIF; LATE BOOKING; LATE; LATE MINUTES; LATE COME MINUTES
missed_visit MISS BOOKING; MISS BOOKING WHATIF; WHATIF NOTCOME; NOTCOME; BOOKING LOST; MISS WHATIF
queue TURN WHEN; TURN; LONG WAIT; LONG WAIT WHEN; LONG TURN; LONG WAIT DOCTOR; MANYAHEAD; TURN COME WHEN; TURN READY WHEN; TURN READY
public_holidays HOLIDAY OPEN; HOLIDAY OPEN CLINIC; HOLIDAY OPEN HOSPITAL; HOLIDAY DOCTOR; HOLIDAY CLINIC
smoking SMOKE WHERE; SMOKE ALLOWED; SMOKE DRINK; SMOKE
photography PHOTO; PHOTO ROOM; PHOTO ALLOWED; PHOTO DOCTOR; PHOTO CLINIC; PHOTO ROOM CLINIC; PHOTO DOCTOR SEE
help_desk HELPDESK; HELPDESK WHERE; HELPDESK WHEN; HELPDESK OPEN; HELPDESK OPEN WHEN; HELPDESK HOSPITAL WHERE
wifi WIFI; WIFI PASSWORD; WIFI PASSWORD GET; WIFI PASSWORD WHERE; WIFI FREE
parking KEEP CAR; CAR WHERE; CAR WHERE KEEP; CAR COST; CAR FREE
facilities TOILET; TOILET WHERE; WATER DRINK; WATER WHERE; WATER GET; WATER WHERE GET; WATER DRINK GET
canteen FOOD; FOOD WHERE; FOOD GET; FOOD WHERE GET; FOOD WHEN; FOOD OPEN; FOOD OPEN WHEN
pharmacy CHEMIST; SHOP MEDICINE; CHEMIST WHERE; CHEMIST WHEN; CHEMIST OPEN; CHEMIST OPEN WHEN; CHEMIST HOSPITAL; MEDICINE BUY; MEDICINE BUY WHERE; MEDICINE WHERE GET
visiting_hours SEE WHEN; SEE PATIENTWORD WHEN; PATIENTWORD GET WHEN; SEE ALLOWED WHEN; SEE FAMILY WHEN; SEE FAMILY ADMIT WHEN; SEE OPEN WHEN
opd_hours CLINIC WHEN; CLINIC OPEN; CLINIC OPEN WHEN; CLINIC WEEKDAY; OPEN WEEKDAY; CLINIC OPEN WEEKDAY; HOSPITAL OPEN WHEN; HOSPITAL OPEN WEEKDAY; DOCTOR OPEN WEEKDAY; DOCTOR WHEN COME
consultation_fee DOCTOR COST; COST SEE; TALK COST; BOOKING COST; DOCTOR SEE COST; DOCTOR TALK COST; CLINIC COST
payment_methods PAY UPI; UPI MONEY; UPI WORKS; PAY CARD; PAY CASH; CREDIT CARD; CREDIT CARD WORKS; CARD PAY WORKS; UPI; CASH WORKS; PAY CREDIT CARD
insurance INSURANCE; INSURANCE WORKS; INSURANCE CARD; INSURANCE WHERE; INSURANCE GET; INSURANCE HOSPITAL WORKS
report_collection REPORT WHERE; REPORT GET WHERE; REPORT GET
report_timing REPORT WHEN; REPORT READY; REPORT READY WHEN; REPORT GET WHEN; REPORT BLOOD READY WHEN; REPORT BLOOD WHEN; REPORT LONG; REPORT LONG READY; REPORT LONG READY WHEN; REPORT TEST WHEN; REPORT TEST READY WHEN
directions HOSPITAL WHERE; HOSPITAL TRANSPORT; TRANSPORT; TRANSPORT WHERE; HOSPITAL TRANSPORT WHERE
lifts LIFT; LIFT WHERE
accessibility STEPS; STEPS WHERE; STEPS FAMILY; STEPS FAMILY GET; STEPS COME
companions FAMILY COME WITHME; COME WITHME FAMILY; COME WITHME; NEED FAMILY WITHME
documents BRING; PAPERS NEED; PAPERS; PAPERS BRING; BRING WITHME; BRING COME; BRING BOOKING; BRING PAPERS BOOKING; PAPERS BOOKING; PAPERS NEED BOOKING
arrival EARLY COME; EARLY COME LONG; EARLY ARRIVE; LONG EARLY COME; EARLY MINUTES COME; EARLY MINUTES; EARLY LONG
billing_process BILL PAY; BILL PAY WHERE; BILL DESK; BILL DESK WHERE; BILL WHERE; BILL GIVE WHERE; MONEY GIVE WHERE; PAY WHERE
""".strip().splitlines()

FILLER = """a an the is are am was were be been do does did done i you we he she it they me us my your our his her their its this that these those
to of in on at for from by into and or also so please ok okay hello hi hey sorry excuse thanks thank just can could will would should may might must shall have has had
want like know tell say ask find go going any some there here what which how why about i'm i'd i've don t s m d ve re ll it's
used use let make made being much many today yes well actually now then there's one yesterday tomorrow think guess with mistake
क्या है हैं था थी थे हो हूं होगा होगी होते होती ही भी तो का की के को में पर से और या मैं मुझे मेरा मेरी मेरे हम हमें आप आपका आपके आपकी आपको यह ये वह वो वहां वहीं यहां इस उस अपना अपनी अपने एक कैसे कौन कौनसा
कर करना करनी करने करें करूं करते करती कराना करानी दर्ज मै करू पूछ पूछूं पूछना पूछनी पूछें उसे उसको उसका उसकी उसके इसे इसका इसकी इसके रहता रहती रहते सकता सकती सकते है। जी नमस्ते बताइए बताओ बताएं जानकारी लिए लगता लगती लगते पड़ेगा पड़ता जाना जाऊं जाए जा गया गई गयी गए ना कितना कितनी कितने कुछ कोनसा होना आज कल दे
hai hain tha thi ho hoon hun hoga hogi hote hoti hi bhi to toh ka ki ke ko mein me main par pe pai se aur ya mujhe lagane mera meri mere hum hame aap aapka aapke aapki yeh ye woh wo wahan wahi yahan is us apna apni apne ek kaise kaun
kar karna karni karne karen karein karun karte sakta sakti sakte ji namaste bataiye batao bataye jaankari jankari liye lagta padega jana jaun jaye ja gaya gayi gaye na kitna kitni kitne kuch kya hona aaj kal le poochna puchna poochun puchu use usko uska uski uske iska iski iske rehta rehti rehte rahta rahti rahte lagwana lagwani lagwane chalta""".split()
# A sentence with one of these is never a plain question about the hospital's services.
STOPS = re.compile(r"(?<![\wऀ-ॿ])(?:pain|ache|aching|hurts?|hurting|fever|bleed\w*|swollen|swelling|breath\w*|cough\w*|vomit\w*|faint\w*|dizzy|unconscious|collapsed?|"
                   r"infection|wound|burn\w*|rash|itch\w*|worse|dying|die|emergency|urgent\w*|ambulance|dose|dosage|mg|overdose|poison\w*|allerg\w*|pregnan\w*|period|ear|eyes?|stomach|chest|"
                   r"appetite|balance|weight|memory|hearing|vision|sight|"
                   r"not|no|never|nahi|nahin|nhi|cannot|can't|cancel|reschedule|cancelled|instead|"
                   r"dard|bukhar|khansi|ulti|chakkar|behosh|saans|jaldi|turant|ilaj|"
                   r"दर्द|बुखार|खून बह\S*|सूजन|सांस|खांसी|उल्टी|चक्कर|बेहोश|जल्दी|तुरंत|इमरजेंसी|एमरजेंसी|इमरजेन्सी|एंबुलेंस|नहीं|नही|मत|रद्द|इलाज|कान|आंख|पेट|सीने|वजन|भूख|घाव|चोट|दिखाना|दिखाने)(?![\wऀ-ॿ])")


def fold(text):
    text = unicodedata.normalize("NFD", text.lower()).replace("़", "").replace("ँ", "ं").replace("'", "'").replace("’", "'")
    return re.sub(r"[^\w'ऀ-ॿ]+", " ", text).strip()


IDEAS, ENDINGS, LONGEST = {}, [], 1
for line in WORDS:
    idea, *words = line.split()
    for word in words:
        word = fold(word.replace("_", " ").replace("~", "")) + ("~" if word.endswith("~") else "")
        if word.endswith("~"):
            ENDINGS.append((word[:-1], idea))
        else:
            IDEAS.setdefault(word, idea)
        LONGEST = max(LONGEST, word.count(" ") + 1)
ENDINGS.sort(key=lambda one: -len(one[0]))
FILLER = {fold(word) for word in FILLER}
RULES = [(line.split()[0], frozenset(part.split())) for line in PAGES for part in line.split(" ", 1)[1].split(";")]


def _near(word):
    """One wrong, missing or extra letter in a long word, as the speech recognition writes them."""
    if len(word) < 6:
        return None
    found = {idea for known, idea in IDEAS.items() if " " not in known and abs(len(known) - len(word)) <= 1 and len(known) > 5
             and known[0] == word[0] and _one_apart(known, word)}
    return found.pop() if len(found) == 1 else None


def _one_apart(a, b):
    if len(a) > len(b):
        a, b = b, a
    i = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), len(a))
    return a[i:] == b[i + 1:] or (len(a) == len(b) and a[i + 1:] == b[i + 1:])


def ideas(text):
    """(ideas in the text, words that mean nothing here)"""
    words, found, unknown, i = fold(text).split(), [], [], 0
    while i < len(words):
        for size in range(min(LONGEST, len(words) - i), 0, -1):
            part = " ".join(words[i:i + size])
            idea = IDEAS.get(part) or next((idea for stem, idea in ENDINGS if part.startswith(stem) and part.count(" ") == stem.count(" ")), None)
            if idea:
                break
        if not idea and part not in FILLER:
            idea = _near(part)
            if not idea:
                unknown.append(part)
        if idea:
            found.append(idea)
        i += size
    return set(found), unknown


# Ideas that say little when they are left over
LIGHT = {"GET", "NEED", "HOSPITAL", "GIVE", "FAMILY", "FREE", "WORKS", "ALLOWED", "PATIENTWORD", "COME", "SERVICE", "WITHME", "WHERE", "WHEN", "OPEN", "DESK", "GOHOME", "PASS", "MONEY"}


def pages(text):
    """[the page] that the text asks for, or []."""
    if len(text) > 160 or STOPS.search(fold(text)) or INCIDENT.search(fold(text)):
        return []
    found, unknown = ideas(text)
    if not found or len(unknown) > 1:
        return []
    best, score = [], 0
    for page, rule in RULES:
        rest = found - rule
        if rule <= found and len(rest - LIGHT) == 0 and len(rest) <= 2:
            worth = 10 * len(rule) - 3 * len(rest) - 6 * len(unknown)
            if worth > score:
                best, score = [page], worth
            elif worth == score and page not in best:
                best.append(page)
    return best if len(best) == 1 and score > 3 else []


# Something is happening to somebody here: no page is read out, whatever place is named. The safety screen has called for help
# before this; if it was wrong for once, the caller is asked again instead of hearing the hours of the canteen.
INCIDENT = re.compile(r"(?<![\wऀ-ॿ])(?:stuck in (?:the |a )?(?:lift|elevator|toilet|washroom|bathroom)|trapped|locked in|fell|fallen|falls|collapsed?|won't get up|cannot get up|"
                      r"fire|burning|smoke in|gas smell|attack\w*|hitting|fighting|swallow\w*|drank|drowning|unconscious|bleeding|"
                      r"gir (?:gaya|gayi|gaye|pad\w*)|phas\w*|aag|dhua\w*|nigal\w*|maar (?:raha|rahe|rahi)|behosh|"
                      r"गिर (?:गया|गई|गयी|गए|पड़\S*)|फंस\S*|फस \S*|आग|धुआं|निगल\S*|मार (?:रहा|रहे|रही)|बेहोश)(?![\wऀ-ॿ])")
FOLLOWS = {"WHERE", "WHEN", "COST", "OPEN", "BRING", "GET", "TALK", "NEED", "LONG", "FREE", "WORKS", "COPY", "DESK", "ALLOWED"}
WHAT_TO_DO = re.compile(r"(?:और |तो )?(?:मुझे )?(?:इसके लिए |उसके लिए )?क्या करना (?:होगा|पडेगा|है)|(?:aur |to )?(?:mujhe )?kya karna (?:hoga|padega|hai)|(?:so |and )?what (?:do|should|must) i do(?: then| now)?")
IT = re.compile(r"(?<![\wऀ-ॿ])(?:it|that|this|there|usko|use|uska|uske|iske|wahan|उसे|उसको|उसका|उसके|उसकी|इसे|इसका|इसके|इसकी|वहां)(?![\wऀ-ॿ])|^(?:और|aur|and) ")


def follows(text):
    """Is this only "where?", "until when?", "what do I bring for it?": a question with no subject of its own?"""
    said = fold(text)
    if len(said.split()) > 11 or STOPS.search(said) or INCIDENT.search(said):
        return False
    if WHAT_TO_DO.fullmatch(said):
        return True
    found, unknown = ideas(said)
    return bool(found - {"ALLOWED"}) and found <= FOLLOWS and not unknown and ("BRING" not in found or bool(IT.search(said)))


GENERAL = {"documents", "companions", "payment_methods", "arrival"}


def better(text, known):
    """The page for the sentence, given what the older patterns found: theirs, unless it is only one of the general pages."""
    if INCIDENT.search(fold(text)):
        return []
    if known and set(known) - GENERAL:
        return known
    return pages(text) or known

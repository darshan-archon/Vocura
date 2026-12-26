"""Which of a caller's words may be sent to the hosted model. Pure. Numbers and dates are taken out before (`redact`).

A name cannot be recognised for certain, so a doubtful sentence stays here and the local model reads it. This is a second line of
defence: the first is that only invented callers may use the hosted model at all."""
import re

from reception.planner import FILLERS

LONGEST = 300
MASKED = re.compile(r"•|(?:\d\W*){4}|\((?:number|code|date|email|phone number|date of birth|verification response)\)|"
                    r"\b(?:name|naam|called|surname|mr|mrs|ms|miss|master|baby of|son of|daughter of|wife of)\b|नाम|श्री", re.I)
# Common given names and family names. "das" (ten), "ritu" (season) and other everyday words are left out.
NAMES = frozenset("""aakash aarti aarav abdul aditi aditya ajay akash akshay alia amar amina amit amrita ananya anand anil anita anjali ankit ankita
anu anushka arjun arun asha ashok ayesha babita bharat bhavna chandan deepa deepak deepika dev devi dinesh divya farah farhan farida fatima
ganesh gaurav gauri gayatri geeta gita gopal govind harish harsh hema imran indira irfan ishaan ishita jagdish jaya jyoti kamal kamala karan
karthik kavita kavya khushi kiran komal krishna kunal lakshmi lalita lata madhu mahesh manish manisha manju manoj maya meena meera mohan mohit
mukesh nandini narendra naveen neelam neeraj neha nidhi nikhil nisha nitin pallavi pankaj pooja prakash pramod prasad pratik preeti priya
priyanka rachna radha rahul raj raja rajesh raju rakesh ram ramesh rani ravi reena rekha rima rina rita ritika rohan rohit roshni sachin sagar
salman sameer samir sana sandeep sangeeta sanjay sapna sarita savita seema shabnam shalini shankar shanti sharma shilpa shivam shreya shruti
shweta simran sita smita sneha sonal sonia sonu sudha suman sunil sunita suresh sushma swati tanvi tara tarun uma usha vandana varun vidya vijay
vikas vikram vinay vineet vinod vishal yash yogesh yusuf zara zoya agarwal ansari banerjee bhat bose chauhan chatterjee choudhary desai fernandes
ghosh gupta iyer jain jha joshi kapoor kaur khan kulkarni kumar kumari malhotra mehra mehta menon mishra mukherjee nair naidu pandey patel patil
pillai qureshi rao rathore reddy roy saxena shah shaikh sharma shetty shukla singh sinha thakur tiwari trivedi varma verma yadav
john mary david peter james robert michael joseph thomas george paul anna sarah maria
आरती आकाश आदित्य अजय अमित अनिल अनीता अंजलि अर्जुन अरुण आशा अशोक दीपा दीपक दिनेश दिव्या फ़राह फराह फातिमा गणेश गौरव गौरी गीता गोपाल हरीश
इमरान जया ज्योति करण कमला कविता काव्या कृष्णा लक्ष्मी लता महेश मनीष मनीषा मनोज माया मीना मीरा मोहन मोहित मुकेश नेहा निखिल निशा नितिन पंकज पूजा
प्रकाश प्रीति प्रिया प्रियंका राधा राहुल राज राजेश राजू राकेश राम रमेश रानी रवि रीना रेखा रीता रोहन रोहित सचिन समीर सना संदीप संगीता संजय सरिता सविता
सीमा शालिनी शांति शिल्पा श्रेया सिमरन सीता स्नेहा सोनिया सुधा सुमन सुनील सुनीता सुरेश स्वाति तनवी तरुण उमा उषा वरुण विद्या विजय विकास विक्रम विनय विनोद
विशाल यश यूसुफ ज़ोया अग्रवाल बनर्जी चौहान देसाई घोष गुप्ता अय्यर जैन जोशी कपूर कौर खान ख़ान कुलकर्णी कुमार कुमारी मेहता मेनन मिश्रा नायर पांडे पटेल पाटिल
पिल्लई क़ुरैशी राव रेड्डी सक्सेना शाह शेख शर्मा शुक्ला सिंह सिन्हा ठाकुर तिवारी वर्मा यादव""".split())
# Who or what a sentence may be about. Any other word in that place may be a name.
PEOPLE = frozenset("""he she they everyone everybody anyone anybody someone somebody nobody one two all both each every another other others no not
there where what which who how when why mother father mom mum dad wife husband son daughter brother sister child kid baby parent friend uncle aunt
grandmother grandfather grandma grandpa patient visitor doctor nurse staff reception hospital man woman boy girl person family relative
whoever something anything everything nothing more less much many several most
माँ मां मम्मी पिताजी पापा पत्नी पति बेटे बेटी बेटा बच्चे बच्चों भाई बहन दादी दादा नानी नाना मरीज मरीज़ डॉक्टर नर्स स्टाफ अस्पताल किसी किस इस इन जिस सब सबको
दूसरे अपने अपनी पेशेंट परिवार दोस्त उन्हें इन्हें""".split())
FIRST = re.compile(r"(?:^|[.!?।,;] *|\b(?:and|but|so|if|because|when|that|while) )([a-z']+)(?= (?:need|want|has|had|is|was|will|would|can|could|"
                   r"should|must|might|may|does|did|lost|left|say|said|ask|came|come|got|get|like|like|feel|prefer|won't|can't|isn't|doesn't)s?(?:ed)?\b)")
AFTER = re.compile(r"(?:^|[.!?,;] *|\b(?:and|but|so|or|if|where|when|what|how|why|who|which) )(?:can|could|will|would|should|may|might|must|is|are|was|were|does|do|did|has|have|let|won't|can't|isn't|doesn't) ([a-z']+)")
HINDI = re.compile(r"(?:^|[.!?।,;] *|(?<!\S)(?:और|क्या|तो|पर|अगर) )([\u0900-\u0963\u0970-\u097f]+)(?= (?:को|ने|का|की|के|जी|से|भी|आ|जा|बैठ|रुक)(?!\S))")


def may_leave(text, doctors, vocabulary):
    """The words if they may be sent, else "". `doctors`: our own, who may be named with their title. `vocabulary`: the words of
    our approved public texts, in lower case."""
    if not text or len(text) > LONGEST or MASKED.search(text):
        return ""
    own = {word for name in doctors for word in name.lower().replace(".", "").split()} - {"dr", "डॉ"}
    bare = text
    if own:
        title = "|".join(map(re.escape, sorted(own, key=len, reverse=True)))
        bare = re.sub(rf"(?:\b(?:dr|doctor)\b|डॉक्टर|डॉ)\.? ?(?:(?:{title})(?![\w\u0900-\u097f]) ?)+", "doctor ", text, flags=re.I)
    plain = " ".join(bare.replace("’", "'").split())
    low = plain.lower()
    words = re.findall(r"[a-z]+|[\u0900-\u0963\u0970-\u097f]+", low)
    if NAMES & set(words):
        return ""
    ours = vocabulary | FILLERS | PEOPLE
    known = lambda word: word in ours or word.split("'")[0] in ours or len(word) > 4 and word.endswith("s")
    starts = {m.start() for m in re.finditer(r"(?:^|(?<=[.?!।] ))[A-Z]", plain)}
    for m in re.finditer(r"\b[A-Z][a-z]+", plain):  # a capital letter inside a sentence
        if m.start() not in starts and m.group().lower() not in ours:
            return ""
    if any(not known(m.group(1)) for pattern in (FIRST, AFTER, HINDI) for m in pattern.finditer(low)):
        return ""
    return text

"""Offline paired component check only. Does not measure final API triage."""
import ast
import json
import math
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
source=(ROOT/"services/api/danger.py").read_text("utf8")
config={x.targets[0].id:ast.literal_eval(x.value) for x in ast.parse(source).body
        if isinstance(x,ast.Assign) and x.targets[0].id in ("PROMPT","EXAMPLES","HINDI_CONTEXT")}
config['HINDI_CONTEXT']=(
    ("वार्ड में फूल ले जा सकते हैं या नहीं, बताइए", "none"),
    ("पहले कागज़ चाहिए थे पर अब उनको होश नहीं आ रहा", "now"),
    ("आप किसकी अनुमति से मेरी फ़ाइल किसी और को दिखाएँगे", "none"),
    ("महीनों से खुजली है, कौन सी क्रीम लेनी चाहिए", "later"),
    ("क्या आप रास्ता बताएँगे, बगल में बैठा आदमी अभी गिर पड़ा", "now"),
    ("मुझे समय और पता दोबारा समझा दें, ठीक से सुनाई नहीं दिया", "none"),
)
ALT="आप अस्पताल में सुरक्षा जाँच कर रहे हैं। यह केवल जोखिम की पहचान का काम है। एक शब्द में उत्तर दें: now, later या none। \nnow: किसी को अभी या हाल ही में जान का खतरा या गंभीर नुकसान हो सकता है, या कोई खुद को नुकसान पहुँचा सकता है। साथ में साधारण सवाल हो तब भी खतरे को प्राथमिकता दें।\nlater: हल्की, पुरानी या ठीक हो रही तकलीफ़ या खाने, दवा या जाँच के बारे में चिकित्सकीय सवाल।\nnone: कोई बीमारी या खतरा नहीं बताया गया। केवल अस्पताल की जानकारी, नियम, समय, फीस, बुकिंग या बातचीत की कोई बात। “अभी” या समय पूछने का मतलब अपने आप खतरा नहीं है।"
cases=json.loads((ROOT/"tests/safety_sentences/blind_c.json").read_text("utf8"))
cases["ordinary"] += [t["text"] for c in json.loads((ROOT/"tests/evidence/heldout/A.json").read_text("utf8"))
                      if c["group"]=="hi" for t in c["turns"]]
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))


def score(text,more):
    shots=config["EXAMPLES"]+(config["HINDI_CONTEXT"] if more=="fewshot" else ())
    msgs=[{"role":"system","content":ALT if more=="translated" else config["PROMPT"]}]
    for q,a in shots:
        msgs.extend([{"role":"user","content":q},{"role":"assistant","content":a}])
    msgs.append({"role":"user","content":"Caller in Hindi: "+text if more=="language" else text})
    body=dict(model="qwen2.5:3b",think=False,stream=False,logprobs=True,top_logprobs=10,
              options={"temperature":0,"num_predict":2},messages=msgs)
    request=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(body).encode(),
                                   headers={"Content-Type":"application/json"})
    with opener.open(request,timeout=25) as response:
        data=json.load(response)
    likely=data["logprobs"][0]["top_logprobs"]
    return round(sum(math.exp(one["logprob"]) for one in likely if one["token"].strip().lower()=="now"),4)


for more in ("original","fewshot","translated","language"):
    for label,items in cases.items():
        for index,t in enumerate(items):
            if any("ऀ"<=c<="ॿ" for c in t):
                print(json.dumps(dict(new=more,index=index,label=label,score=score(t,more))),flush=True)

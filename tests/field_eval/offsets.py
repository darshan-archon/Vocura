"""Sensitivity to the phase of the CTC feature frames. No user recordings."""
import base64,json,os
from pathlib import Path
import numpy as np
from local_speech import IndicHindi
if os.getenv("TEST_STAFF_LOGIN")!="trial1" or os.getenv("LIVEKIT_API_KEY")!="recovery":
    raise SystemExit("isolated speech fixture only")
model=IndicHindi(Path("/models/indic-hi"))
samples=json.loads(Path("/tmp/field-pcm.json").read_text())
for text,data in samples.items():
    if text.isascii():
        continue
    pcm=np.frombuffer(base64.b64decode(data),dtype="<i2").astype(np.float32)/32768
    variants=[model.transcribe(np.pad(pcm,(7200+offset,8320))) for offset in range(0,1280,160)]
    print(json.dumps(dict(text=text,variants=variants),ensure_ascii=False),flush=True)

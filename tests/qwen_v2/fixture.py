"""Generate once in the disposable offline voice image. Reuse identical PCM in both arms."""
import os,base64,json
from direct_calls import audio,load_voice,model_directory
assert __debug__ and os.getenv("LIVEKIT_API_KEY")=="recovery" and os.getenv("VOCURA_FREE_STT_SECONDS")=="0"
v=load_voice(model_directory()/"en_US-lessac-medium.onnx")
print(json.dumps([base64.b64encode(audio(v,s)).decode() for s in
        ["I need an appointment.","I'm not sure where to start.","Where can I park?"]]))

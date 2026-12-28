"""Measure existing non-streaming HTTP calls, without changing requests or replies."""
import os
import sys
import time
import json

def emit(kind, **fields):
    print("BENCH " + json.dumps(dict(event=kind, at=time.time(), **fields)), flush=True)

if (os.getenv("LIVEKIT_API_KEY") == "recovery" and os.getenv("PGPASSWORD","").startswith("isolated-")
        and os.path.basename(sys.argv[0]) == "uvicorn"):
    import httpx
    import hashlib
    send = httpx.post

    def trace(url, **kwargs):
        if url != "http://host.docker.internal:11446/api/chat":
            return send(url, **kwargs)
        body = kwargs["json"]
        assert body["model"] == os.environ["VOCURA_MODEL"]
        info = dict(model=body["model"], start=time.time(),
                    prompt=hashlib.sha256(json.dumps({k:v for k,v in body.items() if k!="model"},
                                                     sort_keys=True).encode()).hexdigest())
        try:
            result = send(url, **kwargs)
            obj = result.json()
            info.update(code=result.status_code, actual=obj.get("model"),
                        **{k:obj.get(k) for k in ("eval_count","eval_duration","load_duration",
                                                "prompt_eval_duration","total_duration")})
            return result
        except Exception as exc:
            info["error"]=type(exc).__name__
            raise
        finally:
            emit("chat", **info)
    httpx.post = trace

# A lazy hook preserves the worker's normal model-loading order.
if os.getenv("TEST_STAFF_LOGIN")=="trial1" and os.getenv("LIVEKIT_API_KEY")=="recovery":
    import importlib.machinery as loaders

    class SpeechTrace:
        @staticmethod
        def find_spec(fullname,path,target=None):
            if fullname!="local_speech":return None
            spec=loaders.PathFinder.find_spec(fullname,path)
            original=spec.loader.exec_module
            def instrument(module):
                original(module)
                recog=module.LocalRecognizer._recognize_impl
                synth=module.LocalUtterance._run
                async def recognize(self,*args,**kwargs):
                    start=time.time()
                    try:return await recog(self,*args,**kwargs)
                    finally:emit('stt',start=start)
                async def generate(self,output_emitter):
                    start=time.time()
                    class Tap:
                        first=True
                        def __getattr__(self,name):return getattr(output_emitter,name)
                        def push(self,chunk):
                            if self.first:
                                self.first=False
                                emit('tts_pcm',start=start)
                            return output_emitter.push(chunk)
                    return await synth(self,Tap())
                module.LocalRecognizer._recognize_impl=recognize
                module.LocalUtterance._run=generate
            spec.loader.exec_module=instrument
            return spec
    sys.meta_path.insert(0,SpeechTrace)

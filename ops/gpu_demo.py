"""Loopback-only Ollama gateway for an authorized synthetic notebook demo."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
import secrets
import signal
import subprocess
import threading
import time
import urllib.request

MODEL="qwen2.5:3b"
SLOTS=threading.BoundedSemaphore(2)


def upstream(path,body=None,timeout=6):
    data=json.dumps(body).encode() if body else None
    with urllib.request.urlopen("http://127.0.0.1:11434/api/"+path,data,timeout=timeout) as response:
        return json.loads(response.read(1048576))


class Gateway(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def reply(self,status,data=None):
        blob=json.dumps(data or {}).encode()
        self.send_response(status)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)

    def authorized(self):
        return secrets.compare_digest(self.headers.get("Authorization","").encode(),
                                      ("Bearer "+self.server.token).encode())

    def do_GET(self):
        if not self.authorized():
            return self.reply(401)
        if self.path!="/health":
            return self.reply(404)
        try:
            model=next((item for item in upstream("ps")["models"] if item["name"]==MODEL),None)
            self.reply(200 if model else 503,dict(model=MODEL,loaded=bool(model),
                gpu_bytes=model.get("size_vram",0) if model else 0))
        except (OSError,KeyError,ValueError,TypeError):
            self.reply(503)

    def do_POST(self):
        if not self.authorized():
            return self.reply(401)
        if self.path!="/api/chat":
            return self.reply(404)
        if not SLOTS.acquire(False):
            return self.reply(429)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=131072:
                return self.reply(413)
            body=json.loads(self.rfile.read(length))
            if (not isinstance(body,dict) or body.get("model")!=MODEL or body.get("stream") is not False
                    or not isinstance(body.get("messages"),list) or not body["messages"]
                    or not isinstance(body.get("options",{}),dict)
                    or any(not isinstance(m,dict) or set(m)-{"role","content"} for m in body["messages"])):
                return self.reply(400)
            args={k:body[k] for k in ("model","messages","stream","format","think","logprobs","top_logprobs") if k in body}
            opts=body.get("options",{})
            args["options"]={k:opts[k] for k in ("temperature","seed","top_p","top_k","stop") if k in opts}
            args["options"]["num_predict"]=min(512,max(1,int(opts.get("num_predict",256))))
            args["keep_alive"]=-1
            result=upstream("chat",args)
            if not result.get("done") or result.get("model")!=MODEL:
                return self.reply(502)
            self.reply(200,result)
        except (ValueError,TypeError,AttributeError):
            self.reply(400)
        except OSError:
            self.reply(503)
        finally:
            SLOTS.release()


def run(token):
    if len(token)<32 or not token.isascii():
        raise ValueError("Use a dedicated 32+ character token")
    with ThreadingHTTPServer(("127.0.0.1",11999),Gateway) as server:
        server.token=token
        server.serve_forever()


if __name__=="__main__":
    def shutdown(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM,shutdown)
    token=os.environ.pop("VOCURA_GPU_TOKEN")
    proc=subprocess.Popen(["ollama","serve"],env={"PATH":os.environ["PATH"],"HOME":os.environ["HOME"],
        "OLLAMA_HOST":"127.0.0.1:11434",**{k:v for k,v in os.environ.items() if k.startswith(("CUDA","NVIDIA","LD_"))}})
    try:
        for _ in range(30):
            if proc.poll() is not None:
                raise RuntimeError("Ollama did not start")
            try:
                upstream("tags")
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError("Ollama startup timeout")
        subprocess.run(["ollama","pull",MODEL],check=True,timeout=1200,
            env={"PATH":os.environ["PATH"],"HOME":os.environ["HOME"],"OLLAMA_HOST":"127.0.0.1:11434"})
        upstream("chat",{"model":MODEL,"messages":[],"stream":False,"keep_alive":-1},120)
        if not any(m["name"]==MODEL for m in upstream("ps")["models"]):
            raise RuntimeError("Model unavailable")
        print("Ready on loopback 11999",MODEL,flush=True)
        run(token)
    finally:
        proc.terminate()
        proc.wait(timeout=10)

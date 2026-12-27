"""Run inside the API container. No tokens, hosts or customer data in output."""
import os
import httpx
import model_gate
import v4


def check():
    issues=[]
    for name,url in (("API and database","http://localhost:8000/api/health"),
                     ("Hospital","http://hospital:8100/health"),
                     ("Worker","http://livekit:8081/"),("LiveKit HTTP","http://livekit:7880/")):
        try:
            httpx.get(url,timeout=4).raise_for_status()
            print(name,"reachable")
        except httpx.HTTPError:
            issues.append(name)
    print("Google configured",bool(v4.project()),"Push configured",bool(v4.push_key()))
    if (os.getenv("SUPABASE_URL") or os.getenv("SUPABASE_PUBLISHABLE_KEY")) and not v4.project():
        issues.append("Invalid Google configuration")
    if any(os.getenv("VAPID_"+x) for x in ("PUBLIC_KEY","PRIVATE_KEY","CONTACT")) and not v4.push_key():
        issues.append("Invalid push configuration")
    remote=model_gate.remote_status()
    print("Notebook",remote)
    if os.getenv("VOCURA_SYNTHETIC_GPU")=="1" and remote!="ready":
        issues.append("Notebook")
    try:
        url=os.environ["OLLAMA_URL"]
        name=model_gate.model()
        def found(path):
            r=httpx.get(url+path,timeout=5)
            r.raise_for_status()
            return any(m["name"]==name for m in r.json()["models"])
        installed=found("/api/tags")
        loaded=found("/api/ps")
        print("Local model",name,"installed",installed,"loaded",loaded)
        if not installed:
            issues.append("Local fallback missing")
    except (KeyError,TypeError,ValueError,httpx.HTTPError):
        issues.append("Local inference")
    if os.getenv("VOCURA_GROQ_ENABLED")=="true":
        try:
            r=httpx.get("https://api.groq.com/openai/v1/models",timeout=4,
                        headers={"Authorization":"Bearer "+os.environ["GROQ_API_KEY"]})
            r.raise_for_status()
            print("Groq catalogue reachable")
        except (KeyError,httpx.HTTPError):
            issues.append("Groq")
    if issues:
        raise SystemExit("Unavailable: "+", ".join(issues))


if __name__=="__main__":
    check()

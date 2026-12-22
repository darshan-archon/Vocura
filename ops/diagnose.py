"""Print bounded non-secret observations. No model load or external probes."""
import json
import platform
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request


def capture(*args):
    try:
        return subprocess.check_output(args,timeout=10,text=True,stderr=subprocess.DEVNULL).strip()
    except (OSError,subprocess.SubprocessError):
        return None


def observe():
    data=dict(system=platform.system(),arch=platform.machine(),cpu=platform.processor(),logical=os.cpu_count(),
              free_disk=shutil.disk_usage(".").free)
    if platform.system()=="Windows":
        for name,fields in (("Processor","Name,NumberOfCores,NumberOfLogicalProcessors"),
                            ("OperatingSystem","TotalVisibleMemorySize,FreePhysicalMemory"),
                            ("VideoController","Name,AdapterRAM,DriverVersion")):
            raw=capture("powershell.exe","-NoProfile","-Command",
                        f"Get-CimInstance Win32_{name} | Select-Object {fields} | ConvertTo-Json -Compress")
            if raw:
                data[name]=json.loads(raw)
    elif Path("/proc/meminfo").exists():
        data["memory_kib"]={row.split(":")[0]:int(row.split()[1])
            for row in Path("/proc/meminfo").read_text().splitlines() if row.startswith(("MemTotal:","MemAvailable:"))}
        data["cpu"]=next((x.split(":")[-1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines()
                           if x.startswith("model name")),data["cpu"])
    elif platform.system()=="Darwin":
        data["memory"]=capture("sysctl","-n","hw.memsize")
        data["physical"]=capture("sysctl","-n","hw.physicalcpu")
    data["docker_cpus_bytes"]=capture("docker","info","--format","{{.NCPU}} {{.MemTotal}}")
    for endpoint in ("version","ps","tags"):
        try:
            with urllib.request.urlopen("http://127.0.0.1:11434/api/"+endpoint,timeout=3) as r:
                body=json.load(r)
            data[endpoint]=body["version"] if endpoint=="version" else [
                {k:m.get(k) for k in ("name","digest","size","size_vram","context_length")}
                for m in body["models"] if m.get("name")=="qwen2.5:3b"]
        except (OSError,ValueError,KeyError):
            data[endpoint]=None
    return data


if __name__=="__main__":
    print(json.dumps(observe(),indent=2))

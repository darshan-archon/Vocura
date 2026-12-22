"""Sample the isolated Compose project. No container IDs, request paths or environment."""
import argparse
from datetime import datetime, timezone
import json
import re
import subprocess
import time

def sample():
    result=subprocess.check_output(["docker","stats","--no-stream","--format",
            "{{.Name}} {{.CPUPerc}} {{.MemUsage}} {{.PIDs}}"],timeout=20,text=True)
    for line in result.splitlines():
        name,cpu,used,_,limit,pids=line.split()
        m=re.fullmatch("vocura-field-stage-(api|db|livekit|voice|web|backup|hospital)-1",name)
        if not m:
            continue
        def mib(size):
            unit=re.fullmatch(r"([0-9.]+)([KMGT]?i?B)",size)
            return round(float(unit[1])*1024**({"B":-2,"KiB":-1,"MiB":0,"GiB":1,"TiB":2}[unit[2]]),2)
        yield dict(service=m[1],cpu_pct=float(cpu.rstrip("%")),used_mib=mib(used),limit_mib=mib(limit),
                   pids=int(pids))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--samples",type=int,default=1,choices=range(1,121),metavar="1..120")
    p.add_argument("--interval",type=int,default=5,choices=range(3,61),metavar="3..60")
    args=p.parse_args()
    for i in range(args.samples):
        if i:
            time.sleep(args.interval)
        services=list(sample())
        if not services:
            raise SystemExit("No field stage services")
        print(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),services=services)),flush=True)

"""Disposable local stack. No actual secrets, persistent volumes or live providers."""
import os,secrets,subprocess
from pathlib import Path
root=Path(__file__).resolve().parent
env=dict(os.environ,VOCURA_MEDIA_IP="127.0.0.1",VOCURA_TEST_SECRET=secrets.token_hex(32))
cmd=["docker","compose","--env-file",os.devnull,"-p","v4-"+secrets.token_hex(4),
     "-f","recovery.compose.yaml","-f","v4.compose.yaml"]
try:
    subprocess.run(cmd+["up","--no-build","--pull","never","-d","--wait","--wait-timeout","90"],
                   cwd=root,env=env,check=True)
    subprocess.run(cmd+["exec","-T","api","python","-B","-"],cwd=root,env=env,
                   input=(root/"v4_gateway.py").read_bytes(),check=True,timeout=50)
    subprocess.run(["node","v4.mjs"],cwd=root,env=env,check=True,timeout=90)
finally:
    subprocess.run(cmd+["down"],env=env,cwd=root,check=True)

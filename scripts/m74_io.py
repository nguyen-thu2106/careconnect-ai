"""Atomic JSON journals: readers never observe a partially rewritten state file."""
import json,os,time,uuid
from pathlib import Path

def read_consistent(path):
    deadline=time.monotonic()+5;attempt=0
    while True:
        try:return json.loads(Path(path).read_text(encoding='utf-8'))
        except (PermissionError,FileNotFoundError,json.JSONDecodeError):
            if time.monotonic()>=deadline:raise
            time.sleep(.002+(attempt%7)*.001);attempt+=1

def write_atomic(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.tmp-'+uuid.uuid4().hex)
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str,allow_nan=False)+'\n',encoding='utf-8')
    deadline=time.monotonic()+5;attempt=0
    while True:
        try:os.replace(temporary,path);return
        except PermissionError:
            if time.monotonic()>=deadline:raise
            # Windows readers may temporarily deny delete/replace sharing.
            time.sleep(.002+(attempt%7)*.001);attempt+=1

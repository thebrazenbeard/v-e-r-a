"""Stage a minimal allowlisted public-source build, without importing it.
Run in a trusted isolated build workspace, never on a held endpoint.
"""
import argparse, hashlib, json, os, re, stat
from pathlib import Path, PurePosixPath

HERE=Path(__file__).resolve().parent
COMMIT='3f8a3157d9903005317e2fa3306479698f2fe285'
ANCHOR='STATIC = Path(__file__).with_name("static")'
GOAL=re.compile(r'^([ ]+)elif path\.path == "/api/goals/current":$',re.M)


def sha(b): return hashlib.sha256(b).hexdigest()
def blob(b): return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()


def no_redirect(p):
    for x in (p,*p.parents):
        st=x.lstat()
        if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
            raise ValueError(f'redirected path: {x}')


def patch_server(raw):
    s=raw.decode('utf-8')
    if s.count(ANCHOR)!=1 or len(list(GOAL.finditer(s)))!=1:
        raise ValueError('server patch anchors changed or ambiguous')
    s=s.replace(ANCHOR,'from .recovery_inventory import inventory\n\n'+ANCHOR,1)
    match=GOAL.search(s)
    indent=match[1]
    lines=['elif path.path == "/api/ecosystem":','    if not self._session_ok():','        return self._reject(403, "local session rejected")','    try:','        projection = inventory()','    except (OSError, ValueError, UnicodeError):','        return self._reject(503, "source inventory unavailable")','    self._send(200, projection)']
    s=s[:match.start()]+''.join(indent+x+'\n' for x in lines)+s[match.start():]
    return s.encode('utf-8')


def stage(source, output, expected):
    source=Path(os.path.abspath(source)); output=Path(os.path.abspath(output))
    no_redirect(source); no_redirect(output.parent)
    if os.path.lexists(output): raise ValueError('destination already exists')
    inputs={}; payload={}
    for name,wanted in expected.items():
        if not re.fullmatch(r'[0-9a-f]{40}',wanted): raise ValueError('invalid blob digest')
        if not re.fullmatch(r'[A-Za-z0-9_./-]+',name) or PurePosixPath(name).is_absolute() or any(x in ('.','..','') for x in name.split('/')):
            raise ValueError('invalid input path')
        p=source/name
        no_redirect(p)
        if not p.is_file() or p.stat().st_size>2000000: raise ValueError('unexpected input')
        data=p.read_bytes()
        if blob(data)!=wanted: raise ValueError(f'blob mismatch: {name}')
        inputs[name]={'git_blob':wanted,'sha256':sha(data),'bytes':len(data)}
        payload[name]=data
    payload['interface/server.py']=patch_server(payload['interface/server.py'])
    for name,src in [('codec_launcher.py','codec_launcher.py'),('interface/recovery_inventory.py','recovery_inventory.py')]:
        payload[name]=(HERE/src).read_bytes()
    for name,data in payload.items():
        if name.endswith('.py'): compile(data,name,'exec')
    receipt={'schema':'VERA_RESPONSE_ONLY_STAGE_V1','baseline_commit':COMMIT,'inputs':inputs,
             'outputs':{name:{'sha256':sha(data),'bytes':len(data)} for name,data in payload.items()},
             'classification':'source_stage_only_not_execution_clearance'}
    output.mkdir()
    for name,data in payload.items():
        p=output/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    (output/'stage-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    return receipt


def main():
    parser=argparse.ArgumentParser();parser.add_argument('source',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();manifest=json.loads((HERE/'source-lock.json').read_text())
    if manifest['commit']!=COMMIT: raise ValueError('commit mismatch')
    result=stage(args.source,args.output,manifest['files']);print(json.dumps(result,indent=2))

if __name__=='__main__':main()

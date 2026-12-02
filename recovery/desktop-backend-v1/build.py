"""Independent Windows candidate build; no deployment or application launch.
Only use on an appropriately qualified, isolated Windows runner.
"""
import argparse, hashlib, json, os, platform, struct, subprocess, sys, venv
from pathlib import Path
import prepare

HERE=Path(__file__).resolve().parent
PYTHON_VERSION=(3,13,17)

def run(args, **kwargs):
    return subprocess.run([str(x) for x in args],check=True,**kwargs)

def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('checkout',type=Path)
    parser.add_argument('wheelhouse',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    if sys.platform!='win32' or struct.calcsize('P')!=8 or platform.machine().lower() not in ('amd64','x86_64') or sys.version_info[:3]!=PYTHON_VERSION:
        raise SystemExit('Requires qualified Windows x64 / CPython 3.13.17 runner')
    checkout=args.checkout.resolve(strict=True); wheelhouse=args.wheelhouse.resolve(strict=True)
    output=args.output.absolute()
    lock=json.loads((HERE/'source-lock.json').read_text())
    if lock['commit']!=prepare.COMMIT: raise ValueError('source commit mismatch')
    head=run(['git','-C',checkout,'rev-parse','HEAD'],capture_output=True,text=True).stdout.strip()
    if head!=lock['commit']: raise ValueError('checkout revision mismatch')
    if os.path.lexists(output): raise ValueError('output exists')
    output.mkdir()
    source=output/'exact-input'; source.mkdir()
    # Read only named blobs from the separate, already reviewed public baseline.
    # No worktree scripts, hooks, private assets, or affected Vera Mono sources.
    for name,expected in lock['files'].items():
        data=run(['git','-C',checkout,'show',f'{head}:{name}'],capture_output=True).stdout
        if prepare.blob(data)!=expected: raise ValueError(f'input mismatch: {name}')
        p=source/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    stage=output/'stage'; receipt=prepare.stage(source,stage,lock['files'])
    lockfile=HERE/'requirements-build-win-x64.txt'
    allowed={line.rsplit('sha256:',1)[1].strip() for line in lockfile.read_text().splitlines() if '--hash=sha256:' in line}
    wheels=sorted(wheelhouse.iterdir())
    if len(wheels)!=len(allowed) or any(not p.is_file() or p.suffix!='.whl' for p in wheels):
        raise ValueError('wheelhouse must contain exactly locked wheels')
    actual={p.name:digest(p) for p in wheels}
    if set(actual.values())!=allowed: raise ValueError('wheelhouse digest mismatch')
    envpath=output/'build-venv'; venv.EnvBuilder(with_pip=True).create(envpath)
    python=envpath/'Scripts/python.exe'
    run([python,'-I','-m','pip','--isolated','install','--disable-pip-version-check','--no-index','--only-binary=:all:','--require-hashes','--find-links',wheelhouse,'-r',lockfile])
    run([python,'-I','-m','pip','check'])
    installed=run([python,'-I','-m','pip','list','--format=json'],capture_output=True,text=True).stdout
    packages=json.loads(installed)
    want={line.split('==')[0].lower().replace('_','-'):line.split('==')[1].split()[0] for line in lockfile.read_text().splitlines() if '--hash=sha256:' in line}
    have={p['name'].lower().replace('_','-'):p['version'] for p in packages if p['name'].lower()!='pip'}
    if have!=want: raise ValueError('installed dependency inventory mismatch')
    # Existing gateway is preserved; optional vault and Volition activation
    # are not part of this fixed response-only launcher or dependency set.
    run([python,'-I','-m','PyInstaller','--noconfirm','--clean','--noupx','--onefile','--console',
         '--name','VeraDesktopCodec','--paths',stage,'--workpath',output/'work','--distpath',output/'dist',
         '--specpath',output/'spec','--add-data',f'{stage/"interface/static"}:interface/static',
         '--add-data',f'{stage/"components.json"}:.',stage/'codec_launcher.py'],cwd=stage)
    exe=output/'dist/VeraDesktopCodec.exe'
    if not exe.is_file(): raise ValueError('expected backend executable missing')
    receipt={'schema':'VERA_DESKTOP_BUILD_V1','classification':'built_not_execution_qualified',
             'baseline_commit':head,'python_version':platform.python_version(),
             'python_executable_sha256':digest(Path(sys.executable)), 'runner_os':platform.platform(),
             'runner_image':os.environ.get('ImageOS'), 'runner_image_version':os.environ.get('ImageVersion'),
             'workflow_commit':os.environ.get('GITHUB_SHA'),'workflow_run':os.environ.get('GITHUB_RUN_ID'),
             'build_lock_sha256':digest(lockfile),'wheel_sha256':actual,'installed_distributions':packages,
             'stage_receipt_sha256':digest(stage/'stage-receipt.json'),
             'inputs':receipt['inputs'],'staged_outputs':receipt['outputs'],
             'backend':{'name':exe.name,'bytes':exe.stat().st_size,'sha256':digest(exe)},
             'application_executed':False,'attestation':'external workflow attestation required; not generated by this script'}
    (output/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt,indent=2))

if __name__=='__main__':main()

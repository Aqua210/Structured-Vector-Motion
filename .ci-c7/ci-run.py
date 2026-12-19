import sys,os,platform,pathlib,subprocess as sp,time,re,json,shlex,shutil
from pathlib import Path as P
out=P(sys.argv[1]).resolve()
out.mkdir(exist_ok=True,parents=True)
sha='93d5f8f323888394a3673ad32406f8ce15c26305'
base='2fc3ff34720ffdf53eb609a0cc57f95836dca348'
def git(*args):
    return sp.check_output(['git',*args],text=True).strip()
assert git('rev-parse','HEAD')==sha and git('log','-1','--format=%P')==base
assert not git('status','--porcelain')
os.environ['PATH']=str(P(sys.executable).parent)+os.pathsep+os.environ['PATH']
os.environ['PYTHONUTF8']='1'
import numpy,av,imageio_ffmpeg
sys.path.insert(0,str(P.cwd()))
from prototype.video_restoration.c7.media7 import resolve_ffmpeg
ff=resolve_ffmpeg()
assert not sys.flags.optimize
def save(name,x): (out/name).write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
save('environment.json',dict(sha=sha,base=base,tree=git('rev-parse','HEAD^{tree}'),start_status=git('status','--porcelain'),os=platform.platform(),python=sys.version,exe=sys.executable,numpy=numpy.__version__,av=av.__version__,libav=av.library_versions,imageio_ffmpeg=imageio_ffmpeg.__version__,ffmpeg=ff,version=sp.check_output([ff,'-version'],text=True).splitlines()[0]))
steps=[('pip-check',[sys.executable,'-m','pip','check']),('pip-list',[sys.executable,'-m','pip','freeze','--all']),('ffmpeg',[ff,'-version'])]
for step in P('.github/workflows/ci.yml').read_text().split('      - name: ')[1:]:
    if '        run: ' not in step:continue
    name=step.splitlines()[0]
    cmd=' '.join(step.split('        run: ')[1].lstrip('>').split())
    if cmd.startswith('python -m pip'):continue
    assert cmd.startswith(('python -m unittest ','python -m ruff ','python -m pyright','svm '))
    if name=='Run tests':
        steps.append(('C7',[sys.executable,'-m','unittest','discover','-s','tests','-p','test_c7_video_restoration.py','-v']))
    argv=shlex.split(cmd)
    argv[0]=sys.executable if argv[0]=='python' else shutil.which('svm')
    steps.append((name,argv))
assert len(steps)==23
summary=[]
for idx,(name,cmd) in enumerate(steps,1):
    fn='%02d.log'%idx
    now=time.time()
    with (out/fn).open('wb') as f:
        f.write((sha+'\n'+name+'\n'+str(cmd)+'\n').encode());f.flush()
        rc=sp.run(cmd,stdout=f,stderr=sp.STDOUT).returncode
        f.write(f'\nexit={rc}\n'.encode())
    t=(out/fn).read_text(encoding='utf8',errors='replace')
    detail={}
    if 'unittest' in cmd:
        m=re.search(r'^Ran (\d+) tests in ([\d.]+)s\s+(OK|FAILED)(?: \((.*)\))?',t,re.M)
        if m:
            counts={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',m[4] or '')}
            detail=dict(total=int(m[1]),passed=int(m[1])-sum(counts.values()),failures=counts.get('failures',0),errors=counts.get('errors',0),skips=counts.get('skipped',0),duration=m[2])
        if name in ('C7','Run tests'):
            detail['C7_ok']=len(re.findall(r'^test_.*\(test_c7_video_restoration\..* \.\.\. ok$',t,re.M))
            detail['media_ok']=all(re.search('^'+case+r' .* \.\.\. ok$',t,re.M) for case in ('test_exported_video_fully_decodes','test_truncated_export_is_detected_by_full_decode'))
    summary.append(dict(step=name,log=fn,exit=rc,seconds=round(time.time()-now,3),**detail))
    save('steps.json',summary)
    print(summary[-1],flush=True)
save('end.json',dict(sha=git('rev-parse','HEAD'),status=git('status','--short'),diff=sp.run(['git','diff','--exit-code','HEAD']).returncode))
assert git('rev-parse','HEAD')==sha and not git('diff','HEAD','--name-only')
assert all(s['exit']==0 and s.get('media_ok',True) and s.get('C7_ok',27)==27 for s in summary)

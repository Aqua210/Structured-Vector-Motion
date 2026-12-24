import sys,os,platform,pathlib,subprocess as sp,time,re,json,shlex,shutil
from pathlib import Path as P
out=P(sys.argv[1]).resolve()
out.mkdir(exist_ok=True,parents=True)
sha='2429d01b6a90098e5e25f549b5a71bb20978d803'
base='2cd3aa1c3042fafe6ee50adff19c94163ade9391'
def git(*args):
    return sp.check_output(['git',*args],text=True).strip()
assert git('rev-parse','HEAD')==sha and git('log','-1','--format=%P')=='69a236b8746b3fb47ec43e70a8bb241f688d75a9'
assert git('rev-parse','HEAD~1^2')==base and git('rev-parse','HEAD^{tree}')=='44ea2a7f3c6085dd9493751cf03eab5411a9ef57'
assert git('rev-parse','HEAD^^')=='a63a661580855a0cd6c39e1e833aaf66ad5f6811'
assert not git('status','--porcelain')
os.environ['PATH']=str(P(sys.executable).parent)+os.pathsep+os.environ['PATH']
os.environ['PYTHONUTF8']='1'
import numpy,av,imageio_ffmpeg
sys.path.insert(0,str(P.cwd()))
from prototype.video_restoration.c7.media7 import resolve_ffmpeg
ff=resolve_ffmpeg()
assert not sys.flags.optimize
def save(name,x): (out/name).write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8')
save('environment.json',dict(sha=sha,parent='69a236b8746b3fb47ec43e70a8bb241f688d75a9',base=base,tree=git('rev-parse','HEAD^{tree}'),start_status=git('status','--porcelain'),os=platform.platform(),python=sys.version,exe=sys.executable,numpy=numpy.__version__,av=av.__version__,libav=av.library_versions,imageio_ffmpeg=imageio_ffmpeg.__version__,ffmpeg=ff,version=sp.check_output([ff,'-version'],text=True).splitlines()[0]))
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
            detail['media_ok']=all(re.search('^'+case+r' .* \.\.\. ok$',t,re.M) for case in ('test_exported_video_fully_decodes','test_truncated_export_is_detected_by_full_decode','test_srgb_transfer_and_half_frame_quality','test_quality_limits_include_each_comparison_half'))
    summary.append(dict(step=name,log=fn,exit=rc,seconds=round(time.time()-now,3),**detail))
    save('steps.json',summary)
    print(summary[-1],flush=True)
save('end.json',dict(sha=git('rev-parse','HEAD'),status=git('status','--short'),diff=sp.run(['git','diff','--exit-code','HEAD']).returncode))
assert git('rev-parse','HEAD')==sha and not git('diff','HEAD','--name-only')
assert all(s['exit']==0 and s.get('media_ok',True) and s.get('C7_ok',41)==41 for s in summary)

assert len(steps[9:])==14 and all('svm' in str(c[0]).lower() for _,c in steps[9:])
import unittest,ast
def ids(t):
    if isinstance(t,unittest.TestSuite):
        for child in t:yield from ids(child)
    else:yield t.id()
def methods(s):return {n.name for n in ast.walk(ast.parse(s)) if isinstance(n,ast.FunctionDef) and n.name.startswith('test_')}
file='tests/test_c7_video_restoration.py'
previous=methods(git('show','HEAD^:'+file));current=methods(P(file).read_text(encoding='utf8'))
assert len(previous)==35 and len(current)==41 and previous<current
save('added.json',sorted(current-previous))
suites=[]
for n,loader,expected in [(7,unittest.TestLoader().discover('tests',pattern='test_c7_video_restoration.py'),41),(8,unittest.TestLoader().discover('tests'),684),(9,unittest.TestLoader().loadTestsFromName('research.studio-motion-reconstruction.test_armor_validation'),7)]:
    discovered=sorted(ids(loader))
    raw=(out/f'{n:02d}.log').read_text(encoding='utf8',errors='replace')
    executed=sorted(re.findall(r'^test_\S+ \(([-\w.]+)\) \.\.\.',raw,re.M))
    save(f'{n:02d}-ids.json',dict(discovered=discovered,executed=executed))
    s=summary[n-1]
    assert len(set(discovered))==len(discovered)==s['total']==s['passed']==expected
    assert executed==discovered and not any(s[k] for k in ['failures','errors','skips'])
    suites.append(set(discovered))
assert suites[0]<suites[1] and current=={x.split('.')[-1] for x in suites[0]}
print('Verified exact test identities, R2 subset, six additions, 14 CLI steps')

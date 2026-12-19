import sys, subprocess as sp, shutil,json,hashlib
from pathlib import Path as P
out=P(sys.argv[1]).resolve()
sha='93d5f8f323888394a3673ad32406f8ce15c26305'
assert sp.check_output(['git','rev-parse','HEAD'],text=True).strip()==sha
assert not sp.check_output(['git','diff','HEAD','--name-only']) and not sys.flags.optimize
out.mkdir(exist_ok=False,parents=True)
def read(p):return json.loads(p.read_text(encoding='utf8'))
def save(p,x):p.write_text(json.dumps(x,sort_keys=True,indent=2)+'\n',encoding='utf8')
def tree(d):return {p.relative_to(d).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob('*')) if p.is_file()}
def launch(*args):
    cmd=[sys.executable,'-B','-m','prototype.video_restoration.c7',*map(str,args)]
    print(sha,cmd,flush=True)
    proc=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,text=True)
    print(proc.stdout,'exit=',proc.returncode,flush=True)
    return proc
f=out/'fixture'
assert launch('fixture','--output',f,'--seed','20261202').returncode==0
orig=tree(f)
save(out/'fixture-before.json',orig)
bad=out/'altered-mask'
shutil.copytree(f/'mask',bad)
shutil.copyfile(bad/'defect/000007.png',bad/'defect/000008.png')
spaced=out/'spaced-input'
shutil.copytree(f/'input',spaced)
v=read(spaced/'video-manifest.json')
v['timebase_ticks_per_second']=24
v['frame_ticks']=list(range(0,48,2))
v.pop('bundle_digest',None)
save(spaced/'video-manifest.json',v)
def variant(tag):
    h=read(f/'hints/valid.json')
    if tag=='camera':h['camera_motion']=[]
    if tag=='confidence':h['subjects'][0]['frames'][12]['confidence']=2.0
    if tag=='interval':
        h['camera_motion']='STATIC'
        h['global_alignment']=[dict(source_index=23,target_index=24,status='SUPPORTED',confidence=.99,reference='VIEW_SPACE',semantics='GLOBAL_VIEW_TRANSLATION',translation=dict(dx=0,dy=0))]
    dst=out/(tag+'.json')
    save(dst,h)
    return dst
cases={}
for tag in ['tamper','standalone','valid','low-confidence','mismatch','forbidden-authorization','occluded','camera','confidence','interval','spaced']:
    dest=out/tag
    source=spaced if tag=='spaced' else f/'input'
    mask=bad if tag=='tamper' else f/'mask'
    hint=None if tag in ('tamper','standalone','spaced') else variant(tag) if tag in ('camera','confidence','interval') else f/'hints'/(tag+'.json')
    snapshots=[tree(source),tree(mask)]
    cmd=['run','--input',source,'--mask',mask,'--config',f/'config.json','--output',dest]
    if hint:cmd+=['--hints',hint]
    proc=launch(*cmd)
    cases[tag]=dict(exit=proc.returncode,fixture_unchanged=tree(f)==orig,inputs_unchanged=[tree(source),tree(mask)]==snapshots,published=dest.exists(),stdout=proc.stdout)
    save(out/'case-results.json',cases)
save(out/'fixture-after.json',tree(f))
assert all(d['exit']=={'tamper':2,'occluded':5}.get(k,0) and d['fixture_unchanged'] and d['inputs_unchanged'] and d['published']==(k!='tamper') for k,d in cases.items())

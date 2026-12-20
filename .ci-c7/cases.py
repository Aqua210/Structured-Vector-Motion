import sys, subprocess as sp, shutil,json,hashlib
from pathlib import Path as P
out=P(sys.argv[1]).resolve()
sha='a63a661580855a0cd6c39e1e833aaf66ad5f6811'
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
seed=sys.argv[2]
assert seed in ('20261202','20261219')
f=out/'fixture'
assert launch('fixture','--output',f,'--seed',seed).returncode==0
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
def seal(v):
    fields={k:t for k,t in v.items() if k not in ('scenario_kind','clip_id','clean_reference_in_input','bundle_digest')}
    fields['frames']=[{k:t for k,t in q.items() if k!='file'} for q in v['frames']]
    v['bundle_digest']='sha256:'+hashlib.sha256(json.dumps(fields,sort_keys=True,separators=(',',':')).encode()).hexdigest()
seal(v)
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
    def snap():return [tree(source),tree(mask),hint.read_bytes() if hint else None]
    snapshots=snap()
    cmd=['run','--input',source,'--mask',mask,'--config',f/'config.json','--output',dest]
    if hint:cmd+=['--hints',hint]
    proc=launch(*cmd)
    cases[tag]=dict(exit=proc.returncode,fixture_unchanged=tree(f)==orig,inputs_unchanged=snap()==snapshots,published=dest.exists(),stdout=proc.stdout)
    save(out/'case-results.json',cases)
controls={}
for key,diagnostic in [('duration','duration_seconds'),('duplicate','duplicate JSON key'),('number','min_confidence')]:
    dst=out/key;source=spaced;cfg=f/'config.json'
    if key=='duration':
        source=shutil.copytree(spaced,out/'duration-input')
        doc=read(source/'video-manifest.json')
        doc['duration_seconds']='3/1'
        seal(doc)
        save(source/'video-manifest.json',doc)
    elif key=='duplicate':
        cfg=out/'duplicate.json'
        cfg.write_text('{"repair":{"max_changed_fraction":"1/1000","max_changed_fraction":"1/4"}}')
    else:
        cfg=out/'number.json'
        save(cfg,{'hints':{'min_confidence':10**320}})
    def state():return [tree(source),tree(f/'mask'),cfg.read_bytes()]
    pre=state()
    proc=launch('run','--input',source,'--mask',f/'mask','--config',cfg,'--output',dst)
    controls[key]=dict(exit=proc.returncode,stdout=proc.stdout,published=dst.exists(),unchanged=pre==state())
    save(out/'controls.json',controls)
    assert pre==state() and not dst.exists() and proc.returncode==2 and diagnostic in proc.stdout and 'Traceback' not in proc.stdout
if seed=='20261202':
    import numpy as np
    from PIL import Image
    sys.path.insert(0,str(P.cwd()))
    from prototype.video_restoration.c7.media7 import export_media
    bars=out/'bars'
    im=np.zeros((256,256,3),dtype=np.uint8)
    for i,val in enumerate((0,1,2,4,8,12,16,24)):
        im[:128,32*i:32*i+32]=val
        im[128:,32*i:32*i+32]=[192 if (i>>k)&1 else 32 for k in range(3)]
    a=np.stack([im]*24);b=a[:,:,::-1,:].copy()
    for sub,frames in [('frames-original',a),('frames-repaired',b)]:
        folder=bars/sub;folder.mkdir(parents=True)
        for i,frame in enumerate(frames):Image.fromarray(frame).save(folder/f'{i:06d}.png')
    pre=tree(bars)
    report=export_media(bars,a,b)
    assert all(tree(bars)[k]==v for k,v in pre.items())
    save(bars/'bars.json',report)
    print('bars',report['status'])
save(out/'fixture-after.json' ,tree(f))
assert all(d['exit']=={'tamper':2,'occluded':5}.get(k,0) and d['fixture_unchanged'] and d['inputs_unchanged'] and d['published']==(k!='tamper') for k,d in cases.items())

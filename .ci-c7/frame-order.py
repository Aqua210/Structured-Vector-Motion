"""Second pass: check all frame pairs and decode all streams via the external FFmpeg."""
import hashlib,json,subprocess as sp,sys
from pathlib import Path
import av,numpy as np
from PIL import Image
root=Path(sys.argv[1]).resolve()
data=json.loads((root/'evidence.json').read_text(encoding='utf8'))
env=json.loads((root.parent/'environment.json').read_text(encoding='utf8'))
assert not sys.flags.optimize
assert data['sha']=='2429d01b6a90098e5e25f549b5a71bb20978d803'==env['sha']==sp.check_output(['git','rev-parse','HEAD'],text=True).strip()
def frames(path):
    return np.stack([np.array(Image.open(path/f'{i:06}.png')) for i in range(24)])
out={}
cache={}
for tag,record in data['scenarios'].items():
    p=root/tag
    src=frames(p/'frames-original')
    dst=frames(p/'frames-repaired')
    out[tag]={}
    for key,ref in [('before',src),('after',dst),('comparison',np.concatenate([src,dst],axis=2))]:
        filename=p/(key+'.mp4')
        cmd=[env['ffmpeg'],'-v','error','-xerror','-nostdin','-i',str(filename),'-map','0:v:0','-f','null','-']
        proc=sp.run(cmd,capture_output=True)
        print(tag,key,'FFmpeg exit',proc.returncode,proc.stderr.decode(errors='replace'),flush=True)
        assert proc.returncode==0
        with av.open(str(filename)) as c:
            samples=np.stack([f.to_ndarray(format='rgb24',src_colorspace='ITU709',src_color_range='MPEG',dst_color_range='JPEG') for f in c.decode(video=0)])
        assert samples.shape==ref.shape
        rgb='sha256:'+hashlib.sha256(samples.tobytes()).hexdigest()
        assert rgb==record['videos'][key]['decoded_sha256']
        if tag=='bars':
            assert np.all(ref==ref[:1])
            out[tag][key]=dict(ffmpeg_exit=0,identical_static_references=True)
            continue
        pair=(rgb,hashlib.sha256(ref.tobytes()).hexdigest())
        if pair not in cache:
            rr=ref.astype(np.int16)
            scores=np.stack([np.abs(rr-row).mean(axis=(1,2,3)) for row in samples])
            assert np.array_equal(scores.argmin(axis=1),np.arange(24))
            sep=np.partition(scores,1,axis=1)[:,1]-scores.diagonal()
            assert min(sep)>0
            cache[pair]=dict(nearest_index=scores.argmin(axis=1).tolist(),margin_dn=sep.tolist())
        out[tag][key]=dict(ffmpeg_exit=proc.returncode,**cache[pair])
(root/'frame-order.json').write_text(json.dumps(out,indent=2),encoding='utf8')
print('All three video paths in all cases verified for',data['sha'])

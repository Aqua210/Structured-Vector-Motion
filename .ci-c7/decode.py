"""Independent audit: no candidate module imports."""
import sys,subprocess as sp,json,hashlib,math
from pathlib import Path as P
from fractions import Fraction
import av,numpy as np
from PIL import Image
root=P(sys.argv[1]).resolve()
sha='2429d01b6a90098e5e25f549b5a71bb20978d803'
assert not sys.flags.optimize and sp.check_output(['git','rev-parse','HEAD'],text=True).strip()==sha
def read(p):return json.loads(p.read_text(encoding='utf8'))
def digest(data):return 'sha256:'+hashlib.sha256(data).hexdigest()
def filehash(p):return digest(p.read_bytes())
def image(p):
    with Image.open(p) as im:return np.array(im)
def frames(p):return np.stack([image(p/f'{i:06}.png') for i in range(24)])
def tree(p):return {q.relative_to(p).as_posix():filehash(q)[7:] for q in p.rglob('*') if q.is_file()}
def decode(path,before,after,c,m,exp):
    videos={}
    for key,ref in [('before',before),('after',after),('comparison',np.concatenate((before,after),axis=2))]:
        if c:assert c[key]==f'preview-{key}-tick-{ticks[k]:04d}.png' and np.array_equal(image(path/c[key]),ref[k])
        name=key+'.mp4'
        v=path/name
        meta=exp['videos'][name]
        assert filehash(v)==meta['sha256']==m['media']['files'][name]['sha256']
        assert meta['verification']==m['media']['files'][name]['verification']
        with av.open(str(v)) as container:
            assert len(container.streams)==len(container.streams.video)==1 and not container.streams.audio
            stream=container.streams.video[0]
            codec=stream.codec_context
            assert (codec.name,codec.pix_fmt,codec.width,codec.height,stream.average_rate)==('h264','yuv420p',ref.shape[2],256,12)
            assert stream.duration*stream.time_base==2
            def check_color(s):
                color=[int(s.colorspace),int(s.color_primaries),int(s.color_range),int(s.color_trc)]
                assert color==[1,1,1,13],(name,color)
                return color
            check_color(codec)
            colors=[]
            pts=[]; ts=[]; rgb=[]
            for i,frame in enumerate(container.decode(stream)):
                assert frame.pts==i and frame.pts*frame.time_base==Fraction(i,12)
                pts.append(frame.pts);ts.append(str(frame.pts*frame.time_base))
                colors.append(check_color(frame))
                rgb.append(frame.to_ndarray(format='rgb24',src_colorspace='ITU709',src_color_range='MPEG',dst_color_range='JPEG'))
            assert len(rgb)==24
        decoded=np.stack(rgb)
        error=decoded.astype('int16')-ref.astype('int16')
        scores=np.abs(error).mean((1,2,3))
        psnr=10*math.log10(255**2/np.mean(error.astype('float64')**2))
        quality={}
        parts=[('full',error)] if key!='comparison' else list(zip(['left','right'],np.split(error,2,axis=2)))
        for label,part in parts:
            maes=np.abs(part).mean((1,2,3))
            mses=(part.astype(np.float64)**2).mean((1,2,3))
            db=[float(10*math.log10(255**2/t)) if t else None for t in mses]
            quality[label]=dict(mae=maes.tolist(),psnr=db)
            for idx in range(24):
                assert maes[idx]<=2 and mses[idx]<=255**2/10000,(path.name,key,label,idx,maes[idx],db[idx])
            rec=meta['verification']['quality'][label]
            assert abs(max(maes)-rec['max_frame_mae_dn'])<1e-8
            assert abs(min(v for v in db if v is not None)-rec['min_frame_psnr_db'])<1e-8
        if key=='comparison':print(path.name,'left[13]',quality['left']['psnr'][13],flush=True)

        info=meta['verification']
        assert digest(decoded.tobytes())==info['decoded_pixel_sha256']
        assert len(rgb)==info['decoded_frames']
        assert pts==info['decoded_pts']
        if c:
            assert len(rgb)==exp['decode_verification']['decoded_frames'][name] and pts==exp['decode_verification']['decoded_pts'][name]
        for x,y in [(scores.max(),info['decoded_max_frame_rgb_mae_dn']),(scores.mean(),info['decoded_rgb_mae_dn']),(psnr,info['psnr_db'])]:assert abs(x-y)<1e-8
        videos[key]=dict(quality=quality,color_fields=['space','primaries','range','transfer'],color=colors,duration=2,file_sha256=meta['sha256'],decoded_sha256=digest(decoded.tobytes()),shape=list(decoded.shape),codec='h264',pixel_format='yuv420p',fps=12,pts=pts,times=ts,per_frame_rgb_mae=scores.tolist(),max_mae=float(scores.max()),psnr=psnr)
    return videos
f=root/'fixture'
initial=read(root/'fixture-before.json')
assert tree(f)==read(root/'fixture-after.json')==initial
cases=read(root/'case-results.json')
assert len(cases)==11 and all(x['fixture_unchanged'] and x['inputs_unchanged'] for x in cases.values())
assert cases['tamper']['exit']==2 and 'SHA-256' in cases['tamper']['stdout'] and not (root/'tamper').exists()
assert (root/'altered-mask/defect/000008.png').read_bytes()==(f/'mask/defect/000007.png').read_bytes()!=(f/'mask/defect/000008.png').read_bytes()
assert tree(root/'altered-mask').keys()==tree(f/'mask').keys()
assert [p for p,h in tree(f/'mask').items() if filehash(root/'altered-mask'/p)[7:]!=h]==['defect/000008.png']
original=frames(f/'input/frames')
roi=frames(f/'mask/roi')==255
photo=frames(f/'mask/photometric')==255
request=(frames(f/'mask/defect')==255)|(frames(f/'mask/ghost')==255)
allowed=request|photo
assert not (allowed&~roi).any()
assert int(allowed.sum())==17456
results=dict(sha=sha,files=len(initial),source_unchanged=True,tamper_rejected=True,scenarios={})
expected={'standalone':'ABSENT','valid':'USABLE','occluded':'USABLE','spaced':'ABSENT','low-confidence':'REJECTED_LOW_CONFIDENCE','mismatch':'REJECTED_MISMATCH','forbidden-authorization':'REJECTED_AUTHORIZATION_FIELD'}
base=frames(root/'standalone/frames-repaired')
auth=read(root/'standalone/run-manifest.json')['authorization']['authorization_id']
for tag in sorted(set(cases)-{'tamper'}):
    path=root/tag
    m=read(path/'run-manifest.json')
    exp=read(path/'video-export-manifest.json')
    assert m['implementation']['code_sha']==sha and m['source']['source_unchanged']
    assert m['source']['archive_matches']
    snapshots=m['source']['snapshot_sha256']
    assert {'config.json','input-manifest.json','mask-manifest.json'} <= set(snapshots)
    assert all(filehash(path/name)==d for name,d in snapshots.items())
    assert m['exit_code']==cases[tag]['exit']==(5 if tag=='occluded' else 0)
    assert m['status']==('PARTIAL' if tag=='occluded' else 'COMPLETE')
    assert m['authorization']['authorization_id']==auth
    hint=m['motion_hints']
    if tag in expected:assert hint['status']==expected[tag],(tag,hint['status'])
    else:
        assert hint['status'] in ('REJECTED_INTEGRITY','REJECTED_MISMATCH') and hint['fallback']=='STANDALONE'
        assert tree(path/'frames-repaired')==tree(root/'standalone/frames-repaired')
    before,after=frames(path/'frames-original'),frames(path/'frames-repaired')
    assert np.array_equal(before,original)
    assert np.array_equal(after,base)==(tag!='occluded')
    diff=np.any(before!=after,axis=-1)
    assert not (diff&~allowed).any() and not (diff&~roi).any()
    assert m['authorization']['support']['write_pixel_occurrences']==int(allowed.sum())
    assert m['comparison']['repair']['changed_pixels']==int(diff.sum())
    assert m['comparison']['repair']['requested_pixels']==int(request.sum())
    ticks=[i*(2 if tag=='spaced' else 1) for i in range(24)]
    assert len(m['frames'])==24 and m['source']['frame_ticks']==exp['source']['frame_ticks']==ticks
    records=[]
    for i,r in enumerate(m['frames']):
        changed=int(diff[i].sum())
        requested=int(request[i].sum())
        written=int((diff[i]&photo[i]).sum())
        assert (r['index'],r['tick'],Fraction(r['presentation_pts']))==(i,ticks[i],Fraction(i,12))
        assert r['input_pixel_sha256']==digest(before[i].tobytes()) and r['output_pixel_sha256']==digest(after[i].tobytes())
        assert r['changed_pixels']==changed and r['photometric']['written_changed_pixels']==written
        assert r['requested_pixels']==requested==r['resolved_pixels']+r['unresolved_pixels']
        status='UNRESOLVED' if r['unresolved_pixels'] else ('REPAIRED' if requested else 'ADJUSTED') if changed else 'UNCHANGED'
        assert status==r['status']
        assert r['resolved_pixels']==int((request[i]&diff[i]).sum())
        assert sum(r['unresolved_reasons'].values())==r['unresolved_pixels']
        records.append(dict(requested=requested,resolved=r['resolved_pixels'],unresolved=r['unresolved_pixels'],reasons=r['unresolved_reasons'],index=i,tick=ticks[i],pts=str(Fraction(i,12)),changed=changed,photo=written,authorized=int(allowed[i].sum()),outside=int((diff[i]&~allowed[i]).sum()),status=status,output=digest(after[i].tobytes())))
    for field in ['requested','resolved','unresolved']:
        assert sum(t[field] for t in records)==m['comparison']['repair'][field+'_pixels']
    assert not m['authorization']['motion_hint_used_for_authorization']
    assert Fraction(exp['source']['duration_seconds'])==Fraction(m['source']['duration_seconds'])==2
    assert [Fraction(t) for t in exp['source']['presentation_pts']]==[Fraction(i,12) for i in range(24)]
    k=int(diff.sum((1,2)).argmax())
    c=m['comparison']
    assert c['frame_index']==k and c['tick']==ticks[k] and c['changed_pixels']==records[k]['changed']
    if tag=='spaced':assert k==8 and ticks[k]==16 and m['source']['timebase_ticks_per_second']==24
    assert exp['decode_verification']['all_frames_decoded'] and m['media']['status']=='VERIFIED'
    videos=decode(path,before,after,c,m,exp)
    result=dict(hint=hint['status'],status=m['status'],exit=m['exit_code'],changed=int(diff.sum()),outside=0,outside_roi=0,occurrences=int(allowed.sum()),same_as_standalone=bool(np.array_equal(after,base)),preview_index=k,preview_tick=ticks[k],frames=records,videos=videos)
    results['scenarios'][tag]=result
    print(tag,{k:v for k,v in result.items() if k not in ('videos','frames')},'decoded 3 x 24 frames',flush=True)
    (root/'evidence.json').write_text(json.dumps(results,indent=2),encoding='utf8')
assert tree(f)==initial
print('verified',sha,'fixture files',len(initial),'videos',3*len(results['scenarios']))

if root.name=='20261202':
    path=root/'bars'
    media=read(path/'bars.json')
    videos=decode(path,frames(path/'frames-original'),frames(path/'frames-repaired'),None,{'media':media},{'videos':media['files']})
    results['scenarios']['bars']=dict(videos=videos)
    (root/'evidence.json').write_text(json.dumps(results,indent=2),encoding='utf8')
    print('verified additional color bars 3 x 24')

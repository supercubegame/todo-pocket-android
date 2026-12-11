#!/usr/bin/env python3
import copy, hashlib, json, tempfile
from pathlib import Path
import sys, types
sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
photo=types.ModuleType("r5_photo_contract")
photo.token=lambda m,manifest,api: f"{m['identity']['run']}-{m['identity']['attempt']}-{api}-r15"
sys.modules["r5_photo_contract"]=photo
import r15_evidence_contract as c
identity={'sha':'a'*40,'tree':'b'*40,'run':'900','attempt':'1','sql':'c'*64}; manifest='d'*64

def lane(api, root):
    cases=[]
    for cid, root_name in zip(c.CASES, ("same_title", "changed_body")):
        case=root/root_name; case.mkdir()
        files=c.CASE_ARTIFACTS[cid]; cells=[]
        for cell in c.CELLS:
            descriptors=[]
            for rel in files[cell]:
                p=case/rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes((cid+'|'+rel).encode())
                raw=p.read_bytes(); descriptors.append({'path':rel,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
            cells.append({'name':cell,'raw':descriptors})
        nonce=photo.token({'identity':identity},manifest,api)
        (case/'record.json').write_text(json.dumps({'schema':1,'manifest':manifest,'api':api,'nonce':nonce,'identity':identity}))
        cases.append({'id':cid,'case_root':root_name,'cells':cells,
                      'replay':{'artifacts':files}})
    return {'schema':2,'scope':'r15-draft-negative-controls','api':api,'identity':identity,'manifest':manifest,
            'attempt':'1','old_ab_artifacts':[],'cases':cases}

def reject(row,lane,needle):
    try: c.validate_lane(row,row['api'],identity,manifest,lane)
    except ValueError as e:
        assert needle in str(e),(needle,e); return
    raise AssertionError('mutation survived: '+needle)

with tempfile.TemporaryDirectory() as td:
    root=Path(td); lanes={}
    for api in c.APIS:
        lane_dir=root/f'device-{api}'/'r15'; lane_dir.mkdir(parents=True)
        row=lane(api,lane_dir); (lane_dir/'counterexamples.json').write_text(json.dumps(row)); lanes[api]=(lane_dir,row)
    for api,(lane_dir,row) in lanes.items(): c.validate_lane(row,api,identity,manifest,lane_dir)
    lane_dir,row=lanes[26]
    x=copy.deepcopy(row); x['old_ab_artifacts']=['old']; reject(x,lane_dir,'old-A-B')
    x=copy.deepcopy(row); x['cases'][1]['case_root']='/tmp/outside'; reject(x,lane_dir,'case roots')
    x=copy.deepcopy(row); x['cases'][1]['case_root']='same_title'; reject(x,lane_dir,'case roots')
    x=copy.deepcopy(row); x['cases'][1]['cells'][2]['raw'][0]['bytes']+=1; reject(x,lane_dir,'byte count')
    x=copy.deepcopy(row); x['cases'][0]['cells'][0]['raw'][0]['sha256']='0'*64; reject(x,lane_dir,'raw hash')
    x=copy.deepcopy(row); x['cases'][1]['cells'][2]['name']='final_after'; reject(x,lane_dir,'four raw cells')
    x=copy.deepcopy(row); x['cases']=x['cases'][:1]; reject(x,lane_dir,'exactly two')
    x=copy.deepcopy(row); x['cases'][1]['replay']['artifacts']['recovery_ui']=[]; reject(x,lane_dir,'artifact map')
    x=copy.deepcopy(row); x['cases'][1]['cells'][3]['raw'][0]=copy.deepcopy(x['cases'][1]['cells'][2]['raw'][0]); reject(x,lane_dir,'case file list/mapping')
    x=copy.deepcopy(row); (lane_dir/'changed_body'/'record.json').write_text(json.dumps({'identity':identity,'manifest':manifest,'api':26,'nonce':'stale'})); reject(x,lane_dir,'nonce')
    x=copy.deepcopy(row); x['cases'][1]['case_root']='../same_title'; reject(x,lane_dir,'case roots')
    # Missing API34 must fail before attempting any replay import.
    (root/'device-34'/'r15'/'counterexamples.json').unlink()
    try: c.validate_report(root,identity,manifest)
    except ValueError as e: assert 'missing R15 API34' in str(e)
    else: raise AssertionError('missing API34 survived')
print('PASS: R15 raw four-cell contract; case-root/file-map/nonce/hash/API26+34 mutations rejected')

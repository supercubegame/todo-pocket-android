"""Host-only controls; made-up emulator streams, no Android claims."""
import sys,json,shutil,tempfile
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import task6466_hosted as h, task6466_postbuild as p

def main():
 with tempfile.TemporaryDirectory() as td:
  t=Path(td);out=t/'report';out.mkdir();sealed=t/'pair';sd=sealed/'sealed';sd.mkdir(parents=True);(sd/'app.apk').write_bytes(b'app');(sd/'android-test.apk').write_bytes(b'test');commit,tree=h.identity(ROOT);pair=dict(schema=3,mode='HOSTED_ACTUAL',source_commit=commit,source_tree=tree,pair_nonce='e'*32,run_id='777',run_attempt='1',artifacts={k:dict(path='sealed/'+v,sha256=h.sha(sd/v)) for k,v in [('app','app.apk'),('android_test','android-test.apk')]});(sealed/'pair.json').write_text(json.dumps(pair));args=SimpleNamespace(root=ROOT,sealed=sealed,output=out)
  for lane in h.LANES:
   suite,api=lane.split('-api');d=out/lane;d.mkdir();shutil.copytree(sd,d/'installed');f=p.write_raw(t,pair,suite,int(api));raw=d/'runner.raw.txt';raw.write_text(f.read_text().split('\n',1)[1].replace('TASK6466_DISPATCH','INSTRUMENTATION_RESULT: stream=TASK6466_DISPATCH',1));row=dict(job_id=lane,lane=lane,status='PASS',serial='emulator-5554',runner_id=lane,serial_scope='per-hosted-runner',source_commit=commit,source_tree=tree,pair_nonce=pair['pair_nonce'],run_id='777',run_attempt='1',process_exit=0,app_sha256=h.sha(sd/'app.apk'),android_test_sha256=h.sha(sd/'android-test.apk'),installed_readback={k:dict(path='installed/'+Path(v['path']).name) for k,v in pair['artifacts'].items()},raw_evidence=raw.name,raw_sha256=h.sha(raw));(d/'lane.json').write_text(json.dumps(row))
  assert h.report(args)==0;d=out/'task66-api34';f=d/'runner.raw.txt';f.write_text(f.read_text().replace('initial_real_repository_query','unknown'));row=json.loads((d/'lane.json').read_text());row['raw_sha256']=h.sha(f);(d/'lane.json').write_text(json.dumps(row));assert h.report(args)!=0;shutil.rmtree(out/'task64-api26');assert h.report(args)!=0;print('HOST ONLY: 4-lane replay; rewritten raw with matching hash and missing lane both rejected')
if __name__=='__main__':main()

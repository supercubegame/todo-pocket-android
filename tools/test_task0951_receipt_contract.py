"""Controlled good/negative reports; optional immutable historical replay (old pin)."""
import sys,tempfile,zipfile,json,shutil,subprocess,importlib.util,re
from pathlib import Path
import task0951_review_orchestrator as c
from task0951_postbuild_lane import CASES

def run():
 with tempfile.TemporaryDirectory() as td:
  t=Path(td);c.selftest(t/'sim');src=t/'sim/collected';lane=src/'task0951-worker-api-34';raw=lane/'runner.raw';base=raw.read_text()
  for key in ['target_before_bytes','target_before_steps_bytes','target_after_bytes','target_after_steps_bytes']:
   # Remove the field only from normal roundtrip; the three other cases stay untouched.
   first,*rest=base.splitlines(True);first,count=re.subn(' '+key+r'=\d+','',first);assert count==1;raw.write_text(first+''.join(rest));r=c.report(src,t/'report');assert r['verdict']=='FAIL' and key in r['workers'][1]['error'];raw.write_text(base)
  raw.write_text(re.sub(r' target_after_bytes=\d+',' target_after_bytes=9999',base,count=1));assert 'length mismatch' in c.report(src,t/'report')['workers'][1]['error'];raw.write_text(base)
  (lane/'duplicate').mkdir();shutil.copyfile(lane/'worker-result.json',lane/'duplicate/worker-result.json');assert c.report(src,t/'report')['verdict']=='FAIL';shutil.rmtree(lane/'duplicate');lane.rename(src/'task0951-worker-api-340');assert c.report(src,t/'report')['verdict']=='FAIL';(src/'task0951-worker-api-340').rename(lane);assert c.report(src,t/'report')['verdict']=='PASS'
  print('CONTROLLED good + 4 missing fields + incorrect length + duplicate + wrong lane: PASS')
  if len(sys.argv)==4:
   # Historical source identity rules, but current discovery and receipt checks. Never alter original raw bytes.
   f=t/'historic.py';f.write_bytes(subprocess.check_output(['git','show','a83c47d70a15b1bd7dd5c0a6f34badd8730a6dc5:tools/task0951_review_orchestrator.py']));spec=importlib.util.spec_from_file_location('historic',f);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);h=t/'history';
   for zname,folder in zip(sys.argv[1:],['task0951-pair','task0951-worker-api-26','task0951-worker-api-34']):
    with zipfile.ZipFile(zname) as z:
     loc=h/folder;loc.mkdir(parents=True)
     for n in ['pair.json','app.apk','test.apk','runner.raw','worker-result.json']:
      if n in z.namelist():(loc/n).write_bytes(z.read(n))
   old=c.read_pair
   try:c.read_pair=m.read_pair;r=c.report(h,t/'historic-report')
   finally:c.read_pair=old
   assert r['verdict']=='FAIL' and [w['api'] for w in r['workers']]==[26,34] and all('invalid byte length target_before_bytes' in w['error'] for w in r['workers']);print('ACTUAL ROUND 4 unchanged raw, both worker paths found, both rejected on target_before_bytes. HISTORICAL FAIL PRESERVED')
if __name__=='__main__':run()

import os,sys,json,traceback,subprocess
from pathlib import Path
import task6466_hosted as h
from task6466_execution import inspect_device,install,installed_readback,SubprocessAdapter
PHASES=('resume_cold','resume_guard','category_search_ui','today_search');RUNNER='com.supercubegame.pockettodo.V12DeviceTest';LANES=[f'{s}-api{n}' for s in PHASES for n in (26,34)]
def worker():
 root=Path(os.environ['RUNNER_TEMP']);out=root/'worker-output';out.mkdir(exist_ok=True);phase=os.environ['PHASE'];api=int(os.environ['API']);stage='source';rid=os.environ['GITHUB_RUN_ID'];sha=os.environ['GITHUB_SHA'];row={'phase':phase,'api':api,'run':rid,'commit':sha,'status':'FAIL'}
 try:
  assert phase=='resume_save26' and api==26;pair=h.load_pair(root/'pair');assert (pair['source_commit'],pair['run_id'],pair['runner_class'],str(pair['run_attempt']))==('5ed7dc217e9b3ae9477ca701d28198162e617cd9','49490578298',RUNNER,'1');assert {k:v['sha256'] for k,v in pair['artifacts'].items()}=={'app':'bf9517553543646b9b2a395539f3bdd5d275c4054b7cf4dee2b0cf013f867a3e','android_test':'fc3dc086e04746138bf51800509a8db8705d9ae635754b7705648fc06654fd61'};row['pair_run']=pair['run_id'];a=SubprocessAdapter();dev=inspect_device(a,'emulator-5554',api);assert dev['qemu']=='1';row['device']=dev
  stage='install-readback';row['installed']={}
  for role,pkg in [('app',h.APP_PACKAGE),('android_test',h.TEST_PACKAGE)]:
   itm=pair['artifacts'][role];install(a,'emulator-5554',pkg,root/'pair'/itm['path']);r=installed_readback(a,'emulator-5554',pkg,out/(role+'.apk'));assert r['sha256']==itm['sha256'];row['installed'][role]=r['sha256']
  stage='observe-single-save';from save26_observe import run
  from r5_photo_device import Wire,keep_failure
  w=Wire(out,rid,api)
  try:run(w,root);row['status']='PASS'
  except Exception as exc:keep_failure(w,exc,traceback.format_exc());raise
 except Exception as e:row['first_stage']=stage;row['error']=repr(e);row['trace']=traceback.format_exc();raise
 finally:(out/'result.json').write_text(json.dumps(row,indent=2))
if __name__=='__main__':worker()

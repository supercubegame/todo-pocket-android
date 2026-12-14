import os,sys,json,traceback,subprocess
from pathlib import Path
import task6466_hosted as h
from task6466_execution import inspect_device,install,installed_readback,SubprocessAdapter
PHASES=('activity_archive29','field_archive29');RUNNER='com.supercubegame.pockettodo.V12DeviceTest';LANES=[f'{s}-api{n}' for s in PHASES for n in (26,34)]
def verify(raw,phase):
 lines=raw.splitlines();assert phase in PHASES and lines.count('ARCHIVE29 '+phase+' cancel archive reopen restore reopen sibling_isolated cells_equal PASS')==1 and lines.count('DEVICE_DATABASE_RESULT '+phase+' 2/2 PASS')==1 and [l for l in lines if l.startswith('INSTRUMENTATION_CODE:')]==['INSTRUMENTATION_CODE: -1'] and 'DEVICE_DATABASE_FAILED' not in raw,'incomplete archive receipt'
def worker():
 root=Path(os.environ['RUNNER_TEMP']);out=root/'worker-output';out.mkdir(exist_ok=True);phase=os.environ['PHASE'];api=int(os.environ['API']);stage='source';rid=os.environ['GITHUB_RUN_ID'];sha=os.environ['GITHUB_SHA'];row={'phase':phase,'api':api,'run':rid,'commit':sha,'status':'FAIL'}
 try:
  assert phase in PHASES and api in (26,34);pair=h.load_pair(root/'pair');assert (pair['source_commit'],pair['run_id'],pair['runner_class'],str(pair['run_attempt']))==(sha,rid,RUNNER,'1');a=SubprocessAdapter();dev=inspect_device(a,'emulator-5554',api);assert dev['qemu']=='1';row['device']=dev
  stage='install-readback';row['installed']={}
  for role,pkg in [('app',h.APP_PACKAGE),('android_test',h.TEST_PACKAGE)]:
   itm=pair['artifacts'][role];install(a,'emulator-5554',pkg,root/'pair'/itm['path']);r=installed_readback(a,'emulator-5554',pkg,out/(role+'.apk'));assert r['sha256']==itm['sha256'];row['installed'][role]=r['sha256']
  stage='instrument';cmd=['adb','-s','emulator-5554','shell','am','instrument','-w','-r','-e','phase',phase,'-e','expectedApi',str(api),pair['runner_component']];row['argv']=cmd
  with (out/'instrument.txt').open('wb') as log:
   ret=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=180);assert ret.returncode==0,'instrument shell failed'
  stage='receipt';raw=(out/'instrument.txt').read_text();verify(raw,phase)
  row['status']='PASS'
 except Exception as e:row['first_stage']=stage;row['error']=repr(e);row['trace']=traceback.format_exc();raise
 finally:(out/'result.json').write_text(json.dumps(row,indent=2))
if __name__=='__main__':
 if sys.argv[1]=='build':
  h.RUNNER_CLASS=RUNNER;h.COMPONENT=h.TEST_PACKAGE+'/'+RUNNER;h.GRADLE_PROPERTY='-PpocketTask6466Runner=false';h.LANES=LANES;sys.exit(h.main())
 worker()

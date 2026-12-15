"""Device-only dispatch; a fresh emulator and independent evidence per phase."""
import os,json,sys,subprocess,traceback
from pathlib import Path
from task6466_hosted import load_pair
from task6466_execution import SubprocessAdapter,installed_readback,inspect_device,install,TEST_PACKAGE,APP_PACKAGE
import verify_activity_schedules as rules,verify_schedule_book as book
PAIR='49423412144';COMMIT='d1430ba9fe87b0207188d710203936f9c4444e33';HASHES={'app':'c36b59134456f6b77253890dd38008a57a43c7d30d951fb1e4d595d598918e21','android_test':'ec3cde53810317f8287c0fc6061d0dcca7ef63f8e99188670bef2f5ee940cb07'}
def main():
 root=Path(os.environ['RUNNER_TEMP']).resolve();out=root/'worker-output';out.mkdir(exist_ok=True);ph=os.environ['PHASE'];api=int(os.environ['API']);r=dict(status='FAIL',phase=ph,api=api,run=os.environ['GITHUB_RUN_ID'],test_commit=os.environ['GITHUB_SHA'],pair_run=os.environ['GITHUB_RUN_ID'],installed={});stage='pair';serial='emulator-5554'
 try:
  assert api in (26,34) and ph in ('activity_schedule','schedule_book_ui');p=load_pair(root/'pair');assert p['source_commit']==r['test_commit'] and str(p['run_id'])==r['run'] and str(p['run_attempt'])=='1' and p['runner_component']==TEST_PACKAGE+'/com.supercubegame.pockettodo.V12DeviceTest';a=SubprocessAdapter();stage='install';r['device']=inspect_device(a,serial,api);assert r['device']['qemu']=='1'
  for role,pkg in [('app',APP_PACKAGE),('android_test',TEST_PACKAGE)]:
   art=p['artifacts'][role];install(a,serial,pkg,root/'pair'/art['path']);r['installed'][role]=installed_readback(a,serial,pkg,out/(role+'.apk'))['sha256'];assert r['installed'][role]==art['sha256']
  os.chdir(out)
  if ph=='schedule_book_ui':stage='prepare-synthetic-book';book.stage('adb',serial,api,APP_PACKAGE)
  stage='instrument';cmd=['adb','-s',serial,'shell','-n','-T','am','instrument','-w','-r','-e','phase',ph,'-e','expectedApi',str(api),p['runner_component']];r['argv']=cmd
  with open('instrument.txt','wb') as f:subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,timeout=190,check=True)
  stage='validate-device-receipt';r['checks']=list((rules if ph=='activity_schedule' else book).parse(Path('instrument.txt').read_text(),api));r['status']='PASS'
 except Exception as e:r.update(first_stage=stage,error=repr(e),trace=traceback.format_exc());raise
 finally:
  for n in ('filter-tree.txt','filter-failure.png'):
   v=subprocess.run(['adb','-s',serial,'exec-out','run-as',APP_PACKAGE,'cat','files/'+n],capture_output=True,timeout=15)
   if not v.returncode and v.stdout:(out/n).write_bytes(v.stdout)
  (out/'result.json').write_text(json.dumps(r,ensure_ascii=False,indent=2))
if __name__=='__main__':main()

from pathlib import Path
import os,json,subprocess as sp,hashlib,re,uuid,sys,shutil
import cold, lane_trace, share_guard, create_trace
from verify_pull import verify,PLATES
T=Path(os.environ['RUNNER_TEMP']);pair=T/'ink65-pair';pkg='com.supercubegame.pockettodo.v12.preview';test=pkg+'.test';runner='com.supercubegame.pockettodo.Task65RasterInstrumentation'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def req(b,s):
 if not b:raise ValueError(s)
def output(*cmd):return sp.check_output(cmd)
def save(p,d):p.write_text(json.dumps(d,indent=2,sort_keys=True))
def identity():return {'commit':os.environ['GITHUB_SHA'],'tree':output('git','rev-parse','HEAD^{tree}').decode().strip(),'run':os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']}
def seal():
 ident=identity();req(output('git','rev-parse','HEAD').decode().strip()==ident['commit'],'checkout');pair.mkdir(exist_ok=True);aapt=os.environ['ANDROID_HOME']+'/build-tools/35.0.0/aapt';hashes={}
 for role,folder,id in [('app','debug',pkg),('test','androidTest/debug',test)]:
  files=list(Path('build/outputs/apk',folder).glob('*.apk'));req(len(files)==1,'ambiguous APK');p=files[0];req("package: name='"+id+"'" in output(aapt,'dump','badging',str(p)).decode(),'wrong package');
  if role=='test':req(runner in output(aapt,'dump','xmltree',str(p),'AndroidManifest.xml').decode(),'runner absent')
  dest=pair/(role+'.apk');shutil.copyfile(p,dest);hashes[role]=sha(dest)
 save(pair/'pair.json',dict(**ident,hashes=hashes,nonce=uuid.uuid4().hex))
def load():
 m=json.loads((pair/'pair.json').read_text());req(all(m[k]==v for k,v in identity().items()),'wrong source/run');req(re.fullmatch(r'[a-f0-9]{32}',m['nonce']),'nonce');req(all(sha(pair/(r+'.apk'))==m['hashes'][r] for r in ('app','test')),'pair mismatch');return m
def legacy(d,api,m):
 req((d/'sdk.txt').read_text().strip()==str(api) and (d/'qemu.txt').read_text().strip()=='1','device identity');req(all((d/(r+'.apk')).read_bytes()==(pair/(r+'.apk')).read_bytes() for r in ('app','test')),'installed readback');share_guard.check(d,api,m);return verify(d/'png',(d/'runner.raw').read_text(),api,m['run'],m['nonce'])
def worker(api):
 m=load();d=T/'worker-output';d.mkdir(exist_ok=True);adb=['adb','-s','emulator-5554']
 with create_trace.observe(api,m), lane_trace.session(d,api,m,adb) as mark:run_cases(d,api,m,adb,mark)
def run_cases(d,api,m,adb,mark):
 for term,key in [('sdk','ro.build.version.sdk'),('qemu','ro.kernel.qemu')]: (d/(term+'.txt')).write_bytes(output(*adb,'shell','getprop',key))
 req((d/'sdk.txt').read_text().strip()==str(api) and (d/'qemu.txt').read_text().strip()=='1','wrong emulator');
 for r,id in [('app',pkg),('test',test)]:
  sp.run([*adb,'install','-t','-r',str(pair/(r+'.apk'))],check=True);paths=output(*adb,'shell','pm','path',id).decode().strip().splitlines();req(len(paths)==1 and paths[0].startswith('package:/'),'installed package path');(d/(r+'.apk')).write_bytes(output(*adb,'exec-out','cat',paths[0][8:]));req(sha(d/(r+'.apk'))==m['hashes'][r],'wrong installed package');
 cp=sp.run([*adb,'shell','am','instrument','-w','-r','-e','task65Run',m['run'],'-e','task65Api',str(api),'-e','task65Nonce',m['nonce'],test+'/'+runner],stdout=sp.PIPE,stderr=sp.STDOUT,timeout=150);(d/'runner.raw').write_bytes(cp.stdout);req(cp.returncode==0 and b'INK65_FAIL' not in cp.stdout,'runner failure');p=d/'png';p.mkdir();
 for k in ('before.zip','fresh.zip','share-private.png','provider.zip','session-b-approved.zip','session-b-survivor.zip','mixed-reviewed.zip','mixed-delivered.zip','ordered-reviewed.zip','ordered-delivered.zip','tagged-source.png'):(d/k).write_bytes(output(*adb,'exec-out','run-as',pkg,'cat','files/ink65-'+m['run']+'-'+m['nonce']+'/'+k))
 for k in PLATES:(p/(k+'.png')).write_bytes(output(*adb,'exec-out','run-as',pkg,'cat','files/ink65-'+m['run']+'-'+m['nonce']+'/'+k+'.png'))
 legacy(d,api,m)

 for paper in cold.PAPERS:
  mark(paper,'started')
  req(output(*adb,'shell','pm','clear',pkg).decode().strip()=='Success','fresh synthetic app data for '+paper)
  cold.capture(d/('cold-'+paper),api,m,paper)
  mark(paper,'pass')
def report():
 m=load();rows={};errors={};cold_rows={};details={}
 for api in (26,34):
  d=T/'workers'/('ink65-api'+str(api)+'-'+m['run']);k=str(api)
  try:rows[k]=legacy(d,api,m)
  except Exception as exc:errors[k+'/legacy']=str(exc)
  details[k],cold_rows[k],issues=lane_trace.replay(d,api,m)
  if issues:errors[k]=issues
 save(T/'ink65-report.json',dict(source=m,lanes=rows,cases=details,cold_private_png=cold_rows,errors=errors,status='FAIL' if errors else 'PASS',release_ready=False));req(not errors,str(errors))
if __name__=='__main__':{'seal':seal,'worker':lambda:worker(int(os.environ['API'])),'report':report}[sys.argv[1]]()

from pathlib import Path
import os,json,subprocess as sp,hashlib,re,uuid,sys,shutil
from verify_pull import verify,PLATES
T=Path(os.environ['RUNNER_TEMP']);pair=T/'card63-pair';pkg='com.supercubegame.pockettodo.v12.preview';test=pkg+'.test';runner='com.supercubegame.pockettodo.Task63RasterInstrumentation'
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
def replay(d,api,m):
 req((d/'sdk.txt').read_text().strip()==str(api) and (d/'qemu.txt').read_text().strip()=='1','device identity');req(all((d/(r+'.apk')).read_bytes()==(pair/(r+'.apk')).read_bytes() for r in ('app','test')),'installed readback');return verify(d/'png',(d/'runner.raw').read_text(),api,m['run'],m['nonce'])
def worker(api):
 m=load();d=T/'worker-output';d.mkdir(exist_ok=True); adb=['adb','-s','emulator-5554'];
 for term,key in [('sdk','ro.build.version.sdk'),('qemu','ro.kernel.qemu')]: (d/(term+'.txt')).write_bytes(output(*adb,'shell','getprop',key))
 req((d/'sdk.txt').read_text().strip()==str(api) and (d/'qemu.txt').read_text().strip()=='1','wrong emulator');
 for r,id in [('app',pkg),('test',test)]:
  sp.run([*adb,'install','-t','-r',str(pair/(r+'.apk'))],check=True);paths=output(*adb,'shell','pm','path',id).decode().strip().splitlines();req(len(paths)==1 and paths[0].startswith('package:/'),'installed package path');(d/(r+'.apk')).write_bytes(output(*adb,'exec-out','cat',paths[0][8:]));req(sha(d/(r+'.apk'))==m['hashes'][r],'wrong installed package');
 cp=sp.run([*adb,'shell','am','instrument','-w','-r','-e','task63Run',m['run'],'-e','task63Api',str(api),'-e','task63Nonce',m['nonce'],test+'/'+runner],stdout=sp.PIPE,stderr=sp.STDOUT,timeout=150);(d/'runner.raw').write_bytes(cp.stdout);req(cp.returncode==0 and b'CARD63_FAIL' not in cp.stdout,'runner failure');p=d/'png';p.mkdir();
 for k in PLATES:(p/(k+'.png')).write_bytes(output(*adb,'exec-out','run-as',pkg,'cat','files/card63-'+m['run']+'-'+m['nonce']+'/'+k+'.png'))
 replay(d,api,m)
def report():
 m=load();rows={};errors={}
 for api in (26,34):
  try:rows[str(api)]=replay(T/'workers'/('card63-api'+str(api)+'-'+m['run']),api,m)
  except Exception as e:errors[str(api)]=str(e)
 save(T/'card63-report.json',dict(source=m,lanes=rows,errors=errors,status='FAIL' if errors else 'PASS',release_ready=False));req(not errors,str(errors))
if __name__=='__main__':{'seal':seal,'worker':lambda:worker(int(os.environ['API'])),'report':report}[sys.argv[1]]()

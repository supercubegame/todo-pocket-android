"""Host contract: real git/orchestrator + simulated Gradle/aapt, never SDK or APK evidence."""
import os, subprocess as sp, sys, tempfile, json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
FAKE='''#!/usr/bin/env python3
import os,sys,subprocess as sp
from pathlib import Path
if '--version' in sys.argv: print('Gradle 8.9');sys.exit()
a=sys.argv[1:]; assert all(a.count(x)==1 for x in ('assembleDebug','assembleDebugAndroidTest','-PpocketStepArchiveRunner=true'))
r=Path(next(x.split('=',1)[1] for x in a if x.startswith('-PpocketStepArchiveBuildDir=')));cache=Path(a[a.index('--project-cache-dir')+1]);assert not r.is_relative_to(Path.cwd()) and not cache.is_relative_to(Path.cwd()); cache.mkdir()
with open(os.environ['COUNT'],'a') as f:print('build',file=f)
for k in ['debug','androidTest/debug']:
 p=r/'outputs/apk'/k;p.mkdir(parents=True);(p/'one.apk').write_text(k)
m=os.environ['MODE']
if m=='duplicate':(p/'two.apk').write_text('duplicate')
if m=='tracked':Path('README.md').write_text('changed')
if m=='untracked':Path('unexpected.tmp').touch()
if m=='ignored':
 with open('.git/info/exclude','a') as f:print('ignored.tmp',file=f)
 Path('ignored.tmp').touch()
if m=='staged':
 Path('stage.tmp').touch();sp.run(['git','add','stage.tmp'],check=True)
if m=='head':sp.run(['git','-c','user.name=fixture','-c','user.email=f@fixture.invalid','commit','--amend','-qm','alternative clean head'],check=True)
'''
def check(mode):
 with tempfile.TemporaryDirectory(prefix='step archive ') as tmp:
  t=Path(tmp); repo=t/'checkout';sp.run(['git','clone','-q',str(ROOT),repo],check=True);sp.run(['git','checkout','-q','--detach'],cwd=repo,check=True);sp.run(['git','remote','set-url','origin','https://github.com/supercubegame/todo-pocket-android.git'],cwd=repo,check=True);head=sp.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip()
  g=t/'gradle';g.write_text(FAKE);g.chmod(0o755);a=t/'aapt';a.write_text('#!/bin/sh\necho com.supercubegame.pockettodo.v12.preview com.supercubegame.pockettodo.v12.preview.test com.supercubegame.pockettodo.ActivityStepArchiveDeviceTest\n');a.chmod(0o755)
  dest=t/'pair';scratch=t/'scratch';env=dict(os.environ,MODE=mode,COUNT=str(t/'count'),ANDROID_HOME=str(t/'empty'),PATH=str(t)+':'+os.environ['PATH'],PYTHONDONTWRITEBYTECODE='1');cmd=[sys.executable,'tools/task0951_review_orchestrator.py','build','--source',str(repo),'--expected-head',head,'--scratch',str(scratch),'--out',str(dest),'--log',str(dest/'gradle.log'),'--run-id','test-1','--expected-ref','refs/heads/candidate/task0951-device'];r=sp.run(cmd,cwd=repo,env=env,capture_output=True,text=True); assert (t/'count').read_text()=='build\n'
  if mode=='good':
   assert r.returncode==0,r.stderr; pair=json.loads((dest/'pair.json').read_text());assert pair['source']['commit']==head and pair['source']['clean'];assert all((dest/pair[k]['path']).exists() for k in ['app','test']);assert not sp.check_output(['git','status','--porcelain','--ignored'],cwd=repo)
  else:
   msg={'tracked':'README.md','untracked':'unexpected.tmp','ignored':'ignored.tmp','staged':'stage.tmp','head':'runtime HEAD mismatch','duplicate':'expected exactly one fresh test APK'}[mode];assert r.returncode and msg in r.stderr and not (dest/'pair.json').exists(),r.stderr
  return f'{mode}: PASS (simulated build, actual packaging code)'
if __name__=='__main__':
 with ThreadPoolExecutor(max_workers=4) as pool: print('\n'.join(pool.map(check,['good','tracked','untracked','ignored','staged','head','duplicate'])))

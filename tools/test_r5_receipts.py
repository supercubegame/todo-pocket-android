"""Offline report validator test. Generated receipts/databases below are NOT Android evidence."""
from pathlib import Path
import contextlib,io,json,os,sqlite3,tempfile
import r5_ci as m, r5_contracts as c
good=[];killed=[]
# A local simulated receipt is only a checker test. Run THE ACTUAL report, including raw instrumentation parsers, DB readback and exact pair binding.
with tempfile.TemporaryDirectory() as td:
 os.chdir(td);p=Path('.');os.environ['GITHUB_STEP_SUMMARY']=str(p/'summary');m.P.mkdir();x={'sha':'f'*40,'tree':'e'*40,'run':'1234','attempt':'1','sql':m.h(c.SQL)};m.ident=lambda:x
 files={};
 for name,pkg in m.NAMES.items():
  f=m.P/name;f.write_bytes(('fixture-not-apk:'+name).encode());files[name]={'package':pkg,'bytes':f.stat().st_size,'sha256':m.h(f)}
 m.store(m.P/'pair.json',{'identity':x,'release_ready':False,'files':files,'cert':'1'*64});dig=m.h(m.P/'pair.json');os.environ['MANIFEST']=dig;host_fixture=c.controls();from verify_note_drafts import SESSION_LABELS;host_fixture['ordinary_draft_session']=dict(status='PASS',scope='ACTUAL_JAVA_SESSION_WITH_MODELED_DB_NOT_ANDROID_SQLITE_UI_OR_RESTART',checks=len(SESSION_LABELS),labels=SESSION_LABELS,compiled_session_mutants=7);host_fixture.update(identity=x,receipt_mutants=['api','manifest','identity','nonce','status','phases','installed','bad_bytes','wrong_role','extra_pull']);m.store(p/'results/host/host.json',host_fixture)
 from verify_ledger_changes import required
 for api in (26,34):
  f=p/'results'/f'device-{api}';f.mkdir(parents=True);nonce=f'1234-1-{api}-original';ins={k:[dict(status='PASS',exact=True,actual_bytes=v['bytes'],expected_bytes=v['bytes'],actual_sha256=v['sha256'],expected_sha256=v['sha256'],transfer={'attempts':1,'returncode':0})] for k,v in files.items()};m.store(f/'lane.json',dict(identity=x,api=api,nonce=nonce,manifest=dig,installed=ins,phases=m.PHASES,status='PASS'))
  for phase in m.PHASES[:2]:
   log=([f'FONT_BASELINE api={api} user=0 nonce={nonce} stage=original package={m.PKG} hardware=ranchu system=1.0 target=1.0','DEVICE_DATABASE_RESULT draft_font_baseline 2/2 PASS','INSTRUMENTATION_CODE: -1'] if phase==m.PHASES[0] else required(api));raw=('R5_RUNTIME '+nonce+' '+x['sha']+' '+phase+'\n'+'\n'.join(log)+'\n').encode();(f/(phase+'.out')).write_bytes(raw);m.store(f/(phase+'.json'),{'exit':0,'attempts':1,'stdout':m.sha(raw)})
  err=b'wrong plan or insufficient remaining credit';(f/'sql-refused.out').write_bytes(b'');(f/'sql-refused.err').write_bytes(err);m.store(f/'sql-refused.json',{'exit':1,'attempts':1,'stdout':m.sha(b''),'stderr':m.sha(err)});db=sqlite3.connect(f/'result.db');db.execute('PRAGMA foreign_keys=ON');c.define(db)
  for i,(k,o,kind,n) in enumerate([('p1',1,'PLANNED',600),('p2',1,'PLANNED',600),('p3',2,'PLANNED',600),('spend',1,'EXPENSE',2000),('in4',1,'INCOME',400)]):c.row(db,k,o,kind,n,i)
  db.executescript(c.SQL.read_text());c.link(db,'ok',1,'p2','in4',400);db.execute('CREATE TABLE r5_witness(nonce TEXT,source TEXT)');db.execute('INSERT INTO r5_witness VALUES(?,?)',(nonce,x['sha']));db.commit();db.close()
  from test_r5_photo import fixture
  fixture(f/'photo', m.load(m.P/'pair.json'),dig,api)
 with contextlib.redirect_stdout(io.StringIO()):m.report()
 good.append('full production report on simulated non-APK fixture only')
 hostfile=p/'results/host/host.json';old=hostfile.read_bytes();wrong=dict(host_fixture,sqlite=list(range(20)));m.store(hostfile,wrong)
 try:m.report()
 except AssertionError:killed.append('count-only host proof')
 else:raise AssertionError('count-only host proof accepted')
 hostfile.write_bytes(old)
 from shutil import copyfile
 f=p/'results/device-34';other=p/'results/device-26';
 for name,target,mode in [('missing device','lane.json','absent'),('borrowed API receipt','lane.json','other'),('borrowed raw runtime','ledger_changes.out','other'),('mutated stored ledger','result.db','corrupt'),('borrowed stored ledger','result.db','other'),('missing negative control','sql-refused.err','empty'),('changed app bytes','app.apk','pair'),('wrong candidate manifest','pair.json','pair')]:
  d=(m.P if mode=='pair' else f)/target;old=d.read_bytes()
  if mode=='absent':d.unlink()
  elif mode=='other':d.write_bytes((other/target).read_bytes())
  elif mode=='corrupt':
   db=sqlite3.connect(d);db.execute("UPDATE ledger SET cents=2200 WHERE id='spend'");db.commit();db.close()
  elif mode=='empty':d.write_bytes(b'')
  else:d.write_bytes(old+b'!')
  try:m.report()
  except (AssertionError,FileNotFoundError):killed.append(name)
  else:raise AssertionError('raw report mutant survived '+name)
  d.write_bytes(old)
 from test_r5_photo import negatives
 killed.extend(negatives(f/'photo',other/'photo',m.load(m.P/'pair.json'),dig,34,m.report))
print(json.dumps({'synthetic_positive':good,'synthetic_negative':killed,'scope':'non-APK report test only'},indent=2))

import sqlite3,tempfile,shutil
from pathlib import Path
from category_cold import APP,DB,DB_FILES,need
from r16_device import _activity_list
from restore26 import reference

def make_seed(src,dst):
 reference(src)
 with tempfile.TemporaryDirectory() as td:
  for f in (src/'settle-after').iterdir():shutil.copyfile(f,Path(td)/f.name)
  with sqlite3.connect(Path(td)/DB) as old,sqlite3.connect(dst) as c:
   old.backup(c);c.execute('pragma foreign_keys=on');assert not list(c.execute('select * from paths'));c.executemany('insert into paths(activity_id,position,text) values(?,?,?)',[(1,0,'First'),(1,1,'Next'),(2,0,'Other')]);assert c.execute('select count(distinct title) from activities where id in (1,2)').fetchone()==(1,)

def run(w,ph,root):
 d=w.f;seed=d/'seed.db';make_seed(root/'settle-source',seed);w.sh('am','force-stop',APP);w.sh('run-as',APP,'mkdir','-p','databases');need(not w.sh('run-as',APP,'ls','-A','databases'),'refuse nonempty target');buf=seed.read_bytes();w.cmd('shell','-T',f"run-as {APP} sh -c 'set -C; cat > databases/{DB}'",data=buf);need(w.private(APP,'databases/'+DB)==buf,'seed mismatch')
 def node(k,tag=None,**kw):return w.app(tag=tag,scroll=True,**{'content-desc':k},**kw)
 def tap(k):w.tap(node(k))
 def step(s,tag):node('resume-step-1',tag,text=s)
 def cold():
  p=w.sh('pidof',APP);need(p.isdigit(),'PID');w.sh('am','force-stop',APP);need(w.sh(f'if pidof {APP}; then exit 1; else echo ABSENT; fi')=='ABSENT','not stopped');w.launch();need(w.sh('pidof',APP)!=p,'not cold')
 w.stage='pin-original';_activity_list(w);tap('activity-1');tap('resume-pin-1');step('第 1/2 步：First','pinned');tap('resume-advance-1');step('第 2/2 步：Next','advanced');w.press('今天');n=node('继续指定活动-1','home-card');need('第 2/2 步：Next' in n.get('text',''),'wrong home step');cold();tap('继续指定活动-1');step('第 2/2 步：Next','cold-owner')
 if ph=='resume_cold':
  w.stage='finish-and-unpin';tap('resume-advance-1');step('所有步骤已完成','finished');tap('resume-remove-1');node('resume-pin-1');w.press('今天');node('从今天搜索活动','unpinned');need(not any(x.get('content-desc','').startswith('继续指定活动-') for x in w.last.iter('node')),'unexpected card')
 else:
  w.stage='changed-path';tap('activity-path-edit-1');e=node('活动路径');w.tap(e);w.sh('input','keyevent','KEYCODE_DPAD_DOWN','KEYCODE_MOVE_END');w.sh('input','text','X');tap('relation-save');step('路径已变化，请重新设为续办','stale');tap('resume-pin-1');step('第 1/2 步：First','reset');w.stage='archived-owner';tap('activity-archive-1');tap('archive-confirm');node('activity-restore-1');w.press('今天');node('从今天搜索活动','archived-hidden');need(not any(x.get('content-desc','').startswith('继续指定活动-') for x in w.last.iter('node')),'archived card or sibling shown')
 w.stage='ledger-invariance';w.sh('am','force-stop',APP);post=d/'final';post.mkdir();names=w.sh('run-as',APP,'ls','databases').splitlines();
 for n in DB_FILES:
  if n in names:(post/n).write_bytes(w.private(APP,'databases/'+n))
 with sqlite3.connect(seed) as a,sqlite3.connect('file:'+str(post/DB)+'?mode=ro',uri=True) as b:
  for t in ('ledger','checkins','todos','notes','media'):
   assert list(a.execute('select * from '+t+' order by rowid'))==list(b.execute('select * from '+t+' order by rowid')),t

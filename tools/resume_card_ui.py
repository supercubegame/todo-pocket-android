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

def verify_editor(tree,expected):
 matches=[n for n in tree.iter('node') if n.get('package')==APP and n.get('class')=='android.widget.EditText' and n.get('content-desc')=='活动路径'];need(len(matches)==1 and matches[0].get('focused')=='true' and matches[0].get('enabled')=='true' and matches[0].get('text')==expected,'path editor identity, focus or exact multiline value differs')

def guarded_edit(w):
 attrs={'class':'android.widget.EditText','content-desc':'活动路径'};old='First\nNext';new=old+'X';w.stage='focus-path-editor';w.tap(w.app(scroll=True,text=old,**attrs));w.app(focused='true',text=old,tag='editor-focused',**attrs);verify_editor(w.last,old)
 w.stage='position-without-focus-navigation';w.sh('input','keycombination','KEYCODE_CTRL_LEFT','KEYCODE_MOVE_END');w.app(focused='true',text=old,**attrs);verify_editor(w.last,old)
 w.stage='read-back-before-save';w.sh('input','text','X');w.app(focused='true',text=new,tag='edited-before-save',**attrs);verify_editor(w.last,new)
 # Scrolling may change the screen. Re-check the same frame used for the only Save tap.
 button=w.app(scroll=True,tag='save-frame',**{'content-desc':'relation-save'});verify_editor(w.last,new);w.tap(button)

def run(w,ph,root):
 d=w.f;seed=d/'seed.db';make_seed(root/'settle-source',seed);w.sh('am','force-stop',APP);w.sh('run-as',APP,'mkdir','-p','databases');need(not w.sh('run-as',APP,'ls','-A','databases'),'refuse nonempty target');buf=seed.read_bytes();w.cmd('shell','-T',f"run-as {APP} sh -c 'set -C; cat > databases/{DB}'",data=buf);need(w.private(APP,'databases/'+DB)==buf,'seed mismatch')
 def node(k,tag=None,**kw):return w.app(tag=tag,scroll=True,**{'content-desc':k},**kw)
 def tap(k):w.tap(node(k))
 def step(s,tag):node('resume-step-1',tag,text=s)
 def cold():
  p=w.sh('pidof',APP);need(p.isdigit(),'PID');w.sh('am','force-stop',APP);need(w.sh(f'if pidof {APP}; then exit 1; else echo ABSENT; fi')=='ABSENT','not stopped');w.launch();need(w.sh('pidof',APP)!=p,'not cold')
 w.stage='pin-original';_activity_list(w);tap('activity-1');tap('resume-pin-1');step('第 1/2 步：First','pinned');tap('resume-advance-1');step('第 2/2 步：Next','advanced');w.press('今天');n=node('继续指定活动-1','home-card');need('第 2/2 步：Next' in n.get('text',''),'wrong home step');cold();tap('继续指定活动-1');step('第 2/2 步：Next','cold-owner')
 if ph=='resume_rewind':
  w.stage='reopen-completed-step';tap('resume-advance-1');step('所有步骤已完成','completed');tap('resume-rewind-1');step('第 2/2 步：Next','reopened-last');w.press('今天');cold();tap('继续指定活动-1');step('第 2/2 步：Next','reopened-cold')
  w.stage='back-to-first';tap('resume-rewind-1');step('第 1/2 步：First','back-first');w.press('今天');cold();tap('继续指定活动-1');step('第 1/2 步：First','first-cold');tap('resume-advance-1');step('第 2/2 步：Next','advance-again')
 elif ph=='resume_cold':
  w.stage='finish-and-unpin';tap('resume-advance-1');step('所有步骤已完成','finished');tap('resume-remove-1');node('resume-pin-1');w.press('今天');node('从今天搜索活动','unpinned');need(not any(x.get('content-desc','').startswith('继续指定活动-') for x in w.last.iter('node')),'unexpected card')
 else:
  w.stage='changed-path';tap('activity-path-edit-1');guarded_edit(w);w.stage='verify-stale';step('路径已变化，请重新设为续办','stale');tap('resume-pin-1');step('第 1/2 步：First','reset');w.stage='archived-owner';tap('activity-archive-1');tap('archive-confirm');node('activity-restore-1');w.press('今天');node('从今天搜索活动','archived-hidden');need(not any(x.get('content-desc','').startswith('继续指定活动-') for x in w.last.iter('node')),'archived card or sibling shown')
 w.stage='ledger-invariance';w.sh('am','force-stop',APP);post=d/'final';post.mkdir();names=w.sh('run-as',APP,'ls','databases').splitlines();
 for n in DB_FILES:
  if n in names:(post/n).write_bytes(w.private(APP,'databases/'+n))
 with sqlite3.connect(seed) as a,sqlite3.connect('file:'+str(post/DB)+'?mode=ro',uri=True) as b:
  for t in ('ledger','checkins','todos','notes','media'):
   assert list(a.execute('select * from '+t+' order by rowid'))==list(b.execute('select * from '+t+' order by rowid')),t

  if ph=='resume_rewind':
   for (t,) in a.execute("select name from sqlite_master where type='table'"):
    need(sorted(a.execute('select * from '+t),key=repr)==sorted(b.execute('select * from '+t),key=repr),'unexpected database change: '+t)
  if ph=='resume_guard':
   need(list(b.execute('select activity_id,position,text from paths order by activity_id,position'))==[(1,0,'First'),(1,1,'NextX'),(2,0,'Other')],'path persisted under wrong owner or with unexpected text');need(list(b.execute('select id,archived from activities order by id'))==[(1,1),(2,0)],'wrong archive owner')

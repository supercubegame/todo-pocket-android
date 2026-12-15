"""Ordinary launch/UI, synthetic preloaded fixture, three stopped DB snapshots."""
import os,json,sys,sqlite3,traceback,tempfile,shutil
from pathlib import Path
from category_cold import Wire,APP,DB,DB_FILES,TEST_PACKAGE,SubprocessAdapter,inspect_device,installed_readback,install,need,put,keep_failure,load_pair,_activity_list
from restore26 import reference

def seed(src,dst):
 reference(src)
 with tempfile.TemporaryDirectory() as td:
  for f in (src/'settle-after').iterdir():shutil.copyfile(f,Path(td)/f.name)
  with sqlite3.connect(Path(td)/DB) as old,sqlite3.connect(dst) as c:
   old.backup(c);c.execute('PRAGMA foreign_keys=ON');c.execute("insert into activities(id,category_id,title,archived) select 71,category_id,title,1 from activities where id=1");c.executemany('insert into fields values(?,?,?,0)',[(k,'Same field','TEXT') for k in ('a29','b29')]);c.executemany('insert into field_values values(1,?,0,?)',[('a29','HistoryA'),('b29','HistoryB')]);need(not list(c.execute('pragma foreign_key_check')),'invalid fixture')
def logical(f):
 with sqlite3.connect('file:'+str(f)+'?mode=ro',uri=True) as c:
  need(c.execute('pragma integrity_check').fetchone()==('ok',),'bad db');out={};
  for t, in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' and name!='android_metadata'"):
   q=lambda s:'"'+s.replace('"','""')+'"';cols=list(c.execute('pragma table_info('+q(t)+')'));pk=[x[1] for x in sorted(cols,key=lambda x:x[5]) if x[5]];need(pk,'missing pk '+t);out[t]=list(c.execute('select * from '+q(t)+' order by '+','.join(map(q,pk))))
  return out

def compare(seedfile,got,phase,step):
 with tempfile.TemporaryDirectory() as t:
  exp=Path(t)/'expected.db';shutil.copyfile(seedfile,exp)
  with sqlite3.connect(exp) as db:
   if step:db.execute('update revision set value=value+?',(step,));db.execute('update activities set archived=? where id=1' if phase=='activity' else "update fields set archived=? where id='a29'",(int(step==1),))
  want=logical(exp);actual=logical(got);need(want==actual,'changed tables '+str([k for k in set(want)|set(actual) if want.get(k)!=actual.get(k)]))

def main():
 root=Path(os.environ['RUNNER_TEMP']);d=root/'worker-output';d.mkdir(exist_ok=True);api=int(os.environ['API']);ph=os.environ['PHASE'];rid=os.environ['GITHUB_RUN_ID'];w=Wire(d,rid,api)
 try:
  w.stage='setup';need(ph in ('activity','field') and api in (26,34),'scope');pair=load_pair(root/'pair');need(pair['source_commit']=='d1430ba9fe87b0207188d710203936f9c4444e33' and str(pair['run_id'])=='49423412144' and str(pair['run_attempt'])=='1','old pair');a=SubprocessAdapter();dev=inspect_device(a,'emulator-5554',api);need(dev['qemu']=='1','not emulator');put(d/'device.json',dev)
  for role,pkg in [('app',APP),('android_test',TEST_PACKAGE)]:
   itm=pair['artifacts'][role];install(a,'emulator-5554',pkg,root/'pair'/itm['path']);need(installed_readback(a,'emulator-5554',pkg,d/(role+'.apk'))['sha256']==itm['sha256'],'wrong installed bytes')
  base=d/'seed.db';seed(root/'settle-source',base);w.sh('am','force-stop',APP);w.sh('run-as',APP,'mkdir','-p','databases');need(not w.sh('run-as',APP,'ls','-A','databases'),'target occupied');w.cmd('shell','-T',f"run-as {APP} sh -c 'set -C; cat > databases/{DB}'",data=base.read_bytes());need(w.private(APP,'databases/'+DB)==base.read_bytes(),'seed changed')
  def node(key,tag=None,**kw):return w.app(tag=tag,scroll=True,**{'content-desc':key},**kw)
  def tap(key,tag=None,**kw):w.tap(node(key,tag,**kw))
  def stop(step):
   pid=w.sh('pidof',APP).strip();need(pid.isdigit(),'missing PID');w.sh('am','force-stop',APP);need(w.sh(f'if pidof {APP}; then exit 1; else echo ABSENT; fi').strip()=='ABSENT','old process remains');out=d/('snap'+str(step));out.mkdir();names=w.sh('run-as',APP,'ls','databases').splitlines();need(DB in names,'missing db');
   for n in DB_FILES:
    if n in names:(out/n).write_bytes(w.private(APP,'databases/'+n))
   compare(base,out/DB,ph,step);return pid
  def openpage(arch):
   _activity_list(w)
   if ph=='activity' and arch:tap('archived-activities');node('archived-activity-71');tap('archived-activity-1');node('archive-history-1')
   else:tap('activity-1');
   if ph=='field':tap('activity-fields-1');node('field-value-a29',text='HistoryA')
  def action(arch):tap(('activity-restore-1' if arch else 'activity-archive-1') if ph=='activity' else 'field-archive-a29')
  def seen(arch,tag):
   if ph=='activity':node('activity-restore-1' if arch else 'activity-archive-1',tag)
   else:
    n=node('field-archive-a29',tag,text=('恢复字段' if arch else '归档'));matches=[n for n in w.last.iter('node') if n.get('content-desc')=='field-edit-a29'];need(len(matches)==1 and matches[0].get('enabled')==('false' if arch else 'true'),'edit control state')
  w.stage='cancel';openpage(False);action(False);tap('archive-cancel' if ph=='activity' else 'field-cancel');seen(False,'cancel');stop(0)
  w.stage='archive';openpage(False);action(False);tap('archive-confirm' if ph=='activity' else 'field-archive-confirm','archive-confirm');seen(True,'archived');pid=stop(1)
  w.stage='cold-history';openpage(True);need(w.sh('pidof',APP).strip()!=pid,'not cold');seen(True,'cold-history');w.stage='restore';action(True);tap('archive-confirm' if ph=='activity' else 'field-archive-confirm','restore-confirm');seen(False,'restored');pid=stop(2);openpage(False);need(w.sh('pidof',APP).strip()!=pid,'not cold');seen(False,'cold-restored');put(d/'result.json',{'phase':ph,'api':api,'run':rid,'pair_run':'49423412144','status':'PASS'})
 except Exception as e:keep_failure(w,e,traceback.format_exc());raise
if __name__=='__main__':main()

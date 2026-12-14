import json,sqlite3,shutil,tempfile
from pathlib import Path
from r5_photo_contract import DB,DB_FILES,need
SQL='select id,activity_id,kind,cents,batch_id from ledger order by id'
def rows(folder):
 with tempfile.TemporaryDirectory() as t:
  for f in Path(folder).iterdir():
   need(f.name in DB_FILES,'unexpected DB file');shutil.copy(f,t)
  with sqlite3.connect('file:'+str(Path(t)/DB)+'?mode=ro',uri=True) as db:
   need(db.execute('pragma integrity_check').fetchall()==[('ok',)] and not db.execute('pragma foreign_key_check').fetchall(),'unreadable/inconsistent database');return db.execute(SQL).fetchall()
def classify(before,after,owner):
 plan=[r for r in before if r[1:4]==(owner,'PLANNED',300) and r[0].startswith('plan1/')];need(len(plan)==1,'ambiguous plan');link='linked1/'+plan[0][0]+'/';need(len(before)==3 and len([r for r in before if r[1:4]==(owner,'INCOME',40) and r[4]==link+r[0]])==1 and len([r for r in before if r[1:4]==(owner,'INCOME',75) and not r[4].startswith('linked1/')])==1,'unexpected starting ledger');
 if sorted(before)==sorted(after):return 'no_new_receipt'
 delta=[r for r in after if r not in before];return 'one_exact_linked_receipt' if len(after)==len(before)+1 and set(before)<=set(after) and len(delta)==1 and delta[0][1:4]==(owner,'INCOME',260) and delta[0][4]==link+delta[0][0] else 'unexpected_ledger_change'
def observe(w,d,app,x):
 errors={}
 def get(key,fn):
  try:fn()
  except Exception as e:errors[key]=repr(e)
 get('pid',lambda:(d/'after-pid.txt').write_text(w.sh('pidof '+app+' || :')));get('crash-log',lambda:(d/'crash.log').write_bytes(w.cmd('logcat','-d','-b','crash','-v','threadtime')));get('runtime-log',lambda:(d/'runtime.log').write_bytes(w.cmd('logcat','-d','-v','threadtime','AndroidRuntime:E','ActivityManager:I','SQLiteLog:E','*:S')))
 def snapshot():
  w.sh('am','force-stop',app);names=w.sh('run-as',app,'ls','databases').splitlines();need(DB in names,'no post database');out=d/'settle-after';out.mkdir();
  for f in DB_FILES:
   if f in names:(out/f).write_bytes(w.private(app,'databases/'+f))
  (d/'settle-outcome.txt').write_text(classify(rows(d/'db'),rows(out),x))
 get('ledger',snapshot)
 if errors:(d/'capture-errors.json').write_text(json.dumps(errors));
 return errors

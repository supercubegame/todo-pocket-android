"""Host replay on a private copy of an already-stopped test DB. No device claim."""
import json,sqlite3,zipfile,tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from category_cold import validate_money
from task66_saved_view_host import java_const,PKG
sql=java_const(PKG/'TrackedRebate.java','READ')+'p.id=? AND p.activity_id=?'
def run(path):
 with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(path) as z:
  for n in z.namelist():
   if n.startswith('db/'):z.extract(n,td)
  a,b,x,y=json.loads(z.read('ids.json'));db=sqlite3.connect(Path(td)/'db/pocket-v12.db');db.execute('PRAGMA foreign_keys=ON');uid=lambda i:'00000000-0000-4000-8000-'+str(i).zfill(12);p='plan1/'+uid(1)
  def write(i,owner,kind,cents,batch):
   db.execute('insert into batches values(?,?,?,0)',(batch,b'fixture',i));db.execute('insert into ledger values(?,?,?,?,?,?,?,0)',(p if i==1 else uid(i),owner,'2026-12-14',kind,cents,'',batch))
  def amount():return db.execute(sql,(p,x)).fetchone()[3]
  write(1,x,'PLANNED',300,uid(71));assert amount()==300;write(2,x,'INCOME',75,uid(72));assert amount()==300;write(3,x,'INCOME',40,'linked1/'+p+'/'+uid(3));assert amount()==validate_money(db,x,y,[40])==260;db.commit();db.close();db=sqlite3.connect(Path(td)/'db/pocket-v12.db');assert amount()==260;write(4,x,'INCOME',260,'linked1/'+p+'/'+uid(4));assert amount()==validate_money(db,x,y,[40,260])==0
  for cmd,args in [('update ledger set activity_id=? where id=?',(y,uid(3))),('update ledger set cents=41 where id=?',(uid(3),)),('update ledger set batch_id=?,position=2 where id=?',(uid(72),uid(3))),('insert into ledger select ?,activity_id,day,kind,cents,memo,batch_id,2 from ledger where id=?',(uid(5),uid(3)))]:
   db.execute('savepoint bad');db.execute(cmd,args)
   try:validate_money(db,x,y,[40,260])
   except Exception:pass
   else:raise AssertionError('corruption not rejected')
   db.execute('rollback to bad');db.execute('release bad')
  db.close();print(Path(path).name,'PASS: planned 300, unrelated 75 unchanged, partial 260, reopen 260, full 0; 4 corrupted receipts rejected')
if __name__=='__main__':
 for path in sys.argv[1:]:run(path)

import sys,sqlite3,zipfile,tempfile,hashlib,io,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from category_cold import validate_archive,match_rows,DB

def refused(fn):
 try:fn()
 except (AssertionError,RuntimeError,ValueError):return
 raise AssertionError('bad evidence accepted')
for arg in sys.argv[1:]:
 z=zipfile.ZipFile(arg);refs=[]
 for stage in ('db','db-final'):
  with tempfile.TemporaryDirectory() as tmp:
   for name in z.namelist():
    if name.startswith(stage+'/') and not name.endswith('/'):(Path(tmp)/Path(name).name).write_bytes(z.read(name))
   with sqlite3.connect(str(Path(tmp)/DB)) as db:refs.append([list(t) for t in db.execute('select id,activity_id,kind,cents,batch_id from ledger order by id')]);
 p,f=refs;assert len(p)==3 and len(f)==4;match_rows(p,p,'restored');match_rows(f,f,'undo');refused(lambda:match_rows(p,f,'stale'));refused(lambda:match_rows(f,p,'undo omitted'));wrong=copy.deepcopy(p);wrong[0][-1]='another-batch';refused(lambda:match_rows(p,wrong,'link'));wrong=copy.deepcopy(p);wrong[0][3]+=1;refused(lambda:match_rows(p,wrong,'amount'))
 print(Path(arg).name,'reference ledgers distinguished; 4 mismatches rejected')

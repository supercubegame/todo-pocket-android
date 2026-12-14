import sys,zipfile,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'));from settle26_snapshot import rows,classify
for path in sys.argv[1:]:
 with tempfile.TemporaryDirectory() as t:
  z=zipfile.ZipFile(path);owner=json.loads(z.read('ids.json'))[2]
  for n in z.namelist():
   if n.startswith(('db/','db-final/')):z.extract(n,t)
  b=rows(Path(t)/'db');assert classify(b,b,owner)=='no_new_receipt';print(Path(path).name,'partial baseline verified')
  if (Path(t)/'db-final').exists():
   f=rows(Path(t)/'db-final');assert classify(b,f,owner)=='one_exact_linked_receipt';r=next(x for x in f if x not in b);a,k,kind,v,l=r
   for other in (b+[r,r],b+[(a,k,kind,259,l)],b+[(a,k+1,kind,v,l)],b+[(a,k,kind,v,'wrong')],[v for v in f if v!=b[0]]):assert classify(b,other,owner)=='unexpected_ledger_change'
   print('exact final credit accepted; five corrupt alternatives rejected')

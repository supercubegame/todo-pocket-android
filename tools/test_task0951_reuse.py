"""Host rehearsal using the real retained ZIP; transport and KVM outputs are controls."""
import sys,tempfile,shutil,subprocess,os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import task0951_reuse as r
c=r.ci

def reject(fn):
 try:fn()
 except Exception:return
 raise AssertionError('negative accepted')

def run(z):
 with tempfile.TemporaryDirectory() as td:
  r.T=t=Path(td);r.dest=t/'pair';p=r.unpack(z);n='999999-1';fake=t/'wrong.zip';fake.write_bytes(b'wrong');reject(lambda:r.unpack(fake));print('REAL_ZIP_AND_BOTH_APK_BYTES_OK; WRONG_ZIP_REJECTED')
  for rc,s in [(1,'KVM is installed and usable'),(0,'KVM is not usable'),(0,'accel: 0')]:reject(lambda:r.accel(rc,s))
  def lane(api):
   d=t/f'w{api}';d.mkdir();base=c.ControlledBinaryAdb(r.dest,api)
   def transport(args,timeout):
    v=base(args,timeout)
    if args[:3]==['shell','am','instrument']:return subprocess.CompletedProcess(args,0,v.stdout.replace('a'*40,r.SOURCE).replace('b'*40,p['source']['tree']),'')
    return v
   def manifest(a,b,o):c.write_json(o,p['manifest'])
   w=c.worker(r.dest/'pair.json',d,base.serial,api,r.scope(n,api),transport=transport,manifest_fn=manifest,execution_id=n);assert w['status']=='PASS',w
   (d/'accel.rc').write_text('0');(d/'accel.log').write_text('accel:\n0\nKVM (version 12) is installed and usable.\naccel');r.verify(d,api,p,n)
   reject(lambda:r.verify(d,api,p,r.PRODUCER));reject(lambda:r.verify(d,60-api,p,n));raw=d/'runner.raw';good=raw.read_text();raw.write_text(good.replace('run_id='+n,'run_id='+r.PRODUCER));reject(lambda:r.verify(d,api,p,n));raw.write_text(good);(d/'test-installed.apk').write_bytes(b'wrong');reject(lambda:r.verify(d,api,p,n));return f'API{api} CONTROLLED: 4 cases; old exec/cross-lane/wrong raw run ID/changed installed bytes rejected'
  with ThreadPoolExecutor(2) as pool:print('\n'.join(pool.map(lane,(26,34))))
  print('KVM parser negatives=3 PASS; real KVM/ADB/Android NOT EXECUTED')
if __name__=='__main__':run(Path(sys.argv[1]))

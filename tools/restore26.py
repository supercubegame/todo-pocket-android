import json,os,sys,hashlib,zipfile,traceback,re
from pathlib import Path
from category_cold import APP,DB,TEST_PACKAGE,Wire,need,put,sealed,receipt,validate_archive,match_rows,keep_failure,inspect_device,install,installed_readback,SubprocessAdapter
from settle26_snapshot import rows,classify
PHASES=('cancel','restored','undone','duplicate-rejected')
def digest(b):return hashlib.sha256(b).hexdigest()
def reference(src):
 pins=json.loads(Path(__file__).with_name('restore26_inputs.json').read_text());need(all(digest((src/n).read_bytes())==v for n,v in pins.items()),'reference file digest mismatch');p=rows(src/'db');f=rows(src/'settle-after');x=json.loads((src/'ids.json').read_text())[2];need(classify(p,f,x)=='one_exact_linked_receipt','settled reference wrong');
 with zipfile.ZipFile(src/'partial.zip') as z:validate_archive(z)
 return [list(r) for r in p],[list(r) for r in f]
def compare(phases,p,f):
 for n in PHASES:match_rows(p if n=='restored' else f,phases[n],n)
def main():
 root=Path(os.environ['RUNNER_TEMP']);src=root/'settle-source';out=root/'worker-output';out.mkdir(exist_ok=True);rid=os.environ['GITHUB_RUN_ID'];need(re.fullmatch('[0-9]+',rid) and os.environ['API']=='26','wrong scope');dname='files/linked-check-'+rid;w=Wire(out,rid,26);phasefiles={}
 try:
  w.stage='verify-originals';p,f=reference(src);s,pair=sealed();a=SubprocessAdapter();dev=inspect_device(a,'emulator-5554',26);need(dev['qemu']=='1' and dev['api']=='26','not isolated API26');put(out/'device.json',dev)
  for role,pkg in [('app',APP),('android_test',TEST_PACKAGE)]:
   itm=pair['artifacts'][role];install(a,'emulator-5554',pkg,s/itm['path']);need(installed_readback(a,'emulator-5554',pkg,out/(role+'.apk'))['sha256']==itm['sha256'],'install mismatch')
  w.stage='seed-clean-test-database';w.sh('am','force-stop',APP);w.sh('run-as',APP,'mkdir','-p','databases',dname);need(not w.sh('run-as',APP,'ls','-A','databases') and not w.sh('run-as',APP,'ls','-A',dname),'refuse nonempty target')
  for n,target in [(f'settle-after/{DB}',f'databases/{DB}'),(f'settle-after/{DB}-journal',f'databases/{DB}-journal'),('partial.zip',dname+'/partial.zip')]:
   b=(src/n).read_bytes();w.cmd('shell','-T',f"run-as {APP} sh -c 'set -C; cat > {target}'",data=b);need(w.private(APP,target)==b,'seed readback mismatch '+n)
  w.stage='restore-undo-once';args={'suite':'linked-restore','sourceCommit':pair['source_commit'],'sourceTree':pair['source_tree'],'pairNonce':pair['pair_nonce'],'runId':rid,'runAttempt':'1','expectedApi':'26','fixture':'task66-money'};argv=[v for k,v0 in args.items() for v in ('-e',k,v0)]
  try:
   raw=w.cmd('shell','-n','-T','am','instrument','-w','-r',*argv,pair['runner_component'],timeout=90).decode();(out/'linked-restore.txt').write_text(raw);receipt(raw,'linked-restore',26,pair)
  finally:
   for n in PHASES:
    try:b=w.private(APP,dname+'/'+n+'.json');(out/(n+'.json')).write_bytes(b);phasefiles[n]=json.loads(b)
    except Exception as e:(out/(n+'.unavailable')).write_text(str(e))
  w.stage='verify-original-ledgers';compare(phasefiles,p,f);put(out/'result.json',{'status':'PASS','api':26,'prior_run':'49328076503','cancel_cents':0,'restore_cents':260,'undo_cents':0,'duplicate_undo_rejected':True,'scope':'existing test data, restore APIs only'})
 except Exception as e:keep_failure(w,e,traceback.format_exc());raise
if __name__=='__main__':main()

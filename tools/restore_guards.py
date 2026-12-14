import json,os,sys,hashlib,zipfile,traceback,re
from pathlib import Path
from category_cold import APP,DB,TEST_PACKAGE,Wire,need,put,sealed,receipt,validate_archive,match_rows,keep_failure,inspect_device,install,installed_readback,SubprocessAdapter
from settle26_snapshot import rows,classify
from task6466_hosted import load_pair
from io import BytesIO
PHASES=('damage-rejected','restored','post-edit','stale-rejected','repeat-rejected')
def digest(b):return hashlib.sha256(b).hexdigest()
def reference(src):
 pins=json.loads(Path(__file__).with_name('restore26_inputs.json').read_text());need(all(digest((src/n).read_bytes())==v for n,v in pins.items()),'reference file digest mismatch');p=rows(src/'db');f=rows(src/'settle-after');x=json.loads((src/'ids.json').read_text())[2];need(classify(p,f,x)=='one_exact_linked_receipt','settled reference wrong');
 with zipfile.ZipFile(src/'partial.zip') as z:validate_archive(z)
 return [list(r) for r in p],[list(r) for r in f]
def damage(original):
 buf=BytesIO()
 with zipfile.ZipFile(original) as source,zipfile.ZipFile(buf,'w') as dest:
  state=bytearray(source.read('state.bin'));state[-1]^=1;dest.writestr('manifest.txt',source.read('manifest.txt'));dest.writestr('state.bin',state)
 return buf.getvalue()
def compare(phases,p,f,owner,rid):
 ident='new-'+rid;expected=sorted(p+[[ident,owner,'INCOME',125,'post-'+ident]])
 for n in PHASES:match_rows(f if n=='damage-rejected' else p if n=='restored' else expected,phases[n],n)
def main():
 root=Path(os.environ['RUNNER_TEMP']);src=root/'settle-source';out=root/'worker-output';out.mkdir(exist_ok=True);rid=os.environ['GITHUB_RUN_ID'];need(re.fullmatch('[0-9]+',rid) and os.environ['API'] in ('26','34'),'wrong scope');dname='files/linked-check-'+rid;api=int(os.environ['API']);w=Wire(out,rid,api);phasefiles={}
 try:
  w.stage='verify-originals';p,f=reference(src);owner=json.loads((src/'ids.json').read_text())[3];s=root/'pair';pair=load_pair(s);need(pair['source_commit']==os.environ['GITHUB_SHA'] and pair['run_id']==rid and str(pair['run_attempt'])=='1','wrong new pair');a=SubprocessAdapter();dev=inspect_device(a,'emulator-5554',api);need(dev['qemu']=='1' and dev['api']==str(api),'not isolated API26');put(out/'device.json',dev)
  for role,pkg in [('app',APP),('android_test',TEST_PACKAGE)]:
   itm=pair['artifacts'][role];install(a,'emulator-5554',pkg,s/itm['path']);need(installed_readback(a,'emulator-5554',pkg,out/(role+'.apk'))['sha256']==itm['sha256'],'install mismatch')
  w.stage='seed-clean-test-database';w.sh('am','force-stop',APP);w.sh('run-as',APP,'mkdir','-p','databases',dname);need(not w.sh('run-as',APP,'ls','-A','databases') and not w.sh('run-as',APP,'ls','-A',dname),'refuse nonempty target')
  for n,target in [(f'settle-after/{DB}',f'databases/{DB}'),(f'settle-after/{DB}-journal',f'databases/{DB}-journal'),('partial.zip',dname+'/partial.zip')]:
   b=(src/n).read_bytes();w.cmd('shell','-T',f"run-as {APP} sh -c 'set -C; cat > {target}'",data=b);need(w.private(APP,target)==b,'seed readback mismatch '+n)
  w.stage='prepare-damaged-copy';broken=damage(src/'partial.zip');(out/'damaged.zip').write_bytes(broken);w.cmd('shell','-T',f"run-as {APP} sh -c 'set -C; cat > {dname}/damaged.zip'",data=broken);need(w.private(APP,dname+'/damaged.zip')==broken,'damaged input changed');w.stage='restore-guards';args={'suite':'linked-guard','sourceCommit':pair['source_commit'],'sourceTree':pair['source_tree'],'pairNonce':pair['pair_nonce'],'runId':rid,'runAttempt':'1','expectedApi':str(api),'neighbor':str(owner),'fixture':'task66-money'};argv=[v for k,v0 in args.items() for v in ('-e',k,v0)]
  try:
   raw=w.cmd('shell','-n','-T','am','instrument','-w','-r',*argv,pair['runner_component'],timeout=90).decode();(out/'linked-guard.txt').write_text(raw);receipt(raw,'linked-guard',api,pair)
  finally:
   for n in PHASES:
    try:b=w.private(APP,dname+'/'+n+'.json');(out/(n+'.json')).write_bytes(b);phasefiles[n]=json.loads(b)
    except Exception as e:(out/(n+'.unavailable')).write_text(str(e))
  w.stage='verify-original-ledgers';compare(phasefiles,p,f,owner,rid);put(out/'result.json',{'status':'PASS','api':api,'prior_run':'49328076503','new_unrelated_income_cents':125,'stale_undo_rejected':True,'scope':'existing test data, restore APIs only'})
 except Exception as e:keep_failure(w,e,traceback.format_exc());raise
if __name__=='__main__':main()

"""No-build verification for the sealed pair produced by 48952324368/1."""
import hashlib,json,os,re,sys,zipfile
from pathlib import Path
import task0951_review_orchestrator as ci
SOURCE='31db6bfe5af922f57af97037f9fd8d9ec0bd5199'; PRODUCER='48952324368-1'; ZIP='f4e7c6e3a9af96ea1ff829afc93a928cd3604b39298f6e7b55116d7033caab76'; PAIR='29cf9bfcdc16a82e094b7fc81a7122662839e27a6471f21637eef878e3bcf3d5'; ART=16606893839
T=Path(os.environ.get('RUNNER_TEMP','/tmp')); dest=T/'reuse-pair'; F=('pair.json','app.apk','test.apk'); read=lambda path:json.loads(path.read_text())
def need(ok,msg):
 if not ok: raise ValueError(msg)
def pair():
 p=ci.read_pair(dest/'pair.json');need((p['pair_sha256'],p['source']['commit'],p['run_id'])==(PAIR,SOURCE,PRODUCER),'wrong producer');return p
def unpack(z):
 need(ci.sha_file(z)==ZIP,'wrong artifact ZIP');dest.mkdir(exist_ok=False)
 with zipfile.ZipFile(z) as a:
  for name in F:(dest/name).write_bytes(a.read(name))
 return pair()
def execution():
 n=os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT'];need(re.fullmatch('[1-9][0-9]*-1',n) and n!=PRODUCER,'not a fresh attempt 1');return n
def scope(n,api):return f'reuse-{n}-api{api}'
def accel(rc,text):
 need(rc==0 and re.search(r'(?im)^\s*KVM[^\n]*\b(?:installed and usable|is usable)\b',text),'no affirmative KVM acceleration evidence')
def verify(d,api,p,n):
 w=read(d/'worker-result.json');require_scope=scope(n,api);serial='emulator-5554';need((w['api'],w['status'],w['pair_sha256'],w['nonce'],w['attempt'],w['runner_scope_id'],w['serial'],w['runner_invocations'])==(api,'PASS',PAIR,n,1,require_scope,serial,1),'worker identity or result');accel(int((d/'accel.rc').read_text()),(d/'accel.log').read_text());
 for label in ['before','after']:
  v=read(d/f'device-identity-{label}.json');need((v['sdk'],v['state'],v['boot_completed'],v['serial'],v['runner_scope_id'])==(str(api),'device','1',serial,require_scope),'device identity')
 for k in ('app','test'):need(ci.sha_file(d/f'{k}-installed.apk')==p[k]['sha256'],'installed bytes differ')
 raw=(d/'runner.raw').read_text(); e=ci.import_executor();rows=e.parse_receipt(raw,'ANDROID',api,p['source'],serial,n,1);e.validate_cases(rows,'ANDROID',e.expected_fixture(),strict_fixture=False);need(all(e.parse_tokens(x).get('run_id')==n for x in raw.splitlines() if x.startswith('TASK0951_RECEIPT ')),'wrong raw execution id');return {'api':api,'cases':[r['case'] for r in rows],'raw_sha256':ci.sha_file(d/'runner.raw')}
def main():
 cmd=sys.argv[1];n=execution()
 if cmd=='unpack':unpack(Path(sys.argv[2]));return
 if cmd=='accel':accel(int(Path(sys.argv[2]).read_text()),Path(sys.argv[3]).read_text());return
 p=pair()
 if cmd=='worker':
  api=int(sys.argv[2]);d=T/f'worker-{api}';w=ci.worker(dest/'pair.json',d,'emulator-5554',api,scope(n,api),execution_id=n);need(w['status']=='PASS',w.get('error','worker failed'));return
 need(cmd=='report','unknown command');r={'build_run':PRODUCER,'artifact':ART,'zip_sha256':ZIP,'pair_sha256':PAIR,'source':SOURCE,'execution':n,'execution_commit':os.environ['GITHUB_SHA'],'verdict':'FAIL','workers':[]};
 for api in (26,34):
  try:r['workers'].append(verify(T/'collected'/f'worker-{api}',api,p,n))
  except Exception as exc:r['workers'].append({'api':api,'error':str(exc)})
 if all('cases' in x for x in r['workers']):r['verdict']='PASS'
 ci.write_json(T/'reuse-report.json',r);need(r['verdict']=='PASS','see per-API results')
if __name__=='__main__':main()

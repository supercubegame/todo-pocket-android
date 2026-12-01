#!/usr/bin/env python3
"""Read one bound native UI result. Host controls exercise format/dispatch, never certify an emulator."""
import hashlib,json,os,re,subprocess,sys,tempfile
from pathlib import Path
PKG='com.supercubegame.pockettodo.v12.preview'
COMPONENT=PKG+'.test/com.supercubegame.pockettodo.V12DeviceTest'
PHASE='note_owner_ui'
STEPS=('owned_schema4_four_notes_eight_blocks','rename_only_target_one_revision','rename_cancel_no_write','same_title_sibling_still_visible','ordinary_select_cancel_no_write','ordinary_exact_markdown_cancel','field_list_back_no_write','field_exact_markdown_cancel','archived_link_refused_no_write','owned_worker_closed_fixture_retained')
def need(ok,why):
    if not ok:raise ValueError(why)
def identity(sha,run,attempt,api):
    need(api in (26,34) and re.fullmatch('[0-9a-f]{40}',sha or '') and all(re.fullmatch('[1-9][0-9]*',x or '') for x in (run,attempt)),'missing source/run/attempt/API binding')
    return f'{sha}-{run}-{attempt}-{api}'
def expected(api,nonce):
    return ['INSTRUMENTATION_RESULT: stream=PASS tests target isolated v1.2 package','PASS actual emulator API equals requested test matrix',f'NOTE_OWNER_SCOPE api={api} nonce={nonce} package={PKG} hardware=ranchu',*['NOTE_OWNER_NATIVE '+v+' PASS' for v in STEPS],'DEVICE_DATABASE_RESULT '+PHASE+' 2/2 PASS','INSTRUMENTATION_CODE: -1']
def parse(raw,sha,run,attempt,api):
    exp=expected(api,identity(sha,run,attempt,api));got=[x for x in raw.decode('utf-8','strict').splitlines() if x!=''];need(got==exp,'missing, extra, misordered, failed or foreign device receipt');return list(STEPS)
def argv(adb,serial,api,nonce):
    need(serial=='emulator-5554','only the disposable matrix emulator');return [str(adb),'-s',serial,'shell','am','instrument','-w','-r','-e','phase',PHASE,'-e','expectedApi',str(api),'-e','noteNonce',nonce,COMPONENT]
def run_one(adb,serial,api,repo,env,invoke=subprocess.run):
    need(env.get('GITHUB_ACTIONS')=='true' and env.get('GITHUB_REPOSITORY')=='supercubegame/todo-pocket-android' and env.get('GITHUB_JOB')=='database' and env.get('GITHUB_EVENT_NAME') in ('workflow_dispatch','push'),'not a current main device matrix job')
    sha,run,attempt=(env.get(v) for v in ('GITHUB_SHA','GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT'));nonce=identity(sha,run,attempt,api);repo=Path(repo);need(subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip()==sha,'checkout SHA differs from run SHA');cmd=argv(adb,serial,api,nonce);base=repo/'device-note-owner';paths=[Path(str(base)+s) for s in ('.txt','-stderr.txt','-command.txt')];need(not any(p.exists() or p.is_symlink() for p in paths),'new receipt files required');start=__import__('time').monotonic();raw=err=b'';rc=None;status='NOT_VERIFIED';error=None
    try:
        try:
            proc=invoke(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=125,check=False);raw,err,rc=proc.stdout,proc.stderr,proc.returncode
        except subprocess.TimeoutExpired as exc:
            raw,err=exc.stdout or b'',exc.stderr or b'';raise
        need(rc==0,'am instrument local exit '+str(rc));parse(raw,sha,run,attempt,api);status='PASS'
    except BaseException as exc:
        error=repr(exc);raise
    finally:
        receipt=dict(scope='SYNTHETIC_NOTE_UI_ONLY_NOT_PHYSICAL_SAF_OR_UPGRADE',status=status,command=cmd,source=sha,run=run,attempt=attempt,api=api,local_exit=rc,attempts=1,budget_s=125,elapsed_s=round(__import__('time').monotonic()-start,3),stdout_sha256=hashlib.sha256(raw).hexdigest(),stderr_sha256=hashlib.sha256(err).hexdigest(),error=error)
        try:
            for path,data in zip(paths,[raw,err,(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode()]):
                with path.open('xb') as fh:fh.write(data)
            print('NOTE_OWNER_FIRST_ATTEMPT '+json.dumps(receipt,sort_keys=True),flush=True)
        except (OSError,ValueError) as secondary:
            if error is None:raise
            print('NOTE_OWNER_DIAGNOSTIC_WRITE_FAILED '+repr(secondary)+' original='+error,flush=True)
    return receipt

def host():
    sha='a1'*20;run='321';attempt='1';total=0
    for api in (26,34):
        nonce=identity(sha,run,attempt,api);good=expected(api,nonce);encode=lambda xs:('\r\n'.join(xs)+'\r\n').encode();need(parse(encode(good),sha,run,attempt,api)==list(STEPS),'positive fixture')
        variants=[*[(f'missing-{i}',good[:i]+good[i+1:]) for i in range(len(good))],('duplicate',good+[good[-1]]),('order',good[:3]+[good[4],good[3]]+good[5:]),('foreign-sha',[x.replace(sha,'ff'*20) for x in good]),('foreign-run',[x.replace('-321-','-322-') for x in good]),('foreign-attempt',[x.replace('-321-1-','-321-2-') for x in good]),('other-api',expected(34 if api==26 else 26,nonce)),('crash',good+['INSTRUMENTATION_ABORTED: died']),('detail-missing',good[:2]+good[-2:]),('terminal',good[:-1]+['INSTRUMENTATION_CODE: 0']),('wrong-phase',good[:-2]+['DEVICE_DATABASE_RESULT other 2/2 PASS',good[-1]])]
        for label,bad in variants:
            need(bad!=good,'inactive negative control '+label)
            try:parse(encode(bad),sha,run,attempt,api)
            except ValueError:total+=1
            else:raise AssertionError('accepted '+label)
    print(f'NOTE_OWNER_RECEIPT_HOST positives=2 rejected={total} (synthetic; no Android execution)',flush=True)
if __name__=='__main__':
    if sys.argv[1:]==['selftest']:host()
    elif len(sys.argv)==7 and sys.argv[1]=='read':
        _,_,file,sha,run,attempt,api=sys.argv;print(json.dumps(parse(Path(file).read_bytes(),sha,run,attempt,int(api))))
    else:raise SystemExit('usage: verify_note_owner_ui.py selftest | read RAW SOURCE_SHA RUN ATTEMPT API')

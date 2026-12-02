#!/usr/bin/env python3
"""Read one bound native UI result. Host controls exercise format/dispatch, never certify an emulator."""
import hashlib,json,os,re,subprocess,sys,tempfile
from pathlib import Path
PKG='com.supercubegame.pockettodo.v12.preview'
COMPONENT=PKG+'.test/com.supercubegame.pockettodo.V12DeviceTest'
PHASE='note_owner_ui'
STEPS=('owned_schema4_five_notes_ten_blocks','early_same_title_save_original','rename_only_target_one_revision','rename_cancel_no_write','same_title_sibling_still_visible','ordinary_select_cancel_no_write','ordinary_exact_markdown_cancel','field_list_back_no_write','field_exact_markdown_cancel','archived_link_refused_no_write','owned_worker_closed_fixture_retained')
def need(ok,why):
    if not ok:raise ValueError(why)
def identity(sha,run,attempt,api):
    need(api in (26,34) and re.fullmatch('[0-9a-f]{40}',sha or '') and all(re.fullmatch('[1-9][0-9]*',x or '') for x in (run,attempt)),'missing source/run/attempt/API binding')
    return f'{sha}-{run}-{attempt}-{api}'
def expected(api,nonce):
    return ['INSTRUMENTATION_RESULT: stream=PASS tests target isolated v1.2 package','PASS actual emulator API equals requested test matrix',f'NOTE_OWNER_SCOPE api={api} nonce={nonce} package={PKG} hardware=ranchu',*['NOTE_OWNER_NATIVE '+v+' PASS' for v in STEPS],'DEVICE_DATABASE_RESULT '+PHASE+' 2/2 PASS','INSTRUMENTATION_CODE: -1']
OFFICIAL_OLD_SOURCE='f6a2c38cc5f436edfa71f1341a609fdd7681244d';OFFICIAL_OLD_RUN='46641439623';OFFICIAL_OLD_ATTEMPT='1';OFFICIAL_OLD_IDENTITIES={(OFFICIAL_OLD_SOURCE,OFFICIAL_OLD_RUN,OFFICIAL_OLD_ATTEMPT,26),(OFFICIAL_OLD_SOURCE,OFFICIAL_OLD_RUN,OFFICIAL_OLD_ATTEMPT,34)}
LEGACY_STEPS=('owned_schema4_four_notes_eight_blocks','rename_only_target_one_revision','rename_cancel_no_write','same_title_sibling_still_visible','ordinary_select_cancel_no_write','ordinary_exact_markdown_cancel','field_list_back_no_write','field_exact_markdown_cancel','archived_link_refused_no_write','owned_worker_closed_fixture_retained')
def _expected_with_steps(api,nonce,steps):
    return ['INSTRUMENTATION_RESULT: stream=PASS tests target isolated v1.2 package','PASS actual emulator API equals requested test matrix',f'NOTE_OWNER_SCOPE api={api} nonce={nonce} package={PKG} hardware=ranchu',*['NOTE_OWNER_NATIVE '+v+' PASS' for v in steps],'DEVICE_DATABASE_RESULT '+PHASE+' 2/2 PASS','INSTRUMENTATION_CODE: -1']
def legacy_expected(api,nonce):
    return _expected_with_steps(api,nonce,LEGACY_STEPS)
def parse_legacy(raw,sha,run,attempt,api):
    exp=legacy_expected(api,identity(sha,run,attempt,api));got=[x for x in raw.decode('utf-8','strict').splitlines() if x!=''];need(got==exp,'legacy receipt missing, extra, misordered, failed or foreign');return list(LEGACY_STEPS)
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

def _receipt_identity(raw):
    lines=raw.decode('utf-8','strict').splitlines();scope=next(x for x in lines if x.startswith('NOTE_OWNER_SCOPE '))
    m=re.fullmatch(r'NOTE_OWNER_SCOPE api=(26|34) nonce=([0-9a-f]{40})-([1-9][0-9]*)-([1-9][0-9]*)-(26|34) package='+re.escape(PKG)+r' hardware=ranchu',scope)
    need(m is not None and m.group(1)==m.group(5),'receipt nonce/API binding malformed')
    return m.group(2),m.group(3),m.group(4),int(m.group(1))

def host(old_receipts=None):
    total=0; supplied=old_receipts is not None
    if old_receipts is None:
        # The larger emulator_gate host selftest has no external files; use a fully
        # bound, independently constructed legacy fixture there. Device replay passes
        # explicit old receipt paths and exercises the archived bytes below.
        sha=OFFICIAL_OLD_SOURCE;run=OFFICIAL_OLD_RUN;attempt=OFFICIAL_OLD_ATTEMPT
        old_receipts=[('\n'.join(legacy_expected(api,identity(sha,run,attempt,api)))+'\n').encode() for api in (26,34)]
    need(len(old_receipts)==2,'exactly two explicitly supplied legacy receipts required')
    observed=[]
    for raw in old_receipts:
        sha,run,attempt,api=_receipt_identity(raw);observed.append((sha,run,attempt,api))
        need((sha,run,attempt,api) in OFFICIAL_OLD_IDENTITIES,'old receipt is not the archived official source/run/attempt/API')
        need(parse_legacy(raw,sha,run,attempt,api)==list(LEGACY_STEPS),'old parser did not accept its own bound receipt')
    need(set(observed)==OFFICIAL_OLD_IDENTITIES,'old receipt set must contain exactly one official API26 and one official API34 receipt')
    for raw in old_receipts:
        sha,run,attempt,api=_receipt_identity(raw)
        try:parse(raw,sha,run,attempt,api)
        except ValueError as exc:
            need('missing, extra, misordered' in str(exc),'new parser rejected old receipt for an unexpected identity reason')
            total+=1
        else:raise AssertionError('new parser accepted old ten-step receipt')
        nonce=identity(sha,run,attempt,api);good=expected(api,nonce);encode=lambda xs:('\r\n'.join(xs)+'\r\n').encode();need(parse(encode(good),sha,run,attempt,api)==list(STEPS),'new bound positive fixture')
        variants=[*[(f'missing-{i}',good[:i]+good[i+1:]) for i in range(len(good))],('duplicate',good+[good[-1]]),('order',good[:3]+[good[4],good[3]]+good[5:]),('foreign-sha',[x.replace(sha,'ff'*20) for x in good]),('foreign-run',[x.replace('-'+run+'-','-999-') for x in good]),('foreign-attempt',[x.replace('-'+run+'-'+attempt+'-','-'+run+'-2-') for x in good]),('other-api',expected(34 if api==26 else 26,nonce)),('crash',good+['INSTRUMENTATION_ABORTED: died']),('detail-missing',good[:2]+good[-2:]),('terminal',good[:-1]+['INSTRUMENTATION_CODE: 0']),('wrong-phase',good[:-2]+['DEVICE_DATABASE_RESULT other 2/2 PASS',good[-1]])]
        for label,bad in variants:
            try:parse(encode(bad),sha,run,attempt,api)
            except ValueError:total+=1
            else:raise AssertionError('accepted '+label)
        for label,bad in (('skipped-click',good[:3]+good[4:]),('extra-write',good+['NOTE_OWNER_NATIVE early_same_title_save_original PASS']),('stale-run',[x.replace('-'+run+'-','-999-') for x in good]),('missing-refresh',good[:4]+[x for x in good[4:] if 'early_same_title_save_original' not in x])):
            try:parse(encode(bad),sha,run,attempt,api)
            except ValueError:total+=1
            else:raise AssertionError('accepted early negative '+label)
    print(f'NOTE_OWNER_RECEIPT_HOST positives=2 rejected={total} old10_same_context_green=2 new_step_difference_red=2 early_negative_controls=8 supplied_old_receipts={supplied} (synthetic; no Android execution)',flush=True)

if __name__=='__main__':
    if sys.argv[1:]==['selftest']:host()
    elif len(sys.argv)==4 and sys.argv[1]=='selftest':host([Path(sys.argv[2]).read_bytes(),Path(sys.argv[3]).read_bytes()])
    elif len(sys.argv)==7 and sys.argv[1]=='read':
        _,_,file,sha,run,attempt,api=sys.argv;print(json.dumps(parse(Path(file).read_bytes(),sha,run,attempt,int(api))))
    else:raise SystemExit('usage: verify_note_owner_ui.py selftest [OLD_API26 OLD_API34] | read RAW SOURCE_SHA RUN ATTEMPT API')

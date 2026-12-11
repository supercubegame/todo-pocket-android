"""One disposable pair, independent Android lanes; never signs/releases a product."""
import copy, hashlib, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, shlex, traceback
from pathlib import Path
from xml.etree import ElementTree as ET
import r5_contracts as c
from verify_draft_font import _baseline_raw
from verify_ledger_changes import parse as ledger_parse
from verify_todo_management import installed_readback
from verify_schema3 import registration

ROOT=c.ROOT; E=Path('r5-evidence'); P=Path('r5-pair'); PKG='com.supercubegame.pockettodo.v12.preview'
NAMES={'app.apk':PKG,'test.apk':PKG+'.test'}; PROD_CERT='d6f2825087e90a73e446a5047ef35e19194cc29aa01d08d304ee22649d046749'
import r5_photo_contract as photo
PHASES=['draft_font_baseline','ledger_changes','r5_sqlite_copy',photo.PHASE]; need=c.check

def sha(b): return hashlib.sha256(b).hexdigest()
def h(p): return sha(p.read_bytes())
def store(p,obj):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,sort_keys=True,ensure_ascii=False,indent=2)+'\n')
def load(p):return json.loads(p.read_text())
def git(x):return subprocess.check_output(['git','rev-parse',x],text=True).strip()
def ident():
    src=git('HEAD');need(src==os.environ['CANDIDATE'] and re.fullmatch('[a-f0-9]{40}',src),'checkout not requested SHA')
    run=os.environ['GITHUB_RUN_ID'];attempt=os.environ['GITHUB_RUN_ATTEMPT'];need(run.isdecimal() and attempt.isdecimal() and int(attempt)>0,'run identity')
    return dict(sha=src,tree=git('HEAD^{tree}'),run=run,attempt=attempt,sql=h(c.SQL))

def run(label,args,budget,input=None,refusal=None):
    E.mkdir(exist_ok=True);a=list(map(str,args));start=time.monotonic();rec=dict(argv=a,budget=budget,attempts=1,input_sha256=None if input is None else sha(input));out=err=b''
    try:
        r=subprocess.run(a,input=input,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=budget);out,err=r.stdout,r.stderr;rec['exit']=r.returncode
        if refusal is None:need(r.returncode==0,label+' failed: '+(out+err)[-1600:].decode(errors='replace'))
        else:need(r.returncode!=0 and refusal.encode() in out+err,'wrong refusal: '+label)
        return out
    except subprocess.TimeoutExpired as ex:
        out,err=ex.stdout or b'',ex.stderr or b'';rec['timed_out']=True;raise
    finally:
        rec.update(elapsed=round(time.monotonic()-start,3),stdout=sha(out),stderr=sha(err));store(E/(label+'.json'),rec);(E/(label+'.out')).write_bytes(out);(E/(label+'.err')).write_bytes(err)

def seal():
    x=ident();P.mkdir();lint=ET.parse('build/reports/lint-results-debug.xml').getroot();need(lint.tag=='issues' and not any(z.get('severity') in ('Error','Fatal') for z in lint.findall('issue')),'lint not clean')
    tools=Path(os.environ['ANDROID_HOME'])/'build-tools/35.0.0';files={};certs=[]
    for (name,pkg),sub in zip(NAMES.items(),('debug','androidTest/debug'),strict=True):
        hits=list((Path('build/outputs/apk')/sub).glob('*.apk'));need(len(hits)==1,'one built APK per role');p=hits[0]
        badge=run('badging-'+name,[tools/'aapt','dump','badging',p],30).decode();need(badge.startswith("package: name='"+pkg+"'"),'wrong package')
        if name=='app.apk':need('application-debuggable' in badge and "sdkVersion:'26'" in badge,'candidate is not expected preview')
        xml=run('manifest-'+name,[tools/'aapt','dump','xmltree',p,'AndroidManifest.xml'],30).decode()
        need((photo.ACT in xml)==(name=='test.apk') and (photo.LABEL in xml)==(name=='test.apk'),'receiver must exist only in test APK')
        sig=run('verify-'+name,[tools/'apksigner','verify','--print-certs',p],30).decode();cert=re.findall(r'^Signer #\d+ certificate SHA-256 digest: ([0-9a-f]{64})$',sig,re.M);need(len(cert)==1 and cert[0]!=PROD_CERT,'wrong signing role');certs+=cert
        shutil.copyfile(p,P/name);files[name]={'package':pkg,'bytes':p.stat().st_size,'sha256':h(p)}
    need(certs[0]==certs[1],'APK signers differ');store(P/'pair.json',dict(identity=x,cert=certs[0],files=files,release_ready=False));digest=h(P/'pair.json')
    with open(os.environ['GITHUB_OUTPUT'],'a') as f:print('manifest='+digest,file=f)

def pair():
    need({p.name for p in P.iterdir()}=={'pair.json',*NAMES},'unexpected pair files');need(h(P/'pair.json')==os.environ['MANIFEST'],'wrong manifest digest');m=load(P/'pair.json');need(m['identity']==ident() and m['release_ready'] is False and set(m['files'])==set(NAMES),'source/run/roles mismatch');need(re.fullmatch('[0-9a-f]{64}',m['cert']) and m['cert']!=PROD_CERT,'invalid signer');
    for name,pkg in NAMES.items():
        p=P/name;need(p.stat().st_size>0 and m['files'][name]==dict(package=pkg,bytes=p.stat().st_size,sha256=h(p)),'wrong '+name)
    return m

def db_replay(p,nonce,source):
    with sqlite3.connect(p.absolute().as_uri()+'?mode=ro',uri=True) as db:
        need(db.execute('SELECT nonce,source FROM r5_witness').fetchall()==[(nonce,source)],'wrong database witness')
        need(c.balances(db)==[(1,'p1',600,0,0,600),(1,'p2',600,400,0,200),(2,'p3',600,0,0,600)],'stored pending mismatch')
        need(db.execute('SELECT * FROM r5_links').fetchall()==[('ok',1,'p2','in4',400)],'wrong link')
        need(db.execute("SELECT id,activity_id,kind,cents FROM ledger ORDER BY id").fetchall()==[('in4',1,'INCOME',400),('p1',1,'PLANNED',600),('p2',1,'PLANNED',600),('p3',2,'PLANNED',600),('spend',1,'EXPENSE',2000)],'wrong cash/rollback')
        need(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)] and not db.execute('PRAGMA foreign_key_check').fetchall(),'invalid DB')

class BatchFailure(RuntimeError): pass


def run_batch(E, m, api, manifest, *, preflight_ok=True, runners=None, replays=None, reset=None, cells_fn=None):
    """Run old picker, same-title, and changed-body exactly once each.

    This is called only after the shared APK/device/legacy phases succeed.
    Each case has its own reset namespace and exception receipt; one failure
    never prevents the remaining cases.  ``runners`` is host-test injection
    only and is not used by production execution.
    """
    from r15_counterexamples_device import _clear_data, _cells
    from r15_same_title_device import run as same_run
    from r15_same_title_replay import verify as same_replay
    from r15_changed_body_device import run as changed_run
    from r15_changed_body_replay import verify as changed_replay
    from r5_photo_device import device as old_run
    import r5_photo_contract as pc
    root=E/'r15'; root.mkdir(parents=True, exist_ok=True)
    names=('old_picker','same_title_foreign_note','changed_body_stale_draft')
    if not preflight_ok:
        rows=[{'id':n,'status':'NOT_EXECUTED','reason':'shared preflight failed'} for n in names]
        store(root/'batch-status.json',{'schema':1,'api':api,'status':'FAILED','cases':rows,'first_exception':{'type':'PreflightFailure','message':'shared preflight failed'}})
        return rows
    if runners is None:
        runners={'old_picker':old_run,'same_title_foreign_note':same_run,'changed_body_stale_draft':changed_run}
    if replays is None:
        replays={'same_title_foreign_note':same_replay,'changed_body_stale_draft':changed_replay}
    if reset is None: reset=_clear_data
    if cells_fn is None: cells_fn=_cells
    rows=[]; first=None
    for case in names:
        row={'id':case,'status':'NOT_EXECUTED'}
        case_root=E/'photo' if case=='old_picker' else root/('same_title' if case.startswith('same') else 'changed_body')
        try:
            reset(root/('isolation-old' if case=='old_picker' else 'isolation-'+case), api, f'{m["identity"]["run"]}-{m["identity"]["attempt"]}-{api}-{case}')
            if case=='old_picker':
                result=runners[case](case_root,m,manifest,api)
                row.update({'status':'PASS','evidence':'photo','replay':result})
            elif case=='same_title_foreign_note':
                runners[case](case_root,m,manifest,api)
                rec=json.loads((case_root/'record.json').read_text()); result=replays[case](case_root,manifest,api,rec['nonce'])
                row.update({'status':'PASS','evidence':'r15/same_title','replay':result,'case_root':'same_title','cells':cells_fn(case,case_root)})
            else:
                runners[case](case_root,m,manifest,api)
                rec=json.loads((case_root/'record.json').read_text()); result=replays[case](case_root,manifest,api,rec['nonce'])
                row.update({'status':'PASS','evidence':'r15/changed_body','replay':result,'case_root':'changed_body','cells':cells_fn(case,case_root)})
        except Exception as exc:
            row.update({'status':'FAILED','first_exception':{'type':type(exc).__name__,'message':str(exc),'traceback':traceback.format_exc()}})
            if first is None: first=row['first_exception']
        rows.append(row)
    summary={'schema':1,'api':api,'status':'PASS' if all(x['status']=='PASS' for x in rows) else 'FAILED','cases':rows,'first_exception':first}
    store(root/'batch-status.json',summary)
    if summary['status']=='PASS':
        report={'schema':2,'scope':'r15-draft-negative-controls','api':api,'identity':m['identity'],'manifest':manifest,'attempt':m['identity']['attempt'],'old_ab_artifacts':[],'cases':[{'id':x['id'],'case_root':x['case_root'],'replay':x['replay'],'cells':x['cells']} for x in rows[1:]]}
        store(root/'counterexamples.json',report)
    else: raise BatchFailure('R15 batch failed: '+(first['message'] if first else 'unknown'))
    return rows

def device():
    m=pair();api=int(os.environ['TEST_API']);need(api in (26,34),'unexpected API');x=ident();nonce=f"{x['run']}-{x['attempt']}-{api}-original";a=['adb','-s','emulator-5554'];rec=dict(identity=x,api=api,nonce=nonce,manifest=os.environ['MANIFEST'],installed={},phases=[],status='INCOMPLETE');E.mkdir(exist_ok=True)
    try:
        for key,val in [('ro.build.version.sdk',str(api)),('ro.kernel.qemu','1'),('ro.hardware','ranchu')]:need(run(key,a+['shell','getprop',key],20).decode().strip()==val,key)
        for name,pkg in NAMES.items():
            p=P/name;need(b'Success' in run('install-'+name,a+['install','-t',str(p)],120),'install receipt');rows=[];rec['installed'][name]=rows
            def read(argv):return run('installed-path-'+name,argv,30).decode()
            installed_readback(read,a,pkg,p.read_bytes(),rows)
        need(registration(run('runner',a+['shell','pm','list','instrumentation'],30).decode(),'V12DeviceTest')['status']=='PASS','wrong test runner')
        runner=PKG+'.test/com.supercubegame.pockettodo.V12DeviceTest'
        for phase in PHASES[:2]:
            args=a+['shell','am','instrument','-w','-r','-e','expectedApi',str(api),'-e','phase',phase];args+=['-e','fontNonce',nonce,'-e','fontStage','original'] if phase==PHASES[0] else []
            command=shlex.join(args[4:]+[runner]); stamp='R5_RUNTIME '+nonce+' '+x['sha']+' '+phase;script=('echo '+shlex.quote(stamp)+'\nexec '+command+'\n').encode();text=run(phase,a+['shell','-T','sh'],180,script).decode();need(text.splitlines().count(stamp)==1,'runtime stamp');(_baseline_raw(text,api,nonce,'original') if phase==PHASES[0] else ledger_parse(text,api));rec['phases'].append(phase)
        # No run-as, no data on a user's phone. Run the candidate SQL on system SQLite on a disposable sample.
        remote='/data/local/tmp/pocket-r5-'+nonce;run('new-dir',a+['shell','mkdir',remote],15);dbfile=remote+'/sample.db';f=E/'input.db';db=sqlite3.connect(f);c.define(db)
        for i,(k,owner,kind,n) in enumerate([('p1',1,'PLANNED',600),('p2',1,'PLANNED',600),('p3',2,'PLANNED',600),('spend',1,'EXPENSE',2000)]):c.row(db,k,owner,kind,n,i)
        db.commit();db.close();run('push-fixture',a+['push',f,dbfile],30);cmd=a+['shell','-T','sqlite3','-batch','-bail',dbfile];prefix=b'PRAGMA foreign_keys=ON;\n';cash="INSERT INTO ledger VALUES('in4',1,'2026-12-08','INCOME',400,'','fixture',4);"
        out=run('sql-seed',cmd,30,prefix+c.SQL.read_bytes()+f"\nBEGIN;{cash} INSERT INTO r5_links VALUES('ok',1,'p2','in4',400);CREATE TABLE r5_witness(nonce TEXT,source TEXT); INSERT INTO r5_witness VALUES('{nonce}','{x['sha']}');COMMIT; SELECT '{nonce}',sqlite_version();\n".encode());need(re.fullmatch(re.escape(nonce)+r'\|\d+\.\d+\.\d+(?:\.\d+)?',out.decode().strip()),'no device sqlite execution')
        wrong=cash.replace("'in4'","'bad'").replace('400','201').replace("'fixture',4","'fixture',5");run('sql-refused',cmd,30,prefix+f"BEGIN;{wrong} INSERT INTO r5_links VALUES('bad',1,'p2','bad',201);COMMIT;\n".encode(),'wrong plan or insufficient remaining credit');run('pull-db',a+['pull',dbfile,E/'result.db'],30);db_replay(E/'result.db',nonce,x['sha']);rec['phases'].append(PHASES[2]);
        mode=trusted_mode(os.environ.get('R5_MODE'))
        rec['mode']=mode
        if mode=='r15-counterexamples':
            rec['batch_cases']=run_batch(E,m,api,os.environ['MANIFEST'],preflight_ok=True)
        elif mode=='r16-text-cancel':
            from r16_device import run as r16_run
            rec['r16']=r16_run(E/'r16',x,os.environ['MANIFEST'],api)
            need(rec['r16']['status']=='PASS' and rec['r16']['schema']==2 and rec['r16']['labels']==['empty_save_with_draft_rejected_readonly','unsaved_cancel_return_reopen_readonly','keyboard_back_distinct_from_cancel'],'R16 device route incomplete')
        elif mode=='r17-discard-confirm':
            from r17_device import run as r17_run
            rec['r17']=r17_run(E/'r17',x,os.environ['MANIFEST'],api)
            need(rec['r17']['status']=='PASS' and rec['r17']['schema']==2 and rec['r17']['scope']=='R17_DISCARD_DRAFT_CONFIRM_CANCEL_OR_CONFIRM','R17 device route incomplete')
        else:
            from r5_photo_device import device as receive
            receive(E/'photo',m,os.environ['MANIFEST'],api)
        if mode not in ('r16-text-cancel','r17-discard-confirm'):
            rec['phases'].append(photo.PHASE)
        rec['status']='PASS'
    finally:store(E/'lane.json',rec)

def trusted_mode(mode=None):
    mode = mode if mode is not None else os.environ.get('ELECTED', 'required')
    need(mode in ('required','outside','daily-pair','r15-counterexamples','r16-text-cancel','r17-discard-confirm'), 'unknown trusted workflow mode')
    return mode

def validate_lane(r,api,m,digest,mode=None):
    mode=trusted_mode(mode);x=m['identity']
    need(r['identity']==x and r['api']==api and r['manifest']==digest and r['nonce']==f"{x['run']}-{x['attempt']}-{api}-original",'wrong lane identity')
    expected_phases = PHASES[:3] if mode in ('r16-text-cancel','r17-discard-confirm') else PHASES
    need(r['status']=='PASS' and r['phases']==expected_phases and set(r['installed'])==set(NAMES),'incomplete execution')
    if mode == 'r16-text-cancel':
        need(r.get('mode') == mode and isinstance(r.get('r16'),dict) and r['r16'].get('schema') == 2,'trusted R16 evidence missing')
    elif mode == 'r17-discard-confirm':
        need(r.get('mode') == mode and isinstance(r.get('r17'),dict) and r['r17'].get('schema') == 2,'trusted R17 evidence missing')
    else:
        need('r16' not in r and 'r17' not in r,'unrequested R16/R17 evidence in ordinary lane')
    for name in NAMES:
        rows=r['installed'][name];v=m['files'][name];need(len(rows)==1,'one pull per role');z=rows[0];need(z['status']=='PASS' and z['exact'] is True and z['actual_bytes']==z['expected_bytes']==v['bytes'] and z['actual_sha256']==z['expected_sha256']==v['sha256'] and z['transfer']['attempts']==1 and z['transfer']['returncode']==0,'wrong installed bytes')

def host():
    with tempfile.TemporaryDirectory() as td:
        d=Path(td);fake={'identity':{'run':'100','attempt':'1'},'files':{k:{'bytes':4,'sha256':sha(k.encode())} for k in NAMES}};dig='f'*64
        r=dict(api=26,identity=dict(fake['identity']),nonce='100-1-26-original',manifest=dig,status='PASS',phases=PHASES.copy(),installed={k:[dict(status='PASS',exact=True,expected_bytes=4,actual_bytes=4,actual_sha256=v['sha256'],expected_sha256=v['sha256'],transfer={'attempts':1,'returncode':0})] for k,v in fake['files'].items()});validate_lane(r,26,fake,dig);killed=[]
        for key,val in [('api',34),('manifest','x'),('identity',{'run':'99','attempt':'1'}),('nonce','100-2-26-original'),('status','SKIPPED'),('phases',PHASES[:-1]),('installed',{}),('bad_bytes',None),('wrong_role',None),('extra_pull',None)]:
            z=copy.deepcopy(r)
            if key=='bad_bytes':z['installed']['app.apk'][0]['actual_sha256']='a'*64
            elif key=='wrong_role':z['installed']['app.apk']=z['installed']['test.apk']
            elif key=='extra_pull':z['installed']['test.apk'][0]['transfer']['attempts']=2
            else:z[key]=val
            try:validate_lane(z,26,fake,dig)
            except AssertionError:killed.append(key)
            else:raise AssertionError('surviving evidence mutation '+key)
    from verify_note_drafts import session_selftest
    result=c.controls();result['ordinary_draft_session']=session_selftest();result['receipt_mutants']=killed;result['identity']=ident();store(E/'host.json',result);print(json.dumps(result,ensure_ascii=False))

def validate_host(v,x):
    need(v['identity']==x,'wrong host identity')
    from verify_note_drafts import SESSION_LABELS
    draft=v['ordinary_draft_session'];need(draft['status']=='PASS' and draft['scope']=='ACTUAL_JAVA_SESSION_WITH_MODELED_DB_NOT_ANDROID_SQLITE_UI_OR_RESTART' and draft['labels']==SESSION_LABELS and draft['checks']==len(SESSION_LABELS) and 'unrelated_change_resume_readonly' in draft['labels'] and 'legacy_unrelated_change_still_refused' in draft['labels'] and draft['compiled_session_mutants']==7,'daily draft host evidence missing')
    for key,n,wanted in [
        ('sqlite',20,{'only second same-amount plan received 400 cents','first receipt leaves net cash minus 1600 cents','expiry does not change real cash','overpay rolls back both the cash and link','close and reopen exact persisted rows'}),
        ('mutants_killed',5,{'other activity cannot claim this plan','cash amount mismatch','overpay rolls back','only second same-amount','no silent edit of event'}),
        ('receipt_mutants',10,{'api','manifest','identity','nonce','status','phases','installed','bad_bytes','wrong_role','extra_pull'})]:
        items=v[key];need(type(items)==list and len(set(items))==len(items)==n and all(isinstance(item,str) and item for item in items) and wanted<=set(items),'host proof mismatch: '+key)
    need(v['jvm']=='R5_JVM draft_readback sibling_isolation stale_base explicit_selection private_only PASS','JVM proof absent')

def report():
    # The original report entry point remains in the graph for legacy modes.
    # R18 uses the standalone file-backed report below and must not execute old
    # business replay or diagnostics.
    if os.environ.get('ELECTED') == 'r18-cross-business-day':
        print('R18 legacy report skipped; standalone report owns acceptance')
        return
    m=pair();x=m['identity'];digest=os.environ['MANIFEST'];mode=trusted_mode(os.environ.get('ELECTED', 'required'));host=load(Path('results/host/host.json'));validate_host(host,x)
    for api in (26,34):
        f=Path('results')/f'device-{api}';r=load(f/'lane.json');validate_lane(r,api,m,digest,mode)
        for phase in PHASES[:2]:
            raw=(f/(phase+'.out')).read_bytes();meta=load(f/(phase+'.json'));need(meta['stdout']==sha(raw) and meta['exit']==0 and meta['attempts']==1,'invalid raw instrumentation');text=raw.decode();need(text.splitlines().count('R5_RUNTIME '+r['nonce']+' '+x['sha']+' '+phase)==1,'stale raw log');(_baseline_raw(text,api,r['nonce'],'original') if phase==PHASES[0] else ledger_parse(text,api))
        db_replay(f/'result.db',r['nonce'],x['sha']);bad=load(f/'sql-refused.json');out=(f/'sql-refused.out').read_bytes();err=(f/'sql-refused.err').read_bytes();need(bad['exit']!=0 and bad['attempts']==1 and bad['stdout']==sha(out) and bad['stderr']==sha(err) and b'wrong plan or insufficient remaining credit' in out+err,'negative control absent')
        if mode not in ('r16-text-cancel','r17-discard-confirm'):
            photo.replay(f/'photo',m,digest,api)
    if mode == 'r15-counterexamples':
        from r15_evidence_contract import validate_report
        validate_report(Path('results'),x,digest)
    elif mode == 'r16-text-cancel':
        import r16_replay
        r16_replay.report(Path('results'), x, digest, m)
    elif mode == 'r17-discard-confirm':
        import r17_replay
        r17_replay.report(Path('results'), x, digest, m)
    if mode == 'r17-discard-confirm':
        s=f"R17 discard preview `{x['sha'][:12]}`: API 26 + 34 tombstone-confirm/cancel evidence replayed from raw commands/UI/stopped SQLite/draft bytes."
    elif mode == 'r16-text-cancel':
        s=f"R16 preview `{x['sha'][:12]}`: API 26 + 34 schema-2 split cases replayed from raw commands/UI/stopped SQLite/draft bytes; no photo success claimed."
    else:
        s=f"R5 preview `{x['sha'][:12]}`: API 26 + 34 installed identical preview bytes. Ledger, font and isolated SQL retained. App SHA-256 `{m['files']['app.apk']['sha256']}`. Run {x['run']}/{x['attempt']}."
    print(s)
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:print(s,file=f)


def r18_device():
    """Run only the standalone R18 collect CLI: no R5 business phases."""
    from r18_device_adapter import cli_collect
    pair_dir = Path(os.environ.get("R18_PAIR_DIR", "r5-pair"))
    identity_file = os.environ.get("R18_EXECUTION_IDENTITY_FILE")
    if identity_file:
        identity = load(Path(identity_file))
    else:
        pair = load(pair_dir / "pair.json")
        # The Actions pull-request default ref is a merge ref.  R18 proves
        # the bytes checked out by this job, so use HEAD/CANDIDATE instead.
        checked_out = git("HEAD")
        need(checked_out == os.environ.get("CANDIDATE", checked_out),
             "R18 checkout is not the requested PR head")
        identity = {
            "source_sha": checked_out,
            "tree": git("HEAD^{tree}"),
            "run_id": os.environ["GITHUB_RUN_ID"],
            "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "pair_manifest_sha256": h(pair_dir / "pair.json"),
        }
    root = Path(os.environ.get("R18_LANE_ROOT", "r18-evidence"))
    # Keep the real device entry and the documented standalone CLI on the
    # same path; the identity file is host metadata, not device evidence.
    if not identity_file:
        identity_path = Path("r18-execution-identity.json")
        store(identity_path, identity)
    else:
        identity_path = Path(identity_file)
    rc = cli_collect([
        "--root", str(root), "--pair-dir", str(pair_dir),
        "--execution-identity", str(identity_path),
        "--api", os.environ["TEST_API"],
        "--serial", os.environ.get("ADB_SERIAL", "emulator-5554"),
        "--runner-scope-id", os.environ["RUNNER_SCOPE_ID"],
        *( ["--wait"] if os.environ.get("R18_WAIT", "0") == "1" else []),
    ])
    need(rc == 0, "R18 lane did not pass")


def r18_report():
    """Run only the independent R18 report over two lane directories."""
    from r18_cross_day_host import replay_campaign_artifacts
    campaign = load(Path(os.environ["R18_CAMPAIGN_FILE"]))
    roots = [Path(os.environ["R18_LANE_26"]), Path(os.environ["R18_LANE_34"])]
    result = replay_campaign_artifacts(campaign, roots)
    output = Path(os.environ.get("R18_REPORT_FILE", "r18-report.json"))
    store(output, result)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    need(result.get("status") == "PASS", "R18 report did not pass")


if __name__=='__main__':{'seal':seal,'device':device,'host':host,'report':report,'r18-device':r18_device,'r18-report':r18_report}[sys.argv[1]]()

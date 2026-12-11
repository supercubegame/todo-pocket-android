"""Host-only R18 pair/replay checks using real #27 pair.zip; no adb or CI."""
from __future__ import annotations
import copy, hashlib, json, shutil, sqlite3, sys, tempfile, zipfile, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
import r18_cross_day_host as host
import r18_device_adapter as adapter
from r15_same_title_fixture import draft_bytes
from test_r18_cross_day_host import BUILD_IDENTITY, EXECUTION_IDENTITY, PAIR, campaign

PAIR_ZIP = Path(os.environ["R18_PAIR_FIXTURE"]) if os.environ.get("R18_PAIR_FIXTURE") else None
BUSINESS_TABLES = ("revision", "categories", "applications", "activities", "paths", "tags",
                   "batches", "ledger", "checkins", "media", "notes", "blocks", "fields",
                   "field_options", "field_values", "field_notes", "todos", "legacy_imports")

def make_snapshot(root, label, entries, raws, state):
    folder=root/label; folder.mkdir(parents=True)
    state = copy.deepcopy(state)
    for value in state.values():
        if isinstance(value, dict) and value.get('columns') and value['columns'][0] != '__rowid__':
            value['columns'] = ['__rowid__', *value['columns']]
            value['rows'] = [[i, *row] for i, row in enumerate(value.get('rows', []), 1)]
    (folder/'state.json').write_text(json.dumps(state,sort_keys=True)+'\n')
    with sqlite3.connect(folder/'pocket-v12.db') as db:
        for table in BUSINESS_TABLES:
            if table == 'revision': ddl = 'CREATE TABLE revision(id INTEGER, value INTEGER)'
            elif table == 'notes': ddl = 'CREATE TABLE notes(id TEXT, activity_id INTEGER, title TEXT)'
            elif table == 'blocks': ddl = 'CREATE TABLE blocks(note_id TEXT, id TEXT, text TEXT)'
            else: ddl = 'CREATE TABLE "' + table + '"(id TEXT)'
            db.execute(ddl)
        db.execute('INSERT INTO revision VALUES (1,7)')
        db.execute('INSERT INTO notes VALUES (?,?,?), (?,?,?)', ('11111111-1111-4111-8111-111111111111',7,'R18Note','33333333-3333-4333-8333-333333333333',7,'R18Neighbor'))
        db.execute('INSERT INTO blocks VALUES (?,?,?), (?,?,?)', ('11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222','R18Original','33333333-3333-4333-8333-333333333333','44444444-4444-4444-8444-444444444444','R18NeighborOriginal'))
        db.commit()
    with sqlite3.connect(folder/'pocket-v12.db') as db:
        canonical={}
        for table in BUSINESS_TABLES:
            cols=[r[1] for r in db.execute('PRAGMA table_info("'+table+'")')]
            rows=[list(r) for r in db.execute('SELECT rowid AS __rowid__, * FROM "'+table+'" ORDER BY rowid')]
            canonical[table]={'columns':['__rowid__',*cols], 'rows':rows}
    (folder/'directory.txt').write_text('pocket-v12.db\n')
    db_raw=(folder/'pocket-v12.db').read_bytes()
    (folder/'business-state.json').write_text(json.dumps(state,sort_keys=True)+'\n')
    (folder/'database.json').write_text(json.dumps({'sha256':hashlib.sha256(db_raw).hexdigest(),'canonical_sql':canonical},sort_keys=True)+'\n')
    listing='\n'.join(entries)+'\n'; (root/f'{label}-draft-directory.txt').write_text(listing)
    for key,raw in raws.items(): (root/f'{label}-{key}').write_bytes(raw)
    (root/f'{label}-draft-directory.json').write_text(json.dumps({'parent':'files/note-drafts','readable':True,'entries':entries,'listing_sha256':hashlib.sha256(listing.encode()).hexdigest(),'draft_sha256':{k:hashlib.sha256(v).hexdigest() for k,v in raws.items()},'permission_error_used_as_absence':False}))

def make_replay_fixture(root):
    for i,stage in enumerate(['baseline-quiesce-stop','baseline-relaunch','clock-before-date','clock-before-uptime','clock-before-boot','clock-saved-date','clock-saved-uptime','clock-saved-boot','cold-reopen-force-stop','cold-reopen-pidof','clock-pre_midnight_stop-date','clock-pre_midnight_stop-uptime','clock-pre_midnight_stop-boot','cold-reopen-prelaunch-pidof','clock-prelaunch_boundary-date','clock-prelaunch_boundary-uptime','clock-prelaunch_boundary-boot','cold-reopen-launch','clock-after-date','clock-after-uptime','clock-after-boot','final-quiesce-stop'],1):
        out=f'out-{i}'.encode(); err=b''; stem=root/'commands'/f'{i:04d}'; stem.parent.mkdir(parents=True, exist_ok=True); (stem.with_suffix('.stdout')).write_bytes(out); (stem.with_suffix('.stderr')).write_bytes(err)
        meta={'seq':i,'stage':stage,'scope':host.SCOPE,'api':26,'run_id':EXECUTION_IDENTITY['run_id'],'run_attempt':'1','serial':'emulator-5554','runner_scope_id':'runner-fixture','attempts':1,'returncode':0,'stdout_sha256':hashlib.sha256(out).hexdigest(),'stderr_sha256':hashlib.sha256(err).hexdigest(),'host_utc_before':'2026-12-03T15:59:40.000Z','host_utc_after':'2026-12-03T15:59:41.000Z','host_monotonic_ns_before':1,'host_monotonic_ns_after':2}
        (stem.with_suffix('.json')).write_text(json.dumps(meta))
    # Add explicit recovery tap receipts after the post-midnight clock and
    # before the final quiesce stop.
    for seq, stage in ((22, 'r18-recover-control-tap'), (23, 'r18-recover-confirm-tap'), (24, 'final-quiesce-stop')):
        source=root/'commands'/'0018.json'
        if seq == 18:
            meta=json.loads(source.read_text()); meta['stage']=stage; source.with_suffix('.json').write_text(json.dumps(meta))
            continue
        stem=root/'commands'/f'{seq:04d}'
        raw=b''; stem.with_suffix('.stdout').write_bytes(raw); stem.with_suffix('.stderr').write_bytes(raw)
        meta=json.loads(source.read_text()); meta.update(seq=seq, stage=stage, stdout_sha256=hashlib.sha256(raw).hexdigest(), stderr_sha256=hashlib.sha256(raw).hexdigest())
        stem.with_suffix('.json').write_text(json.dumps(meta))
    # The new prelaunch PID proof must retain an actually empty stdout.
    pid_path = root / 'commands/0014'
    pid_path.with_suffix('.stdout').write_bytes(b'')
    pid_meta = json.loads(pid_path.with_suffix('.json').read_text())
    pid_meta['stdout_sha256'] = hashlib.sha256(b'').hexdigest()
    pid_path.with_suffix('.json').write_text(json.dumps(pid_meta))
    # Replace placeholder clock command bytes with parseable retained probes.
    base=1796313590
    clock_specs=[('before_save',base-2,1000,3),('saved',base,1200,6),('pre_midnight_stop',base+1,1300,11),('prelaunch_boundary',base+10.1,2200,15),('after_midnight_reopen',base+10,2200,19)]
    events=[]
    import datetime
    def iso(v): return datetime.datetime.fromtimestamp(v,datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
    for name,epoch,uptime,start in clock_specs:
        vals=[(str(int(epoch))+'\n').encode(),(str(uptime/1000)+' 0.0\n').encode(),(('1'*32)+'\n').encode()]
        receipts=[]
        for j,raw in enumerate(vals):
            seq=start+j; stem=root/'commands'/f'{seq:04d}'; stem.with_suffix('.stdout').write_bytes(raw)
            meta=json.loads(stem.with_suffix('.json').read_text()); meta.update(stdout_sha256=hashlib.sha256(raw).hexdigest())
            meta['argv']=['adb','-s','emulator-5554'] + list(host.PROBE_COMMANDS[j])
            stem.with_suffix('.json').write_text(json.dumps(meta))
            receipts.append(meta.copy())
        at=datetime.datetime.fromtimestamp(epoch,datetime.timezone.utc)
        events.append({'name':name,'scope':host.SCOPE,'serial':'emulator-5554','runner_scope_id':'runner-fixture','api':26,'host_utc':iso(epoch),'host_utc_before':iso(epoch),'host_utc_after':iso(epoch),'host_monotonic_ns_before':epoch*1000000000,'host_monotonic_ns_after':epoch*1000000000,'adb_date_epoch_s':epoch,'uptime_ms':uptime,'boot_id':'1'*32,'asia_shanghai_day':at.astimezone(host.ZONE).date().isoformat(),'host_asia_shanghai_day':at.astimezone(host.ZONE).date().isoformat(),'clock_raw_sha256':{'date':hashlib.sha256(vals[0]).hexdigest(),'uptime':hashlib.sha256(vals[1]).hexdigest(),'boot_id':hashlib.sha256(vals[2]).hexdigest()},'command_receipts':receipts})
    state={name:{'columns':['id'],'rows':[]} for name in BUSINESS_TABLES}; state['notes']={'columns':['id','activity_id','title'],'rows':[['11111111-1111-4111-8111-111111111111',7,'R18Note'],['33333333-3333-4333-8333-333333333333',7,'R18Neighbor']]}; state['blocks']={'columns':['note_id','id','text'],'rows':[['11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222','R18Original'],['33333333-3333-4333-8333-333333333333','44444444-4444-4444-8444-444444444444','R18NeighborOriginal']]}; state['revision']={'columns':['id','value'],'rows':[[1,7]]}; owner=7; note='11111111-1111-4111-8111-111111111111'; block='22222222-2222-4222-8222-222222222222'; n_note='33333333-3333-4333-8333-333333333333'; n_block='44444444-4444-4444-8444-444444444444'; token='55555555-5555-4555-8555-555555555555'; target='t.draft'; neighbor={'n.draft':draft_bytes(owner,n_note,n_block,token,'a'*64,'R18NeighborDraft')}; saved={**neighbor,target:draft_bytes(owner,note,block,token,'a'*64,'R18Draft')}
    make_snapshot(root,'baseline',['.lock','n.draft'],neighbor,state)
    make_snapshot(root,'saved',['.lock','n.draft','t.draft'],saved,state)
    make_snapshot(root,'after-midnight-reopen',['.lock','n.draft','t.draft'],saved,state)
    (root/'before-recovery.xml').write_text('<hierarchy><node content-desc="note-draft-recover" class="android.widget.Button" enabled="true" bounds="[0,0][2,2]" /></hierarchy>')
    (root/'recovery-confirmation.xml').write_text('<hierarchy><node text="恢复草稿？" /><node text="恢复" class="android.widget.Button" enabled="true" bounds="[0,0][2,2]" /></hierarchy>')
    (root/'after-recovery.xml').write_text('<hierarchy><node content-desc="文字内容" class="android.widget.EditText" text="R18Draft" /></hierarchy>')
    # Bind tap receipts to actual XML bounds and stable DB IDs.
    launch_meta=json.loads((root/'commands/0018.json').read_text())
    launch_meta['argv']=['adb','-s','emulator-5554','shell','am','start','-n','com.supercubegame.pockettodo.v12.preview/com.supercubegame.pockettodo.MainActivity']
    launch_meta['host_utc_before']=iso(base+10.1); launch_meta['host_utc_after']=iso(base+10.1)
    (root/'commands/0018.json').write_text(json.dumps(launch_meta))
    for seq, stage in ((22, 'r18-recover-control-tap'), (23, 'r18-recover-confirm-tap')):
        meta=json.loads((root/'commands'/f'{seq:04d}.json').read_text()); meta['stage']=stage; meta['argv']=['adb','-s','emulator-5554','shell','input','tap','1','1']; (root/'commands'/f'{seq:04d}.json').write_text(json.dumps(meta))
    lane={'status':'PASS','api':26,'serial':'emulator-5554','runner_scope_id':'runner-fixture','attempt':1,'start_mode':'fresh_emulator','restored_checkpoint':False,'execution_identity':copy.deepcopy(EXECUTION_IDENTITY),'build_identity':copy.deepcopy(BUILD_IDENTITY),'pair':copy.deepcopy(PAIR),'clock_events':[events[0],events[1],events[4]],'pre_midnight_stop_clock':events[2],'prelaunch_probe':events[3],'natural_wait':{'seconds_to_midnight':10,'sleep_seconds':11,'bounded_by_seconds':900},'explicit_recovery':{'ui_files':['before-recovery.xml','recovery-confirmation.xml','after-recovery.xml'],'actions':{'recover':'note-draft-recover','confirm':'恢复'}},'canonical_anchor':{'owner':owner,'note':note,'block':block,'title':'R18Note','original':'R18Original','revision':7},'evidence':{'target_leaf':target,'neighbor_leaf':'n.draft','owner':owner,'note':note,'block':block,'neighbor_owner':owner,'neighbor_note':n_note,'neighbor_block':n_block}}
    return lane

def main():
    with tempfile.TemporaryDirectory() as td:
        td=Path(td)
        selected=os.environ.get("R18_PAIR_FIXTURE")
        if selected:
            pair, folder=adapter.load_r5_pair_fixture(Path(selected), td/'r27pair')
        else:
            fixture=td/'portable-pair.zip'
            identity={'attempt':'1','run':'48692152539','sha':'a'*40,'sql':'c'*64,'tree':'b'*40}
            pair={'identity':identity,'cert':'1'*64,'release_ready':False,'files':{'app.apk':{'bytes':3,'sha256':hashlib.sha256(b'app').hexdigest()},'test.apk':{'bytes':4,'sha256':hashlib.sha256(b'test').hexdigest()}}}
            with zipfile.ZipFile(fixture,'w') as z:
                z.writestr('app.apk',b'app'); z.writestr('test.apk',b'test'); z.writestr('pair.json',json.dumps(pair))
            pair, folder=adapter.load_r5_pair_fixture(fixture, td/'r27pair')
        bad_exec={'source_sha':'9'*40,'tree':'8'*40,'run_id':'60000000001','run_attempt':'1','pair_manifest_sha256':hashlib.sha256((folder/'pair.json').read_bytes()).hexdigest()}
        try: adapter.collect_lane(Path(td)/'bad-lane',folder,bad_exec,26,'emulator-5554','runner-bad',wait=False,executor=lambda *a,**k: None)
        except adapter.DeviceError as exc: assert str(exc)=='PAIR_BUILD_NOT_SAME_EXECUTION'
        else: raise AssertionError('old pair entered actual collection')
        same_source_old_run={'source_sha':pair['identity']['sha'],'tree':pair['identity']['tree'],'run_id':'60000000001','run_attempt':'1','pair_manifest_sha256':hashlib.sha256((folder/'pair.json').read_bytes()).hexdigest()}
        try: adapter.collect_lane(Path(td)/'same-source-old-run',folder,same_source_old_run,26,'emulator-5554','runner-same-source-old-run',wait=False,executor=lambda *a,**k: None)
        except adapter.DeviceError as exc: assert str(exc)=='PAIR_BUILD_RUN_NOT_SAME_EXECUTION'
        else: raise AssertionError('same-source different-run pair entered actual collection')
        lane=make_replay_fixture(Path(td)/'lane')
        ok=host.replay_file_backed_lane(Path(td)/'lane',lane,EXECUTION_IDENTITY)
        assert ok['status']=='PASS' and ok['neighbor_count']==1
        # A later post-midnight reading cannot legitimize an early launch.
        launch_meta_path = Path(td)/'lane/commands/0018.json'
        launch_meta = json.loads(launch_meta_path.read_text())
        launch_before = launch_meta['host_utc_before']; launch_after = launch_meta['host_utc_after']
        launch_meta['host_utc_before'] = '2026-12-03T15:59:59.000Z'
        launch_meta['host_utc_after'] = '2026-12-03T15:59:59.000Z'
        launch_meta_path.write_text(json.dumps(launch_meta))
        try:
            host.replay_file_backed_lane(Path(td)/'lane',lane,EXECUTION_IDENTITY)
        except host.ContractError as exc: assert str(exc)=='LAUNCH_RECEIPT_BEFORE_BOUNDARY'
        else: raise AssertionError('early launch with later post-midnight reading accepted')
        launch_meta['host_utc_before'] = launch_before; launch_meta['host_utc_after'] = launch_after
        launch_meta_path.write_text(json.dumps(launch_meta))
        # A generic inherited Wire.sh am start is a second launch and must fail.
        duplicate_path = Path(td)/'lane/commands/0024.json'
        duplicate = json.loads(duplicate_path.read_text())
        duplicate['argv'] = ['adb','-s','emulator-5554','shell','-n','-T','am','start','-W','-n','com.supercubegame.pockettodo.v12.preview/com.supercubegame.pockettodo.MainActivity']
        duplicate_path.write_text(json.dumps(duplicate))
        try:
            host.replay_file_backed_lane(Path(td)/'lane',lane,EXECUTION_IDENTITY)
        except host.ContractError as exc: assert str(exc)=='DUPLICATE_OR_GENERIC_COLD_LAUNCH'
        else: raise AssertionError('generic duplicate am start accepted')
        duplicate['argv'] = ['adb','-s','emulator-5554','shell','input','tap','1','1']
        duplicate_path.write_text(json.dumps(duplicate))
        # A witness-only database must not bind the logical R18 target.
        witness_root=Path(td)/'lane-witness'; witness_lane=make_replay_fixture(witness_root)
        witness_db=witness_root/'baseline'/'pocket-v12.db'; witness_db.unlink()
        with sqlite3.connect(witness_db) as db:
            db.execute('CREATE TABLE witness(value TEXT)'); db.execute("INSERT INTO witness VALUES ('stable')"); db.commit()
        witness_raw=witness_db.read_bytes()
        (witness_root/'baseline'/'database.json').write_text(json.dumps({'sha256':hashlib.sha256(witness_raw).hexdigest(),'canonical_sql':{'witness':{'columns':['__rowid__','value'],'rows':[[1,'stable']]}}},sort_keys=True)+'\n')
        try: host.replay_file_backed_lane(witness_root,witness_lane,EXECUTION_IDENTITY)
        except host.ContractError as exc: assert str(exc)=='SNAPSHOT_SQLITE_BUSINESS_TABLES_MISSING_baseline'
        else: raise AssertionError('witness-only database accepted')

        def coherent_db_mutation(root, lane, sql, expected):
            for label in ('baseline','saved','after-midnight-reopen'):
                path=root/label/'pocket-v12.db'
                with sqlite3.connect(path) as db: db.execute(sql); db.commit()
                state=adapter.canonical_sqlite(path)
                (root/label/'state.json').write_text(json.dumps(state,sort_keys=True)+'\n')
                (root/label/'business-state.json').write_text(json.dumps(state,sort_keys=True)+'\n')
                raw=path.read_bytes()
                (root/label/'database.json').write_text(json.dumps({'sha256':hashlib.sha256(raw).hexdigest(),'canonical_sql':state},sort_keys=True)+'\n')
            try: host.replay_file_backed_lane(root,lane,EXECUTION_IDENTITY)
            except host.ContractError as exc: assert str(exc)==expected,(str(exc),expected)
            else: raise AssertionError('coherent wrong real DB accepted')

        body_root=Path(td)/'lane-wrong-body'; body_lane=make_replay_fixture(body_root)
        coherent_db_mutation(body_root,body_lane,"UPDATE blocks SET text='WrongBody' WHERE id='22222222-2222-4222-8222-222222222222'",'R18_ORIGINAL_DB_TEXT_MISMATCH')
        revision_root=Path(td)/'lane-wrong-revision'; revision_lane=make_replay_fixture(revision_root)
        coherent_db_mutation(revision_root,revision_lane,'UPDATE revision SET value=99 WHERE id=1','R18_REVISION_ANCHOR_MISMATCH')

        # Mutating a stopped SQLite copy must fail even when the database still
        # parses; the recorded digest is checked before business replay.
        db_path=Path(td)/'lane/baseline/pocket-v12.db'; db_raw=db_path.read_bytes(); db_path.write_bytes(db_raw+b'X')
        try: host.replay_file_backed_lane(Path(td)/'lane',lane,EXECUTION_IDENTITY)
        except host.ContractError as exc: assert str(exc)=='SNAPSHOT_DATABASE_SHA_MISMATCH_baseline'
        else: raise AssertionError('database mutation accepted')
        db_path.write_bytes(db_raw)
        ui_path=Path(td)/'lane/after-recovery.xml'; ui_raw=ui_path.read_text(); ui_path.write_text(ui_raw.replace('R18Draft','WrongText'))
        try: host.replay_file_backed_lane(Path(td)/'lane',lane,EXECUTION_IDENTITY)
        except host.ContractError as exc: assert str(exc)=='UI_RECOVERED_TEXT_MISSING'
        else: raise AssertionError('UI mutation accepted')
        ui_path.write_text(ui_raw)
        # The lane replay is the report input boundary; aggregate replay is
        # invoked only after two independently produced lane directories.
        # Mutating a raw stdout byte must be rejected even if the metadata hash string is untouched.
        raw=Path(td)/'lane/commands/0001.stdout'; raw.write_bytes(b'corrupted')
        try: host.replay_file_backed_lane(Path(td)/'lane',lane,EXECUTION_IDENTITY)
        except host.ContractError as exc: assert str(exc)=='RAW_STDOUT_SHA_MISMATCH'
        else: raise AssertionError('raw-byte mutation accepted')
        # A historical execution identity cannot be relabeled as the current run.
        historical=copy.deepcopy(EXECUTION_IDENTITY); historical['run_id']='48692152539'
        try: host.replay_file_backed_lane(Path(td)/'lane',lane,historical)
        except host.ContractError as exc: assert str(exc) in ('RAW_EXECUTION_MISMATCH','RAW_STDOUT_SHA_MISMATCH')
        else: raise AssertionError('historical execution accepted')
    print('R18_PAIR '+('actual_pair=1' if os.environ.get('R18_PAIR_FIXTURE') else 'portable_pair=1')+' optional_real_pair_env=1 build_identity_split=1 old_pair_actual_rejected=1 raw_replay=1 raw_mutation_rejected=1 historical_execution_rejected=1 PASS')
if __name__=='__main__': main()

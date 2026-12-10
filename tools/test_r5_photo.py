"""Fabricated consumer fixtures. A passing self-test is not Android, an APK, a real tap or receipt."""
import io, json, re, shlex, shutil, sqlite3, subprocess, sys, tempfile, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
import r5_photo_contract as c
import r5_daily_resume as daily
import test_r5_picker_observers as checks
from verify_paged_exports import _RECEIVER_WAIT

def wire(parts):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for k,v in parts:z.writestr(k,v)
    return buf.getvalue()
def xml(f,name,owner,rows,chooser=False):
    root=ET.Element('hierarchy');top=ET.SubElement(root,'node',{'package':owner,'class':'android.widget.FrameLayout','bounds':'[0,0][400,800]','enabled':'true'});wrap=ET.SubElement(top,'node',{'package':owner,'class':'android.widget.LinearLayout','bounds':'[1,1][399,700]','enabled':'true','clickable':'true'}) if chooser else top
    if owner in c.DOCS and any(q.get('resource-id')=='android:id/title' for q in rows):
        area=ET.SubElement(top,'node',{'package':owner,'class':'android.widget.ListView','resource-id':owner+':id/dir_list','bounds':'[0,0][400,700]','enabled':'true'});wrap=ET.SubElement(area,'node',{'package':owner,'class':'android.widget.LinearLayout','bounds':'[1,1][399,68]','enabled':'true','clickable':'true'})
    for row in rows:ET.SubElement(wrap,'node',dict({'class':'android.widget.TextView','bounds':'[8,12][196,54]','enabled':'true','package':owner,'text':'','content-desc':'','clickable':'false'},**row))
    ET.ElementTree(root).write(f/(name+'.xml'),encoding='utf-8')
def att(**kw):return dict(kw)
def checkbox(text,v):return {'text':text,'class':'android.widget.CheckBox','checked':str(v).lower()}
def acquire(f,name,n,argv):
    p=f/'commands'/f'{n:04d}';out=(f/name).read_bytes();p.parent.mkdir(exist_ok=True);p.with_suffix('.out').write_bytes(out);p.with_suffix('.err').write_bytes(b'');c.put(p.with_suffix('.json'),{'argv':['adb','-s','emulator-5554']+argv,'attempts':1,'exit':0,'stdout':c.digest(out),'stderr':c.digest(b'')})
def sync(f,name):
    i=c.load(f/'transfers.json')[name];p=f/'commands'/f'{i:04d}';a=c.load(p.with_suffix('.json'))['argv'][3:];acquire(f,name,i,a)
def mock_source_samples(f,t):
    # A fake transport for the real collector, not a simulated Android pass. Independently allow only
    # the two fixture byte streams from the sender's content-addressed store; never echo an expected hash.
    media={}
    for kind in ('slip','rule'):
        raw=c.png(c.rgba(t,kind));media['files/media/'+c.digest(raw)]=raw
    class SourceWire:
        def __init__(self,first): self.seq=first
        def cmd(self,*args,timeout):
            assert len(args)==2 and args[0]=='exec-out';remote=shlex.split(args[1]);assert remote[:4]==['run-as',c.APP,'sh','-c'] and len(remote)==5
            # Execute the collector's real inner shell on files in a throwaway directory, not on Android.
            with tempfile.TemporaryDirectory() as td:
                for name,data in media.items():
                    dst=Path(td)/name;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(data)
                v=subprocess.run(['sh','-c',remote[4]],cwd=td,stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout)
                assert v.returncode==0 and not v.stderr and v.stdout in media.values();data=v.stdout
                paths=re.findall(r'files/media/[a-f0-9]{64}',remote[4]);assert len(paths)==1 and media[paths[0]]==data
                chosen=Path(td)/paths[0];chosen.write_bytes(data+b'X')
                longer=subprocess.run(['sh','-c',remote[4]],cwd=td,capture_output=True,timeout=timeout)
                assert longer.returncode==65 and longer.stdout==b''  # refuse before relaying any bytes
                chosen.unlink();missing=subprocess.run(['sh','-c',remote[4]],cwd=td,capture_output=True,timeout=timeout)
                assert missing.returncode==66 and missing.stdout==b''
            self.seq+=1
            name=f/'commands'/f'{self.seq:04d}.json';assert not name.exists(),'fake wire collided with an existing event'
            checks.record(f,self.seq,self.stage,list(args),data);v=c.load(name);v['budget']=timeout;c.put(name,v)
            return data
    for point,start in [('media-before-repeat',c.load(f/'copy-trace.json')['query']),('media-after-receipt',c.load(f/'transfers.json')['received.zip'])]:
        w=SourceWire(start);checks.driver.capture_source_bytes(w,t,point);assert w.seq==start+2

def source_mutations(f,opposite,t):
    q=c.load(f/'copy-trace.json')['query'];r=c.load(f/'transfers.json')['received.zip']
    def pref(n):return f/'commands'/f'{n:04d}'
    def bytes_at(n,raw):
        p=pref(n);assert raw!=p.with_suffix('.out').read_bytes();p.with_suffix('.out').write_bytes(raw)
        v=c.load(p.with_suffix('.json'));v['stdout']=c.digest(raw);c.put(p.with_suffix('.json'),v)
    def field(n,key,value):
        p=pref(n).with_suffix('.json');v=c.load(p);assert v[key]!=value;v[key]=value;c.put(p,v)
    def substitute(n,old,new):
        argv=c.load(pref(n).with_suffix('.json'))['argv'];assert argv[-1].count(old)==1;argv[-1]=argv[-1].replace(old,new);field(n,'argv',argv)
    other=c.load(opposite/'scope.json')['nonce'];assert other!=t
    return [
        ('missing original before repeat',lambda:pref(q+1).with_suffix('.json').unlink(),'missing sender original sample'),
        ('absent original after share',lambda:pref(r+2).with_suffix('.json').unlink(),'missing sender original sample'),
        ('old before sample presented as after',lambda:field(r+1,'stage','media-before-repeat'),'missing sender original sample'),
        ('public picker file substituted',lambda:substitute(q+2,'files/media/','/sdcard/Download/'),'wrong original file source'),
        ('test receiver substituted for app store',lambda:substitute(r+1,'run-as '+c.APP+' ','run-as '+c.TEST+' '),'wrong original file source'),
        ('second read of original substituted',lambda:field(r+1,'attempts',2),'failed original file acquisition'),
        ('same metadata but private slip changed',lambda:bytes_at(r+1,c.png(c.rgba(t,'rule'))),'stored original bytes differ'),
        ('rule source from other lane',lambda:bytes_at(r+2,c.png(c.rgba(other,'rule'))),'stored original bytes differ'),
        ('stored original truncated',lambda:bytes_at(q+1,pref(q+1).with_suffix('.out').read_bytes()[:-1]),'stored original bytes differ'),
        ('appended byte despite unchanged source prefix',lambda:bytes_at(r+2,pref(r+2).with_suffix('.out').read_bytes()+b'x'),'stored original bytes differ')]

def fixture(f,m,manifest,api):
    f.mkdir();x=m['identity'];t=c.token(m,manifest,api);ids=('11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222');target=ids[1];bc=checks.IDS;owner=sorted(c.DOCS)[0];chooser=sorted(c.SYSTEM)[0];a,b=10121,10122
    c.put(f/'scope.json',{'identity':x,'manifest':manifest,'api':api,'nonce':t,'package':c.APP,'receiver':c.TEST});(f/'sender.uid').write_text(str(a)+'\n');(f/'receiver.uid').write_text(str(b)+'\n');
    c.put(f/'loss.json',{'old':'47','new':'53','identity':{'status':'PASS','pid':'47','expected_package':c.APP,'uid':str(a)},'absence_probes':[{'returncode':1,'stdout':''}]});
    for mode in ('cancel','retired','slip','rule','copy'):
        allow=mode in ('cancel','retired','rule');xml(f,mode+'-initial',c.APP,[checkbox(c.OPT,False)]);xml(f,mode+'-choice',c.APP,[checkbox(c.OPT,allow)]);xml(f,mode+'-picker',owner,[{'text':c.names(t)['slip' if mode=='slip' else 'rule'],'resource-id':'android:id/title'}])
    for mode,st in [('cancel',c.CANCEL),('retired',c.RETIRED)]:xml(f,mode+'-return',c.APP,[{'content-desc':c.STATUS,'text':st}]);
    for i,k in enumerate(bc):xml(f,'reopen-'+str(i),c.APP,[{'content-desc':'note-selected-id','text':target},{'content-desc':'note-image-privacy-'+k,'text':'非私有图片' if i==1 else '私有图片'},{'text':c.cap(t)[i]}]);
    for k,v in [('empty','false'),('checked','true')]:xml(f,'blocks-'+k,c.APP,[{'text':c.CHOICE},{'class':'android.widget.CheckedTextView','text':'1. 图片：'+c.cap(t)[1],'checked':v},{'class':'android.widget.CheckedTextView','text':'2. 文字：'+daily.words(t)[2],'checked':'false'}]);
    for k,v in [('unchecked',False),('blocked',False),('checked',True)]:xml(f,'preview-'+k,c.APP,[checkbox(c.CONSENT,v)]);
    for k in ('chooser-first','chooser-click'):xml(f,k,chooser,[{'text':c.LABEL}],chooser=True)
    media={k:c.png(c.rgba(t,k)) for k in ('rule','slip')}; hashes={k:c.digest(v) for k,v in media.items()}
    for stage in ('base','cancel','retired','imports','saved','after'):
        d=f/stage;d.mkdir();(d/'directory.txt').write_text(c.DB+'\n');stop={'status':'PASS','force_stop_attempts':1}
        if api==26:stop.update(observed_absent=True,before_pid='41',returncode=0,submitted_connections=1,acknowledged_stops=1)
        else:stop.update(package=c.APP,command={'returncode':0},before={'returncode':0,'stdout':'41\n'},infra_retries=0,probes=[{'returncode':1,'stdout':''}]);
        c.put(d/'stop.json',stop);db=sqlite3.connect(d/c.DB);db.executescript('CREATE TABLE categories(id,name); CREATE TABLE activities(id,cat,app,title,archived); CREATE TABLE notes(id,activity_id,title); CREATE TABLE blocks(note_id,id,position,kind,text,asset_id,caption,private,original_asset_id); CREATE TABLE media(id,mime,bytes);CREATE TABLE revision(id,value); CREATE TABLE ledger(id,activity_id,day,kind,cents,memo,batch_id,position);CREATE TABLE batches(id,payload,revision,undone);')
        existing={q[0] for q in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for tab,cols in daily.COLS.items():
            if tab not in existing:db.execute('CREATE TABLE '+tab+'('+','.join(cols.split())+')')
        db.execute('INSERT INTO categories VALUES(1,?)',('Group'+t[:8],));db.execute('INSERT INTO activities VALUES(1,1,NULL,?,0)',('Campaign'+t[:8],));db.executemany('INSERT INTO notes VALUES(?,1,?)',[(k,'Same'+t[:8]) for k in ids]);db.execute('INSERT INTO blocks VALUES(?,?,0,?,?,?,?,0,NULL)',(ids[0],'old','TEXT','Other'+t,None,''));db.execute('INSERT INTO revision VALUES(1,?)',(5 if stage in ('base','cancel','retired') else 10 if stage=='imports' else 13,));
        if stage in ('imports','saved','after'):
            db.executemany('INSERT INTO media VALUES(?,?,?)',[(hashes[k],'image/png',len(v)) for k,v in media.items()]);
            for i,k in enumerate(('slip','rule','rule')):db.execute('INSERT INTO blocks VALUES(?,?,?,?,?,?,?,?,NULL)',(target,bc[i],i,'IMAGE','',hashes[k],'' if stage=='imports' else c.cap(t)[i],int(i!=1)))
        db.commit();db.close()
    raw=wire([(c.MEMBERS[0],c.doc(t)),(c.MEMBERS[1],media['rule'])]);(f/'received.zip').write_bytes(raw);(f/'sender.zip').write_bytes(raw)
    r={'status':'PASS','scope':c.FORMAT,'api':api,'nonce':t,'source':x['sha'],'run':x['run'],'run_attempt':x['attempt'],'sender_uid':a,'receiver_uid':b,'receiver_package':c.TEST,'authority':c.APP+'.exports','action':'android.intent.action.SEND','mime':'application/zip','r5_manifest':manifest,'r5_tree':x['tree'],'doc_sha256':c.digest(c.doc(t)),'rgba_sha256':c.digest(c.rgba(t,'rule')),'readonly_exact':True,'observed':[{'name':'PocketTodo-notes.zip','bytes':len(raw),'sha256':c.digest(raw)}]};c.put(f/'receipt.json',r);(f/'receipt.complete').write_bytes(c.digest((f/'receipt.json').read_bytes()).encode());
    queries={'sender.uid':['shell','-n','-T','run-as',c.APP,'id','-u'],'receiver.uid':['shell','-n','-T','run-as',c.TEST,'id','-u'],'sender.zip':['exec-out','run-as',c.APP,'cat','cache/approved-exports/export-example/PocketTodo-notes.zip'],'receipt.complete':['shell','-n','-T','run-as '+c.TEST+' sh -c '+shlex.quote(_RECEIVER_WAIT)],'receipt.json':['exec-out','run-as',c.TEST,'cat','files/receipt.json'],'received.zip':['exec-out','run-as',c.TEST,'cat','files/r5-received.zip']};idx=dict(zip(queries,(1,2,260,261,262,263),strict=True));c.put(f/'transfers.json',idx)
    for name,query in queries.items():acquire(f,name,idx[name],query)
    checks.extend_fixture(f,t,api,bc,ids)
    mock_source_samples(f,t)
    from test_r5_ordinary_resume import fixture as daily_fixture
    daily_fixture(f,m,manifest,api,t,target)

def negatives(f,opposite,m,manifest,api,check):
    import contextlib
    names=[];t=c.token(m,manifest,api);q=c.png(c.rgba(t,'rule'));doc=c.doc(t);parts=[(c.MEMBERS[0],doc),(c.MEMBERS[1],q)];base=f.parent/'photo-synthetic-untouched';shutil.copytree(f,base)
    def receipt(**altered):
        r=c.load(f/'receipt.json');r.update(altered);c.put(f/'receipt.json',r);(f/'receipt.complete').write_bytes(c.digest((f/'receipt.json').read_bytes()).encode());sync(f,'receipt.json');sync(f,'receipt.complete')
    def replace_output(items):
        # Update both send/receive raw bodies, transport hashes and the completion marker. Simple hash checks would accept all of them.
        raw=wire(items)
        for k in ('sender.zip','received.zip'):(f/k).write_bytes(raw);sync(f,k)
        receipt(observed=[{'name':'PocketTodo-notes.zip','bytes':len(raw),'sha256':c.digest(raw)}]);return raw
    def db(stage,sql):
        db=sqlite3.connect(f/stage/c.DB);q=db.execute(sql);c.need(q.rowcount==1,'fixture did not mutate one row');db.commit();db.close()
    def edit(p,old,new):
        v=p.read_bytes();a=old.encode();b=new.encode();c.need(v.count(a)==1 and a!=b,'unwitnessed substitution '+str(p));p.write_bytes(v.replace(a,b))
    def wrong_source():
        idx=c.load(f/'transfers.json')['received.zip'];p=f/'commands'/f'{idx:04d}.json';r=c.load(p);r['argv']=['adb','-s','emulator-5554','exec-out','run-as',c.APP,'cat','cache/approved-exports/export-example/PocketTodo-notes.zip'];c.put(p,r)
    def precheck_rule():
        path=f/'blocks-empty.xml';root=ET.parse(path);q,=[n for n in root.iter('node') if n.get('text')=='1. 图片：'+c.cap(t)[1]];c.need(q.get('checked')=='false','unmodified rule fixture');q.set('checked','true');root.write(path,encoding='utf-8')
    def same_uid():(f/'receiver.uid').write_bytes((f/'sender.uid').read_bytes());sync(f,'receiver.uid');receipt(receiver_uid=int((f/'sender.uid').read_text()))
    def borrow(k):(f/k).write_bytes((opposite/k).read_bytes())
    def oldscope():v=c.load(f/'scope.json');v['identity']['run']='90001';c.put(f/'scope.json',v)
    def wrong_phase():
        p=f.parent/'lane.json';v=c.load(p);c.need(v['phases'][-1]==c.PHASE,'phase control');v['phases'].pop();c.put(p,v)
    def stale_restart():v=c.load(f/'loss.json');v['new']=v['old'];c.put(f/'loss.json',v)
    def bad_stop():v=c.load(f/'saved/stop.json');v['force_stop_attempts']=2;c.put(f/'saved/stop.json',v)
    def bad_pixel():v=bytearray(c.rgba(t,'rule'));v[4]^=1;replace_output([parts[0],(c.MEMBERS[1],c.png(bytes(v)))])
    cases=[('no receiver bytes',lambda:(f/'received.zip').unlink(),'received.zip'),('no independent receipt',lambda:(f/'receipt.json').unlink(),'receipt.json'),('marker only',lambda:shutil.rmtree(f/'commands'),'commands'),('sender substituted for receiver read',wrong_source,'wrong acquire command'),('same application UID',same_uid,'distinct actual UIDs'),('writable grant',lambda:receipt(readonly_exact=False),'wrong incoming receipt'),('receipt from previous attempt',lambda:receipt(run_attempt='999'),'wrong incoming receipt'),('receipt from different package',lambda:receipt(receiver_package=c.APP),'wrong incoming receipt'),('borrowed API identity',lambda:borrow('scope.json'),'photo source/run/attempt/API'),('different run',oldscope,'photo source/run/attempt/API'),('private image appended',lambda:replace_output(parts+[('assets/image-2.png',c.png(c.rgba(t,'slip')))]),'ZIP members'),('private caption appended',lambda:replace_output([(c.MEMBERS[0],doc+c.cap(t)[0].encode()),parts[1]]),'selected Markdown text'),('slip instead of rule',lambda:replace_output([parts[0],(c.MEMBERS[1],c.png(c.rgba(t,'slip')))]),'selected rule pixels'),('one changed pixel',bad_pixel,'selected rule pixels'),('missing rule',lambda:replace_output(parts[:1]),'ZIP members'),('private permission copied from public block',lambda:db('imports',"UPDATE blocks SET private=0 WHERE position=2"),'first persisted privacy'),('cancel writes',lambda:db('cancel','UPDATE revision SET value=value+1'),'cancel or retired owner'),('retired owner writes',lambda:db('retired','UPDATE revision SET value=value+1'),'cancel or retired owner'),('same-title sibling changed by send',lambda:db('after',"UPDATE blocks SET text='changed' WHERE id='old'"),'share or reopening'),('requested API stop repeated',bad_stop,'stopped database capture'),('same process accepted as recreated',stale_restart,'stale owner not observed'),('same filename outside a file title',lambda:edit(f/'rule-picker.xml','resource-id="android:id/title"','resource-id="android:id/titleX"'),'expected one'),('wrong file window',lambda:xml(f,'rule-picker',c.APP,[{'text':c.names(t)['rule']}]),'not system file picker'),('eligibility remembered from last file',lambda:edit(f/'copy-initial.xml','checked="false"','checked="true"'),'expected one'),('wrong selected note after reopen',lambda:edit(f/'reopen-0.xml','22222222-2222-4222-8222-222222222222','11111111-1111-4111-8111-111111111111'),'expected one'),('selection was already checked',precheck_rule,'only selected public block'),('consent already checked',lambda:edit(f/'preview-unchecked.xml','checked="false"','checked="true"'),'expected one'),('foreign chooser tile',lambda:edit(f/'chooser-click.xml',c.LABEL,'Other Receiver'),'expected one'),('only old phases',wrong_phase,'incomplete execution')]
    def wrong_meta(seq,field,value):
        p=f/'commands'/f'{seq:04d}.json';meta=c.load(p);c.need(meta[field]!=value,'unchanged mock transfer');meta[field]=value;c.put(p,meta)
    def bad_ctx(key,value):
        p=f/'copy-trace.json';meta=c.load(p);c.need(meta[key]!=value,'unchanged mock context');meta[key]=value;c.put(p,meta)
    def change_repeat_revision():
        db('imports','UPDATE revision SET value=value-1');idx=c.load(f/'imports/acquired.json')[c.DB];checks.record(f,idx,'stop-and-copy-imports',['exec-out','run-as',c.APP,'cat','databases/'+c.DB],(f/'imports'/c.DB).read_bytes())
    def missing_pre_row():
        raw=(f/'copy-before.rows').read_bytes();lines=raw.splitlines(keepends=True);b=[l for l in lines if l.startswith(b'blocks|')];c.need(len(b)==3,'before mock did not contain three rows');lines.remove(b[-1]);raw=b''.join(lines);(f/'copy-before.rows').write_bytes(raw);checks.record(f,21,'before-copy',c.COPY_ARG,raw,c.COPY_SQL)
    cases.extend([
        ('restarted process between rule and repeat',lambda:checks.record(f,29,'picker-copy',['shell','-n','-T','pidof',c.APP],b'8444\n'),'process mismatch'),
        ('old evidence beside failed capture',lambda:c.put(f/'first-failure.json',{'stage':'picker-copy'}),'failed attempt cannot promote'),
        ('repeat did not bump revision',change_repeat_revision,'repeat revision'),
        ('stored rule missing before repeat',missing_pre_row,'before-copy UI and stored block IDs differ'),
        ('missing first picker frame',lambda:(f/'rule-picker-first.xml').unlink(),'rule-picker-first.xml'),
        ('prior rule label not photographed',lambda:(f/'rule-result.xml').unlink(),'rule-result.xml'),
        ('borrowed repeat target identity',lambda:bad_ctx('target','sibling'),'copy context identity'),
        ('out of order picker tap',lambda:bad_ctx('tap',22),'copy action order'),
        ('wrong live read package',lambda:wrong_meta(21,'argv',['adb','shell','sqlite3']),'wrong copy acquisition'),
        ('substituted live SELECT',lambda:wrong_meta(21,'stdin_sha256','0'*64),'wrong copy acquisition'),
        ('wrong tap position',lambda:wrong_meta(26,'argv',['adb','-s','emulator-5554','shell','-n','-T','input','tap','1','1']),'wrong copy acquisition'),
        ('unobserved result frame',lambda:shutil.copyfile(f/'rule-result.xml',f/'copy-result.xml'),'does not match raw'),
        ('unlisted database copy',lambda:wrong_meta(31,'stage','stop-and-copy-base'),'wrong stopped snapshot source'),
        ('truncated stopped DB transfer',lambda:(f/'commands/0031.out').write_bytes(b'not the stopped DB'),'wrong stopped snapshot source'),
        ('journal listed but not captured',lambda:(f/'imports/directory.txt').write_text(c.DB+'\n'+c.DB+'-journal\n'),'missing or unexpected DB companion'),
    ])
    from test_r5_ordinary_resume import mutations as daily_mutations
    cases.extend(daily_mutations(f,opposite));cases.extend(source_mutations(f,opposite,t))
    lane=(f.parent/'lane.json').read_bytes()
    try:
        for name,fn,wanted in cases:
            fn()
            try:
                with contextlib.redirect_stdout(io.StringIO()):check()
            except (AssertionError,FileNotFoundError) as exc:c.need(wanted in str(exc),'unexpected failure for '+name+': '+repr(exc));names.append(name)
            else:raise AssertionError('photo report accepted '+name)
            shutil.rmtree(f);shutil.copytree(base,f);(f.parent/'lane.json').write_bytes(lane)
        print(json.dumps(checks.controls(),ensure_ascii=False),file=sys.stderr)
        return names
    finally:shutil.rmtree(base)

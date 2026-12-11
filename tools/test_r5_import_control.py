"""No devices/real APKs. Drive the actual control orchestration with a fake UI+ADB and real host SQLite.
A successful run proves the checker's decisions, not Android/DocumentsUI behaviour or a receiver delivery.
"""
import contextlib, copy, inspect, json, os, re, shutil, sqlite3, sys, tempfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
import r5_import_control as a, r5_ci as ci, r5_photo_contract as c, r5_photo_device as driver
import verify_todo_management as install
from test_r5_picker_observers import node,grid,image_frame

IMG='11111111-1111-4111-8111-111111111111';OTHER='22222222-2222-4222-8222-222222222222';DATA={'app.apk':b'not a real APK: A','test.apk':b'not a real APK: B'};M={'identity':{'sha':'a'*40,'tree':'b'*40,'run':'10101','attempt':'1'},'files':{n:{'package':p,'sha256':c.digest(DATA[n]),'bytes':len(DATA[n])} for n,p in ci.NAMES.items()}};DIG='c'*64
DOCS='com.android.documentsui';HOME='com.android.launcher3';T=a.token(M,DIG);B=c.png(c.rgba(T,'slip'));PIDS={'normal':('1234','1234'),'after_app_exit':('1234','2351')};BOOTS=['5acc0023-0000-4000-8000-000000000001','5acc0023-0000-4000-8000-000000000002'];proof=[];refused=[];killed=[]
# Independent oracle: the fake must not manufacture success from the production ENTRY constant.
LAUNCHER=['-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER']
ACTIVITY=c.APP+'/com.supercubegame.pockettodo.MainActivity'
EXPLICIT=['am','start','-W',*LAUNCHER,'-n',ACTIVITY]
IMPLICIT=['am','start','-W',*LAUNCHER,'-p',c.APP]
DENIED=('Starting: Intent { act=android.intent.action.MAIN cat=[android.intent.category.LAUNCHER] pkg='+c.APP+' }\nError: Activity not started, unable to resolve Intent { act=android.intent.action.MAIN cat=[android.intent.category.LAUNCHER] flg=0x10000000 pkg='+c.APP+' }\n').encode()
GOOD=('Status: ok\nActivity: '+ACTIVITY+'\nComplete\n').encode()
WARM=b'Warning: Activity not started, its current task has been brought to the front\n'

def plain(owner,items=()):
    root=ET.Element('hierarchy');top=node(root,owner,'FrameLayout','[0,0][400,800]')
    for cls,attrs in items:node(top,owner,cls,'[10,10][110,110]',**attrs)
    return root
def stop_frame():
    root=plain('android');z=root[0]
    def div(parent,rid):return node(parent,'android','LinearLayout','[1,1][399,799]',**{'resource-id':'android:id/'+rid})
    p=div(z,'parentPanel');h=div(p,'topPanel');d=div(p,'customPanel');node(h,'android','TextView','[5,20][300,65]',text='Files has stopped',**{'resource-id':'android:id/alertTitle'});node(d,'android','Button','[5,90][300,120]',text='Open app again',clickable='true',**{'resource-id':'android:id/aerr_restart'});return root
def list_frame():
    root,*_,title=grid();title.set('text',c.names(T)['slip']);return root

def packxml(r):return ET.tostring(r,encoding='utf-8')
def ok(label,test):assert test,label;proof.append(label)
def rejects(label,fn,why):
    try:fn()
    except (AssertionError,KeyError,ValueError,FileNotFoundError) as err:
        assert why in str(err),(label,str(err),why);refused.append(label);return
    raise AssertionError('accepted '+label)

def sample_db(path,tar,sib):
    db=sqlite3.connect(path)
    for table,cols in sorted(a.COLS.items()):db.execute('CREATE TABLE '+table+'('+','.join(cols.split())+')')
    for table,rows in {'android_metadata':[('en_US',)],'activities':[(1,1,None,'Campaign'+T[:8],0)],'categories':[(1,'Group'+T[:8],0)],'notes':[(sib,1,'Same'+T[:8]),(tar,1,'Same'+T[:8])],'blocks':[(sib,OTHER,0,'TEXT','Other'+T,None,'',0,None)],'revision':[(1,5)]}.items():db.executemany('INSERT INTO '+table+' VALUES('+','.join('?' for _ in rows[0])+')',rows)
    db.commit();db.close()

class Fake(driver.Wire):
    mode='list'
    def __init__(self,f,t,api):
        super().__init__(f,t,api);self.arm=os.environ['R5_CONTROL_ARM'];self.n=a.ARMS.index(self.arm);self.tar='ffffffff-0000-4000-8000-00000000000'+str(self.n);self.sib='eeeeeeee-0000-4000-8000-00000000000'+str(self.n);self.db=f/'fake.sqlite';sample_db(self.db,self.tar,self.sib);self.pid=PIDS[self.arm][0];self.park=False;self.view='app';self.wrote=False
    def event(self,args,out=b'',budget=30,data=None,err=b''):
        self.seq+=1;p=self.f/'commands'/f'{self.seq:04d}';p.parent.mkdir(exist_ok=True);p.with_suffix('.out').write_bytes(out);p.with_suffix('.err').write_bytes(err);c.put(p.with_suffix('.json'),dict(argv=a.PREFIX+args,budget=budget,stage=self.stage,exit=0,attempts=1,stdout=c.digest(out),stderr=c.digest(err),stdin_sha256=c.digest(data) if data is not None else None));return out
    def cmd(self,*args,data=None,timeout=30):
        args=list(map(str,args));key=next((k for k,v in a.CFG.items() if args==a.SH+v),None);out=b'';err=b''
        if key:out={'api':'26','emulator':'1','hardware':'ranchu','user':'0','abi':'x86_64','fingerprint':'fake-image','size':'Physical size: 320x640','density':'Physical density: 160','font':'1.0','buildid':'test','home_resolve':HOME+'/.Launcher'}[key].encode()+b'\n'
        elif args==a.SH+['cat','/proc/sys/kernel/random/boot_id']:out=BOOTS[self.n].encode()+b'\n'
        elif args==a.SH+['pm','path','android']:out=b'package:/system/framework/framework-res.apk\n'
        elif args==a.SH+['pm','list','packages',c.APP]:pass
        elif args[:1]==['install']:out=b'Success\n'
        elif args[:3]==['shell','pm','path']:out=('package:/data/app/'+args[3]+'-example/base.apk\n').encode()
        elif args[:1]==['push']:err=b'fixture: 1 file pushed, 0 skipped.\n'
        elif args[:2]==['exec-out','cat'] and args[2].startswith('/sdcard/'):out=B
        elif args==a.SH+a.RESOLVE:out=(a.COMPONENT+'\n').encode()
        elif args[:4]==a.SH+['test'] or args[:5]==a.SH+['am','broadcast']:pass
        elif args==c.COPY_ARG:
            assert data==a.FULL_SQL and timeout==15
            with contextlib.closing(sqlite3.connect(self.db)) as db:out=a.sqlite_wire(db)
        elif args==a.SH+['pidof',c.APP]:out=(self.pid+'\n').encode()
        elif args==['exec-out','run-as',c.APP,'cat','/proc/'+self.pid+'/cmdline']:out=c.APP.encode()+b'\0'
        elif args==['exec-out','run-as',c.APP,'cat','/proc/'+self.pid+'/stat']:out=(self.pid+' (a name) S '+'0 '*18+str(int(self.pid)*3)+' 0 0\n').encode()
        elif args==a.SH+a.HOME_ACTION:self.park=True;self.view='home'
        elif args==a.SH+['am','force-stop',c.APP]:assert self.park and self.arm=='after_app_exit';self.pid=''
        elif args==a.SH+[a.ABSENCE]:assert self.park and not self.pid;out=b'preview 1:\n'
        elif args==a.SH+IMPLICIT or (args==a.SH+EXPLICIT and self.mode=='denied-entry'):
            assert self.park;out=DENIED # shell success without any activity launch
        elif args==a.SH+EXPLICIT:
            assert self.park;self.pid=PIDS[self.arm][1];self.park=False;self.view='app';out=GOOD
            if self.arm=='normal':err=WARM
        elif args==c.original_read_args(B,'files/media/'+c.digest(B)):assert self.wrote;out=B
        elif args[:5]==a.SH+['input','tap']:pass
        else:raise AssertionError('unanticipated fake transport: '+str(args))
        return self.event(args,out,timeout,data,err)
    def frame(self,root):
        name='/data/local/tmp/r5-'+self.t+'-'+str(self.seq)+'.xml';self.event(['exec-out','uiautomator dump '+name+' >/dev/null && cat '+name],packxml(root),20);self.last=root;return root
    def xml(self):
        if self.view=='home':return self.frame(plain(HOME,[('TextView',{'text':'Home'})]))
        if self.view=='files':return self.frame(list_frame() if self.mode!='stop' else stop_frame())
        if self.view=='result':return self.frame(image_frame(self.tar,[(IMG,'私有图片')]))
        return self.frame(plain(c.APP))
    def app(self,tag=None,scroll=False,**attrs):
        if tag=='entry-home':assert not self.park and self.view=='app','launcher still visible after rejected entry'
        if attrs.get('content-desc')=='note-selected-id' and self.view=='result':r=image_frame(self.tar,[(IMG,'私有图片')])
        else:
            if attrs.get('content-desc')=='todo-list-scroll':attrs=dict(attrs,**{'class':'android.widget.ScrollView'})
            r=plain(c.APP,[(attrs.get('class','TextView').split('.')[-1],attrs)])
        self.frame(r)
        if tag:self.save(tag,r)
        return c.one(r,{c.APP},**attrs)
    def launch(self):self.view='app'
    def add_note(self,i):return self.sib if i==1 else self.tar
    def field(self,*args):pass
    def press(self,text,scroll=False):
        if text=='从文件选择':
            r=plain(c.APP,[('CheckBox',{'checked':'false','text':c.OPT}),('Button',{'text':text,'clickable':'true'})]);self.frame(r);driver.Wire.tap(self,c.one(r,{c.APP},text=text));self.view='files'
    def tap(self,n):
        super().tap(n)
        if self.view=='files':
            assert n.get('text')==c.names(T)['slip'] and self.mode!='stop' and not self.wrote;self.wrote=True
            with contextlib.closing(sqlite3.connect(self.db)) as db:
                db.execute('INSERT INTO blocks VALUES(?,?,?,?,?,?,?,?,NULL)',(self.tar,IMG,0,'IMAGE','',c.digest(B),'',1));db.execute('INSERT INTO media VALUES(?,?,?)',(c.digest(B),'image/png',len(B)));db.execute('UPDATE revision SET value=7');db.commit()
            self.view='result'
    def snap(self,stage):
        assert stage=='imports' and self.wrote;d=self.f/stage;d.mkdir();shutil.copyfile(self.db,d/c.DB);(d/'directory.txt').write_text(c.DB+'\n');self.stage='stop-and-copy-imports';c.put(d/'stop.json',dict(status='PASS',observed_absent=True,before_pid=self.pid,force_stop_attempts=1,submitted_connections=1,acknowledged_stops=1,returncode=0,nonce='7'*32,stderr='',stdout=''.join('7'*32+' '+v+'\n' for v in ['BEFORE '+self.pid,'STOP 0','AFTER 1:','END'])));self.event(a.SH+['run-as',c.APP,'ls','databases'],(c.DB+'\n').encode());i=self.seq;self.event(['exec-out','run-as',c.APP,'cat','databases/'+c.DB],self.db.read_bytes());c.put(d/'acquired.json',{'directory':i,c.DB:i+1});return c.states(self.f,stage)

def fake_install(read,prefix,pkg,expected,records):
    path=read(prefix+['shell','pm','path',pkg]).strip().removeprefix('package:');h=c.digest(expected);records.append({'paths':[path],'status':'PASS','actual_sha256':h,'expected_sha256':h,'actual_bytes':len(expected),'expected_bytes':len(expected),'exact':True,'transfer':{'attempts':1,'returncode':0,'actual_sha256':h,'actual_bytes':len(expected),'status':'PASS','command':prefix+['pull','-Z',path,'host/fixture']}});return expected

def synth(base,arm,mode):
    orig=os.getcwd();base.mkdir();os.chdir(base)
    try:
        pair=Path('r5-pair');pair.mkdir();e=Path('r5-evidence');e.mkdir();[(pair/k).write_bytes(v) for k,v in DATA.items()];Fake.mode=mode
        with patch.dict(os.environ,{'GITHUB_ACTIONS':'true','R5_RUNNER_CLASS':'github-hosted','TEST_API':'26','GITHUB_RUN_ATTEMPT':'1','R5_CONTROL_ARM':arm,'MANIFEST':DIG}),patch.object(ci,'E',e),patch.object(ci,'P',pair),patch.object(ci,'pair',lambda:M),patch.object(driver,'Wire',Fake),patch.object(install,'installed_readback',fake_install):
            if mode in ('stop','denied-entry'):
                try:a.device(arm)
                except AssertionError as ex:
                    expected='system file chooser displayed stop dialog' if mode=='stop' else 'Error: Activity not started, unable to resolve Intent'
                    assert expected in str(ex),(expected,str(ex))
                else:raise AssertionError('first device refusal was not retained')
            else:a.device(arm)
    finally:os.chdir(orig)
    return base/'r5-evidence/control'

def run():
    with tempfile.TemporaryDirectory() as td:
        base=Path(td);af=synth(base/'A','normal','list');bf=synth(base/'B','after_app_exit','list');sf=synth(base/'S','after_app_exit','stop');A=a.lane(af,'normal',M,DIG);Bv=a.lane(bf,'after_app_exit',M,DIG);S=a.lane(sf,'after_app_exit',M,DIG)
        ok('normal: one private image with the original process',A['stored_private_import'] and A['old_process']==A['new_process']);ok('after_app_exit: one private image with new process',Bv['stored_private_import'] and Bv['old_process']!=Bv['new_process']);ok('isolated paired imports are not receipts',a.compare([A,Bv])['private_imports_verified']==2 and a.compare([A,Bv])['independent_receipts_measured']==0);ok('stop dialog is observed, import is unverified',S['surface']=='files_stop_dialog' and not S['stored_private_import'] and not (sf/'imports').exists() and a.compare([A,S])['private_imports_verified']==1)
        def change_obj(path,edit):
            old=path.read_bytes();v=json.loads(old);edit(v);c.put(path,v);assert json.loads(old)!=v
        def swap(label,original,cb,why):
            f=base/'mutation';shutil.copytree(original,f);s=c.load(f/'record.json');cb(f,s);rejects(label,lambda:a.lane(f,s['arm'],M,DIG),why);shutil.rmtree(f)
        def meta(f,s,k,fn):change_obj(f/'commands'/('%04d.json'%s['points'][k]),fn)
        def wireout(f,s,k,fn):
            p=f/'commands'/('%04d'%s['points'][k]);old=p.with_suffix('.out').read_bytes();v=fn(old);assert old!=v;p.with_suffix('.out').write_bytes(v);change_obj(p.with_suffix('.json'),lambda m:m.update(stdout=c.digest(v)))
        def mutate_db(f,s,sql):
            p=f/'imports'/c.DB;old=p.read_bytes()
            with contextlib.closing(sqlite3.connect(p)) as db:assert db.execute(sql).rowcount==1;db.commit()
            new=p.read_bytes();assert new!=old;q=f/'commands'/('%04d'%c.load(f/'imports'/'acquired.json')[c.DB]);q.with_suffix('.out').write_bytes(new);change_obj(q.with_suffix('.json'),lambda v:v.update(stdout=c.digest(new)))
        for arm in a.ARMS:
            f=synth(base/('denied-'+arm),arm,'denied-entry');s=c.load(f/'record.json');first=c.load(f/'first-failure.json');i=s['points']['entry'];prefix=f/'commands'/f'{i:04d}'
            assert prefix.with_suffix('.out').read_bytes()==DENIED and c.load(prefix.with_suffix('.json'))['exit']==0
            ok(arm+': one failed launch, no UI or picker actions afterwards',first['stage']=='entry' and first['attempts']==1 and max(int(x.stem) for x in (f/'commands').glob('*.json'))==i and not {'entry-home','new.pid','open','choose'}&s['points'].keys())
            try:a.lane(f,arm,M,DIG)
            except Exception as err:
                info=a.incomplete_detail(f,arm,M,DIG,err)
                ok(arm+': device refusal survives missing later observations',info['device_first_failure']=={k:first[k] for k in ('stage','error','attempts')} and bool(info['replay_error']))
                ok(arm+': foreign manifest supplies no device failure',a.incomplete_detail(f,arm,M,'d'*64,err).get('device_first_failure') is None)
            else:raise AssertionError('unreached import was accepted')
        ok('resolved launcher and explicit same-component entry',a.RESOLVE==['cmd','package','resolve-activity','--brief',*LAUNCHER,'-p',c.APP] and a.ENTRY==EXPLICIT)
        ok('exact cold and recognized warm replies',all(a.launch_reply(GOOD,err) is None for err in (b'',WARM)))
        for label,out,err,reason in [
            ('API26 refusal with exit zero',DENIED,b'','unable to resolve Intent'),
            ('success-looking stdout plus a real refusal',GOOD+DENIED,b'','unable to resolve Intent'),
            ('stderr refusal behind success',GOOD,b'Error: activity did not start\n','Error: activity'),
            ('unknown warm warning',GOOD,b'Warning: Activity not started, unknown state\n','unknown state'),
            ('wrong component',GOOD.replace(c.APP.encode(),b'other.app'),b'','status/activity'),
            ('conflicting second component',GOOD+b'Activity: other.app/.Main\n',b'','status/activity'),
            ('missing launch status',b'Activity: '+ACTIVITY.encode()+b'\n',b'','status/activity'),
            ('mixed success and timeout',GOOD+b'Status: timeout\n',b'','status/activity')]:
            rejects(label,lambda:a.launch_reply(out,err),reason)
        swap('implicit intent cannot pass with a borrowed success',bf,lambda f,s:meta(f,s,'entry',lambda v:v.update(argv=a.PREFIX+a.SH+IMPLICIT)),'wrong raw command')
        swap('archive checks launch text as well as exit',af,lambda f,s:wireout(f,s,'entry',lambda _:GOOD+DENIED),'unable to resolve Intent')
        swap('foreign SHA',af,lambda f,s:change_obj(f/'record.json',lambda v:v['identity'].update(sha='2'*40)),'mixed run');swap('false attempt',af,lambda f,s:meta(f,s,'open',lambda v:v.update(attempts=2)),'failed/unbound');swap('APK pair mismatch',bf,lambda f,s:(f/'installed'/'app.apk').write_bytes(b'not the pair'),'installed APK mismatch');swap('hidden pre-picker stop on normal arm',af,lambda f,s:meta(f,s,'file-scan',lambda v:v.update(argv=a.PREFIX+a.SH+['am','force-stop',c.APP])),'unplanned pre-picker');swap('unknown process is not exited',bf,lambda f,s:wireout(f,s,'absent',lambda _:b'preview 255:\n'),'exit not independently');swap('wrong home window',af,lambda f,s:wireout(f,s,'at-home',lambda x:x.replace(HOME.encode(),b'org.example.other')),'wrong foreground');swap('same title wrong UUID',af,lambda f,s:wireout(f,s,'selected',lambda x:x.replace(s['target'].encode(),s['sibling'].encode())),'expected one');swap('premeasurement changed business DB',af,lambda f,s:wireout(f,s,'before-pick',lambda x:x.replace(b'text:656E5F5553',b'text:656E5F554B')),'pre-import database');swap('false consent',bf,lambda f,s:wireout(f,s,'private',lambda x:x.replace(b'checked="false"',b'checked="true"')),'expected one');swap('unobserved open tap',af,lambda f,s:meta(f,s,'open',lambda v:v['argv'].__setitem__(-1,'529')),'control tap');swap('wrong file at picker selection',af,lambda f,s:meta(f,s,'choose',lambda v:v['argv'].__setitem__(-1,'531')),'control tap');swap('result UI is not durable bytes',af,lambda f,s:(f/'imports'/c.DB).unlink(),'No such file');swap('fresh selection not private',bf,lambda f,s:mutate_db(f,s,"UPDATE blocks SET private=0 WHERE kind='IMAGE'"),'private block');swap('same-title sibling overwritten',af,lambda f,s:mutate_db(f,s,"UPDATE blocks SET text='different' WHERE kind='TEXT'"),'private block');swap('off-target side effect',bf,lambda f,s:mutate_db(f,s,"UPDATE categories SET name='oops'"),'unrelated stored state');swap('revision changed twice too many',bf,lambda f,s:mutate_db(f,s,'UPDATE revision SET value=value+1'),'one new media');swap('sender original substituted',bf,lambda f,s:wireout(f,s,'original',lambda raw:raw[:-1]),'private original missing');swap('chooser appears, no tap was captured',af,lambda f,s:change_obj(f/'record.json',lambda v:v['points'].pop('choose')),'choose');swap('stale future screenshot',sf,lambda f,s:meta(f,s,'surface',lambda v:v.update(argv=a.PREFIX+['exec-out','uiautomator dump /old'])),'wrong UI observer');swap('stop is not complete',sf,lambda f,s:change_obj(f/'record.json',lambda v:v.update(completed=True)),'unexpected success');
        for label,key,value,error in [('same boot','boot',A['boot'],'same emulator'),('different image','fixture','0'*64,'controls differ'),('different run','identity',dict(Bv['identity'],run='10102'),'controls differ'),('different private pair','manifest','0'*64,'controls differ'),('unequal starting data','logical_base',['different'],'controls differ'),('wrong emulator profile','configuration',dict(Bv['configuration'],abi='arm64-v8a'),'controls differ'),('both lanes have exited','old_process',Bv['new_process'],'mislabeled lifecycle')]:
            x=copy.deepcopy(Bv);assert x[key]!=value;x[key]=value;rejects(label,lambda:a.compare([A,x]),error)
        rejects('one missing arm',lambda:a.compare([Bv]),'both assigned arms');rejects('two exits do not make a control',lambda:a.compare([Bv,Bv]),'both assigned arms')
        for label,elem in [('app text posing as Files',packxml(stop_frame()).replace(b'package="android"',b'package="fake"')),('not even XML',b''),('unreadable frame',b'<'),('unowned title',packxml(stop_frame()).replace(b'android:id/alertTitle',b'android:id/misc')),('restart without list',packxml(plain(DOCS))),('hidden stop label',packxml(stop_frame()).replace(b'text="Files has stopped"',b'visible-to-user="false" text="Files has stopped"'))]:ok(label+' is unclassified',a.surface(elem)=='unclassified')
        f=base/'one-observation';shutil.copytree(sf,f);v=c.load(f/'record.json');p=v['points'].pop('surface');c.put(f/'record.json',v);z=f/'commands'/('%04d'%p);[(z.with_suffix(ext)).unlink() for ext in ('.json','.out','.err')];c.put(f/'first-failure.json',{'attempts':1,'stage':'open-private','error':'interrupted after opening'});ok('no post-open data is not a stopped dialog',a.lane(f,'after_app_exit',M,DIG)['surface']=='not_observed');shutil.rmtree(f)
        # A mutant first agrees on the true inputs, then disagrees with the exact same witness.
        def mutant(fun,old,new):
            src=inspect.getsource(fun);assert src.count(old)==1 and old!=new;env=dict(fun.__globals__);exec(compile(src.replace(old,new),'<mutant>','exec'),env);return env[fun.__name__]
        no_refusal=mutant(a.launch_reply,'need(not rejected,','need(True,');assert no_refusal(GOOD,b'')==a.launch_reply(GOOD,b'') and no_refusal(GOOD+DENIED,b'') is None
        rejects('status-only launcher mutant accepts a conflicting refusal',lambda:a.launch_reply(GOOD+DENIED,b''),'unable to resolve Intent');killed.append('accept success-looking status despite a real launch refusal')
        boot_skip=mutant(a.compare,"need(a['boot']!=b['boot'],'same emulator boot is not two isolated samples')","need(True,'same emulator boot is not two isolated samples')");assert boot_skip([A,Bv])==a.compare([A,Bv]);x=copy.deepcopy(Bv);x['boot']=A['boot'];assert boot_skip([A,x])['private_imports_verified']==2;rejects('boot witness, same checker',lambda:a.compare([A,x]),'same emulator');killed.append('accept copied boot as an independent device')
        false_dialog=mutant(a.surface,"if p=='android':","if p:");regular=packxml(stop_frame());wrong=regular.replace(b'package="android"',b'package="org.example"');assert regular!=wrong and false_dialog(regular)==a.surface(regular)=='files_stop_dialog' and false_dialog(wrong)=='files_stop_dialog' and a.surface(wrong)=='unclassified';killed.append('trust matching text from an arbitrary app')
        loose=mutant(a.delta,",'',1,None)",",'',post['blocks'][-1][7],None)");st=c.load(af/'record.json');tk=st['target'];pp=st['points']['before'];pre=a.rows_from((af/'commands'/('%04d.out'%pp)).read_bytes());post=a.stopped_rows(af);assert loose(pre,post,tk,IMG,B)==a.delta(pre,post,tk,IMG,B);bad=copy.deepcopy(post);q=list(bad['blocks'][-1]);q[7]=0;bad['blocks'][-1]=tuple(q);assert bad!=post and loose(pre,bad,tk,IMG,B) is None;rejects('privacy witness, same checker',lambda:a.delta(pre,bad,tk,IMG,B),'private block');killed.append('allow a newly imported slip to be public')
    assert len(set(proof))==len(proof) and len(set(refused))==len(refused)
    print(json.dumps({'scope':'host-only; fake APK/UI/process transport, real SQLite and orchestration/replay; no Android or receiver','positive_count':len(proof),'positive':proof,'refused_count':len(refused),'refused':refused,'code_mutants_killed':killed},ensure_ascii=False,indent=2))
if __name__=='__main__':run()

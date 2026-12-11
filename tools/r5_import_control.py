"""Matched ordinary private-import QA. No system-process intervention, retries, release or share.
Device mode is restricted to a new, explicitly scoped CI emulator; replay is ordinary host Python.
"""
import json, os, re, shutil, sqlite3, sys, tempfile, time, traceback
from pathlib import Path
from xml.etree import ElementTree as ET
import r5_photo_contract as c

ARMS=('normal','after_app_exit'); PREFIX=['adb','-s','emulator-5554']; SH=['shell','-n','-T']; APP=c.APP
HOME_ACTION=['input','keyevent','KEYCODE_HOME']; APP_LAUNCH=['-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER']; COMPONENT=APP+'/com.supercubegame.pockettodo.MainActivity'
RESOLVE=['cmd','package','resolve-activity','--brief',*APP_LAUNCH,'-p',APP]; ENTRY=['am','start','-W',*APP_LAUNCH,'-n',COMPONENT]
ABSENCE='p=$(pidof '+APP+'); r=$?; printf "preview %s:%s\\n" "$r" "$p"'
UUID=r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}'
CFG={'api':['getprop','ro.build.version.sdk'],'emulator':['getprop','ro.kernel.qemu'],'hardware':['getprop','ro.hardware'],'user':['am','get-current-user'],'fingerprint':['getprop','ro.build.fingerprint'],'abi':['getprop','ro.product.cpu.abi'],'size':['wm','size'],'density':['wm','density'],'font':['settings','get','system','font_scale'],'buildid':['getprop','ro.build.id'],'home_resolve':['cmd','package','resolve-activity','--brief','-a','android.intent.action.MAIN','-c','android.intent.category.HOME']}
LIMIT=30; SCOPE='isolated preview private image import; no share, no system fault attribution'
need=c.need

def token(m,dig):return c.digest(('private-import-ab-v1|'+c.token(m,dig,26)).encode())[:32]

def surface(raw):
    try:root=ET.fromstring(raw)
    except (ValueError,ET.ParseError):return 'unclassified'
    tops=root.findall('node');
    if root.tag!='hierarchy' or len(tops)!=1 or not c.visible(tops[0]):return 'unclassified'
    top=tops[0];p=top.get('package');owned={p}
    if p in c.DOCS:
        areas=c.hits(top,owned,**{'resource-id':p+':id/dir_list'})
        if len(areas)==1 and c.contains(top,areas[0]) and areas[0].get('class') in ('android.support.v7.widget.RecyclerView','androidx.recyclerview.widget.RecyclerView','android.widget.GridView','android.widget.ListView'):return 'file_list'
    if p=='android':
        panels=c.hits(top,owned,**{'resource-id':'android:id/parentPanel'})
        if len(panels)==1:
            panel=panels[0];heads=c.hits(panel,owned,**{'resource-id':'android:id/topPanel'});body=c.hits(panel,owned,**{'resource-id':'android:id/customPanel'})
            if len(heads)==len(body)==1:
                a=c.hits(heads[0],owned,**{'class':'android.widget.TextView','text':'Files has stopped','resource-id':'android:id/alertTitle'});b=c.hits(body[0],owned,**{'class':'android.widget.Button','text':'Open app again','resource-id':'android:id/aerr_restart','clickable':'true'})
                if len(a)==len(b)==1 and c.contains(panel,a[0]) and c.contains(panel,b[0]):return 'files_stop_dialog'
    return 'unclassified'

def launcher(raw):
    line=raw.decode().strip().splitlines()[-1];m=re.fullmatch(r'([A-Za-z][\w]*(?:\.[\w]+)+)/[.\w$]+',line)
    need(m is not None and m[1] not in {APP,c.TEST,'android',*c.DOCS},'cannot identify Home');return m[1]

def launch_reply(stdout,stderr):
    # API 26 can return exit 0 and an explicit refusal on stdout. A known warm-start
    # warning is not proof either: still require one exact status, activity, then real UI/PID.
    lines=stdout.decode('utf-8').splitlines();err=stderr.decode('utf-8').splitlines()
    warm=re.compile(r'Warning: Activity not started, (?:its current task has been brought to the front|intent has been delivered to (?:the )?currently running top-most instance)\.?')
    rejected=[s for s in lines if re.match(r'\s*(?:error\b|exception\b|failure\b|securityexception\b|java\.|warning:)',s,re.I) and not warm.fullmatch(s)]
    rejected.extend(s for s in err if s.strip() and not warm.fullmatch(s))
    need(not rejected,'preview entry rejected: '+' | '.join(rejected)[:700])
    need([s for s in lines if s.startswith('Status:')]==['Status: ok'] and [s for s in lines if s.startswith('Activity:')]==['Activity: '+COMPONENT],'unconfirmed preview entry status/activity')

def proc_tuple(pid,cmd,stat):
    n=pid.decode().strip();need(re.fullmatch('[1-9][0-9]+',n) and cmd.split(b'\0',1)[0]==APP.encode() and not cmd[len(APP):].strip(b'\0'),'not one identified preview process')
    s=stat.decode().strip();pos=s.rfind(') ');need(pos>=0 and s.startswith(n+' ('),'mismatched preview proc stat');rest=s[pos+2:].split();need(len(rest)>=20 and rest[19].isdigit() and int(rest[19])>0,'no process start ticks');return n,rest[19]

# Fixed schema of this disposable preview. Include empty tables and schemas, not just four projections.
COLS={**c.COPY_TABLES,'activities':'id category_id application_id title archived','android_metadata':'locale','applications':'id name package_name','batches':'id payload revision undone','categories':'id name position','checkins':'activity_id day status memo recorded_at','field_notes':'note_id field_id','field_options':'field_id id position','field_values':'activity_id field_id position value','fields':'id name type archived','ledger':'id activity_id day kind cents memo batch_id position','legacy_imports':'source_id item_count','paths':'activity_id position text','tags':'activity_id position text','todos':'id title done position'}
FULL_SQL=("PRAGMA query_only=ON;\nBEGIN;\nPRAGMA query_only;\n"+"SELECT 'S',hex(type),hex(name),hex(tbl_name),hex(coalesce(sql,'')) FROM sqlite_master ORDER BY type,name;\n"+''.join("SELECT 'T', '"+table+"';\nSELECT 'R', '"+table+"',"+','.join("typeof("+col+")||':'||hex("+col+")" for col in COLS[table].split())+' FROM '+table+' ORDER BY rowid;\n' for table in sorted(COLS))+"SELECT 'END';\nCOMMIT;\n").encode('ascii')
def rows_from(raw):
    lines=raw.decode('ascii').splitlines();need(lines[:1]==['1'] and lines[-1:]==['END'],'incomplete live read-only transaction');schema=[];out={};table=None
    for line in lines[1:-1]:
        kind,*v=line.split('|')
        if kind=='S':
            need(table is None and len(v)==4,'invalid schema row');schema.append(tuple(bytes.fromhex(i).decode() for i in v));continue
        if kind=='T':
            need(len(v)==1 and v[0] in COLS and v[0] not in out,'unexpected or duplicate table');table=v[0];out[table]=[];continue
        need(kind=='R' and table is not None and v[0]==table and len(v)==1+len(COLS[table].split()),'invalid live row');row=[]
        for cell in v[1:]:
            typ,sep,h=cell.partition(':');need(sep and re.fullmatch('(?:[0-9A-F]{2})*',h) and typ in ('text','integer','null','blob','real') and (typ!='null' or not h),'invalid SQLite cell');b=bytes.fromhex(h);row.append(None if typ=='null' else b.decode() if typ=='text' else int(b) if typ=='integer' else b.hex() if typ=='blob' else float(b))
        out[table].append(tuple(row))
    need(list(out)==sorted(COLS) and sorted(x[1] for x in schema if x[0]=='table')==sorted(COLS),'actual SQLite schema or table enumeration differs');out['_schema']=schema;return out

def baseline_signature(pre,t,target,sib):
    key=pre_rows(pre,t,target,sib);canonical=dict(pre);canonical['notes']=[('sibling',*pre['notes'][0][1:]),('target',*pre['notes'][1][1:])];canonical['blocks']=[('sibling','sibling-text',*pre['blocks'][0][2:])];return [*key,c.digest(json.dumps(canonical,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())]

def sqlite_wire(db):
    lines=[]
    for q in FULL_SQL.decode().splitlines():lines.extend('|'.join(map(str,r)) for r in db.execute(q))
    return ('\n'.join(lines)+'\n').encode('ascii')

def stopped_rows(f):
    stage=f/'imports';c.states(f,'imports') # original sidecar completeness, recovery, integrity and FK guards
    with tempfile.TemporaryDirectory() as td:
        dest=Path(td)
        for name in c.DB_FILES:
            if (stage/name).exists():shutil.copyfile(stage/name,dest/name)
        db=sqlite3.connect((dest/c.DB).as_uri()+'?mode=rw',uri=True)
        try:return rows_from(sqlite_wire(db))
        finally:db.close()

def wait_home(d,owner):
    return d.wait({owner},{'window':'home'},select=lambda root:[n for n in root.findall('node') if n.get('package')==owner and c.visible(n)])

def pre_rows(rows,t,target,sibling):
    ns=rows['notes'];bs=rows['blocks'];rs=rows['revision'];need(target!=sibling and all(re.fullmatch(UUID,i) for i in (target,sibling)) and len(ns)==2 and [q[0] for q in ns]==[sibling,target] and ns[0][1:]==ns[1][1:] and ns[0][2]=='Same'+t[:8],'wrong same-title note roles');need(len(bs)==1 and bs[0][0]==sibling and re.fullmatch(UUID,bs[0][1]) and bs[0][2:]==(0,'TEXT','Other'+t,None,'',0,None) and not rows['media'],'dirty pre-import note or media');need(len(rs)==1 and rs[0][0]==1 and type(rs[0][1]) is int and rs[0][1]>0,'invalid pre-import revision');return (ns[0][1],ns[0][2],bs[0][4],rs[0][1])

def delta(pre,post,target,block,raw):
    need(all(post[k]==v for k,v in pre.items() if k not in ('blocks','media','revision')),'unrelated stored state/schema changed');need(re.fullmatch(UUID,block) and block not in {q[1] for q in pre['blocks']},'new block identity');need(post['notes']==pre['notes'],'notes changed');want=(target,block,0,'IMAGE','',c.digest(raw),'',1,None)
    need(post['blocks']==pre['blocks']+[want],'private block, exact asset or sibling mismatch');need(post['media']==[(c.digest(raw),'image/png',len(raw))],'wrong media registry');need(post['revision']==[(1,pre['revision'][0][1]+2)],'expected one new media registration and one note save')

class Recorder:
    def __init__(self,f,d,s):self.f,self.d,self.s=f,d,s
    def save(self):c.put(self.f/'record.json',self.s)
    def pin(self,label):
        need(label not in self.s['points'],'repeat observation: '+label);self.s['points'][label]=self.d.seq;self.save()
    def cmd(self,label,*args,**kw):
        try:return self.d.cmd(*args,**kw)
        finally:self.pin(label)
    def sh(self,label,*args):return self.cmd(label,*SH,*args).decode().strip()
    def proc(self,k):
        n=self.sh(k+'.pid','pidof',APP);need(re.fullmatch('[1-9][0-9]+',n),'ambiguous preview PID');values=[]
        for part in ('cmdline','stat'):values.append(self.cmd(k+'.'+part,'exec-out','run-as',APP,'cat','/proc/'+n+'/'+part))
        return proc_tuple(n.encode(),*values)
    def rows(self,k):return rows_from(self.cmd(k,*c.COPY_ARG,data=FULL_SQL,timeout=15))

def device(arm):
    import r5_ci as ci
    from r5_photo_device import Wire
    from verify_todo_management import installed_readback
    need(arm in ARMS and os.environ.get('R5_CONTROL_ARM')==arm and os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('R5_RUNNER_CLASS')=='github-hosted' and os.environ.get('TEST_API')=='26' and os.environ.get('GITHUB_RUN_ATTEMPT')=='1','requires explicitly scoped fresh API26 CI attempt 1')
    m=ci.pair();dig=os.environ['MANIFEST'];t=token(m,dig);root=ci.E/'control';root.mkdir(exist_ok=False);d=Wire(root,t,26);s={'schema':1,'scope':SCOPE,'arm':arm,'identity':m['identity'],'manifest':dig,'token':t,'points':{},'installed':{}};r=Recorder(root,d,s);r.save();stage='guard'
    try:
        cfg={k:r.sh('cfg.'+k,*v) for k,v in CFG.items()};home=launcher(cfg['home_resolve'].encode());need([cfg[k] for k in ('api','emulator','hardware','user','abi')]==['26','1','ranchu','0','x86_64'] and all(cfg.values()),'isolated API26 image required');boot=r.sh('boot','cat','/proc/sys/kernel/random/boot_id');need(re.fullmatch(UUID,boot),'no independent boot identity');need(r.sh('pm-anchor','pm','path','android').startswith('package:') and not r.sh('empty-install','pm','list','packages',APP),'preview pair must not already be installed')
        (root/'installed').mkdir();stage='install'
        for name,pkg in ci.NAMES.items():
            file=ci.P/name;need(b'Success' in r.cmd('install.'+name,'install','-t',str(file),timeout=120),'install failed');records=[];s['installed'][name]=records
            def read(args):return r.cmd('path.'+name,*args[3:]).decode()
            actual=installed_readback(read,PREFIX,pkg,file.read_bytes(),records);(root/'installed'/name).write_bytes(actual);r.save()
        stage='fixture';filename=c.names(t)['slip'];raw,path=c.source_reference(t,'slip');local=root/filename;local.write_bytes(raw);remote='/sdcard/Download/'+filename;r.sh('file-new','test','!','-e',remote);r.cmd('file-stage','push',str(local),remote);need(r.cmd('file-read','exec-out','cat',remote)==raw,'fixture readback');need(r.sh('resolve-app',*RESOLVE).splitlines()[-1]==COMPONENT,'launcher cannot resolve this preview');r.sh('file-scan','am','broadcast','-a','android.intent.action.MEDIA_SCANNER_SCAN_FILE','-d','file://'+remote)
        d.launch();d.press('活动');d.press('新建分类');d.field('分类名称','Group'+t[:8]);d.press('保存');d.press('添加活动',True);d.field('活动名称','Campaign'+t[:8]);d.press('保存');d.press('Campaign'+t[:8],True);d.press('笔记',True);sib=d.add_note(1);d.press('加入文字');d.field('文字内容','Other'+t);d.press('保存');d.app(text='Other'+t,scroll=True);target=d.add_note(2);s.update(target=target,sibling=sib);r.save();d.note_selected(target);r.pin('initial-target');pre=r.rows('before');pre_rows(pre,t,target,sib)
        # Return both arms to the same ordinary start surface with no external chooser open.
        d.press('返回活动');d.press('返回分类');d.press('今天');d.app('at-app',**{'content-desc':'todo-list-scroll'});r.pin('at-app');old=r.proc('old');stage='lifecycle';d.stage=stage;r.sh('home',*HOME_ACTION);wait_home(d,home);d.save('at-home',d.last);r.pin('at-home')
        if arm=='after_app_exit':
            r.sh('end-preview','am','force-stop',APP);need(r.sh('absent',ABSENCE)=='preview 1:','old preview absence not confirmed')
        wait_home(d,home);d.save('home-before-entry',d.last);r.pin('home-before-entry')
        stage=d.stage='entry';out=r.cmd('entry',*SH,*ENTRY);launch_reply(out,(root/'commands'/f'{d.seq:04d}.err').read_bytes())
        stage=d.stage='entry-ui';d.app('entry-home',**{'content-desc':'todo-list-scroll'});r.pin('entry-home');d.press('活动');d.press('Campaign'+t[:8],True);d.press('笔记',True);d.press('切换笔记');d.press('2. Same'+t[:8]);d.note_selected(target);r.pin('selected');new=r.proc('new');need((old==new)==(arm=='normal'),'wrong application lifecycle');need(r.rows('before-pick')==pre,'lifecycle changed persisted notes')
        stage='open-private';d.stage=stage;d.press('加入图片');d.app(text=c.OPT,**{'class':'android.widget.CheckBox','checked':'false'});r.pin('private');d.press('从文件选择');r.pin('open');end=time.monotonic()+LIMIT
        while time.monotonic()<end:
            frame=d.xml();kind=surface(ET.tostring(frame))
            if kind in ('file_list','files_stop_dialog'):
                r.pin('surface');need(kind=='file_list','system file chooser displayed stop dialog');break
        else:raise AssertionError('system document picker did not open')
        stage='select';d.stage=stage;d.choose('slip','slip');r.pin('choose');block=d.image_result(target,{},'slip');r.pin('result');need(r.proc('end')==new,'preview process changed during private import');need(r.cmd('original',*c.original_read_args(raw,path),timeout=15)==raw,'stored private original differs');stage='stored';d.snap('imports');delta(pre,stopped_rows(root),target,block,raw);s['completed']=True;r.save();lane(root,arm,m,dig)
    except Exception as ex:
        c.put(root/'first-failure.json',{'stage':stage,'error':str(ex),'type':type(ex).__name__,'attempts':1,'trace':traceback.format_exc()});raise

class Archive:
    def __init__(self,f,t,points):self.f,self.t,self.pts=f,t,points
    def entry(self,i):
        need(type(i)==int and i>0,'invalid command index');p=self.f/'commands'/f'{i:04d}';rec=c.load(p.with_suffix('.json'));out=p.with_suffix('.out').read_bytes();err=p.with_suffix('.err').read_bytes();need(rec['argv'][:3]==PREFIX and rec['stdout']==c.digest(out) and rec['stderr']==c.digest(err) and type(rec.get('exit')) is int and rec['exit']==0 and rec['attempts']==1 and not rec.get('timeout') and (not err or (rec['argv'][3:4]==['push'] and b'1 file pushed, 0 skipped' in err and b'error:' not in err.lower()) or rec['argv'][3:]==SH+ENTRY),'failed/unbound command')
        if rec['argv'][3:]==SH+ENTRY:launch_reply(out,err)
        return rec,out
    def at(self,k,args,budget=30,data=None):
        rec,out=self.entry(self.pts[k]);need(rec['argv'][3:]==list(args) and rec['budget']==budget and rec.get('stdin_sha256')==(None if data is None else c.digest(data)),'wrong raw command: '+k);return out
    def sh(self,k,*args):return self.at(k,SH+list(args)).decode().strip()
    def xml(self,i):
        p='/data/local/tmp/r5-'+self.t+'-'+str(i-1)+'.xml';m,out=self.entry(i);need(m['argv'][3:]==['exec-out','uiautomator dump '+p+' >/dev/null && cat '+p] and m['budget']==20,'wrong UI observer');return ET.fromstring(out)
    def proc(self,k):
        pid=self.sh(k+'.pid','pidof',APP);need(re.fullmatch('[1-9][0-9]+',pid),'unbound process id');return proc_tuple(pid.encode(),*(self.at(k+'.'+part,['exec-out','run-as',APP,'cat','/proc/'+pid+'/'+part]) for part in ('cmdline','stat')))
    def tap(self,i,n):
        x,y,r,b=c.bounds(n);rec,out=self.entry(i);need(rec['argv'][3:]==SH+['input','tap',str((x+r)//2),str((y+b)//2)] and rec['budget']==30 and not out,'not the attested control tap')
    def owner(self,k,p):
        root=self.xml(self.pts[k]);top=root.findall('node');need(len(top)==1 and top[0].get('package')==p,'wrong foreground at '+k);return root

def lane(f,arm,m,dig):
    """Re-read counterevidence before declaring a comparable private import. Never returns a receipt/causation verdict."""
    s=c.load(f/'record.json');t=token(m,dig);p=s['points'];need(arm in ARMS and s['schema']==1 and s['scope']==SCOPE and s['arm']==arm and s['identity']==m['identity'] and s['manifest']==dig and s['token']==t,'mixed run, attempt, arm or manifest');need(len(set(p.values()))==len(p),'aliased evidence points');a=Archive(f,t,p)
    cfg={k:a.sh('cfg.'+k,*v) for k,v in CFG.items()};boot=a.sh('boot','cat','/proc/sys/kernel/random/boot_id');need(re.fullmatch(UUID,boot) and all(cfg.values()) and [cfg[k] for k in ('api','emulator','hardware','user','abi')]==['26','1','ranchu','0','x86_64'],'wrong environment');need(a.sh('pm-anchor','pm','path','android').startswith('package:') and not a.sh('empty-install','pm','list','packages',APP),'dirty device');home=launcher(cfg['home_resolve'].encode())
    for name,pkg in [('app.apk',APP),('test.apk',c.TEST)]:
        raw=(f/'installed'/name).read_bytes();v=m['files'][name];need(v=={'package':pkg,'bytes':len(raw),'sha256':c.digest(raw)} and len(raw)>0,'installed APK mismatch');rec,=s['installed'][name];transfer=rec['transfer'];need(rec['status']=='PASS' and rec['exact'] is True and rec['actual_sha256']==v['sha256'] and rec['actual_bytes']==rec['expected_bytes']==transfer['actual_bytes']==v['bytes'] and rec['expected_sha256']==transfer['actual_sha256']==v['sha256'] and transfer['attempts']==1 and transfer['returncode']==0 and transfer['status']=='PASS' and transfer['command'][:5]==PREFIX+['pull','-Z'] and len(transfer['command'])==7 and transfer['command'][5]==rec['paths'][0] and rec['paths'][0].startswith('/data/app/') and rec['paths'][0].endswith('/base.apk'),'not a single completed installed read');need(b'Success' in a.at('install.'+name,['install','-t','r5-pair/'+name],120) and a.at('path.'+name,['shell','pm','path',pkg]).decode().strip()=='package:'+rec['paths'][0] and len(rec['paths'])==1,'missing one install/source path')
    raw,path=c.source_reference(t,'slip');name=c.names(t)['slip'];need(a.at('file-read',['exec-out','cat','/sdcard/Download/'+name])==raw==(f/name).read_bytes(),'input bytes differ');target=s['target'];sib=s['sibling'];pre=rows_from(a.at('before',c.COPY_ARG,15,FULL_SQL));design=baseline_signature(pre,t,target,sib);need(rows_from(a.at('before-pick',c.COPY_ARG,15,FULL_SQL))==pre,'pre-import database mismatch')
    for key in ('initial-target','selected'):c.one(a.owner(key,APP),{APP},**{'content-desc':'note-selected-id','text':target})
    need(a.sh('resolve-app',*RESOLVE).splitlines()[-1]==COMPONENT,'wrong resolved launcher activity');
    for k in ('at-app','entry-home'):c.one(a.owner(k,APP),{APP},**{'content-desc':'todo-list-scroll','class':'android.widget.ScrollView'})
    a.owner('home-before-entry',home);old=a.proc('old');new=a.proc('new');a.sh('home',*HOME_ACTION);a.owner('at-home',home);a.at('entry',SH+ENTRY);need(p['home']<p['at-home']<p['entry'],'Home/entry order')
    extra=('end-preview','absent') if arm==ARMS[1] else ();need(all((k in p)==bool(extra) for k in ('end-preview','absent')),'lifecycle arm mismatch');need((old==new)==(arm==ARMS[0]),'wrong application lifecycle');
    if extra:
        need(a.sh('end-preview','am','force-stop',APP)=='' and a.sh('absent',ABSENCE)=='preview 1:','preview exit not independently observed')
    # Walk every command around the treatment. Only Home UI observations and the one declared preview stop may intervene.
    seq=['initial-target','before','at-app','old.pid','old.cmdline','old.stat','home','at-home',*extra,'home-before-entry','entry','entry-home','selected','new.pid','new.cmdline','new.stat','before-pick','private','open'];need(all(p[x]<p[y] for x,y in zip(seq,seq[1:])),'wrong action order');need(p['home']==p['old.stat']+1 and p['home-before-entry']>p['at-home']+len(extra) and p['entry']==p['home-before-entry']+1,'intervening lifecycle actions');
    if extra:need(p['end-preview']==p['at-home']+1 and p['absent']==p['end-preview']+1,'misplaced treatment')
    for i in list(range(p['home']+1,p['at-home']+1))+list(range(p['at-home']+len(extra)+1,p['home-before-entry']+1)):a.xml(i)
    allcmd=sorted((f/'commands').glob('*.json'));ids=[int(z.stem) for z in allcmd];need(ids==list(range(1,len(ids)+1)),'command history gap')
    # A premeasurement snapshot would silently turn A into an exit arm. No untracked lifecycle/DB mutation commands in the runner's trace.
    for i in ids[:p['open']]:
        rec,_=a.entry(i);args=rec['argv'][3:];joined=' '.join(args);need(not re.search(r'\b(?:force-stop|kill(?:all)?|am kill|pm clear|reboot)\b',joined) or (extra and i==p['end-preview'] and args==SH+['am','force-stop',APP]),'unplanned pre-picker process intervention')
    need(not any(z.parent.name!='imports' for z in f.glob('*/stop.json')),'unplanned stopped snapshot');
    for i in range(p['private']+1,p['open']):a.xml(i)
    pr=a.owner('private',APP);c.one(pr,{APP},**{'class':'android.widget.CheckBox','text':c.OPT,'checked':'false'});before=a.xml(p['open']-1);but=c.one(before,{APP},**{'class':'android.widget.Button','text':'从文件选择'});c.one(before,{APP},**{'class':'android.widget.CheckBox','text':c.OPT,'checked':'false'});a.tap(p['open'],but)
    out={'arm':arm,'identity':m['identity'],'manifest':dig,'boot':boot,'configuration':cfg,'fixture':c.digest(raw),'logical_base':list(design),'old_process':list(old),'new_process':list(new),'surface':'not_observed','stored_private_import':False,'receiver':'not_tested','causal_link':'not established'}
    if 'surface' not in p:
        # Missing is never a clean run. Retain concrete first failure (if any), without inferring no write.
        later=[i for i in ids if i>p['open']];need(all(surface(ET.tostring(a.xml(i)))=='unclassified' for i in later),'unreported terminal observation');out['surface']='unclassified' if later else 'not_observed';first=c.load(f/'first-failure.json');need(first['attempts']==1 and first['error'],'missing first failure');out['error']=first['error'];return out
    for i in range(p['open']+1,p['surface']):need(surface(ET.tostring(a.xml(i)))=='unclassified','ignored earlier terminal surface')
    need(p['surface']>p['open'],'stale terminal surface');kind=surface(ET.tostring(a.xml(p['surface'])));need(kind in ('file_list','files_stop_dialog'),'unverified observed surface');out['surface']=kind
    if not s.get('completed'):
        first=c.load(f/'first-failure.json');need(first['attempts']==1 and first['error'],'missing first failure');out['error']=first['error'];return out
    need(not (f/'first-failure.json').exists() and kind=='file_list','unexpected success/first failure');i=p['choose'];need(p['surface']<i-2 and i<p['result']<p['end.pid']<p['original'],'wrong import order');n=c.document_pair(a.xml(i-2),a.xml(i-1),name);a.tap(i,n);_,labels,_=c.image_view(a.xml(p['result']),target);need(len(labels)==1 and list(labels.values())==['私有图片'],'no unique private UI result');block=next(iter(labels));need(a.proc('end')==new,'owner changed after selection');need(a.at('original',c.original_read_args(raw,path),15)==raw,'private original missing or changed');c.stop_check(f,'imports',26);terminal=c.load(f/'imports'/'stop.json');tag=terminal['nonce'];frames=terminal['stdout'].splitlines();need(re.fullmatch('[0-9a-f]{32}',tag) and terminal['before_pid']==new[0] and terminal['stderr']=='' and 4<=len(frames)<=124 and frames[:2]==[tag+' BEFORE '+new[0],tag+' STOP 0'] and frames[-2:]==[tag+' AFTER 1:',tag+' END'] and all(line==tag+' AFTER 0:'+new[0] for line in frames[2:-2]),'unbound terminal stopped snapshot');need(p['original']<c.verify_snapshot(f,'imports'),'snapshot before import');delta(pre,stopped_rows(f),target,block,raw);out['stored_private_import']=True;return out

def compare(rows):
    need(len(rows)==2 and [v['arm'] for v in rows]==list(ARMS),'need both assigned arms');a,b=rows;need(a['boot']!=b['boot'],'same emulator boot is not two isolated samples');need(all(a[k]==b[k] for k in ('identity','manifest','configuration','fixture','logical_base')),'controls differ beyond application lifecycle');need(a['old_process']==a['new_process'] and b['old_process']!=b['new_process'],'mislabeled lifecycle');return {'scope':SCOPE,'arms':rows,'comparable_pairs':1,'private_imports_verified':sum(v['stored_private_import'] is True for v in rows),'independent_receipts_measured':0,'release_ready':False}

def incomplete_detail(folder,arm,m,dig,err):
    # Enrich a refusal only; this path can never turn an incomplete lane into a pass.
    info={'replay_error':type(err).__name__+': '+str(err)}
    try:
        s=c.load(folder/'record.json');v=c.load(folder/'first-failure.json')
        if (s.get('schema')==1 and s.get('scope')==SCOPE and s.get('arm')==arm and s.get('identity')==m['identity'] and s.get('manifest')==dig and s.get('token')==token(m,dig)
            and type(v.get('attempts')) is int and v['attempts']==1 and all(isinstance(v.get(k),str) and v[k] for k in ('stage','error'))):
            info['device_first_failure']={k:v[k] for k in ('stage','error','attempts')}
    except (OSError,ValueError,AttributeError,TypeError,KeyError):pass
    return info

def main():
    import r5_ci as ci
    if len(sys.argv)==3 and sys.argv[1]=='device':device(sys.argv[2]);return 0
    if len(sys.argv)==2 and sys.argv[1]=='compare':
        m=ci.pair();dig=os.environ['MANIFEST'];rows=[];errors={}
        for arm in ARMS:
            folder=Path('control-results')/arm/'control'
            try:rows.append(lane(folder,arm,m,dig))
            except Exception as err:errors[arm]=incomplete_detail(folder,arm,m,dig,err)
        if errors:out={'scope':SCOPE,'arms_reviewed':rows,'incomplete':errors,'comparable_pairs':0,'release_ready':False};rc=2
        else:
            try:out=compare(rows);rc=0 if out['private_imports_verified']==2 else 1
            except (KeyError,ValueError,AssertionError) as err:out={'scope':SCOPE,'arms_reviewed':rows,'incomplete':str(err),'comparable_pairs':0,'release_ready':False};rc=2
        c.put(ci.E/'control-comparison.json',out);print(json.dumps(out,ensure_ascii=False));return rc
    raise SystemExit('device {normal|after_app_exit} or compare')
if __name__=='__main__':sys.exit(main())

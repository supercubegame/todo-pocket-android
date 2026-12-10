"""R5 only: one attested preview pair on a fresh CI emulator. No production fixture entry or direct SEND."""
import json, os, re, shlex, subprocess, sys, time, traceback
from pathlib import Path
from xml.etree import ElementTree as ET
import r5_photo_contract as c
import r5_receiver_trace as handoff
import r5_picker_fault as picker_fault
from verify_paged_exports import RECEIVER_JAVA, _RECEIVER_WAIT
from verify_process_control import snapshot_stop26, stop_verified, wait_old_absent
from verify_schema3 import signal_target_identity

JAVA_PATH='src/androidTest/java/com/supercubegame/pockettodo/exportprobe/ReceiverActivity.java'
MAN_PATH='src/androidTest/AndroidManifest.xml'
A='http://schemas.android.com/apk/res/android'
PREVIEW_TITLE={'class':'android.widget.TextView','resource-id':'android:id/alertTitle','text':'Markdown图片包预览'}
SEND_LABELS=('发送 Markdown 图片包','发送 MARKDOWN 图片包')

def preview_body(root,title):
    owner={c.APP};tops=root.findall('node')
    c.need(len(tops)==1 and tops[0].get('package')==c.APP,'not the foreground note preview')
    panel=c.one(tops[0],owner,**{'resource-id':'android:id/parentPanel'})
    head=c.one(panel,owner,**{'resource-id':'android:id/topPanel'})
    c.need(title in head.iter('node'),'preview title outside dialog header')
    return c.one(panel,owner,**{'resource-id':'android:id/customPanel'})

def inputs():
    # Same checked receiver loop as paged exports: no new ContentResolver transport or test app build.
    hook='if(md){out.put("markdown_archive",inspectMarkdown('
    c.need(RECEIVER_JAVA.count(hook)==1,'shared receiver hook changed');extra='if(md && e.has("r5_photo")){com.supercubegame.pockettodo.R5PhotoEvidence.keep(this,uri,e,captured.toByteArray(),out);}else '
    src=handoff.instrument(RECEIVER_JAVA.replace(hook,extra+hook,1))
    manifest=f'''<manifest xmlns:android="{A}">
    <queries><package android:name="{c.APP}" /></queries>
    <application><activity android:name="{c.ACT}" android:label="{c.LABEL}" android:exported="true">
        <intent-filter><action android:name="android.intent.action.SEND" /><category android:name="android.intent.category.DEFAULT" /><data android:mimeType="application/zip" /></intent-filter>
    </activity></application>
</manifest>
''';return {JAVA_PATH:src.encode(),MAN_PATH:manifest.encode()}

def prepare(root):
    out=inputs();c.need(all(not (root/p).exists() for p in out),'refuse pre-existing generated inputs');
    for name,b in out.items():
        f=root/name;f.parent.mkdir(parents=True,exist_ok=True)
        with f.open('xb') as w:w.write(b)
        c.need(f.read_bytes()==b,'generated input readback')
    return {k:c.digest(v) for k,v in out.items()}

class Wire:
    def __init__(self,f,t,api):self.f=f;self.t=t;self.api=api;self.a=['adb','-s','emulator-5554'];self.seq=0;self.stage='scope';self.last=None
    def cmd(self,*args,data=None,timeout=30):
        self.seq+=1;d=self.f/'commands';d.mkdir(exist_ok=True);p=d/f'{self.seq:04d}';argv=self.a+list(map(str,args));out=err=b'';rec={'stage':self.stage,'argv':argv,'budget':timeout,'attempts':1,'stdin_sha256':None if data is None else c.digest(data)};beg=time.monotonic()
        try:
            r=subprocess.run(argv,input=data if data is not None else b'',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout);out,err=r.stdout,r.stderr;rec['exit']=r.returncode;c.need(r.returncode==0,f'{self.stage} rc={r.returncode} '+(out+err)[-1200:].decode(errors='replace'));return out
        except subprocess.TimeoutExpired as ex:out,err=ex.stdout or b'',ex.stderr or b'';rec['timeout']=True;raise
        finally:
            p.with_suffix('.out').write_bytes(out);p.with_suffix('.err').write_bytes(err);rec.update(seconds=round(time.monotonic()-beg,3),stdout=c.digest(out),stderr=c.digest(err));c.put(p.with_suffix('.json'),rec)
    def sh(self,*args):return self.cmd('shell','-n','-T',*args).decode().strip()
    def private(self,p,n):return self.cmd('exec-out','run-as',p,'cat',n)
    def xml(self):
        name='/data/local/tmp/r5-'+self.t+'-'+str(self.seq)+'.xml';line='uiautomator dump '+name+' >/dev/null && cat '+name
        raw=self.cmd('exec-out',line,timeout=20);self.last=ET.fromstring(raw);return self.last
    def save(self,k,root):ET.ElementTree(root).write(self.f/(k+'.xml'),encoding='utf-8',xml_declaration=True)
    def wait(self,owners,attrs,tag=None,scroll=False,*,select=None):
        end=time.monotonic()+40;attempted=set();last=None
        while time.monotonic()<end:
            root=self.xml();hits=c.hits(root,owners,**attrs) if select is None else select(root);c.need(len(hits)<=1,'ambiguous control '+str(attrs));
            if hits:
                if tag:self.save(tag,root)
                return hits[0]
            if scroll and next(root.iter('node')).get('package') in owners:
                panels=[n for n in root.iter('node') if n.get('package') in owners and n.get('class') in ('android.widget.ScrollView','android.widget.ListView') and n.get('scrollable')=='true' and c.visible(n)]
                if len(panels)==1:
                    signature=tuple((n.get('text',''),n.get('content-desc',''),n.get('bounds')) for n in panels[0].iter('node') if n.get('text') or n.get('content-desc'))
                    for direction in (1,-1):
                        if (direction,signature) not in attempted and len(attempted)<8:
                            attempted.add((direction,signature));self.swipe(panels[0],direction);break
            last=[n.get('text') or n.get('content-desc') for n in root.iter('node') if n.get('text') or n.get('content-desc')];time.sleep(.15)
        raise AssertionError('missing '+str(attrs)+' last='+str(last))
    def app(self,tag=None,scroll=False,**attrs):return self.wait({c.APP},attrs,tag,scroll)
    def markdown_preview(self):
        # Observe the just-opened dialog without scrolling or touching consent.
        owner={c.APP}
        title=self.app(**PREVIEW_TITLE)
        root=self.last;content=preview_body(root,title)
        c.one(content,owner,**{'class':'android.widget.TextView','text':c.doc(self.t).decode('utf-8')})
        c.one(content,owner,**{'class':'android.widget.TextView','text':c.MEMBERS[1]})
        self.save('markdown-preview-open',root)
    def press_preview_send(self,checked):
        # Only this Android Button gets an all-caps variant. Never use a generic
        # text fold, tap a caption, or set consent as a side effect of finding it.
        owner={c.APP}
        def select(root):
            body=preview_body(root,c.one(root,owner,**PREVIEW_TITLE))
            targets=[n for n in root.iter('node') if c.visible(n) and n.get('text') in SEND_LABELS]
            c.need(len(targets)<=1,'ambiguous Markdown send label')
            if not targets:return []
            n=targets[0]
            c.need(n in body.iter('node') and c.contains(body,n) and n.get('package')==c.APP
                   and n.get('class')=='android.widget.Button' and n.get('clickable')=='true','not the preview send button')
            checks=c.hits(body,owner,text=c.CONSENT,**{'class':'android.widget.CheckBox'})
            c.need(len(checks)<=1,'ambiguous preview consent')
            if not checks:return []
            check=checks[0]
            c.need(c.contains(body,check) and check.get('checkable')=='true' and check.get('clickable')=='true'
                   and check.get('checked')==str(checked).lower(),'unexpected preview consent state')
            return [n]
        self.tap(self.wait(owner,{'text':SEND_LABELS},scroll=True,select=select))
    def tap(self,n):
        x,y,r,b=c.bounds(n);c.need(c.visible(n),'cannot tap invisible/disabled control');self.sh('input','tap',str((x+r)//2),str((b+y)//2))
    def swipe(self,n,dir):
        x,y,r,b=c.bounds(n);cx=(x+r)//2;dy=(b-y)//4;c.need(dy>=12,'viewport too short');p,q=(b-dy,y+dy) if dir==1 else (y+dy,b-dy);self.sh('input','swipe',str(cx),str(p),str(cx),str(q),'320')
    def press(self,text,scroll=False):self.tap(self.app(text=text,scroll=scroll))
    def field(self,key,v):
        at={'content-desc':key,'class':'android.widget.EditText'};n=self.app(**at);c.need(not n.get('text','') or n.get('text')==key,'field not empty');self.tap(n);c.need(re.fullmatch('[A-Za-z0-9]+',v),'fixture text only');self.sh('input','text',v);self.app(**at,text=v)
    def launch(self):self.sh('am','start','-W','-n',c.APP+'/com.supercubegame.pockettodo.MainActivity');self.app(**{'content-desc':c.STATUS,'text':'已保存到本机'})
    def owner(self,note=None):
        self.launch();self.press('活动');self.press('Campaign'+self.t[:8],True);self.press('笔记',True)
        if note:
            self.press('切换笔记');self.press('2. Same'+self.t[:8]);self.app(**{'content-desc':'note-selected-id','text':note})
    def add_note(self,i):
        title='Same'+self.t[:8];self.press('新建笔记');self.field('笔记标题',title);self.press('创建');self.app(**{'content-desc':'note-current','text':f'{title} · {i} / {i}'});ident=self.app(**{'content-desc':'note-selected-id'}).get('text');c.need(re.fullmatch('[0-9a-f-]{36}',ident),'note identity');return ident
    def photo(self,mode):
        self.stage='picker-'+mode;self.press('加入图片');base={'class':'android.widget.CheckBox','text':c.OPT};n=self.app(mode+'-initial',**base,checked='false');allow=mode in ('rule','retired','cancel');
        if allow:self.tap(n)
        self.app(mode+'-choice',**base,checked=str(allow).lower());probe=self.api==26 and mode=='slip'
        if probe:
            self.picker_fault_window=None
            try:self.picker_fault_window=picker_fault.arm(self)
            except Exception as diag:print('secondary picker observer unavailable: '+type(diag).__name__,file=sys.stderr)
        self.press('从文件选择')  # find the real button afresh AFTER the optional baseline
        if probe:
            try:picker_fault.mark_tapped(self)
            except Exception as diag:print('secondary picker clock unavailable: '+type(diag).__name__,file=sys.stderr)
        end=time.monotonic()+30
        while time.monotonic()<end:
            root=self.xml()
            if next(root.iter('node')).get('package') in c.DOCS:return root
        raise AssertionError('system document picker did not open')
    def choose(self,mode,kind):
        name=c.names(self.t)[kind];end=time.monotonic()+50;seen=set();parent=None
        while time.monotonic()<end:
            root=self.xml();p=next(root.iter('node')).get('package');c.need(p in c.DOCS and parent in (None,p),'picker owner changed');parent=p;hu=c.hits(root,{p},text=name);c.need(len(hu)<=1,'ambiguous synthetic file')
            if hu:
                self.save(mode+'-picker-first',root);root2=self.xml();node=c.document_pair(root,root2,name);self.save(mode+'-picker',root2);self.tap(node);return self.seq
            # Each navigation action may be performed once per observed surface; never choose an approximate filename.
            def action(k,tests):
                if k in seen:return False
                for attrs in tests:
                    v=c.hits(root,{p},**attrs)
                    if len(v)==1:seen.add(k);self.tap(v[0]);return True
                return False
            if action('list',[{'content-desc':'List view'}]):continue
            drawer=any(n.get('resource-id','').endswith(('/roots_list','/roots_drawer','/roots_toolbar')) and c.visible(n) for n in root.iter('node'))
            if drawer and action('downloads',[{'text':'Downloads','resource-id':'android:id/title'},{'text':'Downloads'}]):continue
            if not drawer and action('open-roots',[{'content-desc':'Show roots'},{'content-desc':'Open navigation drawer'},{'content-desc':'Show navigation drawer'}]):continue
            time.sleep(.2)
        raise AssertionError('exact generated fixture not visible: '+name+' navigation='+str(seen))
    def image_result(self,target,known,mode,*,clock=time.monotonic):
        self.note_selected(target);end=clock()+45;visited=set();frames=[];expected='非私有图片' if mode=='rule' else '私有图片'
        try:
            while clock()<end:
                root=self.xml();panel,marks,sig=c.image_view(root,target);fresh=set(marks)-known.keys()
                frames.append({'command':self.seq,'viewport':c.bounds(panel),'signature':c.digest(repr(sig).encode()),'labels':marks,'scroll':False})
                c.need(all(known[k]==marks[k] for k in known.keys() & marks.keys()),'old block changed displayed privacy')
                if fresh:
                    c.need(len(fresh)==1,'ambiguous new image blocks');key=fresh.pop();c.need(marks[key]==expected,'new block displayed with wrong privacy')
                    self.save(mode+'-result',root);return key
                if panel.get('scrollable')=='true' and sig not in visited and len(visited)<6:
                    visited.add(sig);frames[-1]['scroll']=True;self.swipe(panel,1)
            raise AssertionError('no new image block after selector')
        finally:
            try:c.put(self.f/(mode+'-scan.json'),{'target':target,'prior':list(known),'budget':45,'gesture_limit':6,'frames':frames})
            except Exception as e:print('scan record unavailable: '+repr(e),file=sys.stderr)
    def snap(self,stage):
        self.stage='stop-and-copy-'+stage;d=self.f/stage;d.mkdir()
        if self.api==26:snapshot_stop26('adb','emulator-5554',c.APP,emit=lambda r:c.put(d/'stop.json',r))
        else:
            def keep(r):
                c.put(d/'stop.json',r)
            stop_verified('adb','emulator-5554',c.APP,emit=keep)
        c.stop_check(self.f,stage,self.api)
        names=self.sh('run-as',c.APP,'ls','databases').splitlines();(d/'directory.txt').write_text('\n'.join(names)+'\n');c.need(c.DB in names,'missing preview DB')
        transfers={'directory':self.seq}
        for n in c.DB_FILES:
            if n in names:
                (d/n).write_bytes(self.private(c.APP,'databases/'+n));transfers[n]=self.seq
        if stage in ('imports','failed-copy','media-saved','daily-draft','daily-ledger','saved','after'):
            c.put(d/'acquired.json',transfers);c.verify_snapshot(self.f,stage)
        return c.states(self.f,stage)
    def receiver_clean(self):
        # A fresh test APK may already have unrelated private files. Never delete or reuse any of our fixed receipt paths.
        self.sh('run-as',c.TEST,'mkdir','-p','files');ls=self.sh('run-as',c.TEST,'ls','files').splitlines();c.need(not set(ls)&set(handoff.KNOWN),'preexisting receive evidence')
    def note_selected(self,note):self.app(**{'content-desc':'note-selected-id','text':note})

def keep_failure(d,exc,trace):
    stage=d.stage;ctx=getattr(d,'copy_context',None);errors={}
    def keep(name,fn):
        try:fn()
        except Exception as e:errors[name]=str(e);print('secondary diagnostic '+name+': '+repr(e),file=sys.stderr)
    keep('first-failure',lambda:c.put(d.f/'first-failure.json',{'stage':stage,'error':str(exc),'trace':trace,'attempts':1,'copy':ctx}))
    if d.last is not None:keep('last-observed',lambda:d.save('last-observed',d.last))
    if stage=='picker-slip':keep('picker-stop-window',lambda:picker_fault.finish(d,exc))
    keep('screenshot',lambda:(d.f/'failure.png').write_bytes(d.cmd('exec-out','screencap','-p',timeout=10)))
    if stage=='picker-copy' and ctx and 'tap' in ctx:
        def diagnostic():
            post=d.snap('failed-copy');pre=c.read_copy_rows((d.f/'copy-before.rows').read_bytes());target=ctx['target']
            def relevant(data):return {**{k:data[k] for k in ('notes','media','revision')},'target':[q for q in data['blocks'] if q[0]==target],'others':[q for q in data['blocks'] if q[0]!=target]}
            c.put(d.f/'copy-comparison.json',{'scope':'diagnostic only, NOT Android acceptance','context':ctx,'before':relevant(pre),'after':relevant(post)})
        keep('stopped-copy-comparison',diagnostic)
    if errors:keep('diagnostic-errors',lambda:c.put(d.f/'diagnostic-errors.json',errors))

def capture_source_bytes(d,t,stage):
    # Only called inside the isolated, attested preview-emulator scenario. No user media is enumerated.
    c.need(stage in c.SOURCE_POINTS,'invalid original-file observation point');d.stage=stage
    for kind in ('slip','rule'):
        expected,path=c.source_reference(t,kind)
        # Only the two known fixture paths are allowed; retain original stdout, stderr and exit.
        raw=d.cmd(*c.original_read_args(expected,path),timeout=c.SOURCE_READ_BUDGET)
        c.need(raw==expected,'stored original bytes differ: '+stage+'/'+kind)

def observe_then_wait(d,checked_tile,expect,uid):
    d.tap(checked_tile)
    d.stage='independent-receiver'
    try:
        d.handoff_trace=handoff.Trace(d,Wire,uid,c.digest(expect))
        d.handoff_trace.start()
    except Exception as diag:print('secondary handoff observer start: '+repr(diag),file=sys.stderr)
    return d.cmd('shell','-n','-T','run-as '+c.TEST+' sh -c '+shlex.quote(_RECEIVER_WAIT),timeout=75)

def device(f,m,manifest,api):
    t=c.token(m,manifest,api);c.need(os.environ.get('GITHUB_ACTIONS')=='true' and os.environ['CANDIDATE']==m['identity']['sha'] and os.environ['TEST_API']==str(api),'CI preview only');f.mkdir();d=Wire(f,t,api);x=m['identity'];s={'identity':x,'manifest':manifest,'api':api,'nonce':t,'package':c.APP,'receiver':c.TEST};c.put(f/'scope.json',s)
    try:
        c.need(d.sh('getprop','ro.kernel.qemu')=='1' and d.sh('getprop','ro.hardware')=='ranchu' and d.sh('getprop','ro.build.version.sdk')==str(api) and d.sh('am','get-current-user')=='0','disposable primary emulator');
        transfers={};a=d.sh('run-as',c.APP,'id','-u');transfers['sender.uid']=d.seq;b=d.sh('run-as',c.TEST,'id','-u');transfers['receiver.uid']=d.seq;c.need(a.isdigit() and b.isdigit() and min(int(a),int(b))>=10000 and a!=b,'independent installed application UIDs');(f/'sender.uid').write_text(a+'\n');(f/'receiver.uid').write_text(b+'\n');d.receiver_clean();
        for kind,name in c.names(t).items():
            raw=c.png(c.rgba(t,kind));p=f/name;p.write_bytes(raw);remote='/sdcard/Download/'+name;d.sh('test','!','-e',remote);d.cmd('push',p,remote);c.need(d.cmd('exec-out','cat',remote)==raw,'staging readback');d.sh('am','broadcast','-a','android.intent.action.MEDIA_SCANNER_SCAN_FILE','-d','file://'+remote)
        d.stage='normal-note-setup';d.launch();d.press('活动');d.press('新建分类');d.field('分类名称','Group'+t[:8]);d.press('保存');d.press('添加活动',True);d.field('活动名称','Campaign'+t[:8]);d.press('保存');d.press('Campaign'+t[:8],True);d.press('笔记',True);sibling=d.add_note(1);d.press('加入文字');d.field('文字内容','Other'+t);d.press('保存');d.app(text='Other'+t,scroll=True);target=d.add_note(2);c.need(sibling!=target,'same title is not identity');d.snap('base')
        d.owner(target);root=d.photo('cancel');d.save('cancel-picker',root);d.sh('input','keyevent','KEYCODE_BACK');d.app('cancel-return',**{'content-desc':c.STATUS,'text':c.CANCEL});d.snap('cancel')
        d.owner(target);d.photo('retired');old=d.sh('pidof',c.APP);c.need(old.isascii() and old.isdecimal() and int(old)>1,'one live preview process');who=signal_target_identity(old,d.private(c.APP,'/proc/'+old+'/cmdline'),a,d.sh('run-as',c.APP,'cat','/proc/'+old+'/status'),c.APP);c.need(who['status']=='PASS','refuse to signal unknown owner');loss={'old':old,'identity':who};c.put(f/'loss.json',loss);d.sh('run-as',c.APP,'kill','-9',old)
        try:wait_old_absent(d.a,c.APP,old,loss)
        finally:c.put(f/'loss.json',loss)
        d.choose('retired','rule');d.app('retired-return',**{'content-desc':c.STATUS,'text':c.RETIRED});loss['new']=d.sh('pidof',c.APP);c.put(f/'loss.json',loss);d.snap('retired');d.owner(target)
        seen={};ctx=None
        for mode,kind in [('slip','slip'),('rule','rule'),('copy','rule')]:
            if mode=='rule':
                d.stage='rule-session';rule_pid=d.sh('pidof',c.APP);c.need(re.fullmatch('[1-9][0-9]*',rule_pid) and int(rule_pid)>1,'one preview process before rule');rule_probe=d.seq
            if mode=='copy':
                d.stage='before-copy';d.note_selected(target);d.save('copy-before-ui',d.last)
                ctx={'target':target,'sibling':sibling,'prior':list(seen),'nonce':t,'before_ui':d.seq,'rule_probe':rule_probe};d.copy_context=ctx
                raw=d.cmd(*c.COPY_ARG,data=c.COPY_SQL,timeout=15);(f/'copy-before.rows').write_bytes(raw);ctx['query']=d.seq;c.put(f/'copy-trace.json',ctx)
                pre=c.before_copy(f,t,target,list(seen))
                capture_source_bytes(d,t,'media-before-repeat')
            d.photo(mode);clicked=d.choose(mode,kind)
            if mode=='copy':ctx['tap']=clicked;c.put(f/'copy-trace.json',ctx)
            key=d.image_result(target,seen,mode);seen[key]='非私有图片' if mode=='rule' else '私有图片'
            if mode=='copy':
                ctx['observed']=d.seq;copy_pid=d.sh('pidof',c.APP);ctx['copy_probe']=d.seq;c.put(f/'copy-trace.json',ctx);c.need(copy_pid==rule_pid,'rule and repeat did not share a live preview process')
        data=d.snap('imports');c.copy_delta(pre,data,target,list(seen));bs=sorted((q for q in data['blocks'] if q[0]==target),key=lambda q:q[2]);d.owner(target)
        for i,q in enumerate(bs):
            d.stage='caption-'+str(i);d.tap(d.app(scroll=True,**{'content-desc':'note-image-edit-'+q[1]}));d.app(**{'content-desc':'image-private','checked':str(i!=1).lower()});d.field('image-caption',c.cap(t)[i]);d.press('保存');d.app(text=c.cap(t)[i],scroll=True)
        from r5_daily_resume import device as ordinary_resume
        collected=d.snap('media-saved');owner,=[n[1] for n in collected['notes'] if n[0]==target]
        ordinary_resume(d,m,manifest,target,owner)
        for i,q in enumerate(bs):
            d.app(scroll=True,**{'content-desc':'note-image-privacy-'+q[1],'text':'非私有图片' if i==1 else '私有图片'});d.app('reopen-'+str(i),scroll=True,text=c.cap(t)[i]);
        d.stage='ordinary-note-share';d.press('分享此笔记');attrs={'class':'android.widget.CheckedTextView','text':'1. 图片：'+c.cap(t)[1]};d.tap(d.app('blocks-empty',**attrs,checked='false'));d.app('blocks-checked',**attrs,checked='true');d.press('生成预览')
        d.markdown_preview()
        cons={'text':c.CONSENT,'class':'android.widget.CheckBox'}
        d.app('preview-unchecked',scroll=True,**cons,checked='false');d.press_preview_send(False)
        opt=d.app('preview-blocked',scroll=True,**cons,checked='false');d.receiver_clean();d.tap(opt)
        d.app('preview-checked',scroll=True,**cons,checked='true');d.press_preview_send(True)
        # Only the exact unique system-owned test tile is actionable. No direct Intent and no alternate recipient.
        d.stage='system-chooser';d.wait(c.SYSTEM,{'text':c.LABEL},'chooser-first');root=d.last;c.tile(root)
        found=d.sh('run-as',c.APP,'find','cache/approved-exports','-type','f','-name','PocketTodo-notes.zip').splitlines();c.need(len(found)==1 and re.fullmatch(r'cache/approved-exports/export-[A-Za-z0-9_-]{1,80}/PocketTodo-notes\.zip',found[0]),'one staged synthetic file');raw=d.private(c.APP,found[0]);transfers['sender.zip']=d.seq;(f/'sender.zip').write_bytes(raw);check=c.archive(raw,t);expect={'source':x['sha'],'run':x['run'],'run_attempt':x['attempt'],'api':api,'nonce':t,'sender':c.APP,'sender_uid':int(a),'receiver_uid':int(b),'mime':'application/zip','files':[{'name':'PocketTodo-notes.zip','bytes':len(raw),'sha256':c.digest(raw)}],'r5_photo':{'tree':x['tree'],'manifest':manifest,'doc_sha256':c.digest(c.doc(t)),'rgba_sha256':c.digest(c.rgba(t,'rule'))}};v=json.dumps(expect,sort_keys=True).encode();d.cmd('shell','-T','run-as '+c.TEST+' sh -c '+shlex.quote('umask 077; set -C; cat >files/expected.json'),data=v);c.need(d.private(c.TEST,'files/expected.json')==v,'receiver-private expectation readback');root2=d.xml();n2=c.tile_pair(root,root2);d.save('chooser-click',root2)
        marker=observe_then_wait(d,n2,v,int(b));transfers['receipt.complete']=d.seq;(f/'receipt.complete').write_bytes(marker);received=d.private(c.TEST,'files/receipt.json');transfers['receipt.json']=d.seq;(f/'receipt.json').write_bytes(received);c.need(c.digest(received).encode()==marker and json.loads(received).get('status')=='PASS','receiver rejected: '+received[:1000].decode(errors='replace'));(f/'received.zip').write_bytes(d.private(c.TEST,'files/r5-received.zip'));transfers['received.zip']=d.seq;c.put(f/'transfers.json',transfers)
        capture_source_bytes(d,t,'media-after-receipt');d.stage='post-share-readback';d.snap('after');return c.replay(f,m,manifest,api)
    except Exception as ex:
        try:keep_failure(d,ex,traceback.format_exc())
        except Exception as diag:print('secondary diagnostic failed: '+repr(diag),file=sys.stderr)
        raise
    finally:
        if getattr(d,'handoff_trace',None) is not None:
            try:d.handoff_trace.finish()
            except Exception as diag:print('secondary handoff observer finish: '+repr(diag),file=sys.stderr)

if __name__=='__main__':
    if sys.argv[1:]!=['prepare']:raise SystemExit('expected prepare')
    print(json.dumps(prepare(Path.cwd()),indent=2))

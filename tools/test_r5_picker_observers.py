"""Synthetic host controls for the R5 observer, never a device receipt."""
import contextlib, copy, io, json, shutil, sqlite3, tempfile, sys, subprocess
from pathlib import Path
from xml.etree import ElementTree as ET
import r5_photo_contract as c
import r5_photo_device as driver

IDS=['00000000-0000-4000-8000-%012d'%i for i in (1,2,3)]

def node(parent,owner,cls,box,**attrs):
    return ET.SubElement(parent,'node',{'package':owner,'class':'android.widget.'+cls,'bounds':box,'enabled':'true','clickable':'false',**attrs})

def image_frame(target,marks,thumb=None):
    root=ET.Element('hierarchy');a=c.APP;top=node(root,a,'FrameLayout','[0,0][320,640]');node(top,a,'TextView','[10,20][310,60]',text=target,**{'content-desc':'note-selected-id'})
    pane=node(top,a,'ScrollView','[18,394][302,578]',scrollable='true')
    for i,(key,text) in enumerate(marks):
        node(pane,a,'TextView',f'[28,{405+36*i}][140,{427+36*i}]',text=text,**{'content-desc':'note-image-privacy-'+key})
    if thumb:node(pane,a,'ImageView','[28,503][292,578]',**{'content-desc':'note-image-'+thumb})
    return root

def record(f,seq,stage,argv,raw,stdin=None):
    p=f/'commands'/f'{seq:04d}';p.parent.mkdir(exist_ok=True);p.with_suffix('.out').write_bytes(raw);p.with_suffix('.err').write_bytes(b'')
    c.put(p.with_suffix('.json'),dict(stage=stage,argv=['adb','-s','emulator-5554',*argv],exit=0,attempts=1,stdout=c.digest(raw),stderr=c.digest(b''),stdin_sha256=None if stdin is None else c.digest(stdin)))

def db_wire(dbfile):
    out=[]
    with contextlib.closing(sqlite3.connect(dbfile.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        for line in c.COPY_SQL.decode('ascii').splitlines():
            out.extend('|'.join(map(str,row)) for row in db.execute(line))
    return ('\n'.join(out)+'\n').encode('ascii')

def extend_fixture(f,t,api,ids,notes):
    target=notes[1]
    for mode in ('retired','slip','rule','copy'):shutil.copyfile(f/(mode+'-picker.xml'),f/(mode+'-picker-first.xml'))
    choices=('私有图片','非私有图片','私有图片')
    for i,mode in enumerate(('slip','rule','copy')):ET.ElementTree(image_frame(target,[(ids[i],choices[i])],ids[i])).write(f/(mode+'-result.xml'),encoding='utf-8')
    shutil.copyfile(f/'rule-result.xml',f/'copy-before-ui.xml')
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)/'test.db';shutil.copyfile(f/'imports'/c.DB,tmp)
        with contextlib.closing(sqlite3.connect(tmp)) as db:
            assert db.execute('DELETE FROM blocks WHERE note_id=? AND id=?',(target,ids[2])).rowcount==1
            assert db.execute('UPDATE revision SET value=value-1 WHERE id=1').rowcount==1;db.commit()
        raw=db_wire(tmp);(f/'copy-before.rows').write_bytes(raw)
    c.put(f/'copy-trace.json',dict(target=target,sibling=notes[0],prior=ids[:2],nonce=t,before_ui=20,query=21,tap=26,observed=28,rule_probe=19,copy_probe=29))
    for i,k,stage in [(20,'copy-before-ui','before-copy'),(24,'copy-picker-first','picker-copy'),(25,'copy-picker','picker-copy'),(28,'copy-result','picker-copy')]:
        path='/data/local/tmp/r5-'+t+'-'+str(i-1)+'.xml';record(f,i,stage,['exec-out','uiautomator dump '+path+' >/dev/null && cat '+path],(f/(k+'.xml')).read_bytes())
    for i,stage in [(19,'rule-session'),(29,'picker-copy')]:record(f,i,stage,['shell','-n','-T','pidof',c.APP],b'7123\n')
    record(f,21,'before-copy',c.COPY_ARG,raw,c.COPY_SQL)
    title=c.one(c.readxml(f,'copy-picker'),c.DOCS,text=c.names(t)['rule']);l,y,r,b=c.bounds(title);record(f,26,'picker-copy',['shell','-n','-T','input','tap',str((l+r)//2),str((y+b)//2)],b'')
    imports=f/'imports';c.put(imports/'acquired.json',{'directory':30,c.DB:31});record(f,30,'stop-and-copy-imports',['shell','-n','-T','run-as',c.APP,'ls','databases'],(imports/'directory.txt').read_bytes());record(f,31,'stop-and-copy-imports',['exec-out','run-as',c.APP,'cat','databases/'+c.DB],(imports/c.DB).read_bytes())

def grid():
    root=ET.Element('hierarchy');o='com.android.documentsui';top=node(root,o,'FrameLayout','[0,0][320,640]');area=node(top,o,'GridView','[0,140][320,640]',**{'resource-id':o+':id/dir_list','class':'android.support.v7.widget.RecyclerView'});row=node(area,o,'LinearLayout','[16,156][154,349]');wrapper=node(row,o,'RelativeLayout','[16,156][154,349]');thumb=node(wrapper,o,'FrameLayout','[16,156][154,294]',**{'resource-id':o+':id/thumbnail'});plate=node(wrapper,o,'RelativeLayout','[16,294][154,349]',**{'resource-id':o+':id/nameplate'});title=node(plate,o,'TextView','[66,302][142,324]',text='rule0123abcd.png',**{'resource-id':'android:id/title'})
    return root,top,area,row,thumb,plate,title

def companion_controls():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);source=root/'live';source.mkdir();path=source/c.DB
        def capture(stage):
            out=root/stage;out.mkdir();names=[n for n in c.DB_FILES if (source/n).is_file()];(out/'directory.txt').write_text('\n'.join(names)+'\n')
            for n in names:shutil.copyfile(source/n,out/n)
            return out,names
        with contextlib.closing(sqlite3.connect(path)) as db:
            assert db.execute('PRAGMA journal_mode=WAL').fetchone()==('wal',);db.execute('PRAGMA wal_autocheckpoint=0')
            for t in ('categories','activities','notes','blocks','media','ledger'):db.execute('CREATE TABLE '+t+'(id)')
            db.executescript('CREATE TABLE revision(id,value); INSERT INTO revision VALUES(1,5);');db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall();db.execute('UPDATE revision SET value=9');db.commit();dest,names=capture('wal')
            assert c.DB+'-wal' in names and c.DB+'-shm' in names
            assert sqlite_scalar(dest/c.DB)==5 and c.states(root,'wal')['revision']==[(1,9)]
            (dest/(c.DB+'-wal')).unlink()
            try:c.states(root,'wal')
            except AssertionError as exc:assert 'DB companion' in str(exc)
            else:raise AssertionError('missing WAL accepted')
        # Child leaves an actual hot rollback journal with flushed uncommitted pages.
        script='''import sqlite3,sys,os
x=sqlite3.connect(sys.argv[1]);assert x.execute('PRAGMA journal_mode=DELETE').fetchone()==('delete',);x.execute('PRAGMA cache_size=4');x.execute('CREATE TABLE pressure(k INTEGER PRIMARY KEY, pad BLOB)');x.executemany('INSERT INTO pressure VALUES(?,zeroblob(3000))',[(i,) for i in range(200)]);x.commit();x.execute('BEGIN IMMEDIATE');x.execute('UPDATE revision SET value=77');x.execute("UPDATE pressure SET pad=randomblob(3000)");os._exit(0)'''
        subprocess.run([sys.executable,'-c',script,str(path)],check=True,timeout=15)
        dest,names=capture('hot');journal=c.DB+'-journal';assert journal in names and (dest/journal).read_bytes()[:8]==bytes.fromhex('d9d505f920a163d7')
        hashes={n:c.digest((dest/n).read_bytes()) for n in names}
        assert sqlite_scalar(dest/c.DB)==77 and c.states(root,'hot')['revision']==[(1,9)]
        assert hashes=={n:c.digest((dest/n).read_bytes()) for n in names}
        return ['committed WAL value retrieved, missing WAL refused','uncommitted hot-journal change rolled back only on a copy']

def sqlite_scalar(p):
    with contextlib.closing(sqlite3.connect(p.resolve().as_uri()+'?immutable=1&mode=ro',uri=True)) as db:return db.execute('SELECT value FROM revision').fetchone()[0]

def preview_controls(passed,rejected,killed):
    # Synthetic dialog only. The simulated frame clock avoids real waits or ADB.
    from types import SimpleNamespace
    from unittest.mock import patch
    t='1'*32;a=c.APP;title='Markdown图片包预览';body='# Pocket Todo\n\n![Image](assets/image-1.png)\n\nRule'+t+'\n\n'
    def frame():
        r=ET.Element('hierarchy');box='[0,20][320,568]';top=node(r,a,'FrameLayout',box)
        def section(parent,rid):return node(parent,a,'LinearLayout',box,**{'resource-id':'android:id/'+rid})
        p=section(top,'parentPanel');h=section(p,'topPanel');label=node(h,a,'TextView','[20,40][300,80]',text=title,**{'resource-id':'android:id/alertTitle'})
        content=section(p,'customPanel');doc=node(content,a,'TextView','[20,90][300,250]',text=body);asset=node(content,a,'TextView','[20,255][300,290]',text='assets/image-1.png')
        return r,top,h,label,content,doc,asset
    def run(g):
        with tempfile.TemporaryDirectory() as td:
            w=driver.Wire(Path(td),t,26);w.now=0
            def next_frame():w.now+=21;w.last=g[0];return w.last
            def forbidden(*args,**kw):raise AssertionError('preview recognition must not tap or scroll')
            w.xml=next_frame;w.cmd=forbidden
            with patch.object(driver,'time',SimpleNamespace(monotonic=lambda:w.now,sleep=lambda delay:None)):w.markdown_preview()
            assert ET.tostring(c.readxml(Path(td),'markdown-preview-open'))==ET.tostring(g[0])
    good=frame();run(good);passed.append('exact owned Markdown ZIP preview with this selection')
    def reject(label,change,message):
        g=frame();change(g);assert ET.tostring(g[0])!=ET.tostring(good[0]),label
        try:run(g)
        except AssertionError as exc:assert message in str(exc),(label,str(exc))
        else:raise AssertionError('accepted '+label)
        rejected.append(label)
    reject('obsolete preview label',lambda g:g[3].set('text','Markdown预览'),'missing ')
    reject('PDF preview',lambda g:g[3].set('text','PDF预览'),'missing ')
    reject('document saver instead of note preview',lambda g:g[1].set('package','com.android.documentsui'),'not the foreground note preview')
    reject('valid title text only in body',lambda g:(g[2].remove(g[3]),g[4].append(g[3])),'outside dialog header')
    reject('unnamed view instead of dialog title',lambda g:g[3].set('resource-id',''),'missing ')
    reject('ambiguous dialog titles',lambda g:g[2].append(copy.deepcopy(g[3])),'ambiguous control')
    reject('rule from another run',lambda g:g[5].set('text',body.replace(t,'2'*32)),'expected one')
    reject('private caption in preview',lambda g:g[5].set('text',body+'Private'+t[:12]),'expected one')
    reject('missing selected image entry in preview',lambda g:g[6].set('text','assets/image-2.png'),'expected one')
    reject('body outside preview contents',lambda g:(g[4].remove(g[5]),g[1].append(g[5])),'expected one')
    # A title-only implementation would pass the positive, yet accept a stale note.
    def title_only(w):w.app(text=title);w.save('markdown-preview-open',w.last)
    with patch.object(driver.Wire,'markdown_preview',title_only):
        run(good);stale=frame();stale[5].set('text',body.replace(t,'2'*32));run(stale)
    killed.append('title alone accepts another run\'s rule')

    # Exercise the same entry point the device uses; only the final input is recorded here.
    def send_frame(text='发送 MARKDOWN 图片包',state='false'):
        r,top,head,title_node,body,*_=frame()
        cb=node(body,a,'CheckBox','[20,320][300,360]',text=c.CONSENT,checkable='true',clickable='true',checked=state)
        send=node(body,a,'Button','[20,370][300,420]',text=text,clickable='true')
        return r,top,title_node,body,cb,send
    def send(g,expected,taps):
        w=driver.Wire(None,t,26);now=[0];w.swipe=forbidden_swipe
        def xml():now[0]+=21;w.last=g[0];return w.last
        def sh(*args):
            assert args[:2]==('input','tap') and len(args)==4,'unexpected test input';taps.append(args[2:])
        w.xml=xml;w.sh=sh
        with patch.object(driver,'time',SimpleNamespace(monotonic=lambda:now[0],sleep=lambda _:None)):
            w.press_preview_send(expected)
    def forbidden_swipe(*args):raise AssertionError('synthetic fixed frame has no scrollable area')
    for label in ('发送 Markdown 图片包','发送 MARKDOWN 图片包'):
        for expected in (False,True):
            g=send_frame(label,str(expected).lower());before=ET.tostring(g[0]);taps=[];send(g,expected,taps)
            assert taps==[('160','395')] and ET.tostring(g[0])==before
            passed.append('exact send button '+label+' checked='+str(expected))
    def refuse(label,change,message,expected=False):
        g=send_frame();before=ET.tostring(g[0]);change(g);assert ET.tostring(g[0])!=before; taps=[]
        try:send(g,expected,taps)
        except AssertionError as exc:assert message in str(exc),(label,str(exc))
        else:raise AssertionError('accepted '+label)
        assert not taps,label;rejected.append(label)
    refuse('generic partial send text',lambda g:g[5].set('text','发送'),'missing ')
    refuse('unobserved mixed-case label',lambda g:g[5].set('text','发送 MarkDown 图片包'),'missing ')
    refuse('PDF send action',lambda g:g[5].set('text','发送 PDF'),'missing ')
    refuse('same label in plain text',lambda g:g[5].set('class','android.widget.TextView'),'not the preview send button')
    refuse('same label in dialog footer',lambda g:(g[3].remove(g[5]),g[1].append(g[5])),'not the preview send button')
    refuse('nonclickable send',lambda g:g[5].set('clickable','false'),'not the preview send button')
    refuse('disabled send',lambda g:g[5].set('enabled','false'),'missing ')
    refuse('hidden send',lambda g:g[5].set('visible-to-user','false'),'missing ')
    refuse('send outside visible panel',lambda g:g[5].set('bounds','[2,570][300,610]'),'not the preview send button')
    refuse('duplicate send label variants',lambda g:(g[3].append(copy.deepcopy(g[5])),g[3][-1].set('text','发送 Markdown 图片包')),'ambiguous Markdown send label')
    refuse('foreign send control',lambda g:g[5].set('package','other.app'),'not the preview send button')
    refuse('send over wrong foreground window',lambda g:g[1].set('package','android'),'not the foreground note preview')
    refuse('send on other preview format',lambda g:g[2].set('text','PDF预览'),'expected one')
    refuse('no visible consent',lambda g:g[3].remove(g[4]),'missing ')
    refuse('ambiguous consent',lambda g:g[3].append(copy.deepcopy(g[4])),'ambiguous preview consent')
    refuse('unchecked test unexpectedly preapproved',lambda g:g[4].set('checked','true'),'unexpected preview consent state')
    refuse('non-checkable consent',lambda g:g[4].set('checkable','false'),'unexpected preview consent state')
    taps=[]
    try:send(send_frame(),True,taps)
    except AssertionError as exc:assert 'unexpected preview consent state' in str(exc)
    else:raise AssertionError('final send accepted without checked consent')
    assert not taps;rejected.append('final send without explicit consent')
    # A text-only fix accepts the genuine sample AND the tempting non-button.
    def text_only(w,checked):w.press('发送 MARKDOWN 图片包',True)
    with patch.object(driver.Wire,'press_preview_send',text_only):
        g=send_frame();taps=[];send(g,False,taps);assert taps==[('160','395')]
        g[5].set('class','android.widget.TextView');taps=[];send(g,False,taps);assert taps==[('160','395')]
    killed.append('uppercase text alone clicks a non-button')

def chooser_controls(passed,rejected,killed):
    # Synthetic item boundaries derived from the Android 14 first-stop trace; never a device receipt.
    owner='com.android.intentresolver'; mk=lambda p,cls,box,**kw:node(p,owner,cls,box,**kw)
    def frame():
        root=ET.Element('hierarchy');top=mk(root,'FrameLayout','[0,0][320,640]');grid=mk(top,'GridView','[0,285][320,640]',**{'resource-id':'android:id/resolver_list'});band=mk(grid,'LinearLayout','[0,523][320,640]')
        def cell(x,primary,secondary):
            row=mk(band,'LinearLayout',f'[{x},523][{x+64},640]',clickable='true',**{'resource-id':'android:id/item'})
            def leaf(cls,rid,y,b,text):return mk(row,cls,f'[{x+4},{y}][{x+60},{b}]',text=text,**{'resource-id':'android:id/'+rid})
            return row,leaf('ImageView','icon',533,589,''),leaf('TextView','text1',596,613,primary),leaf('TextView','text2',613,630,secondary)
        sibling=cell(192,'Other App','Other Action');row,icon,primary,label=cell(256,c.TEST,c.LABEL)
        return root,top,grid,band,sibling,row,icon,primary,label
    def tap(select,first,second,log):
        w=driver.Wire(None,'0'*32,34);w.sh=lambda *args:log.append(args);w.tap(select(first,second))
    good=frame()[0];args=[('input','tap','288','561')];out=[];tap(c.tile_pair,good,copy.deepcopy(good),out);assert out==args;passed.append('exact two-line Android resolver item in two frames')
    shifted=frame()
    for el in shifted[0].iter('node'):
        l,t,r,b=c.bounds(el);el.set('bounds',f'[{l+17},{t+31}][{r+17},{b+31}]')
    out=[];tap(c.tile_pair,shifted[0],copy.deepcopy(shifted[0]),out)
    assert out==[('input','tap','305','592')];passed.append('receiver icon center follows shifted verified item')
    def negative(name,change,reason):
        f=frame();change(f);assert ET.tostring(good)!=ET.tostring(f[0]),name;issued=[]
        try:tap(c.tile_pair,good,f[0],issued)
        except AssertionError as e:assert reason in str(e),(name,str(e))
        else:raise AssertionError('unexpected chooser tap: '+name)
        assert not issued;rejected.append(name)
    negative('adjacent package and matching receiver label',lambda f:(f[4][2].set('text',c.TEST),f[7].set('text','other.app')),'two-line receiver identity')
    negative('same display name from another package',lambda f:f[7].set('text',c.APP),'two-line receiver identity')
    negative('partial package suffix',lambda f:f[7].set('text',c.TEST+'.extra'),'two-line receiver identity')
    negative('duplicate receiver label in adjacent item',lambda f:f[4][3].set('text',c.LABEL),'expected one')
    negative('missing package leaf',lambda f:f[5].remove(f[7]),'two-line receiver identity')
    negative('wrong package text resource',lambda f:f[7].set('resource-id','android:id/title'),'two-line receiver identity')
    negative('misplaced receiver label resource',lambda f:f[8].set('resource-id','android:id/text1'),'two-line receiver identity')
    negative('receiver package is itself another action',lambda f:f[7].set('clickable','true'),'unsafe receiver components')
    negative('foreign package leaf owner',lambda f:f[7].set('package','foreign.app'),'unsafe receiver components')
    negative('hidden identity line',lambda f:f[7].set('visible-to-user','false'),'unsafe receiver components')
    negative('foreign receiver grid owner',lambda f:f[2].set('package','foreign.app'),'unowned or clipped receiver path')
    negative('wrong grid resource',lambda f:f[2].set('resource-id','android:id/other'),'expected one')
    negative('whole-row hit target',lambda f:f[5].set('bounds',f[3].get('bounds')),'receiver outside resolver grid')
    negative('item cannot receive a tap',lambda f:f[5].set('clickable','false'),'wrong resolver item')
    negative('unexpected extra item control',lambda f:mk(f[5],'Button','[260,531][300,555]',text='Other action',clickable='true'),'two-line receiver identity')
    negative('foreign description in package cell',lambda f:f[7].set('content-desc','other action'),'unsafe receiver components')
    negative('adjacent tile covers the label center',lambda f:f[4][0].set('bounds','[192,523][310,640]'),'overlapping receiver target')
    negative('disabled overlay covers tap',lambda f:mk(f[1],'FrameLayout','[258,603][319,635]',enabled='false'),'overlapping receiver target')
    negative('overlay covers icon but leaves label clear',lambda f:mk(f[1],'FrameLayout','[278,550][301,573]',enabled='false'),'overlapping receiver target')
    negative('grid ancestor clips icon but leaves label visible',lambda f:f[1].set('bounds','[0,550][320,640]'),'clipped receiver tap area')
    negative('icon moved between otherwise identical frames',lambda f:f[6].set('bounds','[264,533][316,589]'),'unstable chooser target')
    negative('receiver item moved while label did not',lambda f:f[5].set('bounds','[258,523][320,640]'),'unstable chooser target')
    negative('test component moved to a different foreground',lambda f:f[1].set('package',c.APP),'not a system chooser')
    # A permissive screen-wide matcher passes the positive but joins two different cells.
    def unsafe(first,second):
        c.one(second,{owner},text=c.TEST);label=c.one(second,{owner},text=c.LABEL)
        parents={ch:par for par in second.iter('node') for ch in par}
        return c.one(parents[label],{owner},**{'resource-id':'android:id/icon'})
    bad=frame();bad[4][2].set('text',c.TEST);bad[7].set('text','other.app');assert ET.tostring(bad[0])!=ET.tostring(good)
    for test in (good,bad[0]):
        out=[];tap(unsafe,good,test,out);assert out==args
    killed.append('screen-wide package/label pairing accepts neighbouring receiver')
    out=[];tap(lambda first,last:c.one(last,{owner},text=c.LABEL),good,copy.deepcopy(good),out)
    assert out==[('input','tap','288','621')] and out!=args;killed.append('bottom caption does not equal verified icon center')
    moved=frame();moved[5].set('bounds','[258,523][320,640]');assert c.bounds(c.tile(good))==c.bounds(c.tile(moved[0])) and ET.tostring(good)!=ET.tostring(moved[0]);out=[];tap(lambda first,last:c.tile(last),good,moved[0],out);assert out==args
    killed.append('label-only bounds miss a changed chooser item')

def controls():
    passed=[];rejected=[];killed=[];name='rule0123abcd.png'
    preview_controls(passed,rejected,killed);chooser_controls(passed,rejected,killed)
    def reject(label,match,fn):
        try:fn()
        except (AssertionError,FileNotFoundError) as exc:
            if match not in str(exc):raise AssertionError(label+': wrong failure: '+str(exc)) from exc
        else:raise AssertionError('accepted '+label)
        rejected.append(label)
    x=grid()[0];assert c.bounds(c.document_pair(x,copy.deepcopy(x),name))==(66,302,142,324);passed.append('non-clickable API26 grid')
    def bad_grid(label,change,why):
        g=grid();change(g);assert ET.tostring(g[0])!=ET.tostring(x),label;reject(label,why,lambda:c.document_pair(x,g[0],name))
    bad_grid('absent title resource',lambda g:g[6].set('resource-id','android:id/search_src_text'),'expected one')
    bad_grid('foreign ancestor',lambda g:g[5].set('package','foreign.app'),'owned visible row')
    bad_grid('generic RecyclerView',lambda g:g[2].set('resource-id','other:id/dir_list'),'expected one')
    bad_grid('missing thumbnail',lambda g:g[4].set('resource-id','none'),'unrecognized grid tile')
    bad_grid('wrong nameplate',lambda g:g[5].set('resource-id','wrong'),'unrecognized grid tile')
    bad_grid('misplaced title',lambda g:g[6].set('bounds','[100,210][120,241]'),'owned visible row')
    bad_grid('whole-list hit target',lambda g:g[3].set('bounds',g[2].get('bounds')),'whole list')
    bad_grid('moved title',lambda g:g[6].set('bounds','[67,302][142,324]'),'moving picker target')
    bad_grid('repositioned tile with same title center',lambda g:g[3].set('bounds','[15,155][155,350]'),'moving picker target')
    bad_grid('second name in toolbar',lambda g:node(g[1],g[1].get('package'),'TextView','[30,30][140,60]',text=name),'ambiguous document text')
    bad_grid('wrong filename',lambda g:g[6].set('text','slip0123abcd.png'),'expected one')
    bad_grid('duplicate file entry',lambda g:g[2].append(copy.deepcopy(g[3])),'expected one')
    bad_grid('disabled row',lambda g:g[3].set('enabled','false'),'owned visible row')
    bad_grid('partially hidden title',lambda g:g[6].set('visible-to-user','false'),'expected one')
    bad_grid('nonclickable overlay',lambda g:node(g[1],g[1].get('package'),'FrameLayout','[60,300][150,330]',enabled='false'),'overlapping file target')
    bad_grid('file title outside list',lambda g:(g[5].remove(g[6]),g[1].append(g[6])),'outside its row')
    # Use the device's real search loop. A duplicate signature, a wrong UI owner or reading only
    # thumbnail IDs must never be sufficient; all frames below are host-controlled, not device evidence.
    target='22222222-2222-4222-8222-222222222222';a,b,z=IDS;known={a:'私有图片',b:'非私有图片'}
    series=[image_frame(target,[(a,known[a])]),image_frame(target,[],a),image_frame(target,[(b,known[b])]),image_frame(target,[],b),image_frame(target,[(z,'私有图片')])]
    class Scan(driver.Wire):
        def __init__(self,f,frames):super().__init__(f,'0'*32,34);self.frames=frames;self.scrolls=0
        def xml(self):self.seq+=1;self.last=self.frames[min(self.scrolls,len(self.frames)-1)];return self.last
        def note_selected(self,n):assert n==target
        def swipe(self,p,d):assert d==1 and c.bounds(p)==(18,394,302,578);self.scrolls+=1
        def tap(self,*args):raise AssertionError('scan attempted an extra click')
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        def run(frames):
            w=Scan(d,frames);record=w.image_result(target,known,'copy',clock=lambda:w.seq*2);return record,w.scrolls
        assert run(series)==(z,4);passed.append('fourth scroll distinguishes two thumbnail-only screens')
        reject('no copy after repeated unchanged frames','no new image block',lambda:run(series[:-1]));log=c.load(d/'copy-scan.json');assert sum(v['scroll'] for v in log['frames'])==4 and len(log['frames'])>=5
        reject('no unbounded swipes','no new image block',lambda:run([image_frame(target,[],str(i)) for i in range(7)]+series[-1:]));assert sum(v['scroll'] for v in c.load(d/'copy-scan.json')['frames'])==6
        reject('wrong note despite matching title','wrong selected note owner',lambda:run([image_frame(a,[(z,'私有图片')])]))
        reject('inherited public flag','wrong privacy',lambda:run([image_frame(target,[(z,'非私有图片')])]))
        reject('old block becomes private','old block changed',lambda:run([image_frame(target,[(b,'私有图片'),(z,'私有图片')])]))
        reject('two fresh blocks','ambiguous new image',lambda:run([image_frame(target,[(z,'私有图片'),('cccccccc-cccc-4ccc-8ccc-cccccccccccc','私有图片')])]))
        reject('duplicate marker','duplicate privacy label',lambda:run([image_frame(target,[(z,'私有图片'),(z,'私有图片')])]))
        mis=image_frame(target,[(z,'私有图片')]);pane=next(n for n in mis.iter('node') if n.get('class')=='android.widget.ScrollView');ch=pane[0];pane.remove(ch);mis[0].append(ch)
        reject('label outside note viewport','out-of-viewport',lambda:run([mis]));
        from unittest.mock import patch
        original=c.image_view
        def old_key(root,owner):
            panel,marks,_=original(root,owner);return panel,marks,tuple((n.get('content-desc'),n.get('bounds')) for n in panel.iter('node') if n.get('content-desc','').startswith('note-image-privacy-'))
        assert run([series[0],series[-1]])==(z,1)
        with patch.object(c,'image_view',old_key):
            assert run([series[0],series[-1]])==(z,1)
            reject('privacy-label-only progress mutation','no new image block',lambda:run(series));killed.append('old label-only progress key')
        # Diagnostic errors stay secondary and never turn the scan into an accepted result.
        w=Scan(d,series);w.stage='picker-copy';w.copy_context={'tap':8,'target':target};w.xml();calls=[]
        def denied(stage):calls.append(stage);raise OSError('snapshot unavailable')
        w.snap=denied;w.cmd=lambda *a,**k:b'synthetic screenshot';err=io.StringIO()
        with contextlib.redirect_stderr(err):driver.keep_failure(w,AssertionError('first picker failure'),'frozen test trace')
        assert calls==['failed-copy'] and c.load(d/'first-failure.json')['error']=='first picker failure' and c.load(d/'diagnostic-errors.json')=={'stopped-copy-comparison':'snapshot unavailable'} and 'secondary' in err.getvalue() and not (d/'received.zip').exists();passed.append('diagnostic failure cannot replace the first error')
    with tempfile.TemporaryDirectory() as td:
        from unittest.mock import patch
        class Picker(driver.Wire):
            def __init__(self,frame):super().__init__(Path(td),'0123abcd'+'0'*24,26);self.roots=iter([frame,copy.deepcopy(frame)]);self.taps=[]
            def xml(self):self.seq+=1;return next(self.roots)
            def tap(self,n):self.taps.append(c.bounds(n))
        def pick(frame):
            w=Picker(frame);w.choose('retired','rule');return w.taps
        fake=grid();fake[6].set('resource-id','android:id/search_src_text')
        def contract():
            assert pick(x)==[(66,302,142,324)]
            try:pick(fake[0])
            except AssertionError as exc:assert 'expected one' in str(exc)
            else:raise AssertionError('action issued on a non-file title')
        contract()
        def by_name(first,second,name):return c.one(second,c.DOCS,text=name)
        with patch.object(c,'document_pair',by_name):
            assert pick(x)==[(66,302,142,324)];reject('text-only picker mutation','action issued on a non-file title',contract);killed.append('text-only file picker')
    passed.extend(companion_controls())
    hp,hr=handoff_controls();passed.extend(hp);rejected.extend(hr)
    fp,fr=files_stop_controls();passed.extend(fp);rejected.extend(fr)
    return {'synthetic_observer_positives':passed,'synthetic_observer_refusals':rejected,'witnessed_code_mutations':killed}


def files_stop_controls():
    """Host doubles only. A useful crash stack is never proof of a successful picker."""
    import os
    from types import SimpleNamespace
    from unittest.mock import patch
    import r5_picker_fault as fault
    pos=[];neg=[];owner='com.android.documentsui';site='at com.android.documentsui.Files.run(Files.java:32)'
    prefix=b'1796213933.123  5100  5100 E AndroidRuntime: ';banner=b'--------- beginning of crash\n'
    def row(s):return prefix+s.encode()+b'\n'
    def fatal(who=owner):return b''.join(map(row,('FATAL EXCEPTION: main','Process: '+who+', PID: 5100','java.lang.IllegalStateException: PRIVATE_MESSAGE',site)))
    raw=fatal();foreign=fatal(c.APP);candidate=fault.compare(banner+foreign,banner+foreign+raw,owner)
    def field(v):return dict(attempts=1,exit=0,timed_out=False,stderr_bytes=0,value=v)
    pid=field('5100');lo=field('1796213931');hi=field('1796213935');good=fault.attribute(candidate,pid,lo,hi)
    assert candidate['observation']=='same_package_candidate_only' and 'stack' not in candidate and good['observation']=='known_picker_pid_java_stack_after_tap' and good['causal_link']=='not established' and good['stack']['exception_types']==['java.lang.IllegalStateException'] and good['stack']['frames']==[site[3:]] and 'PRIVATE_MESSAGE' not in json.dumps(good);pos.append('single matching PID, conservative device-clock window and sanitized class/frame')
    for label,who,start,stop in [('another PID',field('8200'),lo,hi),('missing PID',None,lo,hi),('delayed historical row',pid,field('1796213988'),field('1796213998')),('within ambiguous tap second',pid,field('1796213933'),hi),('future fatal',pid,lo,field('1796213932')),('clock jumps forward',pid,lo,field('1796214000')),('clock moved backwards',pid,hi,lo),('unreadable post-tap time',pid,None,hi),('failed PID probe',dict(pid,exit=1),lo,hi)]:
        result=fault.attribute(candidate,who,start,stop);assert result['observation']=='same_package_candidate_only' and 'stack' not in result and result['causal_link']=='not established',label;neg.append('never attributes '+label)
    for label,before,after in [('unchanged prior Files crash',raw,raw),('other app',b'',foreign),('rotated buffer',foreign,raw),('partial header',b'',raw.split(row('java.lang.IllegalStateException: PRIVATE_MESSAGE'))[0]),('wrong PID',b'',raw.replace(b'PID: 5100',b'PID: 5200')),('different thread for header',b'',raw.replace(prefix+b'Process:',prefix.replace(b'5100 E',b'5200 E')+b'Process:')),('two matching fatals',b'',raw+raw),('missing baseline',None,raw),('read error after',b'',None),('unsupported format',b'',b'not a log\n'),('at tail limit',b'',row('noise')*156+raw)]:
        assert (before,after)!=(banner+foreign,banner+foreign+raw);v=fault.compare(before,after,owner);assert 'candidate' not in v and 'stack' not in v and v['observation']!='same_package_candidate_only',label;neg.append('Files diagnostic refuses '+label)
    with tempfile.TemporaryDirectory() as td:
        f=Path(td);m={'identity':{'sha':'a'*40,'tree':'b'*40,'run':'1010','attempt':'1'}};manifest='c'*64;t=c.token(m,manifest,26);scope=dict(identity=m['identity'],manifest=manifest,api=26,nonce=t,package=c.APP,receiver=c.TEST);c.put(f/'scope.json',scope)
        prior=ET.Element('hierarchy');node(prior,owner,'FrameLayout','[0,0][320,640]');ET.ElementTree(prior).write(f/'retired-picker.xml');box='[12,12][308,400]';r=ET.Element('hierarchy');top=node(r,'android','FrameLayout','[0,0][320,640]');panel=node(top,'android','LinearLayout',box,**{'resource-id':'android:id/parentPanel'});header=node(panel,'android','LinearLayout',box,**{'resource-id':'android:id/topPanel'});title=node(header,'android','TextView','[20,40][300,70]',text='Files has stopped',**{'resource-id':'android:id/alertTitle'});restart=node(panel,'android','Button','[20,300][300,380]',**{'resource-id':'android:id/aerr_restart','clickable':'true'});assert fault.stopped_frame(r)
        for entity,k,v in [(top,'package',c.APP),(title,'text','Pocket Todo has stopped'),(restart,'resource-id','android:id/button1')]:
            old=entity.get(k);assert old!=v;entity.set(k,v);assert not fault.stopped_frame(r);entity.set(k,old);neg.append('Files observer rejects foreign dialog '+k)
        meta=dict(exit=0,attempts=1,budget_seconds=3);calls=[]
        def read():calls.append(1);assert len(calls)<=2;return meta, banner if len(calls)==1 else banner+raw
        d=driver.Wire(f,t,26);d.stage='picker-slip';d.seq=149;d.last=r
        env=dict(GITHUB_ACTIONS='true',GITHUB_REPOSITORY='supercubegame/todo-pocket-android',GITHUB_JOB='device',GITHUB_RUN_ID='1010',GITHUB_RUN_ATTEMPT='1',TEST_API='26',CANDIDATE='a'*40,MANIFEST=manifest)
        field_calls=[]
        def readfield(which,pkg=None):
            field_calls.append((which,pkg,d.seq));assert (which,pkg) in [('pid',owner),('epoch',None)];return [pid,lo,hi][len(field_calls)-1]
        with patch.dict(os.environ,env),patch.object(fault,'sample',side_effect=read),patch.object(fault,'field',side_effect=readfield):
            for k,v in [('GITHUB_JOB','host'),('GITHUB_RUN_ATTEMPT','2'),('GITHUB_ACTIONS','false'),('MANIFEST','d'*64)]:
                with patch.dict(os.environ,{k:v}):assert fault.arm(d) is None and not calls
                neg.append('Files baseline rejects wrong '+k)
            d.api=34;assert fault.arm(d) is None and not calls;d.api=26;neg.append('no Android 14 diagnostic read')
            d.picker_fault_window=fault.arm(d);assert len(calls)==1 and d.picker_fault_window['tap_command'] is None;d.seq=150;fault.mark_tapped(d);assert d.picker_fault_window['tap_command']==150;d.seq=176
            record(f,150,'picker-slip',['shell','-n','-T','input','tap','75','456'],b'');err=AssertionError('system document picker did not open');c.put(f/'first-failure.json',{'error':str(err),'stage':'picker-slip'});d.save('last-observed',r)
            fault.finish(d,AssertionError('unrelated'));d.stage='picker-rule';fault.finish(d,err);d.stage='picker-slip';d.last=prior;fault.finish(d,err);d.last=r;assert len(calls)==1 and not (f/'picker-fault.json').exists();neg.append('unrelated failure, stage or valid picker never samples postmortem')
            fault.finish(d,err);v=c.load(f/'picker-fault.json');assert len(calls)==2 and field_calls==[('pid',owner,149),('epoch',None,150),('epoch',None,176)] and v['run_scope']==scope and v['observation']==good['observation'] and v['last_ui_command']==176 and v['tap_command']==150 and v['primary_sha256']==c.digest((f/'first-failure.json').read_bytes()) and 'PRIVATE_MESSAGE' not in json.dumps(v);pos.append('two bounded reads bracket the single observed tap and bind the primary failure')
        # A supplementary read error must not replace the first failure or suppress its screenshot.
        with patch.object(fault,'sample',side_effect=OSError('reader unavailable')),contextlib.redirect_stderr(io.StringIO()):
            (f/'picker-fault.json').unlink();d.cmd=lambda *a,**kw:b'fixture screenshot';driver.keep_failure(d,err,'original traceback')
        assert c.load(f/'first-failure.json')['error']==str(err) and (f/'failure.png').read_bytes()==b'fixture screenshot' and 'picker-stop-window' in c.load(f/'diagnostic-errors.json') and not (f/'picker-fault.json').exists();neg.append('side read failure never cancels primary error or screenshot')
    for label,rc,stdout,stderr,expired in [('clean',0,banner,b'',False),('stderr',0,b'',b'warn',False),('rc7',7,b'',b'',False),('too large',0,b'x'*(fault.BYTE_LIMIT+1),b'',False),('timeout',None,b'',b'',True)]:
        def proc(argv,**kw):
            assert argv==fault.ARGV and kw['stdin']==subprocess.DEVNULL and kw['timeout']==3;kw['stdout'].write(stdout);kw['stderr'].write(stderr)
            if expired:raise subprocess.TimeoutExpired(argv,3)
            return SimpleNamespace(returncode=rc)
        with patch.object(fault.subprocess,'run',side_effect=proc) as spy:receipt,data=fault.sample()
        assert spy.call_count==1 and receipt['exit']==rc and receipt['timed_out']==expired and receipt['attempts']==1 and receipt['stdout_bytes']==len(stdout) and (data==banner if label=='clean' else data is None)
        (pos if label=='clean' else neg).append('Files one-shot reader: '+label)
    for label,key,pkg,stdout,rc,wanted in [('unique pid','pid',owner,b'5100\n',0,'5100'),('epoch seconds','epoch',None,b'1796213933\n',0,'1796213933'),('multiple pids','pid',owner,b'5100 5144\n',0,None),('failed clock','epoch',None,b'1796213933\n',1,None),('unsupported clock','epoch',None,b'1796213933.%N\n',0,None)]:
        with patch.object(fault.subprocess,'run',return_value=SimpleNamespace(stdout=stdout,stderr=b'',returncode=rc)) as spy:v=fault.field(key,pkg)
        assert spy.call_count==1 and v['value']==wanted and v['attempts']==1 and v['exit']==rc and v['budget_seconds']==2 and v['stdout_sha256']==c.digest(stdout) and spy.call_args.args[0]==fault.ARGV[:3]+('shell','-n','-T')+(('pidof',owner) if key=='pid' else ('date','+%s'));(pos if wanted else neg).append('Files bound field: '+label)
    return pos,neg

def handoff_controls():
    """Real Java marker bytes and independent host doubles. Never a device receipt."""
    import shlex
    from types import SimpleNamespace
    from unittest.mock import patch
    import r5_receiver_trace as trace
    from verify_paged_exports import _RECEIVER_WAIT
    passed=[];rejected=[];nonce='b'*32;uid=10193;expected=b'current synthetic expectation';sha=c.digest(expected)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);src=driver.inputs()[driver.JAVA_PATH].decode();rawhash=src[src.index('private static String hex('):src.index('/** Decode ordinary')]
        assert src.count(trace.HELPER)==1 and src.count('r5Enter(getFilesDir().toPath(),Process.myUid());')==1
        start=src.index(trace.ON_CREATE);assert start<src.index('r5Enter(getFilesDir().toPath()',start)<src.index('final Intent received=getIntent()',start)<src.index('new Thread(',start)
        j=root/'EntryHost.java';j.write_text('import java.io.*;import java.nio.file.*;import java.nio.charset.StandardCharsets;import java.security.*;import java.util.*;class EntryHost{'+rawhash+trace.HELPER+'''
 public static void main(String[] a)throws Exception{
  Path root=Path.of(a[0]),e=root.resolve("expected.json"),m=root.resolve("r5-entry.txt");
  r5Enter(root,10193); if(Files.exists(m))throw new AssertionError("absent expectation");
  Files.write(e,new byte[0]);r5Enter(root,10193);if(Files.exists(m))throw new AssertionError("empty input");
  Files.write(e,new byte[65536]);r5Enter(root,10193);if(Files.exists(m))throw new AssertionError("oversized input");
  Files.writeString(e,"current synthetic expectation");r5Enter(root,9999);if(Files.exists(m))throw new AssertionError("low UID");
  r5Enter(root,10193);byte[] first=Files.readAllBytes(m);Files.writeString(e,"other attempt");
  try{r5Enter(root,10193);throw new AssertionError("overwrote first entry");}catch(FileAlreadyExistsException good){}
  if(!Arrays.equals(first,Files.readAllBytes(m)))throw new AssertionError("changed first entry");
 }}''');subprocess.run(['java',str(j),str(root)],check=True,capture_output=True,timeout=40)
        raw=(root/trace.ENTRY).read_bytes();assert raw==f'R5_ENTRY_V1 {uid} {sha}\n'.encode() and trace.entry_state([trace.ENTRY],raw,uid,sha)=='entered-this-share' and not (root/'receipt.complete').exists() and not (root/'receipt.json').exists();passed.extend(['real exclusive Java entry binds expected bytes and receiver UID','entry hook precedes receiver worker but does not publish a receipt'])
        for label,names,b,u,h in [('no entry',["expected.json"],None,uid,sha),('wrong receiver UID',[trace.ENTRY],raw,uid+1,sha),('previous expectation',[trace.ENTRY],raw,uid,c.digest(b'other')),('partial entry',[trace.ENTRY],raw[:-1],uid,sha),('empty directory',[],None,uid,sha)]:
            assert trace.entry_state(names,b,u,h)==('not-observed' if trace.ENTRY not in names else 'unbound-marker');rejected.append(label+' not positive lifecycle evidence')
        class Commands:
            def __init__(self,folder,t,api):self.f=folder;assert t==nonce and api in (26,34)
            def cmd(self,*args,timeout):
                if self.f.name=='window':
                    k='/data/local/tmp/r5-post-choice-'+nonce+'.xml';assert args==('exec-out','uiautomator dump '+k+' >/dev/null && cat '+k) and timeout==8;return ('<hierarchy><node package="'+c.APP+'"/></hierarchy>').encode()
                if args==('shell','-n','-T','run-as',c.TEST,'ls','files'):
                    assert timeout==5
                    if self.f.parent.parent.name=='denied':raise OSError('fixture could not list receiver files')
                    return (trace.ENTRY+'\nexpected.json\n').encode()
                assert args==('exec-out','run-as',c.TEST,'cat','files/'+trace.ENTRY) and timeout==5;return raw
        def run(api,label):
            d=SimpleNamespace(f=root/label,t=nonce,api=api,seq=330);tr=trace.Trace(d,Commands,uid,sha);tr.start();tr.finish();assert d.seq==330;return tr,c.load(tr.f/'summary.json')
        tr,z=run(34,'window');assert z['entry']=='entered-this-share' and z['target_tap_command']==330 and z['window_observer']=='see-window.json' and c.load(tr.f/'window.json')['window']=='sender';passed.append('post-tap sender window coexists with real entry, neither means ZIP receipt')
        tr,z=run(26,'singleline');assert z['entry']=='entered-this-share' and z['window_observer']=='not-requested' and not (tr.f/'window').exists();passed.append('Android 8 has no supplementary UI command')
        tr,z=run(34,'denied');assert z['entry']=='unavailable' and 'fixture could not list' in z['error'];rejected.append('receiver directory read failure not an empty directory')
        fake=SimpleNamespace(sh=lambda *a:trace.ENTRY if a[-2:]==('ls','files') else '')
        try:driver.Wire.receiver_clean(fake)
        except AssertionError as e:assert 'preexisting receive evidence' in str(e)
        else:raise AssertionError('stale private entry accepted')
        rejected.append('entry predating tap refused')
        class OriginalWait:
            def __init__(self,ok):self.seq=329;self.calls=[];self.ok=ok
            def tap(self,node):assert node=='validated tile';self.calls.append('tap');self.seq+=1
            def cmd(self,*args,timeout):
                self.calls.append('wait');assert self.stage=='independent-receiver' and timeout==75 and args==('shell','-n','-T','run-as '+c.TEST+' sh -c '+shlex.quote(_RECEIVER_WAIT));self.seq+=1
                if self.ok:return b'original marker'
                raise AssertionError('independent-receiver rc=75 ')
        for ok in (True,False):
            w=OriginalWait(ok)
            with patch.object(trace,'Trace',side_effect=OSError('side diagnostic not available')),contextlib.redirect_stderr(io.StringIO()):
                if ok:assert driver.observe_then_wait(w,'validated tile',expected,uid)==b'original marker'
                else:
                    try:driver.observe_then_wait(w,'validated tile',expected,uid)
                    except AssertionError as e:assert str(e)=='independent-receiver rc=75 '
                    else:raise AssertionError('missing original red')
            assert w.calls==['tap','wait'] and w.seq==331
        passed.append('one validated tap and original wait on success or rc75');rejected.append('failed observation cannot replace original rc75 or imply reception')
    return passed,rejected

if __name__=='__main__':print(json.dumps(controls(),ensure_ascii=False,indent=2))

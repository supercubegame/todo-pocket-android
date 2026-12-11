"""Synthetic event/DB controls for the actual day-to-day validator. Never an Android result."""
import copy
import hashlib
import shutil
import sqlite3
import struct
import uuid
from contextlib import closing
from xml.etree import ElementTree as ET

import r5_daily_resume as d
import r5_photo_contract as c
import test_r5_picker_observers as mock


def fixture(f,m,dig,api,t,target):
    daily=f/'daily';daily.mkdir();pts={};block='3567cafe-0001-4000-8000-010203040506';owner=1
    expense='db123fde-1231-4000-8000-098713749088';batch='aa123fde-1231-4000-8000-098713749088'
    # Independent specimen, not a raw device file; clean, pre-delta snapshot at each observation.
    half='Half'+t[:10];draft=half+'Draft';final=draft+'Done';day='2026-12-10';sql=f/'saved'/c.DB
    for stage in ['media-saved','daily-draft','daily-ledger']:shutil.copytree(f/'saved',f/stage)
    def text_bin(s):
        b=s.encode();return len(b).to_bytes(4,'big')+b
    def lng(i):return i.to_bytes(8,'big')
    payload=b'\0\0\0\1'+text_bin(expense)+lng(owner)+text_bin(day)+text_bin('EXPENSE')+lng(2000)+text_bin('')
    for stage,text,rev,paid in [('daily-draft',half,14,False),('daily-ledger',half,15,True),('saved',final,16,True),('after',final,16,True)]:
        with closing(sqlite3.connect(f/stage/c.DB)) as db:
            db.execute("INSERT INTO blocks VALUES(?,?,3,'TEXT',?,NULL,'',0,NULL)",(target,block,text));db.execute('UPDATE revision SET value=?',(rev,))
            if paid:db.execute("INSERT INTO ledger VALUES(?,?,?,'EXPENSE',2000,'',?,0)",(expense,owner,day,batch));db.execute('INSERT INTO batches VALUES(?,?,15,0)',(batch,payload))
            db.commit()
    counter=39
    def raw(key,argv,out,budget=30,stage='synthetic-daily'):
        nonlocal counter
        counter+=1;assert not (f/'commands'/('%04d.json'%counter)).exists();mock.record(f,counter,stage,argv,out)
        path=f/'commands'/('%04d.json'%counter);rec=c.load(path);rec['budget']=budget;c.put(path,rec)
        if key is not None:pts[key]=counter
        return counter
    def snap(stage):
        z=f/stage;one=raw(None,d.SH+['run-as',c.APP,'ls','databases'],(z/'directory.txt').read_bytes(),stage='stop-and-copy-'+stage);two=raw(None,['exec-out','run-as',c.APP,'cat','databases/'+c.DB],(z/c.DB).read_bytes(),stage='stop-and-copy-'+stage);c.put(z/'acquired.json',{'directory':one,c.DB:two})
    def ui(key,typ,text,desc='',tap=False,**kw):
        r=ET.Element('hierarchy');top=mock.node(r,c.APP,'FrameLayout','[0,0][400,800]');mock.node(top,c.APP,typ,'[20,40][260,100]',text=text,**{'content-desc':desc,'clickable':'true' if tap else 'false',**kw});seq=counter+1;path='/data/local/tmp/r5-'+t+'-'+str(seq-1)+'.xml';raw(key,['exec-out','uiautomator dump '+path+' >/dev/null && cat '+path],ET.tostring(r),20)
        if tap:raw(key+'.tap',d.SH+['input','tap','140','70'],b'')
    def proc(k,pid):
        raw(k+'.pid',d.SH+['pidof',c.APP],(pid+'\n').encode());raw(k+'.cmdline',['exec-out','run-as',c.APP,'cat','/proc/'+pid+'/cmdline'],c.APP.encode()+b'\x00');raw(k+'.stat',['exec-out','run-as',c.APP,'cat','/proc/'+pid+'/stat'],(pid+' (app) S '+'0 '*18+str(int(pid)*7)+' 0\n').encode())
    sp=lng(owner)+text_bin(target)+b'\x01'+text_bin(block);filename='files/note-drafts/'+hashlib.sha256(sp).hexdigest()+'.draft'
    def chars(s):return (len(s.encode('utf-16-be'))//2).to_bytes(4,'big')+s.encode('utf-16-be')
    tag=b'pocket/ordinary-text-draft/1';body=len(tag).to_bytes(2,'big')+tag+lng(owner)+chars(target)+chars('Same'+t[:8])+chars(block)+b'\0'+chars(half);anchor=hashlib.sha256(body).hexdigest()
    def draftfile(present):
        token='8404949b-4aac-4e6c-8015-91588f8cd8b'+('1' if present else '2');b=b'PTDR\0\0\0\1'+sp+text_bin(token)+(b'\x01'+text_bin(anchor)+text_bin(draft) if present else b'\x00');return b+hashlib.sha256(b).digest()
    def witness(key,present):raw(key,['exec-out','run-as',c.APP,'cat',filename],draftfile(present))
    snap('media-saved');ui('body','TextView',half,'note-text-'+block);ui('edit','Button','修改文字','note-edit-'+block,True);ui('focus-first','EditText',half,'文字内容',focused='true');raw('focus-first.end',d.SH+['input','keyevent','KEYCODE_MOVE_END'],b'');raw('focus-first.type',d.SH+['input','text','Draft'],b'');ui('draft-input','EditText',draft,'文字内容');ui('save-draft','Button','存草稿','note-draft-save',True);ui('draft-status','TextView','草稿已保存，正文未修改。','note-draft-status');ui('cancel-edit','Button','取消',tap=True);proc('before','4411');raw('clock-before',d.SH+['date','+%s'],b'1796870000\n');snap('daily-draft');witness('draft.before',True)
    ui('money-kind','RadioButton','支出','ledger-kind-EXPENSE',checked='true');ui('money-amount','EditText','20','金额（元）');ui('money-date','EditText',day,'账目日期');ui('post-money','Button','保存账目',tap=True);snap('daily-ledger');witness('draft.after-money',True);proc('after','8277');raw('clock-after',d.SH+['date','+%s'],b'1796870150\n');ui('reopen-edit','Button','修改文字','note-edit-'+block,True);ui('canonical','EditText',half,'文字内容');ui('recover','Button','恢复草稿','note-draft-recover',True);ui('confirm-title','TextView','恢复草稿？');ui('confirm-recover','Button','恢复',tap=True);ui('restored','EditText',draft,'文字内容');ui('focus-final','EditText',draft,'文字内容',focused='true');raw('focus-final.end',d.SH+['input','keyevent','KEYCODE_MOVE_END'],b'');raw('focus-final.type',d.SH+['input','text','Done'],b'');ui('finished-input','EditText',final,'文字内容');ui('commit','Button','保存',tap=True);ui('finished','TextView',final,'note-text-'+block);snap('saved');witness('draft.after-commit',False)
    assert counter<260;counter=269;snap('after');c.put(daily/'record.json',dict(schema=1,identity=m['identity'],manifest=dig,nonce=t,api=api,owner=owner,target=target,block=block,points=pts))

def mutations(f,other):
    pth=f/'daily/record.json';data=c.load(pth);p=data['points'];prefix=lambda n:f/'commands'/('%04d'%n)
    def alter_json(path,key,value):
        obj=c.load(path);assert obj[key]!=value;obj[key]=value;c.put(path,obj)
    def replace_cmd(k,raw):
        q=prefix(p[k]);old=q.with_suffix('.out').read_bytes();assert raw!=old;q.with_suffix('.out').write_bytes(raw);alter_json(q.with_suffix('.json'),'stdout',c.digest(raw))
    def alterdb(stage,sql):
        q=f/stage/c.DB
        with closing(sqlite3.connect(q)) as db:assert db.execute(sql).rowcount==1;db.commit()
        idx=c.load(f/stage/'acquired.json')[c.DB];a=prefix(idx);assert a.with_suffix('.out').read_bytes()!=q.read_bytes();a.with_suffix('.out').write_bytes(q.read_bytes());alter_json(a.with_suffix('.json'),'stdout',c.digest(q.read_bytes()))
    def xy():
        q=prefix(p['confirm-recover.tap']).with_suffix('.json');z=c.load(q);v=z['argv'].copy();v[-1]=str(int(v[-1])+5);alter_json(q,'argv',v)
    def fakeinput():
        q=prefix(p['canonical']).with_suffix('.out');old=q.read_bytes();a=('text="Half'+data['nonce'][:10]+'"').encode();assert old.count(a)==1;replace_cmd('canonical',old.replace(a,a[:-1]+b'Draft"'))
    def selected_text():
        q=f/'blocks-checked.xml';root=ET.parse(q);item,=[r for r in root.iter('node') if r.get('text','').startswith('2. 文字：')];assert item.get('checked')=='false';item.set('checked','true');root.write(q,encoding='utf-8')
    return [ ('missing daily evidence',lambda:pth.unlink(),'daily/record.json'),('other API daily run',lambda:shutil.copyfile(other/'daily/record.json',pth),'daily run/owner/note'),('matched only by same title',lambda:alter_json(pth,'target','11111111-1111-4111-8111-111111111111'),'daily run/owner/note'),('lost editor focus',lambda:replace_cmd('focus-final',prefix(p['focus-final']).with_suffix('.out').read_bytes().replace(b'focused="true"',b'focused="false"')),'expected one'),('backwards device clock',lambda:replace_cmd('clock-after',b'1796869950\n'),'backwards device clock'),('draft restored before explicit choice',fakeinput,'expected one'),('wrong confirmation touch',xy,'not the attested control tap'),('changed draft after writing money',lambda:replace_cmd('draft.after-money',prefix(p['draft.after-commit']).with_suffix('.out').read_bytes()),'unrelated expense rewrote'),('draft not cleared after canonical save',lambda:replace_cmd('draft.after-commit',prefix(p['draft.before']).with_suffix('.out').read_bytes()),'wrong draft base, body or tombstone'),('wrong money owner despite same amount',lambda:alterdb('daily-ledger','UPDATE ledger SET activity_id=999'),'daily unrelated write'),('extra mutation on draft save',lambda:alterdb('daily-draft',"UPDATE blocks SET text='hidden' WHERE id='old'"),'daily unrelated write'),('unselected text mistakenly checked',selected_text,'only selected public block') ]

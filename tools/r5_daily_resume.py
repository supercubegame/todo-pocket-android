"""Ordinary preview UI, cold-reopen and read-only evidence. No clock setting or live database seeding."""
import datetime
import io
import re
import struct
from pathlib import Path

import r5_photo_contract as c
from r5_import_control import Archive, COLS, Recorder, SH, UUID

STAGES=('media-saved','daily-draft','daily-ledger','saved','after')
BUTTON='android.widget.Button'; EDIT='android.widget.EditText'; DEC='content-desc'

def words(t):
    half='Half'+t[:10]
    return half,half+'Draft',half+'DraftDone'

def buf(s):
    b=s.encode('utf-8');return struct.pack('>I',len(b))+b

def slot(owner,note,block):
    return struct.pack('>q',owner)+buf(note)+b'\x01'+buf(block)

def filename(owner,note,block):return 'files/note-drafts/'+c.digest(slot(owner,note,block))+'.draft'

def bound_base(owner,title,note,block,half):
    # Independent rendering of Java's domain-tag, long, and length-framed UTF-16 code units.
    prefix=b'pocket/ordinary-text-draft/1'
    def frame(s):
        b=s.encode('utf-16-be');return struct.pack('>I',len(b)//2)+b
    return c.digest(struct.pack('>H',len(prefix))+prefix+struct.pack('>q',owner)+frame(note)+frame(title)+frame(block)+b'\x00'+frame(half))

def check_file(raw,owner,note,block,base,text):
    c.need(32<len(raw)<8192 and bytes.fromhex(c.digest(raw[:-32]))==raw[-32:],'invalid synthetic draft checksum')
    start=struct.pack('>II',0x50544452,1)+slot(owner,note,block);c.need(raw[:-32].startswith(start),'wrong draft slot or wire version')
    fh=io.BytesIO(raw[len(start):-32]);size=fh.read(4);c.need(len(size)==4 and int.from_bytes(size,'big')==36,'missing draft token')
    tok=fh.read(36).decode('ascii');c.need(re.fullmatch(UUID,tok),'wrong draft token')
    c.need(fh.read()==(b'\x00' if text is None else b'\x01'+buf(base)+buf(text)),'wrong draft base, body or tombstone');return tok

def props(half,draft,final,block):
    return {
        'body':{DEC:'note-text-'+block,'text':half},'edit':{DEC:'note-edit-'+block,'class':BUTTON},
        'focus-first':{DEC:'文字内容','class':EDIT,'text':half,'focused':'true'},'draft-input':{DEC:'文字内容','class':EDIT,'text':draft},'save-draft':{DEC:'note-draft-save','class':BUTTON},
        'draft-status':{DEC:'note-draft-status','text':'草稿已保存，正文未修改。'},'cancel-edit':{'text':'取消','class':BUTTON},
        'money-kind':{DEC:'ledger-kind-EXPENSE','checked':'true'},'money-amount':{DEC:'金额（元）','class':EDIT,'text':'20'},
        'money-date':{DEC:'账目日期','class':EDIT},'post-money':{'text':'保存账目','class':BUTTON},
        'reopen-edit':{DEC:'note-edit-'+block,'class':BUTTON},'canonical':{DEC:'文字内容','class':EDIT,'text':half},
        'recover':{DEC:'note-draft-recover','class':BUTTON},'confirm-title':{'text':'恢复草稿？','class':'android.widget.TextView'},
        'confirm-recover':{'text':'恢复','class':BUTTON},'restored':{DEC:'文字内容','class':EDIT,'text':draft},
        'focus-final':{DEC:'文字内容','class':EDIT,'text':draft,'focused':'true'},'finished-input':{DEC:'文字内容','class':EDIT,'text':final},'commit':{'text':'保存','class':BUTTON},
        'finished':{DEC:'note-text-'+block,'text':final}}
TAPS={'edit','save-draft','cancel-edit','post-money','reopen-edit','recover','confirm-recover','commit'}

def hide_keyboard(d):
    from verify_upgrade import ime_shown
    if ime_shown(d.sh('dumpsys','input_method')) is True:d.sh('input','keyevent','KEYCODE_BACK')

def device(d,m,manifest,target,owner):
    t=d.t;half,draft,final=words(t);p=d.f/'daily';p.mkdir()
    info=dict(schema=1,identity=m['identity'],manifest=manifest,nonce=t,api=d.api,owner=owner,target=target,points={});r=Recorder(p,d,info);r.save()
    d.stage='daily-half';d.owner(target);d.press('加入文字');d.field('文字内容',half);hide_keyboard(d);d.press('保存',True)
    node=d.app(scroll=True,text=half);desc=node.get(DEC,'');c.need(desc.startswith('note-text-') and re.fullmatch(UUID,desc[10:]),'no stable canonical text block');block=desc[10:];info['block']=block;r.save()
    fields=props(half,draft,final,block);path=filename(owner,target,block)
    def ui(k):
        n=d.app(scroll=True,**fields[k]);r.pin(k)
        if k in TAPS:d.tap(n);r.pin(k+'.tap')
        return n
    def append(start,suffix,focus):
        n=d.app(**{DEC:'文字内容','class':EDIT,'text':start});d.tap(n);ui(focus)
        r.sh(focus+'.end','input','keyevent','KEYCODE_MOVE_END');r.sh(focus+'.type','input','text',suffix)
    def sample(k):r.cmd(k,'exec-out','run-as',c.APP,'cat',path)
    ui('body');ui('edit');append(half,'Draft','focus-first');ui('draft-input');hide_keyboard(d);ui('save-draft');ui('draft-status');ui('cancel-edit');d.note_selected(target);r.proc('before');r.sh('clock-before','date','+%s');d.snap('daily-draft');sample('draft.before')
    d.stage='daily-money';d.owner(target);d.press('返回活动');d.press('日历账本',True);d.press('记一笔');ui('money-kind');n=d.app(**{DEC:'金额（元）','class':EDIT});c.need(n.get('text','') in ('','金额（元）','金额（元），例如 15.00'),'amount field not empty');d.tap(n);d.sh('input','text','20');ui('money-amount');hide_keyboard(d);ui('money-date');ui('post-money');d.app(**{DEC:'selected-days'});d.snap('daily-ledger');sample('draft.after-money')
    d.stage='daily-resume';d.owner(target);r.proc('after');r.sh('clock-after','date','+%s');ui('reopen-edit');ui('canonical');ui('recover');ui('confirm-title');ui('confirm-recover');ui('restored');append(draft,'Done','focus-final');ui('finished-input');hide_keyboard(d);ui('commit');ui('finished');d.snap('saved');sample('draft.after-commit');d.owner(target)

def replay(f,m,manifest,api,target,owner):
    t=c.token(m,manifest,api);s=c.load(f/'daily/record.json');p=s['points'];b=s['block'];x=m['identity'];half,draft,final=words(t)
    c.need(s==dict(schema=1,identity=x,manifest=manifest,api=api,nonce=t,owner=owner,target=target,block=b,points=p) and type(s['owner']) is int and re.fullmatch(UUID,b),'daily run/owner/note binding')
    fields=props(half,draft,final,b);groups=list(fields);a=Archive(f,t,p)
    keys=set(fields)|{k+'.tap' for k in TAPS}|{'draft.before','draft.after-money','draft.after-commit','clock-before','clock-after','focus-first.end','focus-first.type','focus-final.end','focus-final.type'}|{k+'.'+v for k in ('before','after') for v in ('pid','cmdline','stat')}
    c.need(set(p)==keys and all(type(i) is int and i>0 for i in p.values()) and len(set(p.values()))==len(p),'daily missing or aliased observations')
    for left,right in zip(groups,groups[1:]):c.need(p[left]<p[right],'daily UI action order')
    for k,v in fields.items():
        n=c.one(a.owner(k,c.APP),{c.APP},**v)
        if k in TAPS:
            c.need(n.get('clickable')=='true' and p[k+'.tap']==p[k]+1,'daily frame and tap not adjacent');a.tap(p[k+'.tap'],n)
    for k,suffix in [('focus-first','Draft'),('focus-final','Done')]:
        c.need(p[k]+1==p[k+'.end'] and p[k]+2==p[k+'.type'] and a.sh(k+'.end','input','keyevent','KEYCODE_MOVE_END')=='' and a.sh(k+'.type','input','text',suffix)=='','unattested input or focus')
    stamps=[a.sh(k,'date','+%s') for k in ('clock-before','clock-after')];c.need(all(re.fullmatch(r'[1-9][0-9]{9}',v) for v in stamps) and int(stamps[0])<=int(stamps[1]),'unobserved or backwards device clock')
    local_days=[datetime.datetime.fromtimestamp(int(v),datetime.timezone(datetime.timedelta(hours=8))).date().isoformat() for v in stamps]
    day=c.one(a.owner('money-date',c.APP),{c.APP},**fields['money-date']).get('text','');c.need(datetime.date.fromisoformat(day).isoformat()==day,'invalid UI ledger date')
    before=a.proc('before');after=a.proc('after');c.need(before!=after,'same process reused for draft')
    for k in ('before','after'):c.need(p[k+'.pid']+1==p[k+'.cmdline'] and p[k+'.cmdline']+1==p[k+'.stat'],'split process identity')
    seq={}
    for stage in STAGES:c.stop_check(f,stage,api);seq[stage]=c.verify_snapshot(f,stage)
    reads=c.load(f/'transfers.json');order=[seq['media-saved'],p['body'],p['cancel-edit.tap'],p['before.pid'],p['before.stat'],p['clock-before'],seq['daily-draft'],p['draft.before'],p['money-kind'],p['post-money.tap'],seq['daily-ledger'],p['draft.after-money'],p['after.pid'],p['after.stat'],p['clock-after'],p['reopen-edit'],p['finished'],seq['saved'],p['draft.after-commit'],reads['sender.zip'],reads['received.zip'],seq['after']];c.need(all(a<b for a,b in zip(order,order[1:])),'daily cross-phase acquisition order')
    st,one,two,end=[c.states(f,k) for k in STAGES[:-1]];c.need(set(st)==set(COLS) and st.keys()==one.keys()==two.keys()==end.keys(),'daily schema inventory')
    def delta(orig,dest,allowed):
        c.need(all(orig[k]==dest[k] for k in orig if k not in allowed) and dest['revision']==[(1,orig['revision'][0][1]+1)],'daily unrelated write or extra revision')
    delta(st,one,{'revision','blocks'});delta(one,two,{'revision','batches','ledger'});delta(two,end,{'revision','blocks'})
    initial=(target,b,3,'TEXT',half,None,'',0,None);last=(target,b,3,'TEXT',final,None,'',0,None)
    c.need(len([v for v in st['blocks'] if v[0]==target])==3 and all(not (q[0]==target and q[1]==b) for q in st['blocks']) and one['blocks']==[*st['blocks'],initial] and end['blocks']==[*st['blocks'],last],'draft changed another block, lost media or committed wrong text')
    c.need(not one['ledger'] and not one['batches'] and len(two['ledger'])==len(two['batches'])==1,'expected exactly one ordinary ledger row');row=two['ledger'][0];key,payload,rev,undone=two['batches'][0]
    c.need(re.fullmatch(UUID,key) and re.fullmatch(UUID,row[0]) and row[1:]==(owner,day,'EXPENSE',2000,'',key,0) and type(row[4]) is int,'wrong activity, date or expense amount');encoded=struct.pack('>I',1)+buf(row[0])+struct.pack('>q',owner)+buf(day)+buf('EXPENSE')+struct.pack('>q',2000)+buf('');c.need(undone==0 and rev==two['revision'][0][1] and payload==encoded,'one-lane batch payload mismatch')
    rr=[n for n in st['notes'] if n[:2]==(target,owner)];c.need(len(rr)==1,'not this note/activity');base=bound_base(owner,rr[0][2],target,b,half);arg=['exec-out','run-as',c.APP,'cat',filename(owner,target,b)]
    before_raw=a.at('draft.before',arg);c.need(before_raw==a.at('draft.after-money',arg),'unrelated expense rewrote the draft');tok=check_file(before_raw,owner,target,b,base,draft);cleared=check_file(a.at('draft.after-commit',arg),owner,target,b,base,None);c.need(cleared!=tok,'same token after clearing')
    return {'scope':'manual draft save, cold reopen, ordinary expense and explicit recovery; no natural day change or real social-app claim','note':target,'owner':owner,'block':b,'expense_cents':2000,'observed_app_zone_days':local_days,'different_process':True,'draft_token_changed_after_commit':True}

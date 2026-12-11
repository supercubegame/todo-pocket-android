"""R17 real-UI discard-confirm cases; reuses R16 Wire/snapshot/draft listing."""
from __future__ import annotations
import hashlib,json,re,traceback,shutil
from pathlib import Path
import r16_device as old
import r17_replay as replay
from r5_photo_device import Wire
from r5_photo_contract import APP
from r15_same_title_fixture import draft_path
API_SET=(26,34); BUTTON='android.widget.Button'; EDIT='android.widget.EditText'; UUID=re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
CASES=('discard-cancel','discard-confirm'); LABELS=replay.LABELS
def need(x,m):
    if not x: raise AssertionError(m)
def write(p,v): p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
def save_case_xml(d,root,name,node=None):
    node=node if node is not None else d.last
    need(node is not None,'missing current UI XML')
    import xml.etree.ElementTree as ET
    root.mkdir(parents=True,exist_ok=True);ET.ElementTree(node).write(root/(name+'.xml'),encoding='utf-8',xml_declaration=True)
def _button(d,text):
    n=d.app(text=text,**{'class':BUTTON});need(n.get('clickable')=='true' and n.get('enabled')=='true','button not actionable');return n
def _confirm(d,root):
    node=d.xml(); owner={APP};titles=[n for n in node.iter('node') if n.get('package') in owner and n.get('text')=='丢弃本机草稿？' and old.c.visible(n)];need(len(titles)==1,'discard confirmation title')
    msg=[n for n in node.iter('node') if n.get('package') in owner and '正文和当前输入不变' in n.get('text','') and old.c.visible(n)];need(len(msg)==1,'discard confirmation message')
    bs=[n for n in node.iter('node') if n.get('package') in owner and n.get('class')==BUTTON and n.get('text') in ('取消','丢弃') and old.c.visible(n)];need(sorted(n.get('text') for n in bs)==['丢弃','取消'] and all(n.get('clickable')=='true' and n.get('enabled')=='true' for n in bs),'confirmation buttons')
    save_case_xml(d,root,'discard-confirmation',node);return {n.get('text'):n for n in bs}
def _record_any(raw):
    # Delegate structural parsing to the independent replay parser after a first slot decode.
    body=raw[:-32];need(len(raw)>=32 and hashlib.sha256(body).digest()==raw[-32:],'draft checksum');at=8
    owner=int.from_bytes(body[at:at+8],'big',signed=True);at+=8
    def s():
        nonlocal at;n=int.from_bytes(body[at:at+4],'big');at+=4;v=body[at:at+n].decode('utf-8');at+=n;return v
    note=s();flag=body[at];need(flag in (0,1),'block flag');at+=1;block=s() if flag else None;token=s();present=body[at];need(present in (0,1),'present flag');at+=1;base=text=None
    if present:base=s();text=s()
    need(at==len(body),'trailing draft bytes');return {'owner':owner,'note':note,'block':block,'token':token,'present':bool(present),'base':base,'text':text}
def _setup_case(d,root,api,label):
    root.mkdir(parents=True,exist_ok=True)
    activity='R17CancelActivity' if label==CASES[0] else 'R17ConfirmActivity';title='R17Cancel' if label==CASES[0] else 'R17Confirm'
    # Reset is performed by run() immediately before this function. Recreate the
    # category through UI after the clear; never inherit the prior case surface.
    old._activity_list(d);d.app(**{'content-desc':old.c.STATUS,'text':'已保存到本机'})
    d.press('新建分类');d.field('分类名称',('R17CancelCategory' if label==CASES[0] else 'R17ConfirmCategory'));d.press('保存')
    old._create_case_activity(d,activity);old._open_activity(d,activity);note,block=old._add_text(d,title,'R17Original',1)
    same_note,same_block=old._add_text(d,title,'R17SameNeighbor',2)
    owner_activity=activity+'Owner';old._create_case_activity(d,owner_activity);old._open_activity(d,owner_activity);owner_note,owner_block=old._add_text(d,'R17Owner','R17OwnerBody',1)
    def save_for(act,ordinal,note_id,block_id,body,save_text):
        old._open_activity(d,act);old._choose_note(d,ordinal,title if act==activity else 'R17Owner',note_id);f=old._editor(d,block_id,body);f=old._type_exact(d,f,save_text);old._hide_keyboard_with_back(d,f.get('text'));d.tap(d.app(**{'content-desc':'note-draft-save','class':BUTTON}));d.app(**{'content-desc':'note-draft-status','text':'草稿已保存，正文未修改。'});d.tap(_button(d,'取消'))
    save_for(activity,2,same_note,same_block,'R17SameNeighbor','R17NeighborDraft')
    save_for(owner_activity,1,owner_note,owner_block,'R17OwnerBody','R17OwnerDraft')
    # New-text/null-block neighbor: save through the actual first-text draft slot.
    old._open_activity(d,activity);old._choose_note(d,1,title,note);d.press('加入文字');d.field('文字内容','R17NewTextDraft');d.tap(d.app(**{'content-desc':'note-draft-save','class':BUTTON}));d.app(**{'content-desc':'note-draft-status','text':'草稿已保存，正文未修改。'});d.tap(_button(d,'取消'))
    # Baseline is deliberately before target A exists. Compute target leaf from real slot identity.
    d.launch();old._open_activity(d,activity);old._choose_note(d,1,title,note);base=old.snapshot(d,root,'baseline',api);_,raw=old.draft_listing(d,root,'baseline')
    nc=base['state']['notes']['columns'];rows=base['state']['notes']['rows'];ni=nc.index('id');ai=nc.index('activity_id');nr=[r for r in rows if r[ni]==note];need(len(nr)==1,'target note absent');owner=int(nr[0][ai]);target_leaf=Path(draft_path(owner,note,block)).name
    need(target_leaf not in raw,'target A must not exist in empty baseline')
    neighbors=[]
    for leaf,b in raw.items():
        rec=_record_any(b);neighbors.append({'leaf':leaf,'owner':rec['owner'],'note':rec['note'],'block':rec['block'],'token':rec['token'],'sha256':hashlib.sha256(b).hexdigest()})
    expected={(owner,same_note,same_block),(owner,note,None),(int(next(r[ai] for r in rows if r[ni]==owner_note)),owner_note,owner_block)}
    need({(n['owner'],n['note'],n['block']) for n in neighbors}==expected,'three exact neighbor slots missing')
    ids={'owner':owner,'note':note,'block':block,'title':title,'activity':activity,'same_note':same_note,'same_block':same_block,'owner_note':owner_note,'owner_block':owner_block,'draft_leaf':target_leaf,'neighbors':neighbors}
    write(root/'identities.json',ids);return base,ids
def _draft_a_b(d,root,ids):
    old._open_activity(d,ids['activity']);old._choose_note(d,1,ids['title'],ids['note']);f=old._editor(d,ids['block'],'R17Original');f=old._type_exact(d,f,'R17Draft');old._hide_keyboard_with_back(d,'R17Draft');d.tap(d.app(**{'content-desc':'note-draft-save','class':BUTTON}));d.app(**{'content-desc':'note-draft-status','text':'草稿已保存，正文未修改。'});save_case_xml(d,root,'after-save-A');_,raw=old.draft_listing(d,root,'draft-saved');need(ids['draft_leaf'] in raw,'target leaf must appear after save A');saved=raw[ids['draft_leaf']];rec=replay.parse_record(saved,ids['owner'],ids['note'],ids['block']);need(rec['present'] and rec['text']=='R17Draft','saved A parser');f=old._type_exact(d,d.app(**{'content-desc':'文字内容','class':EDIT,'text':'R17Draft'}),'R17InputB');old._hide_keyboard_with_back(d,'R17InputB');save_case_xml(d,root,'before-discard-B');return saved
def _reset_case_surface(d):
    """Hard-reset both app data owners before constructing the next case."""
    d.sh('am','force-stop',APP)
    d.sh('pm','clear',APP)
    d.sh('pm','clear',APP+'.test')
    d.launch()
    d.app(**{'content-desc':old.c.STATUS,'text':'已保存到本机'})

def verify_disabled_controls(frame):
    for desc in ('note-draft-recover','note-draft-discard'):
        hits=[n for n in frame.iter('node') if n.get('package')==APP and n.get('class')==BUTTON and n.get('content-desc')==desc and n.get('visible-to-user')!='false']
        need(len(hits)==1 and hits[0].get('enabled')=='false','expected one visible disabled '+desc)
        x,y,u,v=old.c.bounds(hits[0]);need(u>x and v>y,'invalid bounds '+desc)

def _confirmation_action(d,root,label):
    """Open exactly one discard confirmation and activate exactly one button."""
    d.tap(d.app(**{'content-desc':'note-draft-discard','class':BUTTON}))
    buttons=_confirm(d,root)
    if label==CASES[0]:
        save_case_xml(d,root,'discard-confirmation-cancel')
        d.tap(buttons['取消'])
        d.app(**{'content-desc':'文字内容','class':EDIT,'text':'R17InputB'})
        save_case_xml(d,root,'after-discard-cancel-ui')
        return 'cancel'
    save_case_xml(d,root,'discard-confirmation-confirm')
    d.tap(buttons['丢弃'])
    d.app(**{'content-desc':'note-draft-status','text':'草稿已丢弃，正文和当前输入未修改。'})
    d.app(**{'content-desc':'文字内容','class':EDIT,'text':'R17InputB'})
    save_case_xml(d,root,'after-discard-confirm-ui')
    verify_disabled_controls(d.last)
    return 'confirm'

def _case(d,root,api,label):
    start=d.seq+1
    base,ids=_setup_case(d,root,api,label)
    saved=_draft_a_b(d,root,ids)
    action=_confirmation_action(d,root,label)
    _,after_raw=old.draft_listing(d,root,'after-discard-'+action)
    after=old.snapshot(d,root,'after-discard-'+action,api)
    post=replay.parse_record(after_raw[ids['draft_leaf']],ids['owner'],ids['note'],ids['block'])
    saved_rec=replay.parse_record(saved,ids['owner'],ids['note'],ids['block'])
    if action=='cancel':
        need(post['present'] and post['token']==saved_rec['token'] and after_raw[ids['draft_leaf']]==saved,'cancel is read-only')
        labels=LABELS[:2];xml_files=['after-save-A.xml','before-discard-B.xml','discard-confirmation-cancel.xml','after-discard-cancel-ui.xml']
    else:
        need(not post['present'] and post['text'] is None and post['base'] is None and post['token']!=saved_rec['token'],'new tombstone token')
        labels=LABELS[2:];xml_files=['after-save-A.xml','before-discard-B.xml','discard-confirmation-confirm.xml','after-discard-confirm-ui.xml']
    ui={'confirmation_title':'丢弃本机草稿？','top_buttons':['取消','丢弃'],'input':'R17InputB','editor_close_count':0,'actions':{'cancel':'confirmation_negative','confirm':'confirmation_positive'},'confirmation_count':1,'force_stop_before_confirmation':False}
    end=d.seq
    write(root/'result.json',{'schema':1,'label':label,'status':'PASS','attempt':1,'directory':'cases/'+label,'command_range':[start,end],'xml_files':xml_files,'before':base['state_sha256'],'after':after['state_sha256'],'labels':labels,'ui':ui,'draft_leaf':ids['draft_leaf'],'ids':ids})

def schedule_cases(shared,cases,fault_case=None,fault_shared=False):
    if fault_shared:return {'shared':{'status':'FAIL','first_failure':{'type':'RuntimeError','message':'injected R17 shared failure'}},'cases':[],'attempts':{},'first_failure':{'type':'RuntimeError','message':'injected R17 shared failure'}}
    try:ctx=shared()
    except Exception as e:
        f={'type':type(e).__name__,'message':str(e),'traceback':traceback.format_exc()};return {'shared':{'status':'FAIL','first_failure':f},'cases':[],'attempts':{},'first_failure':f}
    out=[];attempts={};first=None
    for label,action in cases:
        attempts[label]=attempts.get(label,0)+1
        try:
            if fault_case==label:raise RuntimeError('injected R17 case failure: '+label)
            out.append({'label':label,'status':'PASS','value':action(ctx)})
        except Exception as e:
            f={'type':type(e).__name__,'message':str(e),'traceback':traceback.format_exc()};out.append({'label':label,'status':'FAIL','first_failure':f});first=first or f
    return {'shared':{'status':'PASS','context':ctx},'cases':out,'attempts':attempts,'first_failure':first}
def run(root,identity,manifest,api,wire_factory=Wire,fault_case=None,fault_shared=False,case_runner=None,shared_runner=None):
    need(api in API_SET,'R17 API');root.mkdir(parents=True,exist_ok=False);d=wire_factory(root,old.c.token({'identity':identity},manifest,api),api);result={'schema':2,'scope':replay.SCOPE,'api':api,'identity':identity,'manifest':manifest,'release_ready':False,'labels':[],'scenario_runs':{c:0 for c in CASES},'case_directories':{c:'cases/'+c for c in CASES},'status':'FAIL','first_failure':None}
    try:
        def shared():
            # Shared preflight checks a live surface only. Category/data creation
            # belongs after each per-case pm-clear reset.
            d.launch();d.app(**{'content-desc':old.c.STATUS,'text':'已保存到本机'});return {'category':'per-case-after-reset'}
        runner=case_runner or (lambda dd,rr,aa,ll:_case(dd,rr,aa,ll));shared_fn=shared_runner or shared
        def one_case(ctx,label):
            _reset_case_surface(d)
            return runner(d,root/'cases'/label,api,label)
        cases=tuple((c,lambda ctx,c=c:one_case(ctx,c)) for c in CASES);scheduled=schedule_cases(shared_fn,cases,fault_case,fault_shared);result['shared_preflight']=scheduled['shared']
        for o in scheduled['cases']:
            label=o['label'];result['scenario_runs'][label]+=1
            if o['status']=='PASS':result['labels'].extend(json.loads((root/'cases'/label/'result.json').read_text())['labels'])
            elif result['first_failure'] is None:result['first_failure']=o['first_failure']
        if scheduled['shared']['status']=='PASS' and all(o['status']=='PASS' for o in scheduled['cases']):result['status']='PASS'
        else:raise RuntimeError(result['first_failure'] or 'R17 failure')
    except Exception as e:
        if result['first_failure'] is None:result['first_failure']={'type':type(e).__name__,'message':str(e),'traceback':traceback.format_exc()}
        write(root/'first-failure.json',result['first_failure']);raise
    finally:
        result['checks']=len(result['labels']);write(root/'result.json',result)
    return result
def selftest():
    for fault in (None,CASES[0],CASES[1]):
        seen=[];got=schedule_cases(lambda:{'ok':True},[(c,lambda _,c=c:seen.append(c)) for c in CASES],fault_case=fault);need(got['attempts']=={c:1 for c in CASES},'attempt once');need(len(got['cases'])==2,'continue after fault')
    need(schedule_cases(lambda:{},[],fault_shared=True)['cases']==[],'shared fault');print('R17_HOST_SPLIT production_entry=1 each_once=1 case_failure_continues=1 shared_block=1 PASS')
if __name__=='__main__':
    import sys
    if sys.argv[1:]!=['selftest']:raise SystemExit('expected selftest')
    selftest()

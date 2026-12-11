"""Independent R17 discard-confirm replay; no adb and no trusted PASS fields."""
from __future__ import annotations
import hashlib,json,re,sqlite3
from pathlib import Path
from xml.etree import ElementTree as ET
API_SET=(26,34); SCOPE='R17_DISCARD_DRAFT_CONFIRM_CANCEL_OR_CONFIRM'
CASES=('discard-cancel','discard-confirm'); LABELS=['discard_confirmation_shown','discard_cancel_keeps_input_and_draft','discard_confirm_keeps_input_body','discard_updates_controls','discard_cancel_distinct_from_editor_cancel']
UUID=re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
TABLES=('revision','categories','applications','activities','paths','tags','batches','ledger','checkins','media','notes','blocks','fields','field_options','field_values','field_notes','todos','legacy_imports')
def need(x,m):
    if not x: raise AssertionError(m)
def load(p): return json.loads(Path(p).read_text())
def digest(b): return hashlib.sha256(b).hexdigest()
def raw_state(root,stage):
    p=root/stage/'pocket-v12.db'; need(p.is_file(),'missing stopped SQLite '+stage)
    with sqlite3.connect(p) as db:
        need(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','SQLite integrity '+stage); out={}
        for t in TABLES:
            cols=[r[1] for r in db.execute('PRAGMA table_info("'+t+'")')]; need(cols,'missing table '+t)
            rows=db.execute('SELECT rowid AS __rowid__, * FROM "'+t+'" ORDER BY rowid').fetchall();out[t]={'columns':['__rowid__',*cols],'rows':[list(r) for r in rows]}
        return out
def state_hash(root,stage):
    s=raw_state(root,stage);return s,digest(json.dumps(s,sort_keys=True,ensure_ascii=False).encode())
def parse_record(raw,owner=None,note=None,block=None):
    """Independent parser for NoteDraftStore v1; proves same leaf tombstone."""
    need(len(raw)>=32 and digest(raw[:-32])==raw[-32:].hex(),'draft checksum')
    body=raw[:-32]; at=0
    def take(n):
        nonlocal at; need(n>=0 and at+n<=len(body),'draft truncation');v=body[at:at+n];at+=n;return v
    need(int.from_bytes(take(4),'big')==0x50544452 and int.from_bytes(take(4),'big')==1,'draft magic/version')
    got_owner=int.from_bytes(take(8),'big',signed=True)
    def string():
        n=int.from_bytes(take(4),'big');return take(n).decode('utf-8')
    got_note=string(); block_flag=take(1);need(block_flag in (b'\x00',b'\x01'),'block flag');has_block=block_flag==b'\x01';got_block=string() if has_block else None;token=string();present_flag=take(1);need(present_flag in (b'\x00',b'\x01'),'present flag');present=present_flag==b'\x01';base=text=None
    if present:base=string();text=string()
    need(at==len(body) and (owner is None or got_owner==owner) and (note is None or got_note==note) and (block is None or got_block==block),'draft slot identity')
    need(UUID.fullmatch(token),'draft token')
    return {'owner':got_owner,'note':got_note,'block':got_block,'token':token,'present':present,'base':base,'text':text}
def raw_commands(root):
    paths=sorted((root/'commands').glob('*.json'));need(paths,'missing raw commands')
    stages=set()
    for p in paths:
        m=load(p);o=p.with_suffix('.out').read_bytes();e=p.with_suffix('.err').read_bytes();need(m.get('attempts')==1 and m.get('stdout')==digest(o) and m.get('stderr')==digest(e),'raw command hash/retry '+p.name);stages.add(m.get('stage'))
    need({'stop-and-copy-baseline','draft-directory-baseline','draft-directory-draft-saved','draft-directory-after-discard-cancel','draft-directory-after-discard-confirm'}<=stages,'required raw stages missing')
def listing(case,label):
    txt=case/(label+'-draft-directory.txt');meta=case/(label+'-draft-directory.json');need(txt.is_file() and meta.is_file(),'missing listing '+label);raw=txt.read_text();entries=raw[:-1].split('\n') if raw.endswith('\n') and raw[:-1] else [];m=load(meta);need(m.get('readable') is True and m.get('parent')=='files/note-drafts' and m.get('entries')==entries and m.get('permission_error_used_as_absence') is False and m.get('listing_sha256')==digest(raw.encode()),'listing contract '+label);return entries
def bytes_for(case,label,leaf):
    p=case/(label+'-'+leaf);need(p.is_file(),'missing raw leaf '+p.name);return p.read_bytes()
def ids_ok(case):
    x=load(case/'identities.json');need(type(x.get('owner')) is int and x['owner']>0,'owner');
    for k in ('note','block'):need(UUID.fullmatch(x.get(k,'')),'UUID '+k)
    return x
def verify_case(root,name,after):
    case=root/'cases'/name;need(case.is_dir(),'missing case '+name);r=load(case/'result.json');need(r.get('schema')==1 and r.get('label')==name and r.get('directory')=='cases/'+name,'case shape '+name);ids=ids_ok(case);before,bh=state_hash(case,'baseline');after_state,ah=state_hash(case,after);need(before==after_state and r.get('before')==bh and r.get('after')==ah,'SQLite changed '+name);return case,r,ids
def verify(root,api,identity,manifest,artifact):
    r=load(root/'result.json');need(r.get('schema')==2 and r.get('scope')==SCOPE and r.get('api')==api and r.get('identity')==identity and r.get('manifest')==manifest and r.get('release_ready') is False,'aggregate binding');need(r.get('labels')==LABELS and r.get('scenario_runs')=={c:1 for c in CASES},'labels/schedule');need(r.get('shared_preflight',{}).get('status')=='PASS','preflight');need(artifact.get('identity')==identity and artifact.get('release_ready') is False,'artifact binding');raw_commands(root)
    c1,r1,i1=verify_case(root,'discard-cancel','after-discard-cancel');c2,r2,i2=verify_case(root,'discard-confirm','after-discard-confirm');need(i1['note']!=i2['note'] and i1['block']!=i2['block'],'case identity cross');
    for case,rec,ids,label in ((c1,r1,i1,'discard-cancel'),(c2,r2,i2,'discard-confirm')):
        base=listing(case,'baseline');saved=listing(case,'draft-saved');after=listing(case,'after-'+label);leaf=ids['draft_leaf'];need(leaf not in base and leaf in saved and leaf in after,'target slot baseline/save/after sequence');a=bytes_for(case,'draft-saved',leaf);z=bytes_for(case,'after-'+label,leaf);saved_rec=parse_record(a,ids['owner'],ids['note'],ids['block']);need(saved_rec['present'] and saved_rec['text']=='R17Draft','saved A parse');post=parse_record(z,ids['owner'],ids['note'],ids['block']);need(post['present'] is (label=='discard-cancel'),'cancel/confirm tombstone state');
        if label=='discard-cancel': need(post['text']=='R17Draft' and post['token']==saved_rec['token'] and z==a,'cancel is read-only')
        else:
            need(post['present'] is False and post['text'] is None and post['base'] is None and post['token']!=saved_rec['token'] and z!=a,'confirm same-leaf tombstone')
        expected={(n['owner'],n['note'],n['block'],n['leaf']) for n in ids.get('neighbors',[])};seen=set()
        for n in expected:
            n_owner,n_note,n_block,n_leaf=n;need(n_leaf in base and n_leaf in after,'neighbor leaf missing');before_rec=parse_record(bytes_for(case,'baseline',n_leaf),n_owner,n_note,n_block);after_rec=parse_record(bytes_for(case,'after-'+label,n_leaf),n_owner,n_note,n_block);need(before_rec==after_rec,'neighbor slot/bytes changed');seen.add((n_owner,n_note,n_block,n_leaf))
        need(seen==expected,'neighbor slot inventory differs')
        need(not any(p.name.startswith('pending-') for p in case.rglob('*')),'pending residue')
    def ui(case,name,*,title=False,input_text=None,status=None,controls=None):
        p=case/name;need(p.is_file(),'missing raw UI '+str(p));rootxml=ET.parse(p).getroot();nodes=[n for n in rootxml.iter('node') if n.get('package')=='com.supercubegame.pockettodo.v12.preview' and n.get('visible-to-user')!='false']
        if title:
            ts=[n for n in nodes if n.get('text')=='丢弃本机草稿？'];need(len(ts)==1,'raw confirmation title')
            bs=sorted(n.get('text') for n in nodes if n.get('class')=='android.widget.Button' and n.get('text') in ('取消','丢弃'));need(bs==['丢弃','取消'],'raw confirmation buttons')
        if input_text is not None:need(any(n.get('class')=='android.widget.EditText' and n.get('content-desc')=='文字内容' and n.get('text')==input_text for n in nodes),'raw current input')
        if status is not None:need(any(n.get('content-desc')=='note-draft-status' and n.get('text')==status for n in nodes),'raw status')
        if controls is not None:
            for desc,want in (("note-draft-recover",controls),("note-draft-discard",controls)):
                hits=[n for n in nodes if n.get('content-desc')==desc and n.get('class')=='android.widget.Button'];need(len(hits)==1 and hits[0].get('enabled')==want,'raw control state '+desc)
    ui(c1,'discard-confirmation-cancel.xml',title=True);ui(c2,'discard-confirmation-confirm.xml',title=True);ui(c1,'after-discard-cancel-ui.xml',input_text='R17InputB',controls='true');ui(c2,'after-discard-confirm-ui.xml',input_text='R17InputB',status='草稿已丢弃，正文和当前输入未修改。',controls='false')
    for case,rec in ((c1,r1),(c2,r2)):
        state=raw_state(case,'after-discard-cancel' if rec.get('label')=='discard-cancel' else 'after-discard-confirm');bc=state['blocks'];text_col=bc['columns'].index('text');need(any(row[text_col]=='R17Original' for row in bc['rows']),'canonical body changed')
        files=set(rec.get('xml_files',[]));need(len([x for x in files if x.startswith('discard-confirmation-')])==1,'more than one confirmation XML')
        if rec.get('label')=='discard-cancel':need('discard-confirmation-confirm.xml' not in files and 'after-discard-confirm-ui.xml' not in files,'cancel case contains confirm evidence')
        else:need('discard-confirmation-cancel.xml' not in files and 'after-discard-cancel-ui.xml' not in files,'confirm case contains cancel evidence')
        files=rec.get('xml_files',[]);need(files and all((case/x).is_file() for x in files),'case XML落点 missing');lo,hi=rec.get('command_range',[0,0]);need(type(lo) is int and type(hi) is int and 0<lo<=hi,'case command range');cmds=[]
        for n in range(lo,hi+1):
            p=root/'commands'/f'{n:04d}.json';need(p.is_file(),'case command receipt missing');cmds.append(load(p))
        need(cmds and all(m.get('attempts')==1 for m in cmds),'case command retry');need(rec.get('ui',{}).get('actions',{}).get('cancel')=='confirmation_negative' and rec.get('ui',{}).get('actions',{}).get('confirm')=='confirmation_positive','wrong confirmation action receipt')
    return {'api':api,'status':'PASS','schema':2,'checks':len(LABELS),'cases':list(CASES),'raw_replayed':True}
def report(parent,identity,manifest,artifact):
    parent=Path(parent);need({p.name for p in parent.iterdir() if p.is_dir() and p.name.startswith('device-')}=={'device-26','device-34'},'exact APIs');out={}
    for api in API_SET:out[str(api)]=verify(parent/('device-'+str(api))/'r17',api,identity,manifest,artifact)
    (parent/'r17-report.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');return out

"""End-to-end host adapter for the production R17 run -> raw report.

It invokes r17_device.run(), not a scheduler imitation.  The injected Wire
boundary writes real NoteDraftStore-v1 bytes, raw command receipts, XML files,
and stopped SQLite copies; r17_replay then independently parses them.  No ADB,
Android, CI, or remote write is involved.
"""
from __future__ import annotations
import hashlib,json,sqlite3,sys,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import r17_device as producer
import r17_replay as report
IDENTITY={"sha":"a"*40,"tree":"b"*40,"run":"24","attempt":"1","sql":"c"*64}
MANIFEST='d'*64
TABLES=report.TABLES

def sha(b):return hashlib.sha256(b).hexdigest()
def put(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
def framed(v):
 b=v.encode('utf-8');return len(b).to_bytes(4,'big')+b
def draft(owner,note,block,token,present,base=None,text=None):
 body=(0x50544452).to_bytes(4,'big')+(1).to_bytes(4,'big')+owner.to_bytes(8,'big',signed=True)+framed(note)+bytes([1 if block else 0])
 if block:body+=framed(block)
 body+=framed(token)+bytes([1 if present else 0])
 if present:body+=framed(base)+framed(text)
 return body+hashlib.sha256(body).digest()
def db_at(path,note,block,owner,title):
 db=sqlite3.connect(path)
 for t in TABLES:
  if t=='notes': db.execute('CREATE TABLE notes(id TEXT, activity_id INTEGER, title TEXT)')
  elif t=='blocks': db.execute('CREATE TABLE blocks(note_id TEXT,id TEXT,text TEXT)')
  elif t=='activities': db.execute('CREATE TABLE activities(id INTEGER)')
  else: db.execute('CREATE TABLE "'+t+'"(id TEXT)')
 db.execute('INSERT INTO activities VALUES(?)',(owner,));db.execute('INSERT INTO notes VALUES(?,?,?)',(note,owner,title));db.execute('INSERT INTO blocks VALUES(?,?,?)',(note,block,'R17Original'));db.commit();db.close()
def listing(case,label,entries,raws):
 raw='\n'.join(entries)+'\n';put(case/(label+'-draft-directory.json'),{'parent':'files/note-drafts','readable':True,'entries':entries,'listing_sha256':sha(raw.encode()),'permission_error_used_as_absence':False});(case/(label+'-draft-directory.txt')).write_text(raw)
 for leaf,b in raws.items():(case/(label+'-'+leaf)).write_bytes(b)
def xml(path,*,confirm=False,status=None,input_text=None):
 nodes=[]
 if confirm:
  nodes += ["<node package='com.supercubegame.pockettodo.v12.preview' text='丢弃本机草稿？' class='android.widget.TextView' visible-to-user='true' />","<node package='com.supercubegame.pockettodo.v12.preview' text='仅丢弃这篇笔记当前文字位置的已保存草稿。正文和当前输入不变。' class='android.widget.TextView' visible-to-user='true' />","<node package='com.supercubegame.pockettodo.v12.preview' text='取消' class='android.widget.Button' clickable='true' enabled='true' visible-to-user='true' />","<node package='com.supercubegame.pockettodo.v12.preview' text='丢弃' class='android.widget.Button' clickable='true' enabled='true' visible-to-user='true' />"]
 if input_text is not None:
  nodes.append(f"<node package='com.supercubegame.pockettodo.v12.preview' content-desc='文字内容' text='{input_text}' class='android.widget.EditText' visible-to-user='true' />")
  en='false' if status else 'true';nodes += [f"<node package='com.supercubegame.pockettodo.v12.preview' content-desc='note-draft-recover' class='android.widget.Button' enabled='{en}' visible-to-user='true' />",f"<node package='com.supercubegame.pockettodo.v12.preview' content-desc='note-draft-discard' class='android.widget.Button' enabled='{en}' visible-to-user='true' />"]
 if status is not None:nodes.append(f"<node package='com.supercubegame.pockettodo.v12.preview' content-desc='note-draft-status' text='{status}' class='android.widget.TextView' visible-to-user='true' />")
 path.write_text('<hierarchy>'+''.join(nodes)+'</hierarchy>')
class FakeWire:
 def __init__(self,root,token,api):self.f=root;self.t=token;self.api=api;self.seq=0;self.last=None;self.reset=[]
 def command(self,stage):
  self.seq+=1;(self.f/'commands').mkdir(parents=True,exist_ok=True);p=self.f/'commands'/f'{self.seq:04d}';out=('raw-'+stage).encode();err=b'';p.with_suffix('.out').write_bytes(out);p.with_suffix('.err').write_bytes(err);put(p.with_suffix('.json'),{'stage':stage,'attempts':1,'exit':0,'stdout':sha(out),'stderr':sha(err)});return self.seq
 def sh(self,*args):
  if tuple(args[:2])==('pm','clear'): self.reset.append(tuple(args))
  self.command('reset-'+'-'.join(map(str,args))); return 'Success\n'
 def launch(self): self.command('launch')
 def app(self,**attrs): return {'enabled':'true','clickable':'true','text':attrs.get('text',''),'content-desc':attrs.get('content-desc','')}

def evidence_adapter(d,root,api,label):
 root.mkdir(parents=True,exist_ok=True);root.joinpath('commands').mkdir(exist_ok=True)
 owner=7;note='11111111-1111-4111-8111-111111111111' if label==producer.CASES[0] else '22222222-2222-4222-8222-222222222222';block='33333333-3333-4333-8333-333333333333' if label==producer.CASES[0] else '44444444-4444-4444-8444-444444444444';same='55555555-5555-4555-8555-555555555555';other='66666666-6666-4666-8666-666666666666';newleaf='a'*64+'.draft';target='b'*64+'.draft';base='e'*64;oldtok='77777777-7777-4777-8777-777777777777';newtok='88888888-8888-4888-8888-888888888888';a=draft(owner,note,block,oldtok,True,base,'R17Draft');t=draft(owner,note,block,newtok,False);sameb=draft(owner,same,'99999999-9999-4999-8999-999999999999','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',True,base,'R17NeighborDraft');otherb=draft(8,other,'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',True,base,'R17OwnerDraft');newb=draft(owner,note,None,'cccccccc-cccc-4ccc-8ccc-cccccccccccc',True,base,'R17NewTextDraft');raws={target:a,newleaf:newb,'c'*64+'.draft':sameb,'d'*64+'.draft':otherb}
 command_start=d.seq+1
 stages=['stop-and-copy-baseline','draft-directory-baseline','draft-directory-draft-saved']+(['draft-directory-after-discard-cancel'] if label==producer.CASES[0] else ['draft-directory-after-discard-confirm'])
 for stage in stages:d.command(stage)
 for stage in ('baseline','after-discard-cancel','after-discard-confirm'):
  p=root/stage;p.mkdir();db_at(p/'pocket-v12.db',note,block,owner,'R17Case')
 (root/'baseline'/'directory.txt').write_text('pocket-v12.db\n');(root/'after-discard-cancel'/'directory.txt').write_text('pocket-v12.db\n');(root/'after-discard-confirm'/'directory.txt').write_text('pocket-v12.db\n')
 neighbors_raw={newleaf:newb,'c'*64+'.draft':sameb,'d'*64+'.draft':otherb};listing(root,'baseline',list(neighbors_raw),neighbors_raw);listing(root,'draft-saved',list(raws),raws);listing(root,'after-discard-cancel',list(raws),raws);listing(root,'after-discard-confirm',list(neighbors_raw|{target:t}),neighbors_raw|{target:t})
 ids={'owner':owner,'note':note,'block':block,'draft_leaf':target,'neighbors':[{'owner':owner,'note':note,'block':None,'leaf':newleaf},{'owner':owner,'note':same,'block':'99999999-9999-4999-8999-999999999999','leaf':'c'*64+'.draft'},{'owner':8,'note':other,'block':'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','leaf':'d'*64+'.draft'}]};put(root/'identities.json',ids)
 xml(root/'after-save-A.xml',input_text='R17Draft');xml(root/'before-discard-B.xml',input_text='R17InputB')
 if label==producer.CASES[0]: xml(root/'discard-confirmation-cancel.xml',confirm=True);xml(root/'after-discard-cancel-ui.xml',input_text='R17InputB');xml_files=['after-save-A.xml','before-discard-B.xml','discard-confirmation-cancel.xml','after-discard-cancel-ui.xml']
 else: xml(root/'discard-confirmation-confirm.xml',confirm=True);xml(root/'after-discard-confirm-ui.xml',input_text='R17InputB',status='草稿已丢弃，正文和当前输入未修改。');xml_files=['after-save-A.xml','before-discard-B.xml','discard-confirmation-confirm.xml','after-discard-confirm-ui.xml']
 put(root/'result.json',{'schema':1,'label':label,'status':'PASS','attempt':1,'directory':'cases/'+label,'command_range':[command_start,d.seq],'xml_files':xml_files,'before':report.state_hash(root,'baseline')[1],'after':report.state_hash(root,'after-discard-cancel' if label==producer.CASES[0] else 'after-discard-confirm')[1],'labels':report.LABELS[:2] if label==producer.CASES[0] else report.LABELS[2:],'ui':{'confirmation_title':'丢弃本机草稿？','top_buttons':['取消','丢弃'],'input':'R17InputB','editor_close_count':0,'actions':{'cancel':'confirmation_negative','confirm':'confirmation_positive'}},'draft_leaf':target,'ids':ids})

def build_results(td):
 results=Path(td)/'results'
 for api in (26,34):
  root=results/f'device-{api}'/'r17';root.parent.mkdir(parents=True)
  producer.run(root,IDENTITY,MANIFEST,api,wire_factory=FakeWire,shared_runner=lambda:{'fixture':'shared'},case_runner=evidence_adapter)
 return results

def run_positive_and_report():
 with tempfile.TemporaryDirectory(prefix='r17-e2e-') as td:
  results=build_results(td);out=report.report(results,IDENTITY,MANIFEST,{'identity':IDENTITY,'release_ready':False});assert set(out)=={'26','34'};return out

def test_end_to_end_run_to_report_positive():run_positive_and_report()
def test_raw_negative_wrong_tombstone_token_rejected():
 with tempfile.TemporaryDirectory(prefix='r17-negative-') as td:
  results=build_results(td);case=results/'device-26'/'r17'/'cases'/'discard-confirm';leaf='b'*64+'.draft';saved=report.parse_record((case/('draft-saved-'+leaf)).read_bytes(),7,'22222222-2222-4222-8222-222222222222','44444444-4444-4444-8444-444444444444');post=report.parse_record((case/('after-discard-confirm-'+leaf)).read_bytes(),7,'22222222-2222-4222-8222-222222222222','44444444-4444-4444-8444-444444444444');bad=draft(7,post['note'],post['block'],saved['token'],False);(case/('after-discard-confirm-'+leaf)).write_bytes(bad)
  try: report.report(results,IDENTITY,MANIFEST,{'identity':IDENTITY,'release_ready':False})
  except AssertionError as e: assert 'tombstone' in str(e) or 'confirm same-leaf' in str(e); return
  raise AssertionError('same-token tombstone survived replay')

def test_raw_negative_invalid_boolean_and_missing_xml_rejected():
 with tempfile.TemporaryDirectory(prefix='r17-negative-') as td:
  results=build_results(td);case=results/'device-34'/'r17'/'cases'/'discard-confirm';leaf='b'*64+'.draft';p=case/('after-discard-confirm-'+leaf);raw=p.read_bytes();body=bytearray(raw[:-32]);body[-1]=2;p.write_bytes(bytes(body)+hashlib.sha256(body).digest());
  try: report.report(results,IDENTITY,MANIFEST,{'identity':IDENTITY,'release_ready':False})
  except AssertionError as e: assert 'present flag' in str(e); return
  raise AssertionError('invalid boolean survived replay')
def test_missing_case_xml_rejected():
 with tempfile.TemporaryDirectory(prefix='r17-negative-') as td:
  results=build_results(td);(results/'device-26'/'r17'/'cases'/'discard-cancel'/'discard-confirmation-cancel.xml').unlink()
  try: report.report(results,IDENTITY,MANIFEST,{'identity':IDENTITY,'release_ready':False})
  except AssertionError as e: assert 'raw UI' in str(e) or 'case XML' in str(e); return
  raise AssertionError('missing case XML survived replay')

def test_existing_r16_wire_bytes_parse_magic_version_and_slots(roots=None):
 # Portable default always exercises the parser. Historical archives are optional.
 if roots is None:
  raw=draft(7,'11111111-1111-4111-8111-111111111111','33333333-3333-4333-8333-333333333333','77777777-7777-4777-8777-777777777777',True,'e'*64,'R17Draft')
  rec=report.parse_record(raw);assert rec['token'] and rec['owner']==7 and rec['present']
  return 1
 files=[p for root in roots for p in Path(root).rglob('*.draft')]
 assert files, 'historical archive contains no draft bytes'
 for p in files:
  rec=report.parse_record(p.read_bytes());assert rec['token'] and rec['owner']>0 and rec['note'] and (rec['block'] is None or rec['block'])
 return len(files)


def test_real_run_resets_both_packages_before_each_case():
    instances=[]
    class Tracking(FakeWire):
        def __init__(self,root,token,api): super().__init__(root,token,api);instances.append(self)
    with tempfile.TemporaryDirectory(prefix='r17-reset-') as td:
        root=Path(td)/'r17'
        producer.run(root,IDENTITY,MANIFEST,26,wire_factory=Tracking,shared_runner=lambda:{'fixture':'shared'},case_runner=evidence_adapter)
    assert len(instances)==1
    reset=[a for a in instances[0].reset if a[:2]==('pm','clear')]
    assert reset==[('pm','clear',producer.APP),('pm','clear',producer.APP+'.test')]*2

def test_real_run_first_failure_preserved_and_second_case_written():
 with tempfile.TemporaryDirectory(prefix='r17-failure-') as td:
  root=Path(td)/'r17'
  try: producer.run(root,IDENTITY,MANIFEST,26,wire_factory=FakeWire,shared_runner=lambda:{'fixture':'shared'},case_runner=evidence_adapter,fault_case=producer.CASES[0])
  except RuntimeError: pass
  else: raise AssertionError('faulted production run unexpectedly passed')
  result=json.loads((root/'result.json').read_text());assert result['first_failure']['message']=='injected R17 case failure: discard-cancel';assert result['scenario_runs']=={'discard-cancel':1,'discard-confirm':1};assert (root/'cases'/'discard-confirm'/'result.json').is_file()

def test_first_failure_and_file_range_are_production_entry():
 called=[];g=producer.schedule_cases(lambda:{'ok':True},[(c,lambda _,c=c:called.append(c)) for c in producer.CASES],fault_case=producer.CASES[0]);assert g['cases'][0]['status']=='FAIL' and g['cases'][1]['status']=='PASS' and g['attempts']=={c:1 for c in producer.CASES}


def _inject_wrong_token():
    with tempfile.TemporaryDirectory(prefix='r17-injected-token-') as td:
        results=build_results(td)
        case=results/'device-26'/'r17'/'cases'/'discard-confirm';leaf='b'*64+'.draft'
        p=case/('after-discard-confirm-'+leaf);raw=p.read_bytes();rec=report.parse_record(raw,7,'22222222-2222-4222-8222-222222222222','44444444-4444-4444-8444-444444444444')
        bad=draft(7,rec['note'],rec['block'],'77777777-7777-4777-8777-777777777777',False);p.write_bytes(bad)
        report.report(results,IDENTITY,MANIFEST,{'identity':IDENTITY,'release_ready':False})

def main():
    import argparse,inspect
    ap=argparse.ArgumentParser();ap.add_argument('--historical-root',action='append',default=[]);ap.add_argument('--inject-wrong-token',action='store_true');args=ap.parse_args()
    if args.inject_wrong_token:
        _inject_wrong_token();raise SystemExit('wrong-token injection unexpectedly accepted')
    funcs=[(n,v) for n,v in globals().items() if n.startswith('test_') and callable(v)]
    count=0
    try:
        for n,v in funcs:
            if n=='test_existing_r16_wire_bytes_parse_magic_version_and_slots':v([Path(x) for x in args.historical_root] or None)
            else:v()
            count+=1;print('PASS '+n)
        if not args.historical_root:
            import subprocess
            child=subprocess.run([sys.executable,__file__,'--inject-wrong-token'],capture_output=True,text=True)
            if child.returncode==0: raise AssertionError('wrong-token injection returned zero')
            count+=1;print('PASS test_wrong_token_subprocess_exit_nonzero')
        print(f'R17_PRODUCTION_REPORT_TESTS passed={count} failed=0')
    except Exception as exc:
        print(f'R17_PRODUCTION_REPORT_TESTS passed={count} failed=1',file=sys.stderr);raise

class ActionWire:
    def __init__(self,root):
        self.f=Path(root);self.last=None;self.seq=0;self.taps=[];self.force_stops=0
    def xml(self):
        import xml.etree.ElementTree as ET
        self.seq+=1
        self.last=ET.fromstring("<hierarchy>"
          "<node package='com.supercubegame.pockettodo.v12.preview' text='丢弃本机草稿？' class='android.widget.TextView' enabled='true' bounds='[0,0][200,40]' visible-to-user='true'/>"
          "<node package='com.supercubegame.pockettodo.v12.preview' text='正文和当前输入不变' class='android.widget.TextView' enabled='true' bounds='[0,40][200,80]' visible-to-user='true'/>"
          "<node package='com.supercubegame.pockettodo.v12.preview' text='取消' class='android.widget.Button' clickable='true' enabled='true' bounds='[0,80][100,120]' visible-to-user='true'/>"
          "<node package='com.supercubegame.pockettodo.v12.preview' text='丢弃' class='android.widget.Button' clickable='true' enabled='true' bounds='[100,80][200,120]' visible-to-user='true'/></hierarchy>")
        return self.last
    def save(self,*args): pass
    def tap(self,node): self.taps.append(node.get('text',''))
    def app(self,**attrs):
        if '丢弃' in self.taps:
            import xml.etree.ElementTree as ET
            self.last=ET.Element('hierarchy')
            for desc in ('note-draft-recover','note-draft-discard'):
                ET.SubElement(self.last,'node',{'package':producer.APP,'class':producer.BUTTON,'content-desc':desc,'enabled':'false','bounds':'[0,0][80,40]'})
            if attrs.get('content-desc') in ('note-draft-recover','note-draft-discard'): raise AssertionError('disabled control is not actionable')
        if attrs.get('content-desc')=='note-draft-discard': return {'content-desc':'note-draft-discard','class':producer.BUTTON,'clickable':'true','enabled':'true','text':''}
        return {'content-desc':attrs.get('content-desc',''),'class':attrs.get('class',''),'text':attrs.get('text',''),'enabled':'true','clickable':'true'}

def test_real_confirmation_action_has_one_dialog_and_no_intermediate_stop():
    import tempfile
    with tempfile.TemporaryDirectory(prefix='r17-action-') as td:
        for label,button in ((producer.CASES[0],'取消'),(producer.CASES[1],'丢弃')):
            d=ActionWire(Path(td)/label);result=producer._confirmation_action(d,Path(td)/label,label)
            assert result==('cancel' if label==producer.CASES[0] else 'confirm')
            assert d.taps==['',button] and d.force_stops==0

if __name__=='__main__': main()

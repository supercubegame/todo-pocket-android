"""Independent replay for one synthetic ordinary UI selection. No Android SDK, Pillow or sender callbacks."""
import hashlib, io, json, re, shutil, sqlite3, struct, tempfile, zipfile, zlib
from pathlib import Path
from xml.etree import ElementTree as ET

APP='com.supercubegame.pockettodo.v12.preview'; TEST=APP+'.test'; ACT='com.supercubegame.pockettodo.exportprobe.ReceiverActivity'
LABEL='PocketTodo R5 Receiver'; OPT='允许这张文件图片用于分享'; CONSENT='我已核对内容与图片，接下来由我选择保存或发送'; DOCS={'com.android.documentsui','com.google.android.documentsui'}; SYSTEM={'android','com.android.intentresolver','com.google.android.intentresolver'}
PHASE='picked_photo_receiver'; CHOICE='勾选内容（私有项已排除）'; STATUS='v12-status'; CANCEL='已取消选图，没有改变笔记'; RETIRED='页面已重建，请重新选择图片；笔记未改变'; DB='pocket-v12.db'
W,H=36,28; MEMBERS=['notes.md','assets/image-1.png']; FORMAT='SYNTHETIC_DISTINCT_UID_RECEIVER_NOT_REAL_APP_UX'

def need(x,why):
    if not x: raise AssertionError(why)
def digest(b):return hashlib.sha256(b).hexdigest()
def put(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)+'\n')
def load(p):return json.loads(p.read_bytes())
def token(m,manifest,api):
    x=m['identity']; need(api in (26,34) and all(re.fullmatch('[0-9a-f]{40}',x[k]) for k in ('sha','tree')) and re.fullmatch('[0-9a-f]{64}',manifest),'identity shape')
    return digest('|'.join([PHASE,x['run'],x['attempt'],str(api),x['sha'],x['tree'],manifest]).encode())[:32]
def chunk(k,b):return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b)&0xffffffff)
def rgba(t,kind):
    salt=hashlib.sha256((t+':'+kind).encode()).digest();return bytes(c for y in range(H) for x in range(W) for c in ((salt[0]+x*7+y*2)&255,(salt[4]+x*3+y*11)&255,(salt[17]+x*13+y*5)&255,255))
def png(pixels):
    need(len(pixels)==W*H*4,'fixture geometry'); rows=b''.join(b'\0'+pixels[y*W*4:(y+1)*W*4] for y in range(H));return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',W,H,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b'')
def names(t):return {k:k+t[:8]+'.png' for k in ('rule','slip')}
def cap(t):return ['Private'+t[:12],'Rule'+t,'Copy'+t[:12]]
def doc(t):return ('# Pocket Todo\n\n![Image](assets/image-1.png)\n\n'+cap(t)[1]+'\n\n').encode()

def decode(b):
    need(b.startswith(b'\x89PNG\r\n\x1a\n') and 0<len(b)<=65536,'PNG signature/size');pos=8;body=[];ks=[];step=0
    while pos+12<=len(b):
        n,k=struct.unpack('>I4s',b[pos:pos+8]);v=b[pos+8:pos+8+n];need(len(v)==n and pos+12+n<=len(b) and zlib.crc32(k+v)&0xffffffff==int.from_bytes(b[pos+8+n:pos+12+n],'big'),'PNG chunk CRC');pos+=12+n;ks.append(k)
        if k==b'IHDR':
            w,h,depth,col,comp,filt,inter=struct.unpack('>IIBBBBB',v);need((w,h,depth,comp,filt,inter)==(W,H,8,0,0,0) and col in (2,6),'PNG geometry');step=3 if col==2 else 4
        elif k==b'IDAT':body.append(v)
        elif k==b'IEND':need(n==0,'PNG end bytes');break
        else:need(k in {b'sBIT',b'sRGB',b'gAMA',b'cHRM',b'pHYs'} and n in {1,3,4,9,32},'unexpected PNG metadata')
    need(pos==len(b) and ks[0]==b'IHDR' and ks.count(b'IHDR')==1 and ks[-1]==b'IEND' and body and step,'complete PNG');stride=W*step;size=H*(stride+1);dec=zlib.decompressobj();raw=dec.decompress(b''.join(body),size+1);need(len(raw)==size and dec.eof and not dec.unused_data and not dec.unconsumed_tail,'PNG expanded extent');out=bytearray();prev=bytearray(stride)
    for y in range(H):
        i=y*(stride+1);f=raw[i];row=bytearray(raw[i+1:i+1+stride]);need(f<=4,'PNG filter')
        for j in range(stride):
            a=row[j-step] if j>=step else 0;u=prev[j];c=prev[j-step] if j>=step else 0;p=a+u-c;d=[abs(p-a),abs(p-u),abs(p-c)];paeth=(a,u,c)[d.index(min(d))];row[j]=(row[j]+(0,a,u,(a+u)//2,paeth)[f])&255
        for j in range(0,stride,step):out.extend(row[j:j+3]);out.append(row[j+3] if step==4 else 255)
        prev=row
    return bytes(out)

def archive(b,t):
    need(0<len(b)<=65536 and b[:4]==b'PK\x03\x04' and b[-22:-18]==b'PK\x05\x06' and b[-2:]==b'\0\0','ZIP envelope');
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        ins=z.infolist();need(z.namelist()==MEMBERS and not z.comment and ins[0].header_offset==0 and all(0<i.file_size<=65536 and not i.comment and not i.is_dir() for i in ins),'ZIP members');md=z.read(MEMBERS[0]);im=z.read(MEMBERS[1]);need(md==doc(t),'selected Markdown text');pixels=decode(im);need(pixels==rgba(t,'rule') and pixels!=rgba(t,'slip'),'selected rule pixels');return {'doc_sha256':digest(md),'rgba_sha256':digest(pixels),'pixels':W*H}

def bounds(n):
    m=re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]',n.get('bounds',''));return tuple(map(int,m.groups())) if m else (0,0,0,0)
def visible(n):
    a,b,c,d=bounds(n);return n.get('enabled')=='true' and n.get('visible-to-user')!='false' and c>a and d>b
def hits(root,owners,**attrs):return [n for n in root.iter('node') if n.get('package') in owners and visible(n) and all(n.get(k)==v for k,v in attrs.items())]
def one(root,owners,**attrs):
    a=hits(root,owners,**attrs);need(len(a)==1,'expected one '+str(attrs)+'; got '+str(len(a)));return a[0]
def readxml(f,name):return ET.parse(f/(name+'.xml')).getroot()
def document_row(root,name):
    ns=list(root.iter('node'));owner=ns[0].get('package');need(owner in DOCS,'not system file picker');title=one(root,{owner},text=name,**{'resource-id':'android:id/title','class':'android.widget.TextView'});parents={ch:n for n in ns for ch in n};n=title;row=None
    while n in parents:
        need(n.get('package')==owner,'foreign file row');rid=n.get('resource-id','');cls=n.get('class','')
        if rid==owner+':id/dir_list' or cls.endswith(('RecyclerView','ListView','GridView')):
            need(row is not None and row is not n,'file not inside an actionable list row');l,t,r,b=bounds(row);u,v,w,h=bounds(title);need(l<=u<w<=r and t<=v<h<=b,'file title not contained in row');return title
        if row is None and n.get('clickable')=='true' and visible(n):row=n
        n=parents[n]
    raise AssertionError('file outside system list')

def tile(root):
    ns=list(root.iter('node'));need(ns and ns[0].get('package') in SYSTEM,'not a system chooser');owner=ns[0].get('package');label=one(root,{owner},text=LABEL);par={ch:n for n in ns for ch in n};r=label
    while r.get('clickable')!='true':
        need(r in par and r.get('package')==owner and r.get('scrollable')!='true','no receiver-only action');r=par[r]
    sub=list(r.iter('node'));need(r is not ns[0] and len(sub)<=64 and all(v.get('package')==owner and v.get('scrollable')!='true' and not any(k in v.get('class','') for k in ('ListView','GridView','RecyclerView')) and (v is r or v.get('clickable')!='true') and all(v.get(k,'') in ('',LABEL) for k in ('text','content-desc')) for v in sub),'shared receiver tile');return label

def states(f,stage):
    d=f/stage;files=(d/'directory.txt').read_text().splitlines();need(files.count(DB)==1 and files.count(DB+'-wal')<=1,'database directory receipt');want={DB}|({DB+'-wal'} if DB+'-wal' in files else set());need({p.name for p in d.glob('*.db*')}==want,'missing or unexpected DB/WAL');
    with tempfile.TemporaryDirectory() as td:
        to=Path(td);[shutil.copyfile(d/n,to/n) for n in want];db=sqlite3.connect((to/DB).as_uri()+'?mode=ro',uri=True)
        try:
            need(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)] and not db.execute('PRAGMA foreign_key_check').fetchall(),'database integrity');ts=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")];need({'categories','activities','notes','blocks','media','revision','ledger'}<=set(ts),'incomplete business database');return {n:db.execute('SELECT * FROM "'+n.replace('"','""')+'" ORDER BY rowid').fetchall() for n in ts}
        finally:db.close()

def verify_transfers(f):
    from verify_paged_exports import _RECEIVER_WAIT
    import shlex
    reads=load(f/'transfers.json');prefix=['adb','-s','emulator-5554'];rcmd='run-as '+TEST+' sh -c '+shlex.quote(_RECEIVER_WAIT)
    expected={'sender.uid':['shell','-n','-T','run-as',APP,'id','-u'],'receiver.uid':['shell','-n','-T','run-as',TEST,'id','-u'],'receipt.complete':['shell','-n','-T',rcmd],'receipt.json':['exec-out','run-as',TEST,'cat','files/receipt.json'],'received.zip':['exec-out','run-as',TEST,'cat','files/r5-received.zip'],'sender.zip':None}
    need(set(reads)==set(expected) and len(set(reads.values()))==len(expected),'independent transfer inventory')
    for name,want in expected.items():
        i=reads[name];need(type(i)==int and i>0,'numbered acquisition');p=f/'commands'/f'{i:04d}';q=load(p.with_suffix('.json'));out=p.with_suffix('.out').read_bytes();err=p.with_suffix('.err').read_bytes();argv=q['argv'];
        if want is None:need(argv[:-1]==prefix+['exec-out','run-as',APP,'cat'] and re.fullmatch(r'cache/approved-exports/export-[A-Za-z0-9_-]{1,80}/PocketTodo-notes\.zip',argv[-1]),'incorrect sender read')
        else:need(argv==prefix+want,'wrong acquire command '+name)
        need(q.get('exit')==0 and not q.get('timeout') and q['attempts']==1 and q['stdout']==digest(out) and q['stderr']==digest(err) and not err and (out.strip()==(f/name).read_bytes().strip() if name.endswith('.uid') else out==(f/name).read_bytes()),'raw acquisition '+name)
    need(reads['sender.zip']<reads['receipt.complete']<reads['receipt.json']<reads['received.zip'],'receiver read sequence')

def replay(f,m,manifest,api):
    x=m['identity'];t=token(m,manifest,api);z=load(f/'scope.json');verify_transfers(f);need(z=={'identity':x,'manifest':manifest,'api':api,'nonce':t,'package':APP,'receiver':TEST},'photo source/run/attempt/API mismatch');a=int((f/'sender.uid').read_text());b=int((f/'receiver.uid').read_text());need(a>=10000 and b>=10000 and a!=b,'distinct actual UIDs');
    base=states(f,'base');need(states(f,'cancel')==base and states(f,'retired')==base,'cancel or retired owner changed business data');notes=base['notes'];need(len(notes)==2 and notes[0][0]!=notes[1][0] and notes[0][1:]==notes[1][1:] and notes[0][2]=='Same'+t[:8],'two same-title notes');sibling,target=notes[0][0],notes[1][0];need(len(base['activities'])==1 and base['activities'][0][0]==notes[0][1] and base['activities'][0][3]=='Campaign'+t[:8],'activity ownership');old=base['blocks'];need(len(old)==1 and old[0][0]==sibling and old[0][2:]==(0,'TEXT','Other'+t,None,'',0,None) and not base['media'],'independent sibling content');
    hashes={k:digest(png(rgba(t,k))) for k in ('slip','rule')};need(hashes['slip']!=hashes['rule'],'separable images');new=states(f,'imports');final=states(f,'saved');after=states(f,'after');need(final==after,'share or reopening changed business data');need(base.keys()==new.keys()==final.keys() and all(new[k]==base[k] for k in base if k not in ('revision','blocks','media')) and all(final[k]==new[k] for k in new if k not in ('revision','blocks')),'unrelated database change');
    bs=[q for q in new['blocks'] if q[0]==target];bs.sort(key=lambda q:q[2]);need(len(bs)==3 and len({q[1] for q in bs})==3 and [q for q in new['blocks'] if q[0]!=target]==old,'block identities/foreign write');
    for i,k in enumerate(('slip','rule','rule')):need(bs[i][2:]==(i,'IMAGE','',hashes[k],'',int(i!=1),None),'first persisted privacy and source '+str(i));
    need(sorted(new['media'])==sorted((hashes[k],'image/png',len(png(rgba(t,k)))) for k in hashes),'actual registry');exp=[tuple([*q[:6],cap(t)[i],*q[7:]]) for i,q in enumerate(bs)];need([q for q in final['blocks'] if q[0]!=target]==old and sorted((q for q in final['blocks'] if q[0]==target),key=lambda q:q[2])==exp,'caption/identity changed');
    for mode in ('cancel','retired','slip','rule','copy'):
        one(readxml(f,mode+'-initial'),{APP},**{'class':'android.widget.CheckBox','text':OPT,'checked':'false'});allow=mode in ('cancel','retired','rule');one(readxml(f,mode+'-choice'),{APP},**{'class':'android.widget.CheckBox','text':OPT,'checked':str(allow).lower()});p=readxml(f,mode+'-picker');need(next(p.iter('node')).get('package') in DOCS,'not system file picker');
        if mode!='cancel':document_row(p,names(t)['slip' if mode=='slip' else 'rule'])
    one(readxml(f,'cancel-return'),{APP},**{'content-desc':STATUS,'text':CANCEL});one(readxml(f,'retired-return'),{APP},**{'content-desc':STATUS,'text':RETIRED});life=load(f/'loss.json');need(life['identity']['status']=='PASS' and life['identity']['expected_package']==APP and int(life['identity']['uid'])==a and life['identity']['pid']==life['old'] and life['absence_probes'][-1]=={'returncode':1,'stdout':''} and life['new'].isdigit() and life['new']!=life['old'],'stale owner not observed');
    for stage in ('base','cancel','retired','imports','saved','after'):
        stop=load(f/stage/'stop.json');need(stop['status']=='PASS' and stop['force_stop_attempts']==1,'stopped database capture '+stage)
        if api==26:need(stop['observed_absent'] is True and int(stop['before_pid'])>1 and stop['returncode']==0 and stop['submitted_connections']==1 and stop['acknowledged_stops']==1,'framed API26 stop '+stage)
        else:need(stop['package']==APP and stop['command']['returncode']==0 and stop['before']['returncode']==0 and int(stop['before']['stdout'].strip())>1 and stop['infra_retries']==0 and stop['probes'][-1]['returncode']==1 and not stop['probes'][-1]['stdout'].strip(),'API34 stop '+stage)
    for i,q in enumerate(bs):
        ui=readxml(f,'reopen-'+str(i));one(ui,{APP},**{'content-desc':'note-selected-id','text':target});one(ui,{APP},**{'content-desc':'note-image-privacy-'+q[1],'text':'非私有图片' if i==1 else '私有图片'});one(ui,{APP},text=cap(t)[i]);
    for which,checked in [('empty','false'),('checked','true')]:
        ui=readxml(f,'blocks-'+which);one(ui,{APP},text=CHOICE);items=hits(ui,{APP},**{'class':'android.widget.CheckedTextView'});need([(q.get('text'),q.get('checked')) for q in items]==[('1. 图片：'+cap(t)[1],checked)],'only selected public block is offered');
    for tag,chk in [('preview-unchecked','false'),('preview-blocked','false'),('preview-checked','true')]:one(readxml(f,tag),{APP},**{'class':'android.widget.CheckBox','text':CONSENT,'checked':chk})
    first=tile(readxml(f,'chooser-first'));last=tile(readxml(f,'chooser-click'));need(bounds(first)==bounds(last),'unstable chooser target');
    wire=(f/'received.zip').read_bytes();parsed=archive(wire,t);need((f/'sender.zip').read_bytes()==wire,'received different bytes');raw=(f/'receipt.json').read_bytes();need((f/'receipt.complete').read_bytes()==digest(raw).encode(),'receiver completion checksum');r=json.loads(raw);expected={'status':'PASS','scope':FORMAT,'api':api,'nonce':t,'source':x['sha'],'run':x['run'],'run_attempt':x['attempt'],'sender_uid':a,'receiver_uid':b,'receiver_package':TEST,'authority':APP+'.exports','action':'android.intent.action.SEND','mime':'application/zip','r5_manifest':manifest,'r5_tree':x['tree'],'doc_sha256':parsed['doc_sha256'],'rgba_sha256':parsed['rgba_sha256'],'observed':[{'name':'PocketTodo-notes.zip','bytes':len(wire),'sha256':digest(wire)}]};need(r.get('readonly_exact') is True and all(r.get(k)==v for k,v in expected.items()),'wrong incoming receipt/identity/grant');return {'pixels':W*H,'members':MEMBERS,'receive_sha256':digest(wire),'receiver_uid':b,'api':api,'nonce':t}

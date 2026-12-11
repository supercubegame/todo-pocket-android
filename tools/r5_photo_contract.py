"""Independent replay for one synthetic ordinary UI selection. No Android SDK, Pillow or sender callbacks."""
import hashlib, io, json, re, shlex, shutil, sqlite3, struct, tempfile, zipfile, zlib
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
def contains(outer,inner):
    l,t,r,b=bounds(outer);x,y,u,v=bounds(inner)
    return l<=x<u<=r and t<=y<v<=b

def document_target(root,name):
    tops=root.findall('node')
    need(len(tops)==1 and tops[0].get('package') in DOCS,'not system file picker')
    top=tops[0]; owner=top.get('package')
    need(re.fullmatch(r'(?:rule|slip)[0-9a-f]{8}\.png',name),'not a generated fixture name')
    title=one(top,{owner},text=name,**{'resource-id':'android:id/title','class':'android.widget.TextView'})
    need([n for n in top.iter('node') if visible(n) and n.get('text')==name]==[title],'ambiguous document text')
    area=one(top,{owner},**{'resource-id':owner+':id/dir_list'})
    need(area.get('class') in ('android.widget.GridView','android.widget.ListView',
         'android.support.v7.widget.RecyclerView','androidx.recyclerview.widget.RecyclerView'),'not a file list')
    parents={ch:n for n in top.iter('node') for ch in n}; path=[title]
    while path[-1] in parents:path.append(parents[path[-1]])
    need(area in path and path.index(area)>=2,'file outside its row in system list')
    idx=path.index(area);row=path[idx-1]
    need(all(n.get('package')==owner and visible(n) and contains(n,title) for n in path),'file title not contained in owned visible row')
    need(contains(area,row) and bounds(area)!=bounds(row),'whole list is not a file row')
    need(all(n.get('clickable')!='true' for n in path[:idx-1]),'nested file title action')
    labels=[n for n in row.iter('node') if n.get('resource-id')=='android:id/title' and visible(n)]
    need(labels==[title],'multiple file titles in one row')
    if row.get('clickable')!='true':
        # API26 dispatches grid item taps from RecyclerView, without setting clickable on the item.
        plate=parents[title];thumbs=hits(row,{owner},**{'resource-id':owner+':id/thumbnail','class':'android.widget.FrameLayout'})
        need(owner=='com.android.documentsui' and area.get('class')=='android.support.v7.widget.RecyclerView'
             and row.get('class')=='android.widget.LinearLayout' and plate.get('resource-id')==owner+':id/nameplate'
             and plate.get('class')=='android.widget.RelativeLayout' and len(thumbs)==1
             and parents.get(plate) is parents.get(thumbs[0]) and parents.get(parents.get(plate)) is row
             and contains(row,plate) and contains(row,thumbs[0]) and bounds(thumbs[0])[3]<=bounds(plate)[1],
             'non-actionable or unrecognized grid tile')
    x,y,r,b=bounds(title);cx,cy=(x+r)//2,(y+b)//2
    def covers(n):
        l,t,r,b=bounds(n)
        return n.get('visible-to-user')!='false' and l<=cx<r and t<=cy<b
    for child,parent in zip(path,path[1:]):
        children=list(parent);i=children.index(child)
        for j,other in enumerate(children):
            if other is child or not covers(other):continue
            # Later siblings can cover the title even when disabled. A plain backing view is not a control.
            need(j<i and parent is not area and all(not covers(v) or
                 (v.get('package')==owner and v.get('clickable')!='true' and not v.get('text') and not v.get('content-desc'))
                 for v in other.iter('node')),'overlapping file target')
    stamp=tuple((n.get('package'),n.get('class'),n.get('resource-id',''),n.get('clickable',''),bounds(n)) for n in path)
    return title,stamp

def document_pair(first,second,name):
    _,a=document_target(first,name);n,b=document_target(second,name)
    need(a==b,'moving picker target or changed owner');return n

def image_view(root,target):
    tops=root.findall('node');need(len(tops)==1 and tops[0].get('package')==APP,'not the note window')
    need(one(root,{APP},**{'content-desc':'note-selected-id'}).get('text')==target,'wrong selected note owner')
    panel=one(root,{APP},**{'class':'android.widget.ScrollView'})
    tagged=[n for n in root.iter('node') if visible(n) and n.get('content-desc','').startswith('note-image-')]
    inside=set(panel.iter('node'))
    need(all(n in inside and n.get('package')==APP and contains(panel,n) for n in tagged),'unowned or out-of-viewport image control')
    marks={}
    for n in tagged:
        desc=n.get('content-desc')
        if desc.startswith('note-image-privacy-'):
            key=desc.removeprefix('note-image-privacy-')
            need(re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',key) and key not in marks
                 and n.get('class')=='android.widget.TextView' and n.get('text') in ('私有图片','非私有图片'),'invalid or duplicate privacy label')
            marks[key]=n.get('text')
    # Empty label sets can occur between different thumbnails. Include all visible content, not just privacy.
    signature=(bounds(panel),tuple((n.get('class'),n.get('content-desc',''),n.get('text',''),bounds(n))
                     for n in panel.iter('node') if visible(n) and (n.get('content-desc') or n.get('text'))))
    return panel,marks,signature

def _receiver_tile(root):
    tops=root.findall('node');need(len(tops)==1 and tops[0].get('package') in SYSTEM,'not a system chooser')
    top=tops[0];owner=top.get('package');label=one(top,{owner},text=LABEL)
    par={ch:n for n in top.iter('node') for ch in n};path=[label]
    while path[-1] in par:path.append(par[path[-1]])
    need(all(n.get('package')==owner and visible(n) and contains(n,label) for n in path),'unowned or clipped receiver path')
    need([n for n in top.iter('node') if n.get('visible-to-user')!='false' and LABEL in (n.get('text'),n.get('content-desc'))]==[label],'ambiguous receiver label')
    def unobstructed(target,chain):
        l,t,u,b=bounds(target);x,y=(l+u)//2,(t+b)//2
        need(all(contains(n,target) for n in chain),'clipped receiver tap area')
        for child,parent in zip(chain,chain[1:]):
            for other in parent:
                if other is child or other.get('visible-to-user')=='false':continue
                a,v,e,f=bounds(other);need(not (a<=x<e and v<=y<f),'overlapping receiver target')
    target=label;unobstructed(label,path)
    if owner=='com.android.intentresolver':
        # Android 14 shows both the package and label. Only this exact two-line item is actionable.
        need(len(path)>=4,'incomplete two-line receiver');row,band,grid=path[1:4]
        need(row.get('resource-id')=='android:id/item' and row.get('class')=='android.widget.LinearLayout' and row.get('clickable')=='true' and row.get('scrollable')!='true' and not row.get('text') and not row.get('content-desc'),'wrong resolver item')
        need(band.get('class')=='android.widget.LinearLayout' and band.get('clickable')!='true' and grid is one(top,{owner},**{'class':'android.widget.GridView','resource-id':'android:id/resolver_list'}) and contains(grid,band) and contains(band,row) and bounds(band)!=bounds(row),'receiver outside resolver grid')
        shape=[('android:id/icon','android.widget.ImageView',''),('android:id/text1','android.widget.TextView',TEST),('android:id/text2','android.widget.TextView',LABEL)]
        cells=list(row);need(len(cells)==3 and cells[2] is label and [(n.get('resource-id'),n.get('class'),n.get('text','')) for n in cells]==shape,'two-line receiver identity mismatch')
        need(all(not len(n) and n.get('package')==owner and visible(n) and contains(row,n) and n.get('clickable')=='false' and n.get('scrollable')!='true' and not n.get('content-desc') for n in cells) and bounds(cells[0])[3]<=bounds(cells[1])[1] and bounds(cells[1])[3]<=bounds(label)[1],'unsafe receiver components')
        # The two text lines identify this exact item. Tap its verified icon, not its bottom caption.
        target=cells[0];unobstructed(target,[target,*path[1:]])
    else:
        row=label
        while row.get('clickable')!='true':
            need(row in par and row.get('package')==owner and row.get('scrollable')!='true','no receiver-only action');row=par[row]
        sub=list(row.iter('node'));need(row is not top and len(sub)<=64 and all(v.get('package')==owner and v.get('scrollable')!='true' and not any(k in v.get('class','') for k in ('ListView','GridView','RecyclerView')) and (v is row or v.get('clickable')!='true') and all(v.get(k,'') in ('',LABEL) for k in ('text','content-desc')) for v in sub),'shared receiver tile')
    stamp=tuple((n.get('package'),n.get('class'),n.get('resource-id',''),n.get('text',''),n.get('content-desc',''),n.get('clickable',''),bounds(n)) for n in row.iter('node'))
    return target,stamp

def tile(root):return _receiver_tile(root)[0]

def tile_pair(first,second):
    _,before=_receiver_tile(first);target,after=_receiver_tile(second)
    need(before==after,'unstable chooser target');return target

DB_FILES=(DB,DB+'-wal',DB+'-shm',DB+'-journal')
# Read this fixed disposable database before re-picking, in ONE transaction, without killing the
# original process or clearing the last per-file choice. Hex cells avoid delimiter/newline ambiguity.
COPY_TABLES={'notes':'id activity_id title','blocks':'note_id id position kind text asset_id caption private original_asset_id',
             'media':'id mime bytes','revision':'id value'}
COPY_SQL=('PRAGMA query_only=ON;\nBEGIN;\nPRAGMA query_only;\n'+''.join(
    "SELECT '"+table+"',"+','.join("typeof("+col+")||':'||hex("+col+")" for col in cols.split())+
    ' FROM '+table+' ORDER BY rowid;\n' for table,cols in COPY_TABLES.items())+"SELECT 'END';\nCOMMIT;\n").encode('ascii')
COPY_ARG=['shell','-T',"run-as "+APP+" sqlite3 -batch -bail 'file:databases/"+DB+"?mode=ro'"]

def read_copy_rows(raw):
    lines=raw.decode('ascii').splitlines();need(len(lines)>2 and lines[0]=='1' and lines[-1]=='END','incomplete before-copy transaction')
    result={k:[] for k in COPY_TABLES}
    for line in lines[1:-1]:
        name,*cells=line.split('|');need(name in result and len(cells)==len(COPY_TABLES[name].split()),'invalid before-copy row')
        row=[]
        for cell in cells:
            kind,sep,h=cell.partition(':');need(sep and re.fullmatch(r'(?:[0-9A-F]{2})*',h) and kind in ('text','integer','null'),'invalid typed cell')
            value=bytes.fromhex(h).decode();need(kind!='null' or not value,'invalid null cell');row.append(None if kind=='null' else int(value) if kind=='integer' else value)
        result[name].append(tuple(row))
    return result

def before_copy(f,t,target,ids):
    live=read_copy_rows((f/'copy-before.rows').read_bytes());base=states(f,'base')
    by=lambda d:[q for q in d['blocks'] if q[0]!=target]
    b=sorted((q for q in live['blocks'] if q[0]==target),key=lambda q:q[2]);imgs=[png(rgba(t,k)) for k in ('slip','rule')]
    need(len(ids)==len(set(ids))==2 and [q[1] for q in b]==list(ids),'before-copy UI and stored block IDs differ')
    need(live['notes']==base['notes'] and len(base['notes'])==2 and base['notes'][1][0]==target and by(live)==base['blocks'] and not any(q[0]==target for q in base['blocks']),'before-copy wrong note or sibling')
    for i,raw in enumerate(imgs):need(b[i][2:]==(i,'IMAGE','',digest(raw),'',1-i,None),'before-copy wrong stored photo')
    need(sorted(live['media'])==sorted((digest(im),'image/png',len(im)) for im in imgs),'before-copy media registry')
    need(len(live['revision'])==1 and live['revision'][0][0]==1 and type(live['revision'][0][1]) is int and live['revision'][0][1]>base['revision'][0][1],'before-copy revision')
    return live

def copy_delta(pre,post,target,ids):
    b=sorted((q for q in post['blocks'] if q[0]==target),key=lambda q:q[2]);a=sorted((q for q in pre['blocks'] if q[0]==target),key=lambda q:q[2])
    need(len(b)==3 and len(a)==2 and [q[1] for q in b]==list(ids) and len(set(ids))==3 and b[:2]==a,'repeat did not append one distinct block to the observed note')
    need(b[2][2:]==(2,'IMAGE','',a[1][5],'',1,None),'repeat must reuse bytes but not permission')
    need(post['media']==pre['media'] and post['notes']==pre['notes'] and [q for q in post['blocks'] if q[0]!=target]==[q for q in pre['blocks'] if q[0]!=target],'repeat changed media, note identity or sibling')
    need(post['revision']==[(1,pre['revision'][0][1]+1)],'repeat revision is not one note write')

def states(f,stage):
    d=f/stage;files=(d/'directory.txt').read_text().splitlines();need(files.count(DB)==1 and len(files)==len(set(files)),'database directory receipt');want=set(files)&set(DB_FILES);need({p.name for p in d.glob('*.db*')}==want,'missing or unexpected DB companion');
    with tempfile.TemporaryDirectory() as td:
        # Recovery of a captured hot rollback journal may need writes, only in this throwaway copy.
        to=Path(td);[shutil.copyfile(d/n,to/n) for n in want];db=sqlite3.connect((to/DB).as_uri()+'?mode=rw',uri=True)
        try:
            need(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)] and not db.execute('PRAGMA foreign_key_check').fetchall(),'database integrity');ts=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")];need({'categories','activities','notes','blocks','media','revision','ledger'}<=set(ts),'incomplete business database');return {n:db.execute('SELECT * FROM "'+n.replace('"','""')+'" ORDER BY rowid').fetchall() for n in ts}
        finally:db.close()

def stop_check(f,stage,api):
    stop=load(f/stage/'stop.json');need(stop['status']=='PASS' and stop['force_stop_attempts']==1,'stopped database capture '+stage)
    if api==26:need(stop['observed_absent'] is True and int(stop['before_pid'])>1 and stop['returncode']==0 and stop['submitted_connections']==1 and stop['acknowledged_stops']==1,'framed API26 stop '+stage)
    else:need(stop['package']==APP and stop['command']['returncode']==0 and stop['before']['returncode']==0 and int(stop['before']['stdout'].strip())>1 and stop['infra_retries']==0 and stop['probes'][-1]['returncode']==1 and not stop['probes'][-1]['stdout'].strip(),'API34 stop '+stage)

def verify_snapshot(f,stage):
    d=f/stage;names=(d/'directory.txt').read_text().splitlines();parts=['directory']+[n for n in DB_FILES if n in names]
    seq=load(d/'acquired.json');need(DB in parts and set(seq)==set(parts) and all(type(seq[n])==int for n in parts) and [seq[n] for n in parts]==list(range(seq['directory'],seq['directory']+len(parts))),'wrong stopped snapshot inventory')
    for n in parts:
        p=f/'commands'/f'{seq[n]:04d}';m=load(p.with_suffix('.json'));out=p.with_suffix('.out').read_bytes();err=p.with_suffix('.err').read_bytes();directory=n=='directory'
        argv=['shell','-n','-T','run-as',APP,'ls','databases'] if directory else ['exec-out','run-as',APP,'cat','databases/'+n]
        need(m['stage']=='stop-and-copy-'+stage and m['argv']==['adb','-s','emulator-5554',*argv] and m.get('exit')==0 and m.get('attempts')==1 and not m.get('timeout') and m['stdout']==digest(out) and not err and m['stderr']==digest(err),'wrong stopped snapshot source')
        need(out.decode().strip().splitlines()==names if directory else out==(d/n).read_bytes(),'stopped snapshot bytes differ')
    return seq['directory']

def copy_acquisitions(f,t,target,sibling,ids):
    ctx=load(f/'copy-trace.json');need(ctx['nonce']==t and ctx['target']==target and ctx['sibling']==sibling and ctx['prior']==ids[:2],'copy context identity')
    ui,query,tap,observed=[ctx[k] for k in ('before_ui','query','tap','observed')];need(all(type(i)==int for i in (ui,query,tap,observed)) and 0<ui<query<tap-2<tap<observed,'copy action order')
    def command(i,stage,argv,stdin=None):
        p=f/'commands'/f'{i:04d}';meta=load(p.with_suffix('.json'));out=p.with_suffix('.out').read_bytes();err=p.with_suffix('.err').read_bytes()
        need(meta['stage']==stage and meta['argv']==['adb','-s','emulator-5554',*argv] and meta.get('exit')==0 and meta.get('attempts')==1 and not meta.get('timeout') and meta['stdout']==digest(out) and not err and meta['stderr']==digest(err) and meta.get('stdin_sha256')==(digest(stdin) if stdin is not None else None),'wrong copy acquisition '+str(i));return out
    def frame(i,stage,label):
        p='/data/local/tmp/r5-'+t+'-'+str(i-1)+'.xml';r=ET.fromstring(command(i,stage,['exec-out','uiautomator dump '+p+' >/dev/null && cat '+p]))
        need(ET.tostring(r)==ET.tostring(readxml(f,label)),'copy frame does not match raw '+label);return r
    a,b=ctx['rule_probe'],ctx['copy_probe'];need(type(a)==type(b)==int and 0<a<ui and observed<b,'copy process probe order')
    pid_argv=['shell','-n','-T','pidof',APP];pid=command(a,'rule-session',pid_argv).strip();need(re.fullmatch(rb'[1-9][0-9]*',pid) and int(pid)>1 and command(b,'picker-copy',pid_argv).strip()==pid,'rule and repeat process mismatch')
    prior=frame(ui,'before-copy','copy-before-ui');need(image_view(prior,target)[1].get(ids[1])=='非私有图片','original public rule was not observed before copy')
    need(command(query,'before-copy',COPY_ARG,COPY_SQL)==(f/'copy-before.rows').read_bytes(),'before-copy raw query differs')
    first=frame(tap-2,'picker-copy','copy-picker-first');second=frame(tap-1,'picker-copy','copy-picker');title=document_pair(first,second,names(t)['rule']);l,y,r,bottom=bounds(title)
    command(tap,'picker-copy',['shell','-n','-T','input','tap',str((l+r)//2),str((y+bottom)//2)])
    frame(observed,'picker-copy','copy-result');need(b<verify_snapshot(f,'imports'),'snapshot is not after the copy')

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

SOURCE_POINTS=('media-before-repeat','media-after-receipt')
SOURCE_READ_BUDGET=15

def source_reference(t,kind):
    # No directory listing, user-supplied filename, arbitrary package or real-device input.
    need(bool(re.fullmatch('[a-f0-9]{32}',t)) and kind in ('slip','rule'),'invalid synthetic media key')
    expected=png(rgba(t,kind))
    return expected,'files/media/'+digest(expected)

def original_read_args(expected,path):
    need(type(expected) is bytes and 0<len(expected)<65536 and path=='files/media/'+digest(expected),'invalid original file path')
    # Both versions already use wc -c and cat for the receiver. Android 8 head lacks -c.
    # Preview-private content-addressed media is immutable. Check regular file and exact length before streaming.
    body=('set -eu; p='+path+'; [ -f "$p" ] && [ ! -L "$p" ] || exit 66; '
          'n=$(wc -c < "$p"); [ "$n" -eq '+str(len(expected))+' ] || exit 65; exec cat "$p"')
    return ['exec-out','run-as '+APP+' sh -c '+shlex.quote(body)]

def verify_source_bytes(f,t):
    """Four raw reads anchored to existing, independently checked UI/receipt command numbers."""
    ctx=load(f/'copy-trace.json'); reads=load(f/'transfers.json'); result={}
    anchors=(ctx['query'],reads['received.zip'])
    need(0<anchors[0] and anchors[0]+2<ctx['tap']-2<ctx['tap']<anchors[1],'source sample order')
    for stage,anchor in zip(SOURCE_POINTS,anchors,strict=True):
        result[stage]={}
        for offset,kind in enumerate(('slip','rule'),1):
            expected,path=source_reference(t,kind); seq=anchor+offset
            p=f/'commands'/f'{seq:04d}'
            need(p.with_suffix('.json').is_file(),'missing sender original sample: '+stage+'/'+kind)
            meta=load(p.with_suffix('.json'))
            want=['adb','-s','emulator-5554',*original_read_args(expected,path)]
            need(meta.get('stage')==stage,'missing sender original sample: '+stage+'/'+kind)
            need(meta.get('argv')==want,'wrong original file source: '+stage+'/'+kind)
            raw=p.with_suffix('.out').read_bytes(); err=p.with_suffix('.err').read_bytes()
            need(meta.get('budget')==SOURCE_READ_BUDGET and meta.get('exit')==0 and meta.get('attempts')==1
                 and not meta.get('timeout') and 'stdin_sha256' in meta and meta['stdin_sha256'] is None
                 and not err and meta.get('stderr')==digest(err) and meta.get('stdout')==digest(raw),'failed original file acquisition: '+stage+'/'+kind)
            need(raw==expected,'stored original bytes differ: '+stage+'/'+kind)
            result[stage][kind]={'command':seq,'bytes':len(raw),'sha256':digest(raw)}
    return result

def replay(f,m,manifest,api):
    need(not any((f/p).exists() for p in ('first-failure.json','failed-copy','diagnostic-errors.json')),'failed attempt cannot promote')
    x=m['identity'];t=token(m,manifest,api);z=load(f/'scope.json');verify_transfers(f);need(z=={'identity':x,'manifest':manifest,'api':api,'nonce':t,'package':APP,'receiver':TEST},'photo source/run/attempt/API mismatch');a=int((f/'sender.uid').read_text());b=int((f/'receiver.uid').read_text());need(a>=10000 and b>=10000 and a!=b,'distinct actual UIDs');
    base=states(f,'base');need(states(f,'cancel')==base and states(f,'retired')==base,'cancel or retired owner changed business data');notes=base['notes'];need(len(notes)==2 and notes[0][0]!=notes[1][0] and notes[0][1:]==notes[1][1:] and notes[0][2]=='Same'+t[:8],'two same-title notes');sibling,target=notes[0][0],notes[1][0];need(len(base['activities'])==1 and base['activities'][0][0]==notes[0][1] and base['activities'][0][3]=='Campaign'+t[:8],'activity ownership');old=base['blocks'];need(len(old)==1 and old[0][0]==sibling and old[0][2:]==(0,'TEXT','Other'+t,None,'',0,None) and not base['media'],'independent sibling content');
    hashes={k:digest(png(rgba(t,k))) for k in ('slip','rule')};need(hashes['slip']!=hashes['rule'],'separable images');new=states(f,'imports');final=states(f,'media-saved');after=states(f,'after');need(states(f,'saved')==after,'share or reopening changed business data');need(base.keys()==new.keys()==final.keys() and all(new[k]==base[k] for k in base if k not in ('revision','blocks','media')) and all(final[k]==new[k] for k in new if k not in ('revision','blocks')),'unrelated database change');
    bs=[q for q in new['blocks'] if q[0]==target];bs.sort(key=lambda q:q[2]);need(len(bs)==3 and len({q[1] for q in bs})==3 and [q for q in new['blocks'] if q[0]!=target]==old,'block identities/foreign write');
    for i,k in enumerate(('slip','rule','rule')):need(bs[i][2:]==(i,'IMAGE','',hashes[k],'',int(i!=1),None),'first persisted privacy and source '+str(i));
    need(sorted(new['media'])==sorted((hashes[k],'image/png',len(png(rgba(t,k)))) for k in hashes),'actual registry');exp=[tuple([*q[:6],cap(t)[i],*q[7:]]) for i,q in enumerate(bs)];need([q for q in final['blocks'] if q[0]!=target]==old and sorted((q for q in final['blocks'] if q[0]==target),key=lambda q:q[2])==exp,'caption/identity changed');
    for mode in ('cancel','retired','slip','rule','copy'):
        one(readxml(f,mode+'-initial'),{APP},**{'class':'android.widget.CheckBox','text':OPT,'checked':'false'});allow=mode in ('cancel','retired','rule');one(readxml(f,mode+'-choice'),{APP},**{'class':'android.widget.CheckBox','text':OPT,'checked':str(allow).lower()});p=readxml(f,mode+'-picker');need(next(p.iter('node')).get('package') in DOCS,'not system file picker');
        if mode!='cancel':document_pair(readxml(f,mode+'-picker-first'),p,names(t)['slip' if mode=='slip' else 'rule'])
    ids=[q[1] for q in bs];copy_acquisitions(f,t,target,sibling,ids);pre=before_copy(f,t,target,ids[:2]);copy_delta(pre,new,target,ids)
    known={}
    for i,mode in enumerate(('slip','rule','copy')):
        _,marks,_=image_view(readxml(f,mode+'-result'),target);expected='非私有图片' if i==1 else '私有图片';need(set(marks)-set(known)=={ids[i]} and marks[ids[i]]==expected and all(marks[k]==known[k] for k in marks.keys() & known.keys()),'observed new block does not match stored privacy '+mode);known[ids[i]]=expected
    one(readxml(f,'cancel-return'),{APP},**{'content-desc':STATUS,'text':CANCEL});one(readxml(f,'retired-return'),{APP},**{'content-desc':STATUS,'text':RETIRED});life=load(f/'loss.json');need(life['identity']['status']=='PASS' and life['identity']['expected_package']==APP and int(life['identity']['uid'])==a and life['identity']['pid']==life['old'] and life['absence_probes'][-1]=={'returncode':1,'stdout':''} and life['new'].isdigit() and life['new']!=life['old'],'stale owner not observed');
    for stage in ('base','cancel','retired','imports','saved','after'):stop_check(f,stage,api)
    for i,q in enumerate(bs):
        ui=readxml(f,'reopen-'+str(i));one(ui,{APP},**{'content-desc':'note-selected-id','text':target});one(ui,{APP},**{'content-desc':'note-image-privacy-'+q[1],'text':'非私有图片' if i==1 else '私有图片'});one(ui,{APP},text=cap(t)[i]);
    import r5_daily_resume as daily
    resumed=daily.replay(f,m,manifest,api,target,notes[1][1]);final_text=daily.words(t)[2]
    for which,checked in [('empty','false'),('checked','true')]:
        ui=readxml(f,'blocks-'+which);one(ui,{APP},text=CHOICE);items=hits(ui,{APP},**{'class':'android.widget.CheckedTextView'});need([(q.get('text'),q.get('checked')) for q in items]==[('1. 图片：'+cap(t)[1],checked),('2. 文字：'+final_text,'false')],'only selected public block may be checked');
    for tag,chk in [('preview-unchecked','false'),('preview-blocked','false'),('preview-checked','true')]:one(readxml(f,tag),{APP},**{'class':'android.widget.CheckBox','text':CONSENT,'checked':chk})
    tile_pair(readxml(f,'chooser-first'),readxml(f,'chooser-click'));
    wire=(f/'received.zip').read_bytes();parsed=archive(wire,t);need((f/'sender.zip').read_bytes()==wire,'received different bytes');raw=(f/'receipt.json').read_bytes();need((f/'receipt.complete').read_bytes()==digest(raw).encode(),'receiver completion checksum');r=json.loads(raw);expected={'status':'PASS','scope':FORMAT,'api':api,'nonce':t,'source':x['sha'],'run':x['run'],'run_attempt':x['attempt'],'sender_uid':a,'receiver_uid':b,'receiver_package':TEST,'authority':APP+'.exports','action':'android.intent.action.SEND','mime':'application/zip','r5_manifest':manifest,'r5_tree':x['tree'],'doc_sha256':parsed['doc_sha256'],'rgba_sha256':parsed['rgba_sha256'],'observed':[{'name':'PocketTodo-notes.zip','bytes':len(wire),'sha256':digest(wire)}]};need(r.get('readonly_exact') is True and all(r.get(k)==v for k,v in expected.items()),'wrong incoming receipt/identity/grant');originals=verify_source_bytes(f,t);return {'ordinary_resume':resumed,'sender_originals':originals,'pixels':W*H,'members':MEMBERS,'receive_sha256':digest(wire),'receiver_uid':b,'api':api,'nonce':t}

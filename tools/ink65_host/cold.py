"""Ordinary MainActivity only. No setup SQL, app relaunch helper after cold open, or retry."""
import sys,re,sqlite3,tempfile,shutil,hashlib,io,traceback
from pathlib import Path
from xml.etree import ElementTree as ET
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import r16_device as old
from r5_photo_device import Wire,keep_failure
from r5_photo_contract import APP,DB,DB_FILES,need,put,load,bounds

PAPERS={'PLAIN':'素纸','RULED':'横线纸','GRID':'方格纸','DOTS':'点阵纸','KRAFT':'牛皮纸'}
def bg(p,x,y):
    if p=='KRAFT':
        k=(31*x+17*y+(x^y))%9;return (219+k,192+k,150+k)
    return {'PLAIN':(251,250,244),'RULED':(167,201,216) if y%32==0 else (255,252,246),'GRID':(197,216,210) if x%24==0 or y%24==0 else (247,251,246),'DOTS':(137,149,160) if x%24<2 and y%24<2 else (246,247,251)}[p]

def fields(m,api,paper='PLAIN'):
    return {'run':m['run'],'nonce':m['nonce'],'api':api,'paper':paper,'activity':'InkAct'+m['nonce'][:8]+str(api)+paper,'title':'InkNote'+m['nonce'][:8],'body':'InkText'+m['nonce'][:8]}

def row(d,ids):
    with tempfile.TemporaryDirectory() as tmp:
        for n in (d/'database').iterdir():
            need(n.name in DB_FILES,'unknown db companion');shutil.copy(n,tmp)
        db=sqlite3.connect('file:'+str(Path(tmp)/DB)+'?mode=ro',uri=True)
        try:
            need(db.execute('pragma integrity_check').fetchall()==[('ok',)],'SQLite integrity')
            notes=db.execute('select n.title,a.title from notes n join activities a on n.activity_id=a.id where n.id=?',(ids['note'],)).fetchall();need(notes==[(ids['title'],ids['activity'])],'owner/note')
            bs=db.execute('select id,kind,text,asset_id,private from blocks where note_id=? order by position',(ids['note'],)).fetchall();need(len(bs)==2 and bs[0][:4]==(ids['text_id'],'TEXT',ids['body'],None) and bs[1][:2]==(ids['image'],'IMAGE') and bs[1][4]==1,'wrong blocks/privacy'); key=bs[1][3];need(re.fullmatch('[0-9a-f]{64}',key),'media id');return key,db.execute('select bytes from media where id=? and mime=?',(key,'image/png')).fetchone()[0]
        finally:db.close()

BRUSHES=('钢笔','铅笔','马克笔','荧光笔')
def brush_samples(p):
    for i,y in enumerate((130,170,210,250)):
        for x in range(395,406):
            for dy in (0,14):
                pos=(x,y+dy);base=bg(p,*pos);a=(255,80+(x*71+y*29)%131,196,82)[i] if dy==0 else 0
                yield pos,tuple((v*a+b*(255-a)+127)//255 for v,b in zip((24,79,113),base))

def ruler_samples(p):
    # Endpoints in page space (180,270) and (300,310); a cancelled anchor at (145,305).
    for i in range(13):
        x,y=180+10*i,270+10*i/3
        yy=round(y);yield (x,yy),(24,79,113)
        for dy in (-10,10):yield (x,yy+dy),bg(p,x,yy+dy)
    for x,y in ((145,305),(162,287),(177,300),(303,320)):yield (x,y),bg(p,x,y)

EDGE_STAGES=('under','over','erased','undo','redo')
def edge_sequence(frames):
    need(len(frames)==5 and len(frames[0])==6,'incomplete erase frames');a,b,c,d,e=frames
    need(all(x!=y for x,y in zip(a,b)) and c==a and d==b and e==a,'edge erase / history / layer mismatch')

def pixels(raw,p='PLAIN'):
    im=Image.open(io.BytesIO(raw));need(im.format=='PNG' and im.size==(900,600),'PNG format');im=im.convert('RGB');need(im.getpixel((230,130))==(24,79,113) and im.getpixel((340,180))==bg(p,340,180),'wrong original page coordinates')

    for y0 in range(48):
        for x0 in range(48):need(im.getpixel((x0,y0))==bg(p,x0,y0),f'wrong paper {p} at {x0},{y0}')
    # Same x on four well separated segments. Stable interior/exterior samples
    # tolerate input coordinate rounding, but cannot confuse widths 8 and 24.
    paper=(251,250,244);blue=(24,79,113);red=(168,67,50)
    for y,ink,wide in [(130,blue,False),(170,red,False),(210,red,True),(250,blue,True)]:
        for dy in (-15,-8,0,8,15):
            expected=ink if dy==0 or (wide and abs(dy)==8) else bg(p,230,y+dy)
            need(im.getpixel((230,y+dy))==expected,f'wrong stroke style y={y} offset={dy}')

    for pos,col in brush_samples(p):need(im.getpixel(pos)==col,f'wrong brush {p} {pos}')

    for pos,col in ruler_samples(p):need(im.getpixel(pos)==col,f'wrong ruler {p} {pos}')

    for x in (305,325,345):
        for y in (100,110):need(im.getpixel((x,y))==((24,79,113) if y==100 else bg(p,x,y)),f'wrong final erased layer {x},{y}')

def verify(d,m,api,paper='PLAIN'):
    ids=load(d/'ids.json');need(all(ids[k]==v for k,v in fields(m,api,paper).items()),'wrong lane');key,n=row(d,ids);raw=(d/'stopped.png').read_bytes();need(len(raw)==n and hashlib.sha256(raw).hexdigest()==key and raw==(d/'cold.png').read_bytes(),'private bytes');pixels(raw,paper)
    with Image.open(io.BytesIO(raw)) as keyboard_image:
        rgb=keyboard_image.convert('RGB')
        for x in (290,300,310):need(rgb.getpixel((x,190))==(24,79,113),'keyboard line missing')
        for pos in ((285,205),(300,199),(315,198)):need(rgb.getpixel(pos)==bg(paper,*pos),'cancelled line or cursor persisted')
    stop=(d/'stop.raw').read_text().splitlines();need(len(stop)==3 and re.fullmatch(r'BEFORE [1-9][0-9]*',stop[0]) and stop[1:]==['STOP 0','ABSENT 1'],'process absent');new=(d/'cold.pid').read_text().strip();need(re.fullmatch('[1-9][0-9]*',new) and new!=stop[0].split()[1],'fresh PID')
    for i,label in enumerate(BRUSHES):
        tree=ET.parse(d/f'brush-{i}.xml');need(sum(n.get('package')==APP and n.get('content-desc')=='选择手记笔刷' and n.get('text')==label for n in tree.iter('node'))==1,'brush selection '+label)
    selector=ET.parse(d/'selected-paper.xml');need(sum(n.get('package')==APP and n.get('content-desc')=='选择手记纸张' and n.get('text')==PAPERS[paper] for n in selector.iter('node'))==1,'saved paper choice XML')
    for stage in ('saved','reopened'):
        for suffix,desc,text,cls in [('note','note-selected-id',ids['note'],None),('privacy','note-image-privacy-'+ids['image'],'私有图片',None),('preview','note-image-'+ids['image'],None,'android.widget.ImageView')]:
            root=ET.parse(d/(stage+'-'+suffix+'.xml'));need(sum(node.get('package')==APP and node.get('content-desc')==desc and (text is None or node.get('text')==text) and (not cls or node.get('class')==cls) for node in root.iter('node'))==1,stage+' '+suffix)
    coords=load(d/'edge-screen-points.json');need(len(coords)==6 and len(set(map(tuple,coords)))==6,'invalid screen probes')
    frames=[]
    for stage in EDGE_STAGES:
        with Image.open(d/('edge-'+stage+'.png')) as f:frames.append([f.convert('RGB').getpixel(tuple(pt)) for pt in coords])
    edge_sequence(frames);return key

def verify_touch(d,m,api,paper):
    import edge_events
    meta=load(d/'edge-window-meta.json');token=m['nonce']+str(api)+paper;need(meta['token']==token,'wrong case window');pid=(d/'stop.raw').read_text().splitlines()[0].split();need(pid==['BEFORE',meta['pid']],'wrong touch process');node=[n for n in ET.parse(d/'board.xml').iter('node') if n.get('package')==APP and n.get('content-desc')=='手记画布'];need(len(node)==1,'missing board geometry');x,y,r,b=bounds(node[0]);k=min((r-x)/900,(b-y)/600);screen=[round((x+r)/2+80*k),round((y+b)/2-140*k)];need(meta['screen']==screen,'wrong target');result=edge_events.parse((d/'edge-window.log').read_text(),token,meta['pid'],screen);need(result['confirmed'],'missing erase mode, wrong point, or no hit: '+str(result));need(not (d/'edge-disable-error.txt').exists(),'log switch cleanup failed');return result

def capture(d,api,m,paper):
    d.mkdir();ids=fields(m,api,paper);w=Wire(d,m['nonce'],api)
    def control(desc,tag=None,**kw):return w.app(tag=tag,scroll=True,**{'content-desc':desc},**kw)
    def observe(stage):
        control('note-selected-id',stage+'-note',text=ids['note']); node=w.app(tag=stage+'-privacy',scroll=True,text='私有图片'); block=node.get('content-desc','').removeprefix('note-image-privacy-');need(old.UUID.fullmatch(block),'private block id');need(ids.setdefault('image',block)==block,'different image');control('note-image-'+block,stage+'-preview',**{'class':'android.widget.ImageView'})
    try:
        w.stage='fixture';old._activity_list(w);w.press('新建分类');w.field('分类名称','InkCat'+m['nonce'][:8]+paper);w.press('保存');old._create_case_activity(w,ids['activity']);old._open_activity(w,ids['activity']);ids['note'],ids['text_id']=old._add_text(w,ids['title'],ids['body'],1)
        w.stage='ordinary-note-ink';w.tap(control('note-ink-open','entry'));w.tap(control('切换画布倍率'));w.tap(control('视口右移'));w.tap(control('视口下移'));x,y,r,b=bounds(control('手记画布','board'));k=min((r-x)/900,(b-y)/600);need(k>0,'canvas bounds');point=lambda u,v:(str(round((x+r)/2+(u-450)*k)),str(round((y+b)/2+(v-300)*k)));draw=lambda v:w.sh('input','swipe',*point(300,v),*point(380,v),'300')
        def select(label):
            w.tap(control('手记笔色和线宽'));w.press(label);control('手记画布')
        draw(180);w.tap(control('选择手记纸张'));w.tap(w.app(text=PAPERS[paper],**{'class':'android.widget.CheckedTextView'}));control('选择手记纸张',tag='selected-paper',text=PAPERS[paper]);select('砖红色');draw(260);select('粗线宽（24）');draw(340);select('海蓝色');draw(420);select('标准线宽（8）')
        for i,label in enumerate(BRUSHES):
            w.tap(control('选择手记笔刷'));w.tap(w.app(text=label,**{'class':'android.widget.CheckedTextView'}));control('选择手记笔刷',tag=f'brush-{i}',text=label);v=180+80*i;w.sh('input','swipe',*point(640,v),*point(720,v),'300')
        w.tap(control('选择手记笔刷'));w.tap(w.app(text='钢笔',**{'class':'android.widget.CheckedTextView'}));select('两点直尺');w.sh('input','tap',*point(170,530));select('退出两点直尺');select('两点直尺');w.sh('input','tap',*point(240,460));w.sh('input','tap',*point(480,540));w.press('撤销');w.press('重做')
        select('退出两点直尺');coords=[list(map(int,point(2*xx-120,2*yy-80))) for xx in (305,325,345) for yy in (100,110)];put(d/'edge-screen-points.json',coords)
        def snap(stage):
            control('手记画布');(d/('edge-'+stage+'.png')).write_bytes(w.cmd('exec-out','screencap','-p'))
        def segment():w.sh('input','swipe',*point(480,120),*point(580,120),'300')
        segment();snap('under');w.tap(control('选择手记笔刷'));w.tap(w.app(text='荧光笔',**{'class':'android.widget.CheckedTextView'}));select('砖红色');select('粗线宽（24）');segment();snap('over');button=w.app(tag='edge-erase-button',text='整笔擦除');screen=tuple(map(int,point(530,160)));pid=w.sh('pidof',APP);need(pid.isdigit(),'one app PID');token=m['nonce']+str(api)+paper
        put(d/'edge-window-meta.json',{'pid':pid,'token':token,'screen':screen});w.sh('setprop','log.tag.Ink65Touch','DEBUG');w.sh('log','-t','Ink65Gate','BEGIN'+token)
        try:
            w.tap(button);w.sh('input','tap',*map(str,screen))
        finally:
            import sys
            failing=sys.exc_info()[0] is not None
            try:
                w.sh('log','-t','Ink65Gate','END'+token);(d/'edge-window.log').write_bytes(w.cmd('logcat','-d','-v','threadtime','-b','main','Ink65Gate:I','Ink65Touch:D','*:S'))
            except Exception as exc:
                (d/'edge-log-error.txt').write_text(str(exc))
                if not failing:raise
            finally:
                try:w.sh('setprop','log.tag.Ink65Touch','SUPPRESS')
                except Exception as exc:(d/'edge-disable-error.txt').write_text(str(exc))
        snap('erased');w.press('撤销');snap('undo');w.press('重做');snap('redo')
        w.stage='keyboard-line';w.tap(control('选择手记笔刷'));w.tap(w.app(text='钢笔',**{'class':'android.widget.CheckedTextView'}));select('海蓝色');select('标准线宽（8）')
        def keyboard():
            w.tap(control('手记笔色和线宽'));w.press('键盘画线');control('键盘画线：方向键移动，回车选起点和终点，Esc 退出')
        keyboard();w.sh('input','keyevent','66','20','20','111');keyboard();w.sh('input','keyevent','66','22','22','22','66','111');control('手记画布');w.stage='save-private'
        w.press('加入笔记（私有）');observe('saved');put(d/'ids.json',ids)
        w.stage='force-stop';script=f'''p=$(pidof {APP}) || exit 11; echo BEFORE $p; am force-stop {APP} || exit 12; echo STOP 0; q=$(pidof {APP}); r=$?; [ "$r" = 1 ] && [ -z "$q" ] || exit 13; echo ABSENT 1''';(d/'stop.raw').write_bytes(w.cmd('shell','-n','-T',script));dbdir=d/'database';dbdir.mkdir();names=w.sh('run-as',APP,'ls','databases').splitlines();need(DB in names,'primary DB missing');
        for n in DB_FILES:
            if n in names:(dbdir/n).write_bytes(w.private(APP,'databases/'+n))
        key,n=row(d,ids);file='files/media/'+key;(d/'stopped.png').write_bytes(w.private(APP,file));pixels((d/'stopped.png').read_bytes(),paper)
        w.stage='cold-reopen';old._open_activity(w,ids['activity']);old._choose_note(w,1,ids['title'],ids['note']);observe('reopened');(d/'cold.pid').write_text(w.sh('pidof',APP));(d/'cold.png').write_bytes(w.private(APP,file));verify(d,m,api,paper);verify_touch(d,m,api,paper)
    except Exception as exc:
        keep_failure(w,exc,traceback.format_exc());raise

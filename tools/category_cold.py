"""Ordinary category identity precondition, not saved-view/settlement acceptance."""
import os,re,sys,json,hashlib,tempfile,shutil,sqlite3,traceback
from pathlib import Path
from xml.etree import ElementTree as ET
from r5_photo_contract import APP,STATUS,DB,DB_FILES,need,put
from task6466_hosted import load_pair
from task6466_execution import SubprocessAdapter,inspect_device,install,installed_readback,TEST_PACKAGE
from r5_photo_device import Wire,keep_failure
from r16_device import _activity_list
def sealed():
 s=Path(os.environ['RUNNER_TEMP'])/'pair';p=load_pair(s);need(p['source_commit']==os.environ['GITHUB_SHA'] and p['run_id']==os.environ['GITHUB_RUN_ID'] and str(p['run_attempt'])=='1','wrong sealed build');return s,p
def identity(db,ids,old,new,title):
 a,b,x,y=ids;need(min(ids)>0 and a!=b and x!=y,'duplicate identities');need(db.execute('pragma integrity_check').fetchall()==[('ok',)],'db integrity');need(sorted(db.execute('select id,name from categories where id in (?,?)',(a,b)))==sorted([(a,new),(b,old)]),'category identity');need(sorted(db.execute('select id,category_id,title,archived from activities where category_id in (?,?)',(a,b)))==sorted([(x,a,title,0),(y,b,title,0)]),'wrong activity owner or extra row')
def labels(api):return tuple(x+os.environ['GITHUB_RUN_ID']+str(api) for x in ('Cat','Renamed','Same'))
def verify(d,api):
 old,new,title=labels(api);a,b,x,y=json.loads((d/'ids.json').read_text());dev=json.loads((d/'device.json').read_text());need(dev['api']==str(api) and dev['qemu']=='1','device');s,p=sealed();need((d/'pair-source').read_text()==p['source_commit'],'pair source');
 for role,item in p["artifacts"].items():v=item["sha256"];need(hashlib.sha256((d/(role+'.apk')).read_bytes()).hexdigest()==v,'installed '+role)
 before,absent=(d/'stop.txt').read_text().splitlines();after=(d/'cold.pid').read_text().strip();need(before.isdigit() and after.isdigit() and before!=after and absent=='ABSENT','cold process');
 for k,desc,text in [('old','category-name-'+str(a),old),('renamed','category-name-'+str(a),new),('reuse','category-name-'+str(b),old),('cold-a','category-name-'+str(a),new),('cold-b','category-name-'+str(b),old),('cold-x','activity-'+str(x),title),('cold-y','activity-'+str(y),title)]:
  nodes=ET.parse(d/(k+'.xml')).iter('node');need(sum(n.get('package')==APP and n.get('content-desc')==desc and n.get('text')==text for n in nodes)==1,'UI mismatch '+k)
 for stage,name,amount in [('saved-view',old,'0.00'),('planned',new,'3.00'),('unlinked',new,'3.00'),('partial',new,'2.60'),('reopened-view',new,'2.60'),('neighbor-view',None,'0.00'),('settled',new,'0.00')]:
  text='尚未保存常用视图' if name is None else '分类：'+name+'\n条件：只看待返\n匹配活动：'+('0' if amount=='0.00' else '1')+'，待返：'+amount+' 元'
  need(sum(n.get('package')==APP and n.get('text')==text for n in ET.parse(d/(stage+'.xml')).iter('node'))==1,'saved predicate '+stage)
 with tempfile.TemporaryDirectory() as td:
  for p in (d/'db').iterdir():need(p.name in DB_FILES,'unexpected db companion');shutil.copy(p,td)
  with sqlite3.connect('file:'+str(Path(td)/DB)+'?mode=ro',uri=True) as db:identity(db,(a,b,x,y),old,new,title)
 for folder,expected in [('db',[40]),('db-final',[40,260])]:
  with tempfile.TemporaryDirectory() as td:
   for f in (d/folder).iterdir():need(f.name in DB_FILES,'db name');shutil.copy(f,td)
   with sqlite3.connect('file:'+str(Path(td)/DB)+'?mode=ro',uri=True) as db:
    identity(db,(a,b,x,y),old,new,title);validate_money(db,x,y,expected)
def validate_money(db,x,y,expected):
 rows=list(db.execute('select id,activity_id,kind,cents,batch_id from ledger where activity_id in (?,?) order by rowid',(x,y)));need(all(r[1]==x for r in rows),'other owner ledger changed');plans=[r for r in rows if r[2]=='PLANNED'];need(len(plans)==1 and plans[0][3]==300 and re.fullmatch(r'plan1/[a-f0-9-]{36}',plans[0][0]),'wrong plan');plan=plans[0][0];income=[r for r in rows if r[2]=='INCOME'];linked=[r for r in income if r[4]=='linked1/'+plan+'/'+r[0]];need([r[3] for r in linked]==expected and len(rows)==2+len(expected) and [r[3] for r in income if r not in linked]==[75],'wrong linked/unlinked money');return 300-sum(expected)
def worker(d,api):
 d.mkdir(parents=True,exist_ok=True);w=Wire(d,os.environ['GITHUB_RUN_ID'],api);old,new,title=labels(api);s,pair=sealed();(d/'pair-source').write_text(pair['source_commit']);adapter=SubprocessAdapter();put(d/'device.json',inspect_device(adapter,'emulator-5554',api));
 for role,pkg in [('app',APP),('android_test',TEST_PACKAGE)]:
  itm=pair['artifacts'][role];install(adapter,'emulator-5554',pkg,s/itm['path']);need(installed_readback(adapter,'emulator-5554',pkg,d/(role+'.apk'))['sha256']==itm['sha256'],'installed digest')
 def bydesc(desc,**kw):return w.app(scroll=True,**{'content-desc':desc},**kw)
 def findcat(name,stage):
  n=w.app(text=name,scroll=True,tag=stage,**{'class':'android.widget.TextView'});v=n.get('content-desc','');need(re.fullmatch('category-name-[1-9][0-9]*',v),'category id');return int(v.split('-')[-1])
 def view(cid,choice,name,stage,amount="0.00"):
  w.tap(bydesc('category-view-'+str(cid)));w.press(('保存：只看待返','保存：全部活动','打开已保存视图')[choice]);text='尚未保存常用视图' if name is None else '分类：'+name+'\n条件：只看待返\n匹配活动：'+('0' if amount=='0.00' else '1')+'，待返：'+amount+' 元';w.app(tag=stage,text=text);w.press('关闭')
 def ledger():w.tap(bydesc('activity-'+str(x)));w.press('日历账本',True);w.app(**{'content-desc':'metric-PLANNED'})
 def categories():w.press('返回活动');w.press('返回分类');w.app(**{'content-desc':'activity-list-scroll'})
 def moneyfield(label,value):
  n=w.app(**{'class':'android.widget.EditText','content-desc':label});w.tap(n);w.sh('input','text',value);w.app(text=value,**{'content-desc':label})
 def enter(kind,value):
  ledger();w.press('记一笔');w.tap(bydesc('ledger-kind-'+kind));moneyfield('金额（元）',value);w.press('保存账目',True);w.app(**{'content-desc':'metric-PLANNED'});categories()
 def receive(value):
  ledger();from r5_photo_contract import visible
  n=w.wait({APP},{},scroll=True,select=lambda root:[n for n in root.iter('node') if n.get('package')==APP and n.get('content-desc','').startswith('receipt-for-plan1/') and visible(n)]);w.tap(n);moneyfield('本次到账（元）',value);w.press('确认到账',True);w.app(**{'content-desc':'metric-PLANNED'});categories()
 def addcat():w.press('新建分类');w.field('分类名称',old);w.press('保存')
 def additem(cid):w.tap(bydesc('category-add-'+str(cid)));w.field('活动名称',title);w.press('保存');w.app(**{'content-desc':STATUS,'text':'已保存到本机'})
 try:
  w.stage='ordinary-create';_activity_list(w);addcat();a=findcat(old,'old');additem(a);view(a,0,old,'saved-view');item=w.app(text=title,scroll=True);x=int(item.get('content-desc').split('-')[-1]);w.stage='rename';w.tap(bydesc('category-rename-'+str(a)));field=w.app(text=old,**{'class':'android.widget.EditText'});w.tap(field);w.sh('input','keyevent','KEYCODE_MOVE_END');w.sh('input','keyevent',*(['KEYCODE_DEL']*len(old)));w.field('分类名称',new);w.press('保存');need(findcat(new,'renamed')==a,'rename changed ID');addcat();b=findcat(old,'reuse');need(a!=b,'old name rebound');additem(b)
  w.stage='ordinary-plan';enter('PLANNED','3.00');view(a,2,new,'planned','3.00');w.stage='unrelated-income';enter('INCOME','0.75');view(a,2,new,'unlinked','3.00');w.stage='partial';receive('0.40');view(a,2,new,'partial','2.60')
  w.stage='stop';(d/'stop.txt').write_text(w.sh(f'p=$(pidof {APP}) || exit 1; echo "$p"; am force-stop {APP} || exit 2; q=$(pidof {APP}); test "$?" = 1 && test -z "$q" && echo ABSENT'));dbdir=d/'db';dbdir.mkdir();names=w.sh('run-as',APP,'ls','databases').splitlines();need(DB in names,'main db missing');
  for name in DB_FILES:
   if name in names:(dbdir/name).write_bytes(w.private(APP,'databases/'+name))
  with tempfile.TemporaryDirectory() as td:
   for f in dbdir.iterdir():shutil.copy(f,td)
   with sqlite3.connect('file:'+str(Path(td)/DB)+'?mode=ro',uri=True) as db:
    matches=db.execute('select id from activities where category_id=? and title=?',(b,title)).fetchall();need(len(matches)==1,'missing target row');y=matches[0][0];identity(db,(a,b,x,y),old,new,title)
  put(d/'ids.json',[a,b,x,y]);w.stage='cold';_activity_list(w);(d/'cold.pid').write_text(w.sh('pidof',APP));
  for k,desc,text in [('cold-a',f'category-name-{a}',new),('cold-b',f'category-name-{b}',old),('cold-x',f'activity-{x}',title),('cold-y',f'activity-{y}',title)]:bydesc(desc,tag=k,text=text)
  view(a,2,new,'reopened-view','2.60');view(b,2,None,'neighbor-view');w.stage='settle';receive('2.60');view(a,2,new,'settled');w.sh('am','force-stop',APP);final=d/'db-final';final.mkdir();names=w.sh('run-as',APP,'ls','databases').splitlines();need(DB in names,'missing final db');
  for f in DB_FILES:
   if f in names:(final/f).write_bytes(w.private(APP,'databases/'+f))
  verify(d,api)
 except Exception as e:keep_failure(w,e,traceback.format_exc());raise
if __name__=='__main__':
 root=Path(os.environ['RUNNER_TEMP']);
 if sys.argv[1]=='worker':worker(root/'worker-output',int(os.environ['API']))
 else:
  for api in (26,34):verify(root/'workers'/('category-cold-'+str(api)),api)
  print('PASS: normal category UI and cold identity on API26/34; saved pending-only filter: 3.00 -> 2.60 -> cold 2.60 -> 0.00; isolated unrelated income and owner checked')

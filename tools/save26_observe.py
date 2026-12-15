import json,sqlite3,time
from resume_card_ui import APP,DB,DB_FILES,need,make_seed,guarded_edit,_activity_list

def state(tree):
 def nodes(key):return [v for v in tree.iter('node') if v.get('package')==APP and v.get('content-desc')==key]
 def value(key,attr):
  hits=nodes(key);return hits[0].get(attr) if len(hits)==1 else None
 return {'step':value('resume-step-1','text'),'edit':value('活动路径','text'),'save_enabled':value('relation-save','enabled'),'validation':value('relation-validation','text')}

def classify(frames,paths):
 old=[(1,0,'First'),(1,1,'Next'),(2,0,'Other')];new=[(1,0,'First'),(1,1,'NextX'),(2,0,'Other')];end=frames[-1]
 ui='returned' if end['step']=='路径已变化，请重新设为续办' else 'editor' if end['edit']=='First\nNextX' else 'other'
 return ui+'-'+('changed' if paths==new else 'unchanged' if paths==old else 'unexpected')
def run(w,root):
 d=w.f;seed=d/'seed.db';make_seed(root/'settle-source',seed);w.sh('am','force-stop',APP);w.sh('run-as',APP,'mkdir','-p','databases');need(not w.sh('run-as',APP,'ls','-A','databases'),'refuse nonempty target');buf=seed.read_bytes();w.cmd('shell','-T',f"run-as {APP} sh -c 'set -C; cat > databases/{DB}'",data=buf);need(w.private(APP,'databases/'+DB)==buf,'seed mismatch')
 def node(k,tag=None,**kw):return w.app(tag=tag,scroll=True,**{'content-desc':k},**kw)
 def tap(k):w.tap(node(k))
 def step(s,tag):node('resume-step-1',tag,text=s)
 def cold():
  p=w.sh('pidof',APP);need(p.isdigit(),'PID');w.sh('am','force-stop',APP);need(w.sh(f'if pidof {APP}; then exit 1; else echo ABSENT; fi')=='ABSENT','not stopped');w.launch();need(w.sh('pidof',APP)!=p,'not cold')
 w.stage='pin-original';_activity_list(w);tap('activity-1');tap('resume-pin-1');step('第 1/2 步：First','pinned');tap('resume-advance-1');step('第 2/2 步：Next','advanced');w.press('今天');n=node('继续指定活动-1','home-card');need('第 2/2 步：Next' in n.get('text',''),'wrong home step');cold();tap('继续指定活动-1');step('第 2/2 步：Next','cold-owner')
 w.stage='open-path';tap('activity-path-edit-1');frames=[];first=None
 try:
  # Same gesture/preconditions as the failed run; no touches after this helper.
  guarded_edit(w);w.stage='passive-after-save';start=time.monotonic()
  for i in range(6):
   tree=w.xml();w.save('after-save-'+str(i),tree);frames.append(dict(state(tree),seconds=round(time.monotonic()-start,3)));(d/'passive.json').write_text(json.dumps(frames,ensure_ascii=False));time.sleep(.3)
 except Exception as exc:first=exc
 try:
  for name,args in [('input-dispatch',['dumpsys','input']),('logcat',['logcat','-d','-t','400','-v','threadtime'])]:
   try:(d/(name+'.txt')).write_text(w.sh(*args))
   except Exception as exc:(d/(name+'-unavailable.txt')).write_text(repr(exc))
  w.stage='stopped-snapshot';w.sh('am','force-stop',APP);need(w.sh(f'if pidof {APP}; then exit 1; else echo ABSENT; fi')=='ABSENT','process still running');post=d/'final';post.mkdir();names=w.sh('run-as',APP,'ls','databases').splitlines();need(DB in names,'missing db');
  for n in DB_FILES:
   if n in names:(post/n).write_bytes(w.private(APP,'databases/'+n))
  with sqlite3.connect('file:'+str(post/DB)+'?mode=ro',uri=True) as b,sqlite3.connect(seed) as a:
   need(b.execute('pragma integrity_check').fetchone()==('ok',),'database integrity');paths=list(b.execute('select activity_id,position,text from paths order by 1,2'));result=classify(frames,paths) if frames else 'no-passive-frame';delta=[t for (t,) in a.execute("select name from sqlite_master where type='table'") if sorted(a.execute('select * from '+t),key=repr)!=sorted(b.execute('select * from '+t),key=repr)];(d/'outcome.json').write_text(json.dumps(dict(result=result,paths=paths,changed_tables=delta),ensure_ascii=False));need(set(delta)<=set(('paths','revision')),'unexpected other writes');need(result=='returned-changed','single Save: '+result)
 except Exception as exc:
  if first is None:raise
  (d/'secondary.txt').write_text(repr(exc))
 if first is not None:raise first

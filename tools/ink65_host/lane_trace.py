"""One recorder per emulator. Separate raw case evidence from collection errors."""
from contextlib import contextmanager
import json,subprocess as sp,time,traceback
import cold,create_trace

def get(p):return json.loads(p.read_bytes())
def events_ok(events):
 expected=[(p,s) for p in cold.PAPERS for s in ('started','pass')];return [(e['paper'],e['state']) for e in events]==expected[:len(events)]

@contextmanager
def session(d,api,m,adb):
 events=[];rec={'api':api,'source':m,'events':events,'first_failure':None,'collection_errors':[]};proc=None
 def write():
  t=d/'lane.tmp';t.write_text(json.dumps(rec,ensure_ascii=False));t.replace(d/'lane.json')
 def mark(p,s):
  events.append(dict(paper=p,state=s,time=time.time()));cold.need(events_ok(events),'out of order');write()
 write()
 with (d/'system-crash.log').open('wb') as out,(d/'logcat.err').open('wb') as err:
  try:
   proc=sp.Popen([*adb,'logcat','-v','epoch','-b','main','-b','system','-b','crash','AccessibilityManager:V','AccessibilityManagerService:V','UiAutomation:V','WindowManager:I','AndroidRuntime:E','ActivityManager:I','libc:F','DEBUG:I','*:S'],stdout=out,stderr=err);yield mark
  except BaseException as e:
   rec['first_failure']={'paper':events[-1]['paper'] if events and events[-1]['state']=='started' else None,'error':str(e),'trace':traceback.format_exc()};raise
  finally:
   try:
    if proc is None or proc.poll() is not None or out.tell()==0:rec['collection_errors'].append('no continuous live log')
    with (d/'crash-buffer.txt').open('wb') as f:sp.run([*adb,'logcat','-d','-b','crash','-v','threadtime'],stdout=f,stderr=sp.STDOUT,timeout=15,check=True)
   except Exception as e:rec['collection_errors'].append(repr(e))
   finally:
    if proc is not None and proc.poll() is None:
     proc.terminate()
     try:proc.wait(timeout=4)
     except sp.TimeoutExpired:proc.kill();proc.wait()
    write()
 if rec['collection_errors']:raise RuntimeError(rec['collection_errors'])

def replay(d,api,m):
 cases={};hashes={};errors=[];states={};rec={}
 try:
  rec=get(d/'lane.json');cold.need(rec['api']==api and rec['source']==m,'trace identity');events=rec['events'];cold.need(events_ok(events),'event order');states={e['paper']:e['state'] for e in events};errors.extend(rec['collection_errors']);
  if rec['first_failure']:errors.append(rec['first_failure'])
  cold.need((d/'system-crash.log').stat().st_size and (d/'crash-buffer.txt').is_file(),'missing log evidence')
 except Exception as e:errors.append(str(e))
 for p in cold.PAPERS:
  case=d/('cold-'+p);f=case/'first-failure.json'
  if f.exists():
   try:reason=get(f)
   except Exception as e:reason=str(e)
   cases[p]={'status':'failed','first_failure':reason};errors.append(p+': recorded first failure')
   try:cases[p]['create']=create_trace.check(case,api,m,p)
   except Exception as e:cases[p]['create_trace_error']=str(e)
   continue
  if not case.exists():
   cases[p]={'status':'not_started' if states and p not in states else 'unverified'};errors.append(p+': no case evidence');continue
  try:
   key=cold.verify(case,m,api,p);touch=cold.verify_touch(case,m,api,p);creation=create_trace.check(case,api,m,p);cold.need(creation['next_ui']!='crash_dialog' and 'note_visible_seq' in creation,'first UI after create: '+str(creation));hashes[p]=key;cases[p]={'status':'pass','touch':touch,'create':creation}
   if states.get(p)!='pass':errors.append(p+': missing completed trace')
  except Exception as e:cases[p]={'status':'unverified','error':str(e)};errors.append(p+': '+str(e))
 return cases,hashes,errors

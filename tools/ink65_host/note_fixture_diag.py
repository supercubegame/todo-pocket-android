"""One isolated API26 run; observe existing driver commands, no extra UI queries."""
import hashlib,json,os,subprocess as sp,time,traceback
from contextlib import contextmanager
import hosted as h
SRC='2a012ad8b4737c6261089edd19848e7bdf3d845f'; TREE='9b195993cdfab9c51cc3e4c8780a2ec4537c8fe8'; RUN='49224978355-1'; HASH={'app':'92c8f68d7fa409bdc02d3c45d47f458ea446007f008f12ba3fa5462557979887','test':'a8411f364808fba42b92df576a3693583c74cd2c0132a38402da0ba8e67b29b0'}
def source():
 m=json.loads((h.pair/'pair.json').read_bytes());h.req((m['commit'],m['tree'],m['run'],m['hashes'])==(SRC,TREE,RUN,HASH) and all(h.sha(h.pair/(k+'.apk'))==v for k,v in HASH.items()),'wrong source pair');return m
@contextmanager
def observe(d):
 base=h.cold.Wire
 class Trace(base):
  def cmd(self,*args,**kw):
   if self.f.name!='cold-DOTS' or self.stage!='fixture':return super().cmd(*args,**kw)
   seq=self.seq+1;start=time.time_ns();event={'seq':seq,'host_start_ns':start,'argv':list(map(str,args))}
   try:return super().cmd(*args,**kw)
   except BaseException as e:event['error']=repr(e);raise
   finally:
    event['host_end_ns']=time.time_ns()
    with (d/'fixture-commands.jsonl').open('a') as f:f.write(json.dumps(event)+'\n')
 h.cold.Wire=Trace
 try:yield
 finally:h.cold.Wire=base
def main():
 original=source();ident=h.identity();h.req(os.environ['GITHUB_RUN_ATTEMPT']=='1' and ident['run']!=RUN,'attempt');m=dict(original,run=ident['run'],nonce=h.uuid.uuid4().hex);d=h.T/'worker-output';d.mkdir(exist_ok=True);adb=['adb','-s','emulator-5554'];h.req(list(h.cold.PAPERS)[:4]==['PLAIN','RULED','GRID','DOTS'],'case order');state={'source':original,'diagnostic':ident,'nonce':m['nonce'],'first_failure':None,'release_ready':False};h.save(d/'diagnostic.json',state)
 # Device epoch log includes lifecycle and available accessibility messages. Do not enable a new service.
 with (d/'fixture-system.log').open('wb') as f,(d/'fixture-logcat.err').open('wb') as err:
  proc=sp.Popen([*adb,'logcat','-v','epoch','-b','main','-b','system','-b','events','-b','crash','AccessibilityManager:V','AccessibilityManagerService:V','AccessibilityInteractionController:V','UiAutomation:V','UiAutomationManager:V','WindowManager:I','ActivityManager:I','am_crash:I','am_on_resume_called:I','am_on_paused_called:I','AndroidRuntime:E','*:S'],stdout=f,stderr=err)
  try:
   with observe(d), h.lane_trace.session(d,26,m,adb) as mark:
    def record(p,s):
     mark(p,s)
     if p=='KRAFT':raise AssertionError('unexpected fifth case')
    # Original run_cases iterates PAPERS; fixtures and input/inspection methods are unchanged.
    papers=h.cold.PAPERS;h.cold.PAPERS={k:papers[k] for k in list(papers)[:4]}
    try:h.run_cases(d,26,m,adb,record)
    finally:h.cold.PAPERS=papers
   h.req(proc.poll() is None and f.tell()>0 and (d/'fixture-commands.jsonl').stat().st_size>0,'missing diagnostic trace');state['outcome']='four_cases_completed_this_run_only'
  except BaseException as e:state.update(outcome='failed',first_failure={'error':str(e),'trace':traceback.format_exc()});raise
  finally:
   h.save(d/'diagnostic.json',state)
   if proc.poll() is None:proc.terminate()
   try:proc.wait(timeout=4)
   except sp.TimeoutExpired:proc.kill();proc.wait()
if __name__=='__main__':main()

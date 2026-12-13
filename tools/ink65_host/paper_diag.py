"""Read-only log collection on a disposable API26 emulator; never re-run a case."""
import json,os,subprocess as sp,time,traceback
import hosted as h
SRC='9b4b3888d9517d02fd90f0b5ff634680aaeb6ebe';RUN='49080269267-1';TREE='fefd7a07d320e6dd665af61f0b06447e2bfed8ea'
HASH={'app':'a16ae29efba6747cde666789c3a754bb9881d62e08550416281554fdf3c76784','test':'875bb57e0dbb03976172d40cc9bb735e197e62551983dd3ec8d962cc45066e67'}
def source():
 m=json.loads((h.pair/'pair.json').read_text());h.req((m['commit'],m['run'],m['tree'],m['hashes'])==(SRC,RUN,TREE,HASH),'wrong original seal');h.req(all(h.sha(h.pair/(k+'.apk'))==v for k,v in HASH.items()),'wrong APK bytes');return m

def main():
 original=source();ident=h.identity();h.req(ident['run']!=RUN and os.environ['GITHUB_RUN_ATTEMPT']=='1','diagnostic attempt');m=dict(original,run=ident['run'],nonce=h.uuid.uuid4().hex);d=h.T/'worker-output';d.mkdir(exist_ok=True);adb=['adb','-s','emulator-5554'];h.req(h.output(*adb,'shell','getprop','ro.build.version.sdk').strip()==b'26','not API26');order=list(h.cold.PAPERS);cases={p:'not_started' for p in order};state={'source':original,'diagnostic':ident,'nonce':m['nonce'],'cases':cases,'first_failure':None,'release_ready':False};active=None
 def checkpoint():h.save(d/'diagnostic.json',state)
 def mark(s,p):
  with (d/'timeline.jsonl').open('a') as f:f.write(json.dumps([time.time(),s,p])+'\n')
 def before(p):
  nonlocal active
  active=p;cases[p]='started';mark('before_pm_clear',p);checkpoint()
 def after(p):
  h.cold.verify(d/('cold-'+p),m,26,p);cases[p]='pass';mark('verified_cold',p);checkpoint()
 checkpoint()
 with (d/'system-crash.log').open('wb') as out,(d/'logcat.err').open('wb') as err:
  logger=sp.Popen([*adb,'logcat','-v','epoch','-b','main','-b','system','-b','crash','AndroidRuntime:E','ActivityManager:I','libc:F','DEBUG:I','*:S'],stdout=out,stderr=err)
  try:
   time.sleep(.3);h.req(logger.poll() is None,'log collector did not start');h.run_worker(26,m,before,after);h.req(logger.poll() is None and out.tell()>0,'no live diagnostic log');state['outcome']='all_five_passed_this_run_only'
  except BaseException as exc:
   if active and cases[active]=='started':cases[active]='failed'
   state.update(outcome='failed',first_failure={'paper':active,'error':str(exc),'trace':traceback.format_exc()});raise
  finally:
   checkpoint()
   try:
    with (d/'crash-buffer.txt').open('wb') as f:
     dump=sp.run([*adb,'logcat','-d','-b','crash','-v','threadtime'],stdout=f,stderr=sp.STDOUT,timeout=12);state['crash_dump_exit']=dump.returncode
   except Exception as exc:state['diagnostic_collection_error']=repr(exc)
   logger.terminate()
   try:logger.wait(timeout=4)
   except sp.TimeoutExpired:logger.kill();logger.wait()
   checkpoint()
if __name__=='__main__':main()

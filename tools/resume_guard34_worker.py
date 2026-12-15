import os,sys,json,traceback,subprocess
from pathlib import Path
import task6466_hosted as h
from task6466_execution import inspect_device,install,installed_readback,SubprocessAdapter
PHASES=('resume_cold','resume_guard','category_search_ui','today_search');RUNNER='com.supercubegame.pockettodo.V12DeviceTest';LANES=[f'{s}-api{n}' for s in PHASES for n in (26,34)]
def worker():
 root=Path(os.environ['RUNNER_TEMP']);out=root/'worker-output';out.mkdir(exist_ok=True);phase=os.environ['PHASE'];api=int(os.environ['API']);stage='source';rid=os.environ['GITHUB_RUN_ID'];sha=os.environ['GITHUB_SHA'];row={'phase':phase,'api':api,'run':rid,'commit':sha,'status':'FAIL'}
 try:
  assert phase=='resume_guard' and api==34;pair=h.load_pair(root/'pair');assert (pair['source_commit'],pair['run_id'],pair['runner_class'],str(pair['run_attempt']))==('de3641b80890d7b30adb910d7994e6c4b06bb18a','49471955014',RUNNER,'1');assert {k:v['sha256'] for k,v in pair['artifacts'].items()}=={'app':'84881e11ca6835642d2bf57852a7a4cd2cc2cd0b7579e6d9594e00fa4b2084db','android_test':'8ca375eb72e18b5f10a9a12a5383333f2a68df67e11d447afcd83a14ac95ea0f'};row['pair_run']=pair['run_id'];a=SubprocessAdapter();dev=inspect_device(a,'emulator-5554',api);assert dev['qemu']=='1';row['device']=dev
  stage='install-readback';row['installed']={}
  for role,pkg in [('app',h.APP_PACKAGE),('android_test',h.TEST_PACKAGE)]:
   itm=pair['artifacts'][role];install(a,'emulator-5554',pkg,root/'pair'/itm['path']);r=installed_readback(a,'emulator-5554',pkg,out/(role+'.apk'));assert r['sha256']==itm['sha256'];row['installed'][role]=r['sha256']
  if phase.startswith('resume_'):
   stage='resume-ui';from resume_card_ui import run;from r5_photo_device import Wire,keep_failure
   w=Wire(out,rid,api)
   try:run(w,phase,root);row['status']='PASS';return
   except Exception as exc:keep_failure(w,exc,traceback.format_exc());raise
  if phase=='category_search_ui':
   stage='scope-ui';from category_search_ui import run;from r5_photo_device import Wire,keep_failure
   w=Wire(out,rid,api)
   try:run(w);row['status']='PASS';return
   except Exception as exc:keep_failure(w,exc,traceback.format_exc());raise
  if phase=='today_search':
   stage='home-entry-and-back';from r5_photo_device import Wire,keep_failure
   w=Wire(out,rid,api)
   try:
    def enter(key,hint,value):
     attrs={'class':'android.widget.EditText','content-desc':key};n=w.app(**attrs);assert n.get('text','') in ('',key,hint),'unexpected prefilled input';w.tap(n);w.sh('input','text',value);w.app(text=value,**attrs)
    w.launch();enter('新待办输入','下一件小事…','DraftKeep');w.app(text='DraftKeep',**{'content-desc':'新待办输入'});w.tap(w.app(tag='home-entry',**{'content-desc':'从今天搜索活动'}));w.app(tag='search-page',text='返回今天');enter('活动标题关键词','输入活动标题','NoMatchTest');w.press('搜索');w.app(tag='empty-result',text='没有匹配的活动。');w.press('返回今天');w.app(tag='draft-back',text='DraftKeep',**{'content-desc':'新待办输入'});w.tap(w.app(**{'content-desc':'从今天搜索活动'}));w.app(text='返回今天');w.sh('input','keyevent','KEYCODE_BACK');w.app(tag='system-back',text='DraftKeep',**{'content-desc':'新待办输入'});row['status']='PASS';return
   except Exception as exc:keep_failure(w,exc,traceback.format_exc());raise
  stage='instrument';cmd=['adb','-s','emulator-5554','shell','am','instrument','-w','-r','-e','phase',phase,'-e','expectedApi',str(api),pair['runner_component']];row['argv']=cmd
  with (out/'instrument.txt').open('wb') as log:
   ret=subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,timeout=180);assert ret.returncode==0,'instrument shell failed'
  stage='receipt';raw=(out/'instrument.txt').read_text();from emulator_gate import search_native_receipt,template_native_receipt,parse_category_impact
  if phase=='activity_search':search_native_receipt(raw,require_v3=True)
  elif phase=='activity_template':template_native_receipt(raw)
  else:parse_category_impact(raw,api)
  row['status']='PASS'
 except Exception as e:row['first_stage']=stage;row['error']=repr(e);row['trace']=traceback.format_exc();raise
 finally:(out/'result.json').write_text(json.dumps(row,indent=2))
if __name__=='__main__':
 if sys.argv[1]=='build':
  h.RUNNER_CLASS=RUNNER;h.COMPONENT=h.TEST_PACKAGE+'/'+RUNNER;h.GRADLE_PROPERTY='-PpocketTask6466Runner=false';h.LANES=LANES;sys.exit(h.main())
 worker()

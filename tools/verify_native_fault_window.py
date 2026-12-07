"""Full-job evidence on two specific failure shapes. Never a pass, a retry, or a diagnosis of cause."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

PKG='com.supercubegame.pockettodo.v12.preview'
SERIAL='emulator-5554'
EVENTS=('am_proc_start','am_proc_died','am_kill','am_crash')
CAP=96*1024

def _pid(s):
    return type(s) is str and re.fullmatch(r'[1-9][0-9]{0,8}\n?',s) and int(s)>1

def _kind(adb,api,exc,result):
    pref=[str(adb),'-s',SERIAL,'shell','-n','-T']
    if result.get('status')!='FAIL' or result.get('api')!=api or result.get('error')!=repr(exc):return None
    if api==26:
        req=pref+['run-as',PKG,'ls','databases'];logs=result.get('database_directory_traces',[])
        if not (isinstance(exc,subprocess.CalledProcessError) and exc.returncode==255 and exc.cmd==req
                and exc.stdout in ('',b'') and exc.stderr in ('',b'') and logs):return None
        d=logs[-1]
        if not (d.get('command')==req and d.get('command_kind')=='database_directory' and d.get('attempts')==1
                and d.get('status')=='OBSERVED_NOT_ROOT_CAUSE' and d.get('command_returncode')==255 and d.get('timed_out') is False):return None
        return 'directory_255',(),['-b','main','-b','system','-d','-t','120','-v','epoch','adbd:I','*:S']
    if api!=34 or type(exc) is not AssertionError or exc.args!=('unexpected process after force-stop',):return None
    stops=result.get('process_stops',[])
    if not stops:return None
    s=stops[-1];before=s.get('before',{});cmd=s.get('command',{});probes=s.get('probes',[])
    if not(s.get('package')==PKG and s.get('status')=='FAIL' and s.get('error')==repr(exc) and s.get('force_stop_attempts')==1 and probes):return None
    if not(cmd.get('args')==pref+['am','force-stop',PKG] and cmd.get('returncode')==0 and cmd.get('stdout')==cmd.get('stderr')==''):return None
    if not all(r.get('args')==pref+['pidof',PKG] and r.get('returncode')==0 and r.get('stderr')=='' and _pid(r.get('stdout')) for r in [before,*probes]):return None
    old=int(before['stdout']);new=int(probes[-1]['stdout'])
    if old==new or any(int(r['stdout'])!=old for r in probes[:-1]):return None
    return 'changed_pid',(old,new),['-b','events','-d','-t','160','-v','epoch',*[v+':I' for v in EVENTS],'*:S']

def _classify(data,kind,pids,anchor):
    # Host/device clock alignment is not an assumption of causality. Only nearby
    # matching timestamps are eligible; a clock mismatch or silence is inconclusive.
    if not math.isfinite(anchor):return []
    out=[]
    for line in data.decode('utf-8','replace').splitlines():
        m=re.fullmatch(r'\s*(\d{9,12}\.\d{1,9})\s+\d+\s+\d+\s+[VDIWEFA]\s+(\w+)\s*:\s*(.*)',line)
        if not m:continue
        ts=float(m[1]);d=ts-anchor
        if not -10<=d<=2:continue
        tag,msg=m[2],m[3]
        row={'epoch':m[1],'offset_s':round(d,3),'tag':tag}
        if kind=='changed_pid':
            if tag not in EVENTS or not(msg.startswith('[') and msg.endswith(']')):continue
            cols=[x.strip() for x in msg[1:-1].split(',')];pos=3 if tag=='am_proc_start' else 2
            if len(cols)<=pos or cols[0]!='0' or not _pid(cols[1]) or int(cols[1]) not in pids or cols[pos]!=PKG:continue
            row['pid']=int(cols[1]);row['role']='before' if row['pid']==pids[0] else 'after'
            if tag=='am_proc_start':
                if not cols[2].isdigit() or not 10000<=int(cols[2])<100000:continue
                row['uid']=int(cols[2]);h=cols[4].lower() if len(cols)>4 else ''
                row['hosting_class']=h if h in {'activity','next-activity','service','broadcast','content provider','added application','instrumentation','backup','on-hold'} else 'unclassified'
        else:
            if tag!='adbd':continue
            # Only fixed categories are retained; never store raw OS/other-app output.
            matches=[k for k,pat in (('transport_disconnected',r'\b(?:transport|connection)\b.{0,60}\b(?:closed|disconnected|reset)\b'),('peer_closed',r'\b(?:peer closed|closed by peer|connection reset by peer)\b'),('transport_offline',r'\btransport\b.{0,60}\boffline\b')) if re.search(pat,msg,re.I)]
            if not matches:continue
            row['class']=matches[0]
        out.append(row)
    return out

def attach_failure_window(adb,serial,package,api,exc,result,folder,*,environment=None,runner=None,wall=time.time,clock=time.monotonic):
    # The caller already validated this CI AVD's qemu/SDK before writing the six-field binding.
    # Calling on a different job, process, run or device cannot start a log reader.
    env=os.environ if environment is None else environment
    if not (serial==SERIAL and package==PKG and type(api) is int and api in (26,34)
            and env.get('GITHUB_ACTIONS')=='true' and env.get('GITHUB_JOB')=='database'
            and env.get('GITHUB_REPOSITORY')=='supercubegame/todo-pocket-android' and env.get('TEST_API')==str(api)):return
    spec=_kind(adb,api,exc,result)
    if spec is None:return
    kind,pids,filters=spec;bound=[env.get(k) for k in ('GITHUB_SHA','GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT')]+[api]
    if not re.fullmatch(r'[0-9a-f]{40}',bound[0] or '') or not all(re.fullmatch(r'[1-9][0-9]*',v or '') for v in bound[1:3]):return
    record={'status':'NOT_OBSERVED','release_ready':False,'root_cause_confirmed':False,'kind':kind,'binding':bound,'pid_pair':list(pids),'reads':0,'timeout_seconds':4,'scope':'POST_FAILURE_FILTERED_CORRELATION_NOT_ROOT_CAUSE_OR_ACCEPTANCE'}
    result['first_failure_window']=record
    try:
        binding=json.loads((Path(folder)/'full-observer'/'binding.json').read_bytes());valid=isinstance(binding,list) and len(binding)==6 and binding[:4]==bound and re.fullmatch(r'[0-9a-f]{32}',binding[4]) and re.fullmatch(r'[0-9a-f]{64}',binding[5]);
        if not valid:record['status']='BINDING_UNAVAILABLE_NO_QUERY';return
        if api==26 and any(result['database_directory_traces'][-1]['binding'].get(k)!=v for k,v in zip(('GITHUB_SHA','GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT','TEST_API'),[*bound[:3],str(api)])):
            record['status']='BINDING_UNAVAILABLE_NO_QUERY';return
        record['binding']=binding;start=clock();now=wall();record['host_epoch']=now
        with tempfile.TemporaryFile() as so,tempfile.TemporaryFile() as se:
            remaining=4-(clock()-start)
            if remaining<=0:record['status']='DIAGNOSTIC_BUDGET_ELAPSED';return
            record['reads']=1;cmd=[str(adb),'-s',SERIAL,'logcat',*filters]
            p=(subprocess.run if runner is None else runner)(cmd,stdin=subprocess.DEVNULL,stdout=so,stderr=se,timeout=remaining,check=False)
            size=so.seek(0,2);err=se.seek(0,2);record.update(reader_exit=p.returncode,stdout_bytes=size,stderr_bytes=err)
            if p.returncode or err:record['status']='LOG_UNAVAILABLE_NO_RETRY';return
            if clock()-start>4 or size>CAP:record['status']='INCOMPLETE_BOUND';return
            so.seek(0);rows=_classify(so.read(CAP),kind,pids,now);record['events']=rows
            record['status']='MATCHING_CONTEXT_ONLY' if rows else 'NO_MATCH_IN_BOUNDED_WINDOW'
    except Exception as err:
        # Never persist raw output or exception text. Never recover the original command here.
        record['status']='NO_RESULT_NO_RETRY';record['diagnostic_error_kind']=type(err).__name__

def selftest():
    from copy import deepcopy
    from types import SimpleNamespace
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);(root/'full-observer').mkdir();file=root/'full-observer/binding.json'
        for api in (26,34):
            env={'GITHUB_ACTIONS':'true','GITHUB_JOB':'database','GITHUB_REPOSITORY':'supercubegame/todo-pocket-android','GITHUB_RUN_ID':'918','GITHUB_RUN_ATTEMPT':'1','GITHUB_SHA':'1'*40,'TEST_API':str(api)}
            bind=[env['GITHUB_SHA'],'918','1',api,'a'*32,'b'*64];prefix=['fake-adb','-s',SERIAL,'shell','-n','-T'];command=prefix+['run-as',PKG,'ls','databases'];ts=1700000000
            err=subprocess.CalledProcessError(255,command,output='',stderr='') if api==26 else AssertionError('unexpected process after force-stop')
            def x(args,code,stdout):return dict(args=args,returncode=code,stdout=stdout,stderr='')
            a,b='101\n','103\n';pq=prefix+['pidof',PKG];stop={'error':repr(err),'status':'FAIL','package':PKG,'before':x(pq,0,a),'command':x(prefix+['am','force-stop',PKG],0,''),'force_stop_attempts':1,'probes':[x(pq,0,b)]}
            trace=dict(command=command,command_kind='database_directory',attempts=1,status='OBSERVED_NOT_ROOT_CAUSE',command_returncode=255,timed_out=False,binding=env)
            base=dict(status='FAIL',api=api,error=repr(err),database_directory_traces=[trace],process_stops=[stop]);counter=0
            if api==26:
                expect=['fake-adb','-s',SERIAL,'logcat','-b','main','-b','system','-d','-t','120','-v','epoch','adbd:I','*:S'];line=f'{ts}.010 100 103 I adbd: transport socket disconnected private-sentinel'; foreign=line.replace(' adbd:', ' Other:')
            else:
                expect=['fake-adb','-s',SERIAL,'logcat','-b','events','-d','-t','160','-v','epoch','am_proc_start:I','am_proc_died:I','am_kill:I','am_crash:I','*:S'];line=f'{ts}.010 200 206 I am_proc_start: [0,103,10192,{PKG},activity,PRIVATE_SENTINEL]';foreign=line.replace(PKG,PKG+'.other')
            def check_case(label,expected,nreads=1,*,data=line,code=0,stderr=b'',raise_exc=None,binding=bind,scope=env,fixture=None,problem=err,serial=SERIAL,package=PKG,late=False):
                nonlocal counter
                counter+=1;calls=[];v=deepcopy(base if fixture is None else fixture);previous=deepcopy(v);file.write_text(json.dumps(binding));cl=[0,0,5 if late else .01]
                def runner(cmd,**kw):
                    calls.append(cmd);assert cmd==expect and len(calls)==1 and kw['timeout']==4 and kw['check'] is False and kw['stdin']==subprocess.DEVNULL
                    if raise_exc:raise raise_exc
                    kw['stdout'].write(data.encode());kw['stderr'].write(stderr);return SimpleNamespace(returncode=code)
                attach_failure_window('fake-adb',serial,package,api,problem,v,root,environment=scope,runner=runner,wall=lambda:ts,clock=lambda:cl.pop(0));r=v.pop('first_failure_window',{});assert v==previous and len(calls)==nreads and r.get('status')==expected,(api,label,r)
                assert 'private_sentinel' not in json.dumps(r).lower() and 'private-sentinel' not in json.dumps(r).lower()
                if expected is not None:assert r['reads']==nreads and r['root_cause_confirmed'] is False and r['release_ready'] is False
                return r
            hit=check_case('positive: matching owned event','MATCHING_CONTEXT_ONLY');assert len(hit['events'])==1
            check_case('wrong tag or package','NO_MATCH_IN_BOUNDED_WINDOW',data=foreign)
            check_case('no logged event','NO_MATCH_IN_BOUNDED_WINDOW',data='')
            check_case('event too old','NO_MATCH_IN_BOUNDED_WINDOW',data=line.replace(str(ts)+'.010',str(ts-12)+'.000'))
            check_case('device clock outside correlation','NO_MATCH_IN_BOUNDED_WINDOW',data=line.replace(str(ts)+'.010',str(ts+30)+'.010'))
            check_case('unknown output without accepted syntax','NO_MATCH_IN_BOUNDED_WINDOW',data='private-sentinel')
            check_case('output refused','LOG_UNAVAILABLE_NO_RETRY',code=1,stderr=b'private-sentinel')
            check_case('unexpected stderr on zero','LOG_UNAVAILABLE_NO_RETRY',stderr=b'private-sentinel')
            check_case('timeout','NO_RESULT_NO_RETRY',raise_exc=subprocess.TimeoutExpired(expect,4))
            check_case('reader missing','NO_RESULT_NO_RETRY',raise_exc=OSError('private-sentinel'))
            check_case('size limit','INCOMPLETE_BOUND',data='x'*(CAP+1))
            check_case('time limit after read','INCOMPLETE_BOUND',late=True)
            check_case('non-CI',None,0,scope=dict(env,GITHUB_ACTIONS='false'))
            check_case('other workflow job',None,0,scope=dict(env,GITHUB_JOB='export_probe'))
            check_case('unrelated repository',None,0,scope=dict(env,GITHUB_REPOSITORY='fixture/other'))
            check_case('wrong serial',None,0,serial='not-an-emulator')
            check_case('wrong package',None,0,package=PKG+'.test')
            check_case('wrong attempt','BINDING_UNAVAILABLE_NO_QUERY',0,binding=[bind[0],bind[1],'2',*bind[3:]])
            check_case('bad observer token','BINDING_UNAVAILABLE_NO_QUERY',0,binding=[*bind[:4],'bad',bind[5]])
            check_case('primary success',None,0,fixture=dict(base,status='PASS'))
            check_case('other error',None,0,problem=ValueError('private-sentinel'))
            if api==26:
                check_case('tracer time-out',None,0,fixture=dict(base,database_directory_traces=[dict(trace,timed_out=True)]))
                check_case('old trace source','BINDING_UNAVAILABLE_NO_QUERY',0,fixture=dict(base,database_directory_traces=[dict(trace,binding=dict(env,GITHUB_SHA='0'*40))]))
                e=subprocess.CalledProcessError(255,command,output='',stderr='permission denied');check_case('other 255 not original shape',None,0,problem=e,fixture=dict(base,error=repr(e)))
                check_case('unrelated adb operation',None,0,fixture=dict(base,database_directory_traces=[dict(trace,command=prefix+['version'])]))
                check_case('incomplete trace',None,0,fixture=dict(base,database_directory_traces=[]))
            else:
                check_case('foreign PID','NO_MATCH_IN_BOUNDED_WINDOW',data=line.replace(',103,',',105,'))
                check_case('other user','NO_MATCH_IN_BOUNDED_WINDOW',data=line.replace('[0,103','[10,103'))
                check_case('other UID domain','NO_MATCH_IN_BOUNDED_WINDOW',data=line.replace('10192','1000'))
                check_case('different pid observation',None,0,fixture=dict(base,process_stops=[dict(stop,probes=[x(pq,0,a)])]))
                check_case('second stop forbidden',None,0,fixture=dict(base,process_stops=[dict(stop,force_stop_attempts=2)]))
                r=check_case('old death, new start','MATCHING_CONTEXT_ONLY',data=f'{ts}.005 120 124 I am_proc_died: [0,101,{PKG},10,2]\n'+line);assert [i['role'] for i in r['events']]==['before','after'] and r['events'][1]['hosting_class']=='activity'
            print('NATIVE_FAULT_WINDOW_HOST api=%d checks=%d; synthetic reader, no Android calls'%(api,counter),flush=True)

if __name__=='__main__':selftest()

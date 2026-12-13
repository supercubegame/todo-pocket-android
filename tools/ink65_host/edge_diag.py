import json,os,traceback,uuid
import hosted as h
S='588324059a942779f46a0f452f890e027e3e3ff5';TREE='d41951da62cb7dbdc358ea4aff3792c3b0faaf94';H={'app':'88fb6b11efd8b16e2ec2827de8a81a9d6dcea37df8e7ad2f46aeeb497fd4d616','test':'fd2b615356a2a106ef415f68200e7ef67b5a7ad7d9140df29995dbeed01ff3f9'}
def source():
 m=json.loads((h.pair/'pair.json').read_bytes());h.req((m['commit'],m['tree'],m['run'],m['hashes'])==(S,TREE,'49099021866-1',H) and all(h.sha(h.pair/(r+'.apk'))==H[r] for r in H),'original pair mismatch');return m

def run():
 src=source();ident=h.identity();h.req(os.environ['GITHUB_RUN_ATTEMPT']=='1' and ident['run']!=src['run'],'diagnostic identity');m=dict(src,run=ident['run'],nonce=uuid.uuid4().hex);d=h.T/'worker-output';d.mkdir(exist_ok=True);adb=['adb','-s','emulator-5554'];rec={'path':os.environ['EDGE_PATH'],'source':src,'diagnostic':ident,'nonce':m['nonce'],'first_failure':None,'release_ready':False,'status':'incomplete'}
 try:
  with h.lane_trace.session(d,34,m,adb) as mark:h.run_cases(d,34,m,adb,mark,('PLAIN',))
  h.cold.verify(d/'cold-PLAIN',m,34,'PLAIN');rec['status']='passed_this_single_case_only'
 except BaseException as e:rec.update(status='failed',first_failure={'error':str(e),'trace':traceback.format_exc()});raise
 finally:h.save(d/'diagnostic.json',rec)
if __name__=='__main__':run()

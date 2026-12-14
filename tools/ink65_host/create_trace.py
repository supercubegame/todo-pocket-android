"""Timestamp existing fixture commands only; no added Android probes or retries."""
from contextlib import contextmanager
import hashlib,json,re,time,xml.etree.ElementTree as ET
import cold
@contextmanager
def observe(api,m):
 base=cold.Wire
 class Wire(base):
  def cmd(self,*a,**kw):
   if self.stage!='fixture':return super().cmd(*a,**kw)
   ev=dict(api=api,nonce=m['nonce'],run=m['run'],case=self.f.name,seq=self.seq+1,argv=list(map(str,a)),start_ns=time.time_ns());fault=False
   try:return super().cmd(*a,**kw)
   except BaseException as e:fault=True;ev['error']=repr(e);raise
   finally:
    ev['end_ns']=time.time_ns()
    try:
     with (self.f/'fixture-timing.jsonl').open('a') as f:f.write(json.dumps(ev)+'\n')
    except OSError:
     if not fault:raise
 cold.Wire=Wire
 try:yield
 finally:cold.Wire=base

def check(d,api,m,p):
 rows=[json.loads(v) for v in (d/'fixture-timing.jsonl').read_text().splitlines()];last=None;pending=None;result=None;prev=0;end=0
 for r in rows:
  seq=r['seq'];cold.need((r['api'],r['nonce'],r['run'],r['case'])==(api,m['nonce'],m['run'],'cold-'+p) and seq==prev+1 and end<=r['start_ns']<=r['end_ns'],'fixture identity/order');prev=seq;end=r['end_ns'];f=d/'commands'/('%04d'%seq);cmd=json.loads(f.with_suffix('.json').read_text());raw=f.with_suffix('.out').read_bytes();a=r['argv'];cold.need(a and cmd['argv'][-len(a):]==a and cmd['stage']=='fixture' and cmd['stdout']==hashlib.sha256(raw).hexdigest(),'fixture command mismatch');
  if a[-4:-2]==['input','tap'] and last:
   x,y=map(int,a[-2:]);l,t,rr,b=last
   if l<=x<rr and t<=y<b:
    cold.need(pending is None and result is None,'duplicate create tap');pending=(seq,[x,y],last,r['start_ns']);last=None
  if not raw.lstrip().startswith(b'<?xml'):continue
  nodes=list(ET.fromstring(raw).iter('node'))
  if pending:
   ok=any(n.get('content-desc')=='note-current' and n.get('text')==cold.fields(m,api,p)['title']+' · 1 / 1' for n in nodes);crash=any('has stopped' in n.get('text','') for n in nodes);result=dict(tap_seq=pending[0],tap=pending[1],button=pending[2],next_ui_seq=seq,elapsed_ms=(end-pending[3])/1e6,next_ui='note_visible' if ok else ('crash_dialog' if crash else 'other'));pending=None
  if result is not None and any(n.get('content-desc')=='note-current' and n.get('text')==cold.fields(m,api,p)['title']+' · 1 / 1' for n in nodes):result.setdefault('note_visible_seq',seq)
  btn=[n for n in nodes if n.get('text')=='创建' and n.get('enabled')=='true'];last=list(map(int,re.findall(r'-?\d+',btn[0].get('bounds','')))) if len(btn)==1 else None
 cold.need(result is not None,'missing create tap or following UI');return result

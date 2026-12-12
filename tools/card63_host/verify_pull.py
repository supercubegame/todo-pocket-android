"""Verify an exported directory against an instrumentation stream, not a substitute for installed APK readback."""
from pathlib import Path
from PIL import Image
import re,hashlib,base64
PLATES=('COUPON','WARNING','REBATE','STEPS','STORE','DEADLINE')
def require(ok,message):
 if not ok: raise ValueError(message)
def pixel_hash(im):
 r,g,b,a=im.convert('RGBA').split();return base64.b64encode(hashlib.sha256(Image.merge('RGBA',(a,r,g,b)).tobytes()).digest()).decode()
def verify(folder,raw,api,run,nonce):
 require(api in (26,34) and re.fullmatch(r'[0-9]+-[1-9][0-9]*',run) and re.fullmatch('[a-f0-9]{32}',nonce),'identity');ls=[l.removeprefix('INSTRUMENTATION_RESULT: stream=') for l in raw.splitlines()];require([l for l in ls if l.startswith('CARD63_PASS')]==[f'CARD63_PASS api={api} run={run} nonce={nonce}'] and not any('CARD63_FAIL' in l for l in ls),'final marker');require([l for l in ls if l.startswith('INSTRUMENTATION_CODE:')]==['INSTRUMENTATION_CODE: -1'],'instrumentation did not finish OK');require({p.name for p in folder.iterdir()}=={k+'.png' for k in PLATES},'unexpected files');seen={};arts=set()
 for line in ls:
  if not line.startswith('CARD63_PLATE'): continue
  m=re.fullmatch(r'CARD63_PLATE ([A-Z]+) art=([A-Za-z0-9+/]{43}=) full=([A-Za-z0-9+/]{43}=) bytes=([1-9][0-9]*)',line);require(m,'invalid receipt');k,art,full,n=m.groups();require(k in PLATES and k not in seen,'plate identity');p=folder/(k+'.png');require(p.stat().st_size==int(n),'length mismatch');
  with Image.open(p) as im:
   require(im.format=='PNG' and im.size==(900,1200),'PNG dimensions');require(pixel_hash(im)==full and pixel_hash(im.crop((60,500,840,840)))==art,'pixel mismatch')
  require(art not in arts,'duplicate artwork');arts.add(art);seen[k]=full
 require(set(seen)==set(PLATES),'incomplete set');return seen

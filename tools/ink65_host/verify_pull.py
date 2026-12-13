"""Verify an exported directory against an instrumentation stream, not a substitute for installed APK readback."""
from pathlib import Path
from PIL import Image
import re,hashlib,base64
PAPERS=('PLAIN','RULED','GRID','DOTS','KRAFT'); BRUSHES=('PEN','PENCIL','MARKER','HIGHLIGHTER'); PLATES=tuple(p+'-'+b for p in PAPERS for b in BRUSHES)
def require(ok,message):
 if not ok: raise ValueError(message)
def pixel_hash(im):
 r,g,b,a=im.convert('RGBA').split();return base64.b64encode(hashlib.sha256(Image.merge('RGBA',(a,r,g,b)).tobytes()).digest()).decode()
def verify(folder,raw,api,run,nonce):
 require(api in (26,34) and re.fullmatch(r'[0-9]+-[1-9][0-9]*',run) and re.fullmatch('[a-f0-9]{32}',nonce),'identity');ls=[l.removeprefix('INSTRUMENTATION_RESULT: stream=') for l in raw.splitlines()];require([l for l in ls if l.startswith('INK65_PASS')]==[f'INK65_PASS api={api} run={run} nonce={nonce}'] and not any('INK65_FAIL' in l for l in ls),'final marker');require([l for l in ls if l.startswith('INSTRUMENTATION_CODE:')]==['INSTRUMENTATION_CODE: -1'],'instrumentation did not finish OK');require({p.name for p in folder.iterdir()}=={k+'.png' for k in PLATES},'unexpected files');seen={};papers={};inks={}
 require([l for l in ls if l.startswith('INK65_ERASER')]==['INK65_ERASER release_sync_cancel_moveout_single_click PASS'],'missing synchronous release/cancel checks')
 stages=('open','cancel','draw','erase','undo','redo','dirty_discard','reopen_discard','dirty_back','reopen_back');dirty={'draw','undo','dirty_discard','dirty_back'}
 expected=[f"INK65_UI {k} strokes={2 if k in dirty else 1} probe={'ff184f71' if k in dirty else 'fffbfaf4'} seed=ff803020" for k in stages]
 require([x for x in ls if x.startswith('INK65_UI')]==expected,'missing, reordered or incorrect touch evidence')
 require([x for x in ls if x.startswith('INK65_NOTE')]==['INK65_NOTE '+k+' PASS' for k in ('discard','back','private_png','stale','owner')],'missing or incorrect note persistence evidence')
 require([x for x in ls if x.startswith('INK65_VIEW')]==['INK65_VIEW zoom_pan_reset PASS','INK65_VIEW saved_page_coordinates PASS'],'missing viewport/persistence evidence')
 for line in ls:
  if not line.startswith('INK65_ROW'): continue
  m=re.fullmatch(r'INK65_ROW ([A-Z]+-[A-Z]+) full=([A-Za-z0-9+/]{43}=) bytes=([1-9][0-9]*)',line);require(m,'invalid receipt');k,full,n=m.groups();require(k in PLATES and k not in seen,'plate identity');p=folder/(k+'.png');require(p.stat().st_size==int(n),'length mismatch');
  with Image.open(p) as im:
   require(im.format=='PNG' and im.size==(900,600),'PNG dimensions');require(pixel_hash(im)==full,'pixel mismatch')
   paper=k.split('-')[0];bg=pixel_hash(im.crop((0,0,900,40)));require(papers.setdefault(paper,bg)==bg,'paper mismatch');inks.setdefault(paper,set()).add(pixel_hash(im.crop((319,180,360,181))));seen[k]=full
 require(set(seen)==set(PLATES) and len(set(seen.values()))==20 and len(set(papers.values()))==5 and all(len(v)==4 for v in inks.values()),'incomplete set');return seen

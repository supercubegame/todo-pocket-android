import hashlib,re,zipfile
from PIL import Image

def check(d,api,m):
 marks=re.findall(r'^INK65_SHARE stale_refused consumed fresh_public_only PASS asset=([0-9a-f]{64})$',(d/'runner.raw').read_text(),re.M);png=d/'share-private.png'
 if marks!=[hashlib.sha256(png.read_bytes()).hexdigest()]:raise ValueError('private share receipt')
 with Image.open(png) as im:
  if im.format!='PNG' or im.size!=(900,600) or im.convert('RGB').getpixel((210,130))!=(24,79,113):raise ValueError('private share ink')
 wanted=('# Pocket Todo\n\nPublicInk'+str(api)+m['nonce']+'\n\n').encode()
 for name in ('before.zip','fresh.zip'):
  with zipfile.ZipFile(d/name) as z:
   if z.namelist()!=['notes.md'] or z.read('notes.md')!=wanted:raise ValueError('share ZIP content '+name)

 delivered=(d/'provider.zip').read_bytes()
 if delivered!=(d/'fresh.zip').read_bytes():raise ValueError('delivered ZIP bytes differ')
 receipts=[x for x in (d/'runner.raw').read_text().splitlines() if x.startswith('INK65_HANDOFF')]
 if receipts!=[f"INK65_HANDOFF readonly_zip aborted_uri PASS api={api} nonce={m['nonce']} bytes={len(delivered)}"]:raise ValueError('wrong handoff receipt')

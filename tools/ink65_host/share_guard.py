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

 b=(d/'session-b-approved.zip').read_bytes();live=(d/'session-b-survivor.zip').read_bytes()
 if live!=b or live==delivered:raise ValueError('session isolation bytes')
 with zipfile.ZipFile(d/'session-b-survivor.zip') as z:
  if z.namelist()!=['notes.md'] or z.read('notes.md')!=('# Pocket Todo\n\nOtherPublic'+str(api)+m['nonce']+'\n\n').encode():raise ValueError('session B selected text')
 sessions=[x for x in (d/'runner.raw').read_text().splitlines() if x.startswith('INK65_SESSIONS')]
 if sessions!=[f"INK65_SESSIONS distinct abort_a_preserves_b both_closed PASS api={api} nonce={m['nonce']}"]:raise ValueError('wrong session isolation receipt')
 mixed(d,api,m)
 ordered(d,api,m)
 png_text(d,api,m)

def mixed(d,api,m):
 import io
 n=m['nonce']; expected=f'# Pocket Todo\n\nChosen{api}{n}\n\n![Image](assets/image-1.png)\n\nPublicImage{api}{n}\n\n'.encode();a=(d/'mixed-reviewed.zip').read_bytes();b=(d/'mixed-delivered.zip').read_bytes()
 if a!=b:raise ValueError('mixed handoff differs from preview')
 with zipfile.ZipFile(io.BytesIO(b)) as z:
  if z.namelist()!=['notes.md','assets/image-1.png'] or z.read('notes.md')!=expected:raise ValueError('mixed selection contents')
  with Image.open(io.BytesIO(z.read('assets/image-1.png'))) as im:
   if im.format!='PNG' or im.size!=(32,24) or list(im.convert('RGBA').getdata())!=[(x*7,y*9,api,255) for y in range(24) for x in range(32)]:raise ValueError('wrong selected image')
 if [l for l in (d/'runner.raw').read_text().splitlines() if l.startswith('INK65_MIXED')]!=[f'INK65_MIXED selected_public_image_only PASS api={api} nonce={n}']:raise ValueError('mixed receipt')

def ordered(d,api,m):
 import io
 n=m['nonce'];a=(d/'ordered-reviewed.zip').read_bytes();b=(d/'ordered-delivered.zip').read_bytes();link=lambda i:f'![Image](assets/image-{i}.png)';md=('\n\n'.join(['# Pocket Todo',link(1),f'First{api}{n}',f'Between{n}',link(2),f'Second{api}{n}',link(1),f'Again{api}{n}'])+'\n\n').encode()
 if a!=b:raise ValueError('ordered delivery differs')
 with zipfile.ZipFile(io.BytesIO(b)) as z:
  if z.namelist()!=['notes.md','assets/image-1.png','assets/image-2.png'] or z.read('notes.md')!=md:raise ValueError('ordered entries, references or captions')
  for j in (1,2):
   with Image.open(io.BytesIO(z.read(f'assets/image-{j}.png'))) as im:
    if im.format!='PNG' or im.size!=(32,24) or list(im.convert('RGBA').getdata())!=[(7*x,9*y,api,255) if j==1 else (245,19,api,255) for y in range(24) for x in range(32)]:raise ValueError('ordered image mismatch')
 if [l for l in (d/'runner.raw').read_text().splitlines() if l.startswith('INK65_ORDER')]!=[f'INK65_ORDER selected_order_dedup PASS api={api} nonce={n}']:raise ValueError('ordered receipt')

 raw=(d/'runner.raw').read_text().splitlines();two=[l.split(' ')[0] for l in raw if l.startswith(('INK65_COUNT','INK65_ORDER'))]
 if two!=['INK65_COUNT','INK65_ORDER'] or f'INK65_COUNT one_refused PASS api={api} nonce={n}' not in raw:raise ValueError('ordered count refusal receipt')


def png_text(d,api,m):
 import io,struct,zlib
 marker=('FixtureOnly'+str(api)+m['nonce']).encode('ascii');source=(d/'tagged-source.png').read_bytes()
 def chunks(b):
  if b[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('PNG signature')
  off=8; chunks=[]
  while off+12<=len(b):
   sz=struct.unpack('>I',b[off:off+4])[0];kind=b[off+4:off+8];end=off+8+sz;v=b[off+8:end]
   if end+4>len(b) or zlib.crc32(kind+v)!=int.from_bytes(b[end:end+4],'big'):raise ValueError('PNG chunk CRC/length')
   chunks.append((kind,v));off=end+4
   if kind==b'IEND':break
  if not chunks or chunks[-1]!=(b'IEND',b'') or off!=len(b):raise ValueError('PNG end')
  return chunks
 if (b'tEXt',b'Comment\0'+marker) not in chunks(source):raise ValueError('missing tagged source')
 expected=[(7*x,9*y,api,255) for y in range(24) for x in range(32)]
 def pixels(b):
  with Image.open(io.BytesIO(b)) as im:
   if im.size!=(32,24) or list(im.convert('RGBA').getdata())!=expected:raise ValueError('source/selected image pixels')
 pixels(source)
 for n in ('mixed-reviewed','mixed-delivered','ordered-reviewed','ordered-delivered'):
  with zipfile.ZipFile(d/(n+'.zip')) as z:
   for name in z.namelist():
    raw=z.read(name)
    if marker in raw:raise ValueError('fixture comment leaked')
    if name.endswith('.png') and any(k in (b'tEXt',b'iTXt',b'zTXt') for k,_ in chunks(raw)):raise ValueError('exported PNG text chunk')
    if name=='assets/image-1.png':pixels(raw)

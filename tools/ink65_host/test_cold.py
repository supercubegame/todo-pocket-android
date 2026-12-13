"""Host-only controls for candidate evidence verifier; no Android execution."""
import unittest,tempfile,sqlite3,io,hashlib
from pathlib import Path
from PIL import Image,ImageDraw
import cold
from xml.etree import ElementTree as E
class ColdControls(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.d=d=Path(self.tmp.name);self.m=m={'run':'17-1','nonce':'a'*32};self.ids=i=dict(cold.fields(m,26),note='note',image='img',text_id='txt');cold.put(d/'ids.json',i);(d/'database').mkdir();im=Image.new('RGB',(900,600),(251,250,244));
  for y,col,width in [(130,(24,79,113),8),(170,(168,67,50),8),(210,(168,67,50),24),(250,(24,79,113),24)]:ImageDraw.Draw(im).line((210,y,250,y),fill=col,width=width)
  for pos,color in cold.brush_samples('PLAIN'):im.putpixel(pos,color)
  for pos,color in cold.ruler_samples('PLAIN'):im.putpixel(pos,color)
  for j,label in enumerate(cold.BRUSHES):
   root=E.Element('hierarchy');E.SubElement(root,'node',{'package':cold.APP,'content-desc':'选择手记笔刷','text':label});E.ElementTree(root).write(d/f'brush-{j}.xml',encoding='utf-8')
  for x in (305,325,345):im.putpixel((x,100),(24,79,113))
  coords=[[x,0] for x in range(6)];cold.put(d/'edge-screen-points.json',coords)
  for stage in cold.EDGE_STAGES:Image.new('RGB',(6,1),'red' if stage in ('over','undo') else 'blue').save(d/('edge-'+stage+'.png'))
  buf=io.BytesIO();im.save(buf,'PNG');raw=buf.getvalue();key=hashlib.sha256(raw).hexdigest();(d/'stopped.png').write_bytes(raw);(d/'cold.png').write_bytes(raw);(d/'cold.pid').write_text('321');(d/'stop.raw').write_text('BEFORE 211\nSTOP 0\nABSENT 1\n');self.dbpath=d/'database'/cold.DB;db=sqlite3.connect(self.dbpath);db.executescript('create table activities(id,title);create table notes(id,title,activity_id);create table media(id,mime,bytes);create table blocks(id,note_id,position,kind,text,asset_id,private);');db.execute('insert into activities values(1,?)',(i['activity'],));db.execute('insert into notes values(?,?,1)',('note',i['title']));db.execute('insert into media values(?,?,?)',(key,'image/png',len(raw)));db.executemany('insert into blocks values(?,?,?,?,?,?,?)',[('txt','note',0,'TEXT',i['body'],None,0),('img','note',1,'IMAGE','',key,1)]);db.commit();db.close()
  root=E.Element('hierarchy');E.SubElement(root,'node',{'package':cold.APP,'content-desc':'选择手记纸张','text':'素纸'});E.ElementTree(root).write(d/'selected-paper.xml',encoding='utf-8')
  for stage in ('saved','reopened'):
   for suf,desc,text,cls in [('note','note-selected-id','note','TextView'),('privacy','note-image-privacy-img','私有图片','TextView'),('preview','note-image-img','','ImageView')]:
    root=E.Element('hierarchy');E.SubElement(root,'node',{'package':cold.APP,'content-desc':desc,'text':text,'class':'android.widget.'+cls});E.ElementTree(root).write(d/(stage+'-'+suf+'.xml'),encoding='utf-8')
 def check(self):return cold.verify(self.d,self.m,26)
 def reject(self):
  with self.assertRaises(Exception):self.check()
 def test_good(self):self.assertEqual(len(self.check()),64)
 def test_no_absence(self):(self.d/'stop.raw').write_text('BEFORE 211\nSTOP 0');self.reject()
 def test_same_pid(self):(self.d/'cold.pid').write_text('211');self.reject()
 def test_wrong_lane(self):self.m['nonce']='b'*32;self.reject()
 def test_wrong_image(self):(self.d/'cold.png').write_bytes(b'wrong');self.reject()
 def test_wrong_owner(self):
  with sqlite3.connect(self.dbpath) as db:db.execute('update notes set activity_id=2')
  self.reject()
 def test_not_private(self):
  with sqlite3.connect(self.dbpath) as db:db.execute('update blocks set private=0')
  self.reject()
 def test_broken_preview(self):
  p=self.d/'reopened-preview.xml';p.write_bytes(p.read_bytes().replace(b'ImageView',b'TextView'));self.reject()
 def test_wrong_pixel(self):
  im=Image.open(self.d/'cold.png').copy();im.putpixel((230,130),(251,250,244));im.putpixel((340,180),(24,79,113));b=io.BytesIO();im.save(b,'PNG');
  with self.assertRaises(AssertionError):cold.pixels(b.getvalue())
if __name__=='__main__':unittest.main()

"""Deterministic host raster reference, not an Android renderer or share permission."""
from PIL import Image,ImageDraw,ImageFont
import hashlib,json,sys,itertools
from pathlib import Path
from functools import lru_cache
keys=['COUPON','WARNING','REBATE','STEPS','STORE','DEADLINE'];names=['领券规则','避坑提醒','返现复盘','步骤清单','门店速查','截止提醒'];ink='#122e29';paper='#f6f4e8';green='#b8de89';base=dict(title='周末市集',body='出发前核对活动时间、地点与使用条件。',image='market-01',owner='synthetic-owner',palette='ORIGINAL')
@lru_cache(None)
def font(size,bold):return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-'+('Bold' if bold else 'Regular')+'.ttc',size,index=2)
def render(k,c):
 i=keys.index(k); im=Image.new('RGB',(900,1200),paper);d=ImageDraw.Draw(im);accent=green if c['palette']=='ORIGINAL' else '#8ad7e8';
 def text(x,y,t,size=28,col=ink,b=False):d.text((x,y),t,font=font(size,b),fill=col)
 text(56,42,'POCKET  /  FIELD NOTES',23,b=True);text(744,42,'NO. 0'+str(i+1),22);d.line((56,100,844,100),fill=ink,width=3);text(56,124,names[i],30);text(52,185,c['title'],92,b=True);text(58,324,c['body'],28);d.rectangle((56,436,844,935),fill=ink)
 # Plate-specific structural artwork; unchanged body, palette and image input across all exports.
 col=accent
 if i==0:
  d.rounded_rectangle((154,559,746,807),28,fill=col);[d.ellipse((x-38,645,x+38,721),fill=ink) for x in (154,746)];[d.line((600,y,600,y+10),fill=ink,width=4) for y in range(570,791,23)];text(247,604,'票',90,b=True)
 elif i==1:
  d.polygon([(450,493),(697,855),(203,855)],fill=col);d.rounded_rectangle((438,620,462,733),10,fill=ink);d.ellipse((435,765,465,795),fill=ink)
 elif i==2:
  for j,h in enumerate((95,156,238,307)):d.rounded_rectangle((179+j*142,837-h,275+j*142,837),8,fill=col)
 elif i==3:
  for j in range(3):
   y=521+j*114;d.rounded_rectangle((170,y,238,y+68),10,outline=col,width=5);d.line([(183,y+35),(197,y+48),(224,y+17)],fill=col,width=6);d.rectangle((282,y+21,721-j*71,y+43),fill=col)
 elif i==4:
  for j in range(6):d.polygon([(160+j*96,538),(255+j*96,538),(272+j*96,652),(145+j*96,652)],fill=col if j%2==0 else paper)
  d.rectangle((187,664,708,838),outline=col,width=10);d.rectangle((260,702,470,779),fill=col);d.rectangle((545,710,635,838),outline=col,width=7)
 else:
  d.ellipse((272,487,630,845),outline=col,width=14);d.line([(451,553),(451,665),(546,722)],fill=col,width=15);d.ellipse((437,651,465,679),fill=col)
 # Actual synthetic picture bytes affect rendering (a thumbnail), not merely the review token.
 tile=Image.new('RGB',(72,72),accent);td=ImageDraw.Draw(tile);td.polygon([(0,70),(34,10),(71,70)],fill=ink if c['image']=='market-01' else '#ce6559');im.paste(tile,(60,1002));text(154,998,'活动资料卡',28,b=True);text(156,1050,'合成素材  /  仅供校样',22);d.line((56,1124,844,1124),fill=ink,width=2);text(56,1145,'CARD STUDIO     /     PRINT STUDY',19);return im
sha=lambda b:hashlib.sha256(b).hexdigest()
def review(k,c,im):return sha(json.dumps([k,c,sha(im.tobytes())],sort_keys=True,ensure_ascii=False).encode())
def main(out):
 out.mkdir(exist_ok=True,parents=True);rows=[];images=[]
 for k,name in zip(keys,names):
  im=render(k,base);path=out/(k+'.png');im.save(path);back=Image.open(path).convert('RGB');assert back.size==(900,1200) and back.tobytes()==im.tobytes()==render(k,base).tobytes();images.append(back);stamp=review(k,base,back)
  for change in ({'title':'夜间市集'},{'body':'新的核对内容'},{'image':'market-02'},{'palette':'LAKE'}):
   alt=base|change;new=render(k,alt);assert back.tobytes()!=new.tobytes() and review(k,alt,new)!=stamp
  assert review(keys[(keys.index(k)+1)%6],base,render(keys[(keys.index(k)+1)%6],base))!=stamp
  rows.append(dict(plate=k,name=name,size=list(back.size),pixel_sha256=sha(back.tobytes()),png_sha256=sha(path.read_bytes())))
 for a,b in itertools.combinations(images,2):assert a.crop((56,436,845,936)).tobytes()!=b.crop((56,436,845,936)).tobytes()
 (out/'proofs.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2));print('6 verified PNGs; 15/15 artwork regions distinct; 30/30 changed inputs invalidate prior local review fingerprint. HOST ONLY.')
if __name__=='__main__':main(Path(sys.argv[1]))

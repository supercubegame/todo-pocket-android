import re

def parse(log,token,pid,screen):
    rows=log.splitlines();one=lambda s:[i for i,line in enumerate(rows) if re.search(r'Ink65Gate\s*:\s*'+s+re.escape(token)+r'$',line)];a,b=one('BEGIN'),one('END');assert len(a)==len(b)==1 and a[0]<b[0],'invalid event window';data=[]
    for line in rows[a[0]+1:b[0]]:
        m=re.search(r'\s'+re.escape(str(pid))+r'\s+\d+\s+D\s+Ink65Touch\s*:\s*(.*)$',line)
        if m:data.append(dict(x.split('=',1) for x in m[1].split()))
    ok=len(data)==3 and data[0].get('mode_button')=='erase' and all(e.get('mode')=='erase' for e in data[1:]) and [e.get('a') for e in data[1:]]==['0','1'] and data[1].get('t')==data[2].get('t') and data[1].get('result')=='down' and data[2].get('result')=='hit' and all(abs(float(e['sx'])-screen[0])<=1 and abs(float(e['sy'])-screen[1])<=1 and abs(float(e['px'])-325)<=3 and abs(float(e['py'])-120)<=3 for e in data[1:]);return {'pid':pid,'events':data,'confirmed':ok}

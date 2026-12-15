from r16_device import _activity_list
from r5_photo_contract import APP,STATUS,need

def run(w):
 def desc(k,tag=None,**kw):return w.app(tag=tag,scroll=True,**{'content-desc':k},**kw)
 def tap(k):w.tap(desc(k))
 def status(v):w.app(text=v,**{'content-desc':STATUS})
 def textin(k,h,v):
  n=desc(k,**{'class':'android.widget.EditText'});need(n.get('text','') in ('',h,k),'unexpected existing value');w.tap(n);w.sh('input','text',v);desc(k,text=v)
 def choose(label):tap('选择搜索范围');w.press(label,True)
 def count(n,tag):w.app(text='第 1 页 · 本页 '+str(n)+' 项',tag=tag)
 _activity_list(w)
 for cid in [1,2]:
  w.stage='seed-synthetic-category-'+str(cid);w.press('新建分类');w.field('分类名称','Scope');w.press('保存');desc('category-name-'+str(cid),text='Scope');tap('category-add-'+str(cid));w.field('活动名称','Twin');w.press('保存');status('已保存到本机');desc('activity-'+str(cid),text='Twin')
 w.stage='home-scope';w.press('今天');tap('从今天搜索活动');textin('活动标题关键词','输入活动标题','Twin');w.press('搜索');count(2,'all');choose('Scope · #2');count(1,'scope-two');desc('选择搜索范围',text='搜索范围：Scope · #2');w.tap(desc('Twin，Scope · 活动 #2'));w.press('返回搜索',True);count(1,'returned');desc('选择搜索范围',text='搜索范围：Scope · #2');tap('选择搜索范围');w.press('取消');desc('Twin，Scope · 活动 #2','cancel-kept');choose('Scope · #1');count(1,'scope-one');desc('Twin，Scope · 活动 #1');choose('全部分类');count(2,'all-again');w.press('返回今天');desc('新待办输入','home')

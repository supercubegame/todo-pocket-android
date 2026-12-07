"""Replay the owned draft button's real Java decision with synthetic frames. No Android I/O."""
from pathlib import Path
import subprocess, tempfile

FILE = Path('src/androidTest/java/com/supercubegame/pockettodo/DraftFontChecks.java')
CASES = ('stable26','stable34','drift26','drift34','never_stable','shared_budget','global_budget','occluded',
         'no_keyboard','lost_focus','disabled','detached','changed_box','wrong_window','swapped_button',
         'changed_text','clipped_line','late_return','denied')

def section(source, start, stop):
    if source.count(start)!=1 or source.count(stop)!=1: raise ValueError('Java boundary missing or ambiguous: '+start)
    return source[source.index(start):source.index(stop,source.index(start)+len(start))]

def program(code):
    # Use the actual method bodies, including Frame equality, full-hit logic and text layout checks.
    # The older method is also executable so its recorded first failure can be replayed using the same oracle.
    old='private Button measure(String tag' in code
    chunks=[section(code,'    private static final class Frame {','    private static Rect visiblePart('),
            section(code,'    private Frame steady(','    // Navigation may use'),
            section(code,'    private static Rect hit(','    private void click('),
            section(code,'    private Button measure(' if old else '    private String measureLayout(','    private static void visibleNamed('),
            section(code,'    private void measuredTap(','    private void confirm(')]
    return HEADER+'\n'.join(chunks)+TAIL

def run_java(folder,code,cases,*,capture=False):
    folder.mkdir(exist_ok=True);p=folder/'DraftReplay.java';p.write_text(program(code))
    subprocess.run(['javac','--release','17','-encoding','UTF-8','-d',str(folder),str(p)],check=True,timeout=40)
    return subprocess.run(['java','-cp',str(folder),'DraftReplay',*cases],check=not capture,
                          capture_output=capture,text=True,timeout=30)

def one(source,cases=CASES,mutations=False):
    code=source.read_text()
    with tempfile.TemporaryDirectory(prefix='draft_tap_java_') as td:
        folder=Path(td);run_java(folder/'actual',code,cases)
        if not mutations:return
        # Each altered body must first pass the same normal input, then fail the designated case for the right reason.
        variants=(
            ('stale_receipt','if(candidate.matches(now))','if(original.sameNonIme(now))','drift26','receipt not the accepted keyboard'),
            ('new_budget','long deadline=Math.min(end,SystemClock.uptimeMillis()+8000);\n        int min=','long deadline=end;\n        int min=','shared_budget','should stop without touching'),
            ('switched_window','original.sameNonIme(now)&&now.ime!=null','now.ime!=null','wrong_window','should stop without touching'),
            ('wrong_button','widgetUnsafe(key)==b&&r.equals(frame.box)','r.equals(frame.box)','swapped_button','should stop without touching'),
            ('extra_tap','tapRect(now.box);return;','tapRect(now.box);if(candidate!=original)tapRect(now.box);return;','drift34','should tap once'),
            ('ellipsized_caption','l.getEllipsisCount(i)==0&&l.getLineLeft(i)','l.getLineLeft(i)','clipped_line','should stop without touching'))
        for name,old,new,case,reason in variants:
            if code.count(old)!=1:raise AssertionError('mutation not uniquely applied: '+name)
            out=run_java(folder/name,code.replace(old,new,1),('stable26',case),capture=True)
            if out.returncode==0 or 'CASE PASS stable26 taps=1' not in out.stdout or 'independent oracle:' not in out.stderr or reason not in out.stderr:
                raise AssertionError('not a witnessed refusal: '+name+' '+str(out))
            print('MUTANT REJECTED '+name+' after stable input passed: '+case,flush=True)
        print('DRAFT_TAP_MUTANTS rejected='+str(len(variants))+' HOST ONLY',flush=True)

HEADER=r'''import java.util.*;
class DraftReplay {
 static final class Rect {
  int left,top,right,bottom; Rect(){} Rect(int a,int b,int c,int d){left=a;top=b;right=c;bottom=d;} Rect(Rect o){this(o.left,o.top,o.right,o.bottom);}
  int width(){return right-left;} int height(){return bottom-top;} boolean isEmpty(){return width()<=0||height()<=0;}
  boolean contains(Rect r){return !isEmpty()&&!r.isEmpty()&&left<=r.left&&right>=r.right&&top<=r.top&&bottom>=r.bottom;}
  static boolean intersects(Rect a,Rect b){return a.left<b.right&&b.left<a.right&&a.top<b.bottom&&b.top<a.bottom;}
  public boolean equals(Object o){if(!(o instanceof Rect))return false;Rect r=(Rect)o;return r.left==left&&r.top==top&&r.right==right&&r.bottom==bottom;}
  public int hashCode(){return Objects.hash(left,top,right,bottom);} float exactCenterX(){return (left+right)*.5f;}
  String toShortString(){return "["+left+","+top+"]["+right+","+bottom+"]";}
 }
 static class View{} static class ScrollView extends View{} static class ViewGroup {static class LayoutParams{static final int WRAP_CONTENT=-2;int height=-2;}}
 static final class SystemClock{static long time;static long uptimeMillis(){return time;}static void sleep(long ms){time+=ms;}}
 static final class Density{float density=1f;Density getDisplayMetrics(){return this;}Density getResources(){return this;}}
 final Density c=new Density();final View own=new View(),foreign=new View();final ScrollView scroll=new ScrollView();
 final String caseName; final int api,scale=130;String step="setup",lastGeometry="none";long end=120000;int samples,taps,measurements;Rect measuredBox,measuredKeyboard,finalKeyboard;Button measuredButton; final StringBuilder out=new StringBuilder();
 final String key,caption;final Button intended=new Button(),other=new Button();
 DraftReplay(String name){caseName=name;api=name.endsWith("34")?34:26;key=api==26?"note-draft-recover":"note-draft-save";caption=api==26?"恢复草稿":"存草稿";}
 static void need(boolean v,String m){if(!v)throw new AssertionError("draft-font: "+m);}
 static void expect(boolean v,String m){if(!v)throw new AssertionError("independent oracle: "+m);}
 void at(String k){step=k;} <T>T ui(java.util.concurrent.Callable<T> f)throws Exception{return f.call();}
 boolean is(String s){return s.equals(caseName);} boolean after(){return samples>=3;}
 class Button extends View {
  boolean hasWindowFocus(){return true;} boolean isEnabled(){return true;} boolean isClickable(){return true;}
  int getWidth(){return 280;}int getHeight(){return 48;}int getCompoundPaddingLeft(){return 8;}int getCompoundPaddingRight(){return 8;}int getCompoundPaddingTop(){return 2;}int getCompoundPaddingBottom(){return 2;}
  int getMinHeight(){return 48;} ViewGroup.LayoutParams getLayoutParams(){return new ViewGroup.LayoutParams();}
  String getText(){return after()&&is("changed_text")?"wrong":caption;} Layout getLayout(){measurements++;return new Layout();}
 }
 class Layout {int getLineCount(){return 1;}int getLineStart(int i){return 0;}int getLineEnd(int i){return caption.length();}
  int getHeight(){return 20;}int getEllipsisCount(int i){return after()&&is("clipped_line")?1:0;}float getLineLeft(int i){return 0;}float getLineRight(int i){return 56;}int getLineTop(int i){return 0;}int getLineBottom(int i){return 20;}}
 View widget(boolean modal,String k,Class<?> type){expect(modal&&key.equals(k)&&type==Button.class,"wrong requested button");if(is("shared_budget"))SystemClock.time+=7400;return intended;}
 View widgetUnsafe(String k){return is("swapped_button")&&after()?other:intended;}
 boolean onScreen(View b){return true;} void gesture(Rect r,boolean d,float x){throw new AssertionError("unexpected gesture in fully visible replay");}
 static boolean inside(Rect a,Rect b){return a!=null&&b!=null&&!a.isEmpty()&&!b.isEmpty()&&b.contains(a);}
 Rect full(View b){return api==26?new Rect(20,327,300,375):new Rect(20,254,300,302);}
 Rect beforeIme(){return api==26?new Rect(0,391,320,640):new Rect(0,581,320,816);} Rect afterIme(){return api==26?new Rect(0,395,320,644):new Rect(0,405,320,640);}
 Rect keyboard(){return beforeIme();} int tapSample; long sendAt=-1;
 Frame sample(View v,boolean required){expect(v==intended&&required,"wrong sampled button or absent keyboard guard");samples++;SystemClock.time++;
  Frame f=new Frame();f.ime=beforeIme();f.box=full(v);f.window=new Rect(0,24,320,api==26?391:405);f.viewport=new Rect(0,api==26?126:125,320,api==26?391:405);
  f.focused=f.shown=f.attached=f.enabled=f.clickable=true;f.decor=own;f.sc=scroll;f.rawVisible=true;f.down=true;f.child=api==26?393:386;f.slop=8;f.y=0;
  if(after()){
   boolean keepsMoving=is("never_stable")||is("global_budget")||(is("shared_budget")&&SystemClock.time<8350);
   if(!caseName.startsWith("stable")&&!is("denied"))f.ime=keepsMoving&&samples%2==0?beforeIme():afterIme();
   if(samples>=4){if(is("changed_box"))f.box.top--;if(is("wrong_window"))f.decor=foreign;if(is("lost_focus"))f.focused=false;if(is("disabled"))f.enabled=false;if(is("detached"))f.attached=false;if(is("occluded"))f.ime=new Rect(0,f.box.top+4,320,640);if(is("no_keyboard"))f.ime=null;if(is("late_return"))SystemClock.time+=8100;}
  }
  f.rawLocal=new Rect(0,0,f.box.width(),f.box.height());f.rawScreen=new Rect(f.box);f.inWindow=new Rect(f.box);f.visible=new Rect(f.box);if(f.ime!=null&&Rect.intersects(f.visible,f.ime))f.visible.bottom=f.ime.top;
  finalKeyboard=f.ime;return f;
 }
 void tapRect(Rect r){taps++;tapSample=samples;sendAt=SystemClock.time;expect(r.equals(full(intended)),"wrong touch rectangle");if(is("denied"))throw new SecurityException("synthetic input refused");}
'''
TAIL=r'''
 void runCase()throws Exception{
  SystemClock.time=0;if(is("global_budget"))end=220;
  String failure="";try{measuredTap(key,caption);}catch(AssertionError|SecurityException e){failure=e.getClass().getSimpleName()+": "+e.getMessage();}
  boolean ok=caseName.startsWith("stable")||caseName.startsWith("drift");
  if(ok){expect(failure.isEmpty()&&taps==1,caseName+" should tap once, got "+taps+"; "+failure);Rect k=caseName.startsWith("drift")?afterIme():beforeIme();
   String coords=k.left+","+k.top+","+k.right+","+k.bottom;
   expect(out.toString().lines().filter(l->l.startsWith("FONT_GEOMETRY ")).count()==1&&out.toString().contains(" ime="+coords+" "),"receipt not the accepted keyboard on "+caseName);
   if(caseName.startsWith("drift"))expect(measurements>=2&&tapSample>=4,"no second native layout and fresh sample");expect(sendAt<8000&&sendAt<end,"late tap");
  }else if(is("denied")){expect(failure.startsWith("SecurityException")&&taps==1,"permission error swallowed or touch retried");}
  else{expect(failure.startsWith("AssertionError: draft-font:")&&taps==0,caseName+" should stop without touching, got "+taps+"; "+failure);
   if(is("never_stable")||is("shared_budget")||is("global_budget"))expect(SystemClock.time<=Math.min(8000,end)+70,"new time budget granted");}
  System.out.println("CASE PASS "+caseName+" taps="+taps+" samples="+samples+" geometry_reads="+measurements+" time_ms="+SystemClock.time);
 }
 public static void main(String[] args)throws Exception{for(String s:args)new DraftReplay(s).runCase();System.out.println("DRAFT_TAP_REPLAY passed="+args.length+" JAVA_SOURCE_HOST_ONLY");}
}'''

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--source',type=Path,default=FILE);ap.add_argument('--case',action='append',choices=CASES)
    ap.add_argument('--mutations',action='store_true');a=ap.parse_args();one(a.source,a.case or CASES,a.mutations)

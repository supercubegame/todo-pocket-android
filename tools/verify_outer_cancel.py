"""Run the checkout's actual draft outerCancel, input and close-wait methods on the JVM.
Android views, the IME/window observations, event dispatch and monotonic time are doubles.
The expected coordinates, sent/accepted input and dialog outcome come from the fixture,
not from DraftFontChecks' logs. No adb, Gradle, old checkout, network, or SDK required.
Optional historical reproduction: pass --source <#808 DraftFontChecks.java> --case stable
--case ime-hide. The latter must fail on #808 before input. --evidence pins the raw receipt.
"""
from pathlib import Path
import argparse
import hashlib
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/androidTest/java/com/supercubegame/pockettodo/DraftFontChecks.java'
TODAY = ROOT/'src/main/java/com/supercubegame/pockettodo/TodayScreen.java'
RAW808 = '10c935283c3c54ebe285325dd64574ddf9f22bffa392e157e505d59ea0eb0d1e'
CASES = ('stable','stable-ime','ime-hide','ime-flaps','agreement-recovers','dialog-stuck',
         'api26-compact','api26-wide','clip','keyboard-overlap','insets-missing',
         'insets-shown-a11y-hidden','insets-hidden-a11y-shown','never-steady',
         'window-change','token-change','package-change','button-replaced','duplicate-button',
         'focus-lost','target-moved','late-layout','just-expired','global-expired','within-budget',
         'down-refused','up-refused')


def member(text, marker):
    """Use a unique declaration boundary, ignoring braces inside strings and comments."""
    if text.count(marker) != 1:
        raise ValueError('missing/ambiguous Java declaration: '+marker)
    start = text.index(marker)
    left = text.index('{', start)
    depth, i, mode = 0, left, ''
    while i < len(text):
        c, token = text[i], text[i:i+2]
        if mode in ('"', "'"):
            if c == '\\': i += 1
            elif c == mode: mode = ''
        elif mode == '//':
            if c == '\n': mode = ''
        elif mode == '/*':
            if token == '*/': mode = ''; i += 1
        elif token in ('//','/*'): mode = token; i += 1
        elif c in ('"', "'"): mode = c
        elif c == '{': depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0: return text[start:i+1]
        i += 1
    raise ValueError('unclosed Java member: '+marker)


MEMBERS = ('static void need(', 'private <T>T ui(', 'private <T>T until(', 'private void at(',
           'private static Rect full(', 'private static boolean onScreen(', 'private static ScrollView parentScroll(',
           'private Rect keyboard(', 'private void motion(', 'private void tapRect(', 'private static boolean inside(',
           'private static final class Frame {', 'private static Rect visiblePart(', 'private static Rect safeArea(',
           'private Frame sample(', 'private Frame steady(', 'private static Rect hit(', 'private static int direction(',
           'private Frame readyFrame(View v,boolean withIme,boolean strict,int[] moves)',
           'private Frame readyFrame(View v,boolean withIme,boolean strict,int[] moves,long deadline)',
           'private void click(', 'private static void visibleNamed(', 'private Button modernOuter(', 'private void outerCancel(')


def source_program(code, today, name):
    methods = [member(code, sig) for sig in MEMBERS]
    if 'private void tapTopCancel34(' in code: methods.append(member(code,'private void tapTopCancel34('))
    routing = '\n'.join(member(today, k) for k in ('static boolean largeWorkbench(', 'static boolean roomyDraftNeeded('))
    return (HEADER+'\nstatic class TodayScreen {\n'+routing+'\n}\n'+'\n'.join(methods)+TAIL).replace('OuterCancelReplay', name)


HEADER = r'''import java.util.*;
import java.util.concurrent.Callable;
public class OuterCancelReplay {
    static class Rect {
        int left,top,right,bottom;
        Rect(){} Rect(int l,int t,int r,int b){left=l;top=t;right=r;bottom=b;} Rect(Rect r){set(r);}
        void set(Rect r){left=r.left;top=r.top;right=r.right;bottom=r.bottom;} void setEmpty(){left=top=right=bottom=0;}
        boolean isEmpty(){return left>=right||top>=bottom;} int width(){return right-left;} int height(){return bottom-top;}
        float exactCenterX(){return (left+right)*.5f;} float exactCenterY(){return (top+bottom)*.5f;}
        boolean contains(Rect r){return !isEmpty()&&left<=r.left&&top<=r.top&&right>=r.right&&bottom>=r.bottom;}
        static boolean intersects(Rect a,Rect b){return a.left<b.right&&b.left<a.right&&a.top<b.bottom&&b.top<a.bottom;}
        boolean intersect(Rect r){if(!intersects(this,r))return false;left=Math.max(left,r.left);top=Math.max(top,r.top);right=Math.min(right,r.right);bottom=Math.min(bottom,r.bottom);return true;}
        void offset(int x,int y){left+=x;right+=x;top+=y;bottom+=y;} public boolean equals(Object o){if(!(o instanceof Rect))return false;Rect r=(Rect)o;return left==r.left&&top==r.top&&right==r.right&&bottom==r.bottom;}
        public int hashCode(){return Objects.hash(left,top,right,bottom);} String toShortString(){return "["+left+","+top+"]["+right+","+bottom+"]";}
    }
    static final String PKG="com.supercubegame.pockettodo.v12.preview";
    static class Build {static class VERSION {static int SDK_INT;}}
    static class SystemClock {static long now;static long uptimeMillis(){return now;}static void sleep(long n){if(n<0)throw new IllegalStateException("negative wait");now+=n;}}
    static class IBinder {}
    static class Config {float fontScale=1; int screenWidthDp=320;}
    static class Metrics {float density=1;}
    static class Resources {Config cfg=new Config();Metrics m=new Metrics(); Config getConfiguration(){return cfg;} Metrics getDisplayMetrics(){return m;}}
    static class Context {Resources r=new Resources();String pkg=PKG;Resources getResources(){return r;}String getPackageName(){return pkg;}}
    static class WindowInsets {Boolean ime; WindowInsets(boolean ime){this.ime=ime;} static class Type {static int ime(){return 8;}} boolean isVisible(int t){if(t!=8)throw new IllegalArgumentException();return ime;}}
    interface ViewParent {ViewParent getParent();}
    static class View implements ViewParent {
        ViewGroup parent; Rect box=new Rect(0,0,320,640),local; boolean focus=true,shown=true,attached=true,enabled=true,clickable=true; Object tag; IBinder token=new IBinder();Context ctx=new Context();
        public ViewParent getParent(){return parent;} View getRootView(){return parent==null?this:parent.getRootView();}
        IBinder getWindowToken(){return getRootView().token;}Context getContext(){return ctx;}
        boolean hasWindowFocus(){return focus&&getRootView().focus;}boolean isShown(){return shown;}boolean isAttachedToWindow(){return attached;}boolean isEnabled(){return enabled;}boolean isClickable(){return clickable;}
        int getWidth(){return box.width();}int getHeight(){return box.height();}void getLocationOnScreen(int[] xy){xy[0]=box.left;xy[1]=box.top;}
        boolean getLocalVisibleRect(Rect r){r.set(local==null?new Rect(0,0,getWidth(),getHeight()):local);return shown&&attached&&!r.isEmpty();}
        void getWindowVisibleDisplayFrame(Rect r){r.set(new Rect(0,24,320,640));}
        WindowInsets getRootWindowInsets(){OuterCancelReplay h=active;h.insetsQueries++;if(Build.VERSION.SDK_INT<34)throw new IllegalStateException("unexpected new API on Android 8");
            if(h.reads==3){if(h.is("just-expired"))SystemClock.now=8000;if(h.is("global-expired"))SystemClock.now=h.end;if(h.is("within-budget"))SystemClock.now=7999;}
            return h.rootIme==null?null:new WindowInsets(h.rootIme);}
    }
    static class ViewGroup extends View {ArrayList<View> children=new ArrayList<>();void add(View v){v.parent=this;children.add(v);}int getChildCount(){return children.size();}View getChildAt(int i){return children.get(i);}}
    static class ScrollView extends ViewGroup {int getScrollY(){return 0;}boolean canScrollVertically(int dir){return false;}}
    static class Button extends View {String name;Button(String n,String t,Rect box){name=n;tag=t;this.box=box;}String getText(){return name;}Object getTag(){return tag;}}
    static class Window {ViewGroup decor;Window(ViewGroup d){decor=d;}ViewGroup getDecorView(){return decor;}}
    static class MainActivity extends Context {Window w=new Window(new ViewGroup());Window getWindow(){return w;}}
    static class AlertDialog {static final int BUTTON_POSITIVE=-1,BUTTON_NEGATIVE=-2;Window w;Button legacy;long closeAt=Long.MAX_VALUE;int openReadsAfterUp,closedReads;
        Window getWindow(){return w;}Button getButton(int id){return id==BUTTON_NEGATIVE?legacy:null;}
        boolean isShowing(){boolean open=SystemClock.now<closeAt;if(active.delivered.indexOf("U")>=0){if(open)openReadsAfterUp++;else closedReads++;}return open;}}
    static class ViewConfiguration {static ViewConfiguration get(Context c){return new ViewConfiguration();}int getScaledTouchSlop(){return 8;}}
    static class AccessibilityWindowInfo {static final int TYPE_INPUT_METHOD=2;Rect r;AccessibilityWindowInfo(Rect r){this.r=r;}int getType(){return TYPE_INPUT_METHOD;}void getBoundsInScreen(Rect out){out.set(r);}void recycle(){} }
    static class Automation {List<AccessibilityWindowInfo> getWindows(){OuterCancelReplay h=active;h.advance();return h.ime==null?Collections.emptyList():Collections.singletonList(new AccessibilityWindowInfo(h.ime));}}
    static class InputDevice {static final int SOURCE_TOUCHSCREEN=4098;}
    static class MotionEvent {static final int ACTION_DOWN=0,ACTION_UP=1,ACTION_MOVE=2;int action,source;long down,time;float x,y;
        static MotionEvent obtain(long d,long t,int a,float x,float y,int unused){MotionEvent e=new MotionEvent();e.down=d;e.time=t;e.action=a;e.x=x;e.y=y;return e;}void setSource(int s){source=s;}void recycle(){} }
    static class Instrumentation {void runOnMainSync(Runnable r){r.run();OuterCancelReplay h=active;if(h.is("late-layout")&&h.reads==3&&!h.layoutDrifted){h.layoutDrifted=true;h.original.box.offset(0,4);}} Automation getUiAutomation(){return new Automation();}void sendPointerSync(MotionEvent e){active.dispatch(e);}}
    // These two scroll-only endpoints cannot be taken by the fixed top action or the wide native button fixtures.
    int paddedDraftLane(Frame f){throw new IllegalStateException("unexpected padded scroll lane");}
    void gesture(Rect r,boolean down,float x){throw new IllegalStateException("unexpected scroll gesture");}
    static OuterCancelReplay active;
    final String id; final int api,scale=100; long end; String step="setup",lastGeometry="none"; int reads,insetsQueries,firstDownRead=-1,pairs; long downTime=-1;
    final StringBuilder out=new StringBuilder(),attempted=new StringBuilder(),delivered=new StringBuilder(); Rect ime; Boolean rootIme=false;
    final Context c=new Context();final MainActivity main=new MainActivity();final AlertDialog dialog=new AlertDialog();final Instrumentation ins=new Instrumentation();
    final ViewGroup decor=new ViewGroup();final Button original=new Button("取消","note-draft-cancel",new Rect(0,72,160,120));
    final Button save=new Button("保存","note-draft-commit",new Rect(160,72,320,120));final Button legacy=new Button("取消","legacy",new Rect(176,504,304,552));
    boolean registeredDown,layoutDrifted; String lastPoint="none";
    OuterCancelReplay(String id){this.id=id;active=this;api=id.startsWith("api26-")?26:34;Build.VERSION.SDK_INT=api;SystemClock.now=0;
        end=is("global-expired")?121:114962;boolean wide=is("api26-wide");main.r.cfg.screenWidthDp=wide?400:320;dialog.w=new Window(decor);
        decor.add(save);decor.add(original);decor.add(legacy);legacy.shown=wide;original.shown=save.shown=!wide;dialog.legacy=legacy;}
    boolean is(String s){return id.equals(s);}
    void advance(){reads++;boolean a11y=is("stable-ime")||is("keyboard-overlap")||is("insets-hidden-a11y-shown")||(is("ime-hide")&&reads<=2)||(is("ime-flaps")&&(reads<=2||reads==4))||(is("never-steady")&&(reads%2==1));
        ime=a11y?new Rect(0,is("keyboard-overlap")?100:405,320,640):null;rootIme=a11y;
        if(is("insets-missing"))rootIme=null;if(is("insets-shown-a11y-hidden")||(is("agreement-recovers")&&reads==3))rootIme=true;if(is("insets-hidden-a11y-shown"))rootIme=false;
        if(is("clip"))original.local=new Rect(0,0,105,48);
        if(reads==3){if(is("window-change"))dialog.w=new Window(decor);if(is("token-change"))decor.token=new IBinder();if(is("package-change"))original.ctx.pkg="foreign.fixture";
            if(is("button-replaced")){decor.children.remove(original);decor.add(new Button("取消","note-draft-cancel",new Rect(0,72,160,120)));}
            if(is("duplicate-button"))decor.add(new Button("取消","note-draft-cancel",new Rect(0,140,160,188)));
            if(is("focus-lost"))decor.focus=false;if(is("target-moved"))original.box.offset(0,4);}}
    void dispatch(MotionEvent e){String op=e.action==0?"D":e.action==1?"U":"M";attempted.append(op);lastPoint=e.x+","+e.y;
        if((op.equals("D")&&is("down-refused"))||(op.equals("U")&&is("up-refused")))throw new SecurityException("fixture refused "+op);
        delivered.append(op);boolean correct=op.length()==1&&e.source==4098&&(is("api26-wide")?(e.x==240&&e.y==528):(e.x==80&&e.y==96));
        if(op.equals("D")){if(firstDownRead<0)firstDownRead=reads;registeredDown=correct;downTime=e.down;}
        if(op.equals("U")){if(registeredDown&&correct&&e.down==downTime&&e.time-downTime==30){pairs++;if(!is("dialog-stuck"))dialog.closeAt=SystemClock.now+70;}registeredDown=false;}}
'''

TAIL = r'''
    static String causes(Throwable t){StringJoiner s=new StringJoiner(" | ");for(;t!=null;t=t.getCause())s.add(t.getClass().getSimpleName()+": "+t.getMessage());return s.toString();}
    void test() {
        Throwable err=null;try{outerCancel();}catch(Exception|AssertionError ex){err=ex;}
        String failure=causes(err);String expectedError="",a="DU",d="DU";int expectedPairs=1,first=3;boolean success=true;
        switch(id){
          case "stable":case "stable-ime":case "api26-compact":case "api26-wide":case "within-budget":break;
          case "ime-hide":first=5;break;case "ime-flaps":first=7;break;case "agreement-recovers":first=6;break;
          case "dialog-stuck":expectedError="native dialog did not close";success=false;break;
          case "down-refused":expectedError="fixture refused D";a="D";d="";expectedPairs=0;first=-1;success=false;break;
          case "up-refused":expectedError="fixture refused U";d="D";expectedPairs=0;success=false;break;
          default:
            a="";d="";expectedPairs=0;first=-1;success=false;
            switch(id){
              case "clip":case "keyboard-overlap":case "focus-lost":case "target-moved":expectedError="top cancel target changed or clipped";break;
              case "token-change":case "window-change":case "package-change":expectedError="top cancel owner changed";break;
              case "button-replaced":case "late-layout":expectedError="top cancel identity or geometry changed";break;
              case "duplicate-button":expectedError="expected one owned top action";break;
              case "insets-missing":case "insets-shown-a11y-hidden":case "insets-hidden-a11y-shown":case "never-steady":expectedError="top cancel did not settle";break;
              case "just-expired":case "global-expired":expectedError="top cancel deadline before input";break;
              default:throw new IllegalArgumentException(id);
            }
        }
        boolean open=SystemClock.now<dialog.closeAt;boolean denied=id.endsWith("refused");
        boolean msg=success?err==null:(err!=null&&failure.contains(expectedError));
        boolean close=success?(!open&&dialog.openReadsAfterUp>=1&&dialog.closedReads>=1):open;
        boolean route=api==26?insetsQueries==0:true;
        boolean refusal=!denied||(!out.toString().contains("input=down_up")&&out.toString().contains("DRAFT_INPUT_REFUSED action="+(is("down-refused")?"down":"up")+" no_retry"));
        boolean stuck=!is("dialog-stuck")||dialog.openReadsAfterUp>=2;
        boolean time=!expectedError.contains("did not settle")||(SystemClock.now==Math.min(end,8000));
        String dump="case="+id+" attempts="+attempted+" delivered="+delivered+" target="+lastPoint+" pairs="+pairs+" firstDownSample="+firstDownRead+" samples="+reads+" insets="+insetsQueries+" clock="+SystemClock.now+" dialogOpen="+open+" closePolls="+dialog.openReadsAfterUp+"/"+dialog.closedReads+" result="+(err==null?"returned":failure);
        if(!msg||!a.contentEquals(attempted)||!d.contentEquals(delivered)||pairs!=expectedPairs||first!=firstDownRead||!close||!stuck||!route||!refusal||!time)throw new AssertionError("independent oracle: "+dump);
        System.out.println("OUTER_CASE PASS "+dump);
    }
    public static void main(String[] args){for(String id:args)new OuterCancelReplay(id).test();}
}
'''

# Each mutant first passes an ordinary input; the same Java oracle must then reject its designated case.
MUTATIONS = (
    ('ignore-ime-agreement','return insets!=null&&insets.isVisible(WindowInsets.Type.ime())==(f.ime!=null);','return true;','insets-missing'),
    ('allow-new-token','b.getWindowToken()==token&&','b.getWindowToken()!=null&&','token-change'),
    ('allow-replacement','AlertDialog.BUTTON_NEGATIVE)==b,','AlertDialog.BUTTON_NEGATIVE)!=null,','button-replaced'),
    ('skip-final-deadline','need(SystemClock.uptimeMillis()<deadline,"top cancel deadline before input");','need(true,"top cancel deadline before input");','just-expired'),
    ('double-tap-after-transition','tapRect(target);','tapRect(target);if(reads>3)tapRect(target);','ime-hide'),
    ('ignore-stuck-dialog','until("native dialog did not close",()->ui(()->!dialog.isShowing()?Boolean.TRUE:null));','try{until("native dialog did not close",()->ui(()->!dialog.isShowing()?Boolean.TRUE:null));}catch(AssertionError ignored){}','dialog-stuck'),
)


def evidence(path):
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=RAW808: raise ValueError('not the unmodified #808 API34/100 receipt')
    txt=raw.decode(); last=txt.split('DRAFT_FIRST_FAILURE step=editor-cancel remainingMs=114962 ')
    if len(last)!=2 or last[0].count('DRAFT_STEP editor-cancel')!=2: raise ValueError('not the second outer cancel')
    pre,after=last[1].split('DEVICE_DATABASE_FAILED\n',1)
    if not ('target=[0,72][160,120]' in pre and 'ime=[0,405][320,640]' in pre and 'top cancel not fully reachable before tap:' in after and 'ime=none' in after.splitlines()[0] and 'INSTRUMENTATION_CODE: 0' in after): raise ValueError('original failure does not match')
    print('OUTER_EVIDENCE #808 api=34 font=100 second cancel [0,72][160,120], IME [0,405][320,640] to none; before injection; raw_sha256='+RAW808,flush=True)


def one(path=SOURCE,cases=CASES,mutations=False):
    code=Path(path).read_text();today=TODAY.read_text(); cases=tuple(cases)
    if not cases or any(k not in CASES for k in cases): raise ValueError('unknown/empty case set')
    with tempfile.TemporaryDirectory(prefix='outer_cancel_jvm_') as tmp:
        d=Path(tmp);variants=[('OuterCancelReplay',code,None,None)]
        if mutations:
            for i,(label,old,new,case) in enumerate(MUTATIONS):
                if code.count(old)!=1: raise ValueError('mutation not uniquely applied: '+label)
                variants.append(('OuterCancelMutant'+str(i),code.replace(old,new,1),label,case))
        for name,body,_,_ in variants: (d/(name+'.java')).write_text(source_program(body,today,name),encoding='utf-8')
        subprocess.run(['javac','--release','17','-encoding','UTF-8','-d',str(d),*[str(d/(v[0]+'.java')) for v in variants]],check=True,timeout=45)
        def run(name,cs): return subprocess.run(['java','-cp',str(d),name,*cs],text=True,capture_output=True,timeout=12)
        result=run('OuterCancelReplay',cases);print(result.stdout,end='',flush=True)
        if result.returncode!=0: raise RuntimeError(result.stderr.rstrip())
        seen=[line.split()[2].split('=',1)[1] for line in result.stdout.splitlines() if line.startswith('OUTER_CASE PASS case=')]
        if seen!=list(cases): raise AssertionError('missing or unordered outer case: '+str(seen))
        for name,_,label,case in variants[1:]:
            p=run(name,('stable',case))
            if p.returncode!=1 or 'OUTER_CASE PASS case=stable ' not in p.stdout or 'independent oracle: case='+case+' ' not in p.stderr: raise AssertionError('unwitnessed '+label+' '+str(p))
            print('OUTER_MUTANT REJECTED '+label+' after stable passed: '+case,flush=True)
        print(f'OUTER_CANCEL_HOST {len(cases)}/{len(cases)}; {len(variants)-1} witnessed mutants; Android framework doubles, not a device run.',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,default=SOURCE);p.add_argument('--case',choices=CASES,action='append');p.add_argument('--evidence',type=Path);p.add_argument('--mutations',action='store_true');args=p.parse_args()
    if args.evidence:evidence(args.evidence)
    one(args.source,args.case or CASES,args.mutations)

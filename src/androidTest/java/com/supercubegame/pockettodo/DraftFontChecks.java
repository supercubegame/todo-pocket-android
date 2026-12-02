package com.supercubegame.pockettodo;

import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.*;
import android.content.*;
import android.database.Cursor;
import android.graphics.Rect;
import android.os.*;
import android.provider.Settings;
import android.text.Layout;
import android.view.*;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.Callable;

/** Installed UI, owned emulator only. Geometry is framework layout, never a claim about pixels or physical IMEs. */
final class DraftFontChecks {
    private final Instrumentation ins;private final Bundle args;private final StringBuilder out;private final Context c;
    private int api,scale;private String db,note,block;private long end;private MainActivity main;private AlertDialog dialog;private byte[] before;
    private NoteDraftStore drafts;private NoteDraftStore.Slot slot;private final String title="合成同名笔记的长标题，用于大字体草稿验收，不包含个人资料。第二段保持原样。第三段保留编号。";
    private static final String PKG="com.supercubegame.pockettodo.v12.preview",BASE="font-fixture-original",DRAFT="  font-fixture-saved  ",UNSAVED="font-fixture-uncommitted";
    DraftFontChecks(Instrumentation i,Bundle a,StringBuilder o){ins=i;args=a;out=o;c=i.getTargetContext();}
    static void need(boolean ok,String why){if(!ok)throw new AssertionError("draft-font: "+why);}
    private <T>T ui(Callable<T> task)throws Exception{java.util.concurrent.FutureTask<T> r=new java.util.concurrent.FutureTask<>(task);ins.runOnMainSync(r);return r.get();}
    private <T>T until(String reason,Callable<T> value)throws Exception{long limit=Math.min(end,SystemClock.uptimeMillis()+8000);do{T v=value.call();if(v!=null)return v;SystemClock.sleep(45);}while(SystemClock.uptimeMillis()<limit);throw new AssertionError("draft-font: "+reason);}
    private void pass(String name){out.append("FONT_CASE ").append(name).append(" PASS\n");}
    private static void scan(View v,String key,Class<?> type,ArrayList<View> hits){if(type.isInstance(v)&&(key.contentEquals(String.valueOf(v.getContentDescription()))||(v instanceof TextView&&key.contentEquals(((TextView)v).getText()))))hits.add(v);if(v instanceof ViewGroup){ViewGroup g=(ViewGroup)v;for(int i=0;i<g.getChildCount();i++)scan(g.getChildAt(i),key,type,hits);}}
    private View widget(boolean modal,String key,Class<?> cl)throws Exception{return until("unique control "+(modal?"dialog":"workbench"),()->ui(()->{Window w=modal?dialog.getWindow():main.getWindow();if(w==null||!w.getDecorView().isAttachedToWindow()||!w.getDecorView().hasWindowFocus())return null;ArrayList<View> v=new ArrayList<>();scan(w.getDecorView(),key,cl,v);need(v.size()<=1,"ambiguous owned control");return v.isEmpty()?null:v.get(0);}));}
    private static Rect full(View v){int[] xy=new int[2];v.getLocationOnScreen(xy);return new Rect(xy[0],xy[1],xy[0]+v.getWidth(),xy[1]+v.getHeight());}
    private static boolean onScreen(View v){Rect r=new Rect();return v.isShown()&&v.isAttachedToWindow()&&v.getWidth()>0&&v.getHeight()>0&&v.getLocalVisibleRect(r)&&r.equals(new Rect(0,0,v.getWidth(),v.getHeight()));}
    private static ScrollView parentScroll(View v){for(ViewParent p=v.getParent();p instanceof View;p=p.getParent())if(p instanceof ScrollView)return (ScrollView)p;return null;}
    private Rect keyboard(){Rect keyboard=null;List<AccessibilityWindowInfo> windows=ins.getUiAutomation().getWindows();try{for(AccessibilityWindowInfo w:windows)if(w.getType()==AccessibilityWindowInfo.TYPE_INPUT_METHOD){Rect r=new Rect();w.getBoundsInScreen(r);if(r.isEmpty())continue;need(keyboard==null,"ambiguous input method windows");keyboard=r;}}finally{for(AccessibilityWindowInfo w:windows)w.recycle();}return keyboard;}
    private void motion(long down,int action,float x,float y){MotionEvent e=MotionEvent.obtain(down,SystemClock.uptimeMillis(),action,x,y,0);try{e.setSource(InputDevice.SOURCE_TOUCHSCREEN);ins.sendPointerSync(e);}catch(SecurityException denied){out.append("DRAFT_INPUT_REFUSED action=").append(action==MotionEvent.ACTION_DOWN?"down":action==MotionEvent.ACTION_UP?"up":action==MotionEvent.ACTION_MOVE?"move":"other").append(" no_retry\n");throw denied;}finally{e.recycle();}}
    private void tapRect(Rect r){need(r!=null&&!r.isEmpty(),"no visible target");long t=SystemClock.uptimeMillis();motion(t,MotionEvent.ACTION_DOWN,r.exactCenterX(),r.exactCenterY());SystemClock.sleep(30);motion(t,MotionEvent.ACTION_UP,r.exactCenterX(),r.exactCenterY());}
    private void gesture(Rect viewport,boolean downContent,float x){need(viewport.width()>=12&&viewport.height()>=18,"insufficient scroll viewport");need(x>viewport.left&&x<viewport.right,"outside verified scroll lane");float lo=viewport.top+viewport.height()*.22f,hi=viewport.top+viewport.height()*.78f;float from=downContent?hi:lo,to=downContent?lo:hi;long t=SystemClock.uptimeMillis();motion(t,MotionEvent.ACTION_DOWN,x,from);for(int i=1;i<=8;i++){SystemClock.sleep(25);motion(t,MotionEvent.ACTION_MOVE,x,from+(to-from)*i/8f);}SystemClock.sleep(90);motion(t,MotionEvent.ACTION_MOVE,x,to);motion(t,MotionEvent.ACTION_UP,x,to);}
    private String step="setup";
    private void at(String where){step=where;out.append("DRAFT_STEP ").append(where).append('\n');}
    private static boolean inside(Rect a,Rect b){return a!=null&&b!=null&&!a.isEmpty()&&!b.isEmpty()&&b.contains(a);}
    private static final class Frame {
        Rect box,visible,window,viewport,ime;boolean focused,shown,attached,enabled,clickable,up,down;int y,child,slop;ScrollView sc;View decor;Rect rawLocal=new Rect(),rawScreen=new Rect(),inWindow=new Rect();boolean rawVisible;
        int laneX=-1;
        boolean matches(Frame b){return b!=null&&Objects.equals(ime,b.ime)&&sameNonIme(b);}
        boolean sameNonIme(Frame b){return b!=null&&decor==b.decor&&sc==b.sc&&box.equals(b.box)&&visible.equals(b.visible)&&window.equals(b.window)&&viewport.equals(b.viewport)&&focused==b.focused&&shown==b.shown&&attached==b.attached&&enabled==b.enabled&&clickable==b.clickable&&up==b.up&&down==b.down&&y==b.y&&child==b.child&&slop==b.slop&&laneX==b.laneX&&rawVisible==b.rawVisible&&rawLocal.equals(b.rawLocal)&&rawScreen.equals(b.rawScreen)&&inWindow.equals(b.inWindow);}
        String diag(){return "rawVisible="+rawVisible+" rawLocal="+rawLocal.toShortString()+" screenBeforeClip="+rawScreen.toShortString()+" afterWindow="+inWindow.toShortString()+" laneX="+laneX+" target="+box.toShortString()+" localOnScreen="+visible.toShortString()+" window="+window.toShortString()+" scrollArea="+viewport.toShortString()+" ime="+(ime==null?"none":ime.toShortString())+" focus="+focused+" shown="+shown+" attached="+attached+" up="+up+" down="+down+" y="+y+" child="+child+" slop="+slop;}
    }
    private static Rect visiblePart(View v){Rect r=new Rect();if(!v.getLocalVisibleRect(r))return new Rect();int[] p=new int[2];v.getLocationOnScreen(p);r.offset(p[0],p[1]);return r;}
    private static Rect safeArea(Rect src,Rect window,Rect ime){Rect r=new Rect(src);if(!r.intersect(window))return new Rect();if(ime!=null&&Rect.intersects(ime,r))r.bottom=Math.min(r.bottom,ime.top);return r.isEmpty()?new Rect():r;}
    // Use only padding proven on the current, app-owned draft body. Do not infer a safe gesture from a screenshot or a fixed edge coordinate.
    private static int insetLane(Rect viewport,Rect decorBounds,int bodyLeft,int bodyRight,int padLeft,int padRight,int edgeLeft,int edgeRight,int reserve,List<Rect> occupied){
        if(viewport==null||decorBounds==null||viewport.isEmpty()||!decorBounds.contains(viewport)||reserve<1||bodyRight<=bodyLeft)return -1;
        int safeL=Math.max(viewport.left+1,decorBounds.left+Math.max(reserve,edgeLeft)+1),safeR=Math.min(viewport.right-1,decorBounds.right-Math.max(reserve,edgeRight)-1);
        int[] lo={Math.max(safeL,bodyLeft+1),Math.max(safeL,bodyRight-padRight+1)},hi={Math.min(safeR,bodyLeft+padLeft-1),Math.min(safeR,bodyRight-1)};
        for(int i=0;i<2;i++){if(hi[i]-lo[i]<2)continue;int x=lo[i]+(hi[i]-lo[i])/2;boolean clear=true;
            for(Rect rect:occupied)if(!rect.isEmpty()&&rect.bottom>viewport.top&&rect.top<viewport.bottom&&x>=rect.left&&x<rect.right){clear=false;break;}
            if(clear)return x;
        }return -1;
    }
    static void validatePaddingLane(){
        // Device coordinates observed in #791; child boxes here are explicit synthetic controls, not coordinates measured in that failed run.
        Rect viewport=new Rect(0,162,320,391),decor=new Rect(0,0,320,640);List<Rect> kids=Arrays.asList(new Rect(20,170,300,275),new Rect(20,348,300,396));
        int x=insetLane(viewport,decor,0,320,20,20,0,0,8,kids);need(x>8&&x<20,"owned left lane");
        need(insetLane(viewport,decor,0,320,20,20,24,0,8,kids)>300,"system edge excluded");
        need(insetLane(viewport,decor,0,320,20,20,24,24,8,kids)==-1,"both system edges excluded");
        need(insetLane(viewport,decor,0,320,20,20,0,0,8,Collections.singletonList(new Rect(0,170,320,200)))==-1,"foreign child blocks path");
        need(insetLane(viewport,decor,0,320,0,0,0,0,8,kids)==-1,"no padding is not a gesture lane");
    }
    private int paddedDraftLane(Frame f){
        if(f.sc==null||f.sc.getChildCount()!=1||!(f.sc.getChildAt(0) instanceof LinearLayout)||f.ime==null)return -1;
        LinearLayout body=(LinearLayout)f.sc.getChildAt(0);int[] xy=new int[2];body.getLocationOnScreen(xy);ArrayList<Rect> occupied=new ArrayList<>();
        for(int i=0;i<body.getChildCount();i++){View item=body.getChildAt(i);if(item.getVisibility()==View.VISIBLE)occupied.add(full(item));}
        WindowInsets in=f.decor.getRootWindowInsets();if(in==null)return -1;int l=in.getStableInsetLeft(),r=in.getStableInsetRight();
        if(Build.VERSION.SDK_INT>=29){android.graphics.Insets side=in.getSystemGestureInsets();l=Math.max(l,side.left);r=Math.max(r,side.right);}
        int reserve=Math.max(f.slop,Math.round(8*c.getResources().getDisplayMetrics().density));
        return insetLane(f.viewport,full(f.decor),xy[0],xy[0]+body.getWidth(),body.getPaddingLeft(),body.getPaddingRight(),l,r,reserve,occupied);
    }
    private Frame sample(View v,boolean requireIme)throws Exception {Rect k=keyboard();return ui(()->{Frame f=new Frame();Window owned=dialog!=null&&dialog.isShowing()?dialog.getWindow():main.getWindow();need(owned!=null&&owned.getDecorView()==v.getRootView(),"target left the owned window: "+step);f.decor=owned.getDecorView();f.attached=v.isAttachedToWindow();f.shown=v.isShown();f.focused=f.decor.hasWindowFocus()&&v.hasWindowFocus();f.enabled=v.isEnabled();f.clickable=v.isClickable();f.ime=k;f.box=full(v);f.window=new Rect();f.decor.getWindowVisibleDisplayFrame(f.window);if(!f.window.intersect(full(f.decor)))f.window.setEmpty();f.rawVisible=v.getLocalVisibleRect(f.rawLocal);if(f.rawVisible){int[] xy=new int[2];v.getLocationOnScreen(xy);f.rawScreen.set(f.rawLocal);f.rawScreen.offset(xy[0],xy[1]);}f.inWindow=safeArea(f.rawScreen,f.window,null);f.visible=safeArea(f.inWindow,f.window,k);f.sc=parentScroll(v);f.viewport=f.sc==null?new Rect():safeArea(visiblePart(f.sc),f.window,k);f.slop=ViewConfiguration.get(c).getScaledTouchSlop();if(f.sc!=null){f.y=f.sc.getScrollY();f.up=f.sc.canScrollVertically(-1);f.down=f.sc.canScrollVertically(1);f.child=f.sc.getChildCount()==1?f.sc.getChildAt(0).getHeight():0;}if(requireIme&&api==26&&scale==200&&"note-draft-discard".equals(step))f.laneX=paddedDraftLane(f);return f;});}
    private static void checkImeFrameComparison(){
        Frame a=new Frame(),b=new Frame();a.box=new Rect(20,342,300,390);b.box=new Rect(a.box);a.window=new Rect(0,24,320,391);b.window=new Rect(a.window);a.viewport=new Rect(0,128,320,357);b.viewport=new Rect(a.viewport);a.visible=new Rect();b.visible=new Rect();a.laneX=b.laneX=14;
        a.ime=new Rect(0,391,320,640);b.ime=new Rect(0,395,320,644);
        need(a.sameNonIme(b)&&!a.matches(b),"moving IME requires a new measurement");b.ime=new Rect(a.ime);need(a.matches(b),"stable IME comparison");b.laneX=15;need(!a.sameNonIme(b)&&!a.matches(b),"changed gesture lane must not be reused");
    }
    private String lastGeometry="none";
    private Frame steady(View v,boolean requireIme,long deadline)throws Exception {Frame prev=null;for(;;){Frame f=sample(v,requireIme);lastGeometry=f.diag();if(f.focused&&f.attached&&f.shown&&f.enabled&&f.clickable&&(!requireIme||f.ime!=null)&&!f.box.isEmpty()&&!f.window.isEmpty()&&(!f.visible.isEmpty()||!f.viewport.isEmpty())&&f.matches(prev))return f;if(SystemClock.uptimeMillis()>=deadline)throw new AssertionError("draft-font: window not stable/owned "+step+" "+lastGeometry);prev=f;SystemClock.sleep(55);}}
    // Navigation may use a *visible* hit inside a large row. Never substitute it for the full measured action or touch a keyboard.
    private static Rect hit(Frame f,boolean strict,int minimum){if(!f.focused||!f.attached||!f.shown||!f.enabled||!f.clickable||f.visible.isEmpty())return null;if(strict&&!inside(f.box,f.visible))return null;Rect r=strict?f.box:f.visible;if(r.width()<minimum||r.height()<minimum||(f.ime!=null&&Rect.intersects(r,f.ime)))return null;return new Rect(r);}
    private static int direction(Frame f,int minimum){if(f.sc==null||f.viewport.isEmpty()||f.box.width()<minimum||f.box.height()<minimum||f.viewport.height()<minimum||f.viewport.width()<minimum)return 0;if(f.box.bottom>f.viewport.bottom&&f.down)return 1;if(f.box.top<f.viewport.top&&f.up)return -1;return 0;}
    private Frame readyFrame(View v,boolean withIme,boolean strict,int[] moves)throws Exception {
        return readyFrame(v,withIme,strict,moves,Math.min(end,SystemClock.uptimeMillis()+8000));
    }
    private Frame readyFrame(View v,boolean withIme,boolean strict,int[] moves,long deadline)throws Exception {
        int minimum=Math.round(c.getResources().getDisplayMetrics().density*48f);
        while(SystemClock.uptimeMillis()<deadline){Frame f=steady(v,withIme,deadline);Rect hit=hit(f,strict,minimum);if(hit!=null)return f;
            int dir=direction(f,minimum);need(dir!=0,"no safe directional scroll: "+step+" "+f.diag());need(moves[0]<12&&f.viewport.height()*.56f>f.slop,"insufficient owned scroll span: "+step+" "+f.diag());
            // Stay clear of screen edges and the IME, entirely inside the observed ScrollView.
            float x=f.viewport.exactCenterX();if(strict&&withIme&&api==26&&scale==200&&"note-draft-discard".equals(step)){
                need(f.laneX>=0,"no verified padding lane; no gesture sent: "+f.diag());Frame rightNow=sample(v,true);
                if(!f.matches(rightNow)){
                    // On Android 8 an IME animation can move after two equal frames. Re-observe only;
                    // never use the old point, and never restart the deadline or retry a sent gesture.
                    need(f.sameNonIme(rightNow)&&f.ime!=null&&rightNow.ime!=null&&!rightNow.ime.isEmpty(),"gesture surface changed; no gesture sent: "+rightNow.diag());
                    lastGeometry=rightNow.diag();out.append("DRAFT_WAIT ime_moved_no_touch\n");SystemClock.sleep(45);continue;
                }
                x=f.laneX;out.append("DRAFT_GESTURE section=discard startX=").append(f.laneX).append(" dir=").append(dir).append(" scrollY=").append(f.y).append('\n');
            }gesture(f.viewport,dir>0,x);moves[0]++;boolean moved=false;while(SystemClock.uptimeMillis()<deadline){Frame after=sample(v,withIme);lastGeometry=after.diag();if(after.sc==f.sc&&after.focused&&((dir>0&&after.y>f.y)||(dir<0&&after.y<f.y))){moved=true;break;}SystemClock.sleep(45);}need(moved,"one physical gesture did not move in the expected direction: "+step+" before="+f.diag()+" after="+lastGeometry);
        }throw new AssertionError("draft-font: action deadline "+step+" "+lastGeometry);
    }
    private void click(View v,boolean ime)throws Exception {int[] moves={0};Frame f=readyFrame(v,ime,false,moves);Frame now=sample(v,ime);need(f.matches(now),"navigation geometry changed before tap: "+step+" "+now.diag());Rect r=hit(now,false,Math.round(c.getResources().getDisplayMetrics().density*48f));need(r!=null,"no safe navigation hit: "+step);tapRect(r);}
    private void open()throws Exception{at("open-editor");View edit=widget(false,"note-edit-"+block,Button.class);click(edit,false);dialog=until("draft dialog not shown",()->ui(()->{java.lang.ref.WeakReference<AlertDialog> ref=MainActivity.draftFontDialog;AlertDialog d=ref==null?null:ref.get();return d!=null&&d.isShowing()&&d.getWindow()!=null&&d.getWindow().getDecorView().hasWindowFocus()?d:null;}));need(ui(()->(dialog.getWindow().getAttributes().softInputMode&WindowManager.LayoutParams.SOFT_INPUT_MASK_ADJUST)==WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE),"draft dialog window did not request resize");need(ui(()->{android.content.res.Configuration cfg=main.getResources().getConfiguration();WindowManager.LayoutParams lp=dialog.getWindow().getAttributes();return !TodayScreen.roomyDraftNeeded(cfg.fontScale,cfg.screenWidthDp)||(lp.width==ViewGroup.LayoutParams.MATCH_PARENT&&lp.height==ViewGroup.LayoutParams.MATCH_PARENT);}),"compact draft window did not use available space");}
    private EditText input()throws Exception{return (EditText)widget(true,"文字内容",EditText.class);}
    private void showIme(String edit)throws Exception{EditText input=input(); // Focus is explicit; we never infer IME visibility from focus or a show() return.
        ui(()->{input.requestFocus();if(edit!=null){input.setText(edit);input.setSelection(input.length());}((InputMethodManager)c.getSystemService(Context.INPUT_METHOD_SERVICE)).showSoftInput(input,InputMethodManager.SHOW_IMPLICIT);return true;});until("real input method window not shown",this::keyboard);}
    private String measureLayout(Button b,String key,String caption,Frame frame,int min,int moves)throws Exception{
        return ui(()->{
            Rect r=full(b),ime=frame.ime;Layout l=b.getLayout();
            int width=b.getWidth()-b.getCompoundPaddingLeft()-b.getCompoundPaddingRight();
            int height=b.getHeight()-b.getCompoundPaddingTop()-b.getCompoundPaddingBottom();
            need(widgetUnsafe(key)==b&&r.equals(frame.box)&&b.hasWindowFocus()&&b.isEnabled()&&b.isClickable()
                    &&onScreen(b)&&ime!=null&&!ime.isEmpty()&&!Rect.intersects(r,ime)&&r.width()>=min&&r.height()>=min,
                    "clipped or changed owned target, state or IME overlap");
            need(b.getLayoutParams().height==ViewGroup.LayoutParams.WRAP_CONTENT&&b.getMinHeight()>=min&&caption.contentEquals(b.getText())
                    &&l!=null&&l.getLineCount()>0&&l.getHeight()<=height,"unmeasured or clipped native text layout");
            need(l.getLineStart(0)==0&&l.getLineEnd(l.getLineCount()-1)==caption.length(),"missing native layout characters");
            for(int i=0;i<l.getLineCount();i++)need(l.getEllipsisCount(i)==0&&l.getLineLeft(i)>=-1f&&l.getLineRight(i)<=width+1f
                    &&l.getLineTop(i)>=0&&l.getLineBottom(i)<=height,"ellipsized or clipped native line");
            return r.left+","+r.top+","+r.right+","+r.bottom+" ime="+ime.left+","+ime.top+","+ime.right+","+ime.bottom
                    +" min="+min+" lines="+l.getLineCount()+" chars="+caption.length()+" scrolls="+moves;
        });
    }
    private static void visibleNamed(View v,String caption,ArrayList<Button> hits){
        if(!v.isAttachedToWindow()||!v.isShown())return;
        if(v instanceof Button&&caption.contentEquals(((Button)v).getText()))hits.add((Button)v);
        if(v instanceof ViewGroup){ViewGroup g=(ViewGroup)v;for(int i=0;i<g.getChildCount();i++)visibleNamed(g.getChildAt(i),caption,hits);}
    }
    private Button modernOuter(View decor,String caption,String tag,int nativeId){
        ArrayList<Button> hits=new ArrayList<>();visibleNamed(decor,caption,hits);Button old=dialog.getButton(nativeId);
        need((old==null||!old.isShown())&&hits.size()==1&&tag.equals(hits.get(0).getTag())&&hits.get(0).isEnabled(),"expected one owned top action: "+caption);return hits.get(0);
    }
    // Only the compact Android 14 editor's fixed top action. Other buttons keep their original IME and scroll rules.
    private void tapTopCancel34(Button b)throws Exception{
        if(Build.VERSION.SDK_INT<34)throw new AssertionError("draft-font: unexpected top cancel API");
        final long deadline=Math.min(end,SystemClock.uptimeMillis()+8000);
        final AlertDialog owner=dialog;
        final Window w=ui(owner::getWindow);
        final IBinder token=ui(b::getWindowToken);
        need(w!=null&&token!=null,"missing top cancel window or token");
        int min=Math.round(c.getResources().getDisplayMetrics().density*48f),equal=0,reads=0;
        Frame anchor=null,prev=null;
        for(;;){
            need(SystemClock.uptimeMillis()<deadline,"top cancel did not settle; no touch: "+lastGeometry);
            Frame f=sample(b,false);Rect target=hit(f,true,min);lastGeometry=f.diag();
            need(target!=null&&(anchor==null||anchor.sameNonIme(f)),"top cancel target changed or clipped; no touch: "+lastGeometry);
            if(anchor==null)anchor=f;
            boolean imeAgreement=ui(()->{
                need(dialog==owner&&owner.isShowing()&&owner.getWindow()==w&&w.getDecorView()==f.decor
                        &&b.getRootView()==f.decor&&b.getWindowToken()==token&&PKG.equals(b.getContext().getPackageName()),
                        "top cancel owner changed; no touch");
                Rect display=new Rect();f.decor.getWindowVisibleDisplayFrame(display);
                need(f.decor.hasWindowFocus()&&b.hasWindowFocus()&&b.isClickable()&&onScreen(b)&&full(b).equals(target)&&display.contains(target)
                        &&modernOuter(f.decor,"取消","note-draft-cancel",AlertDialog.BUTTON_NEGATIVE)==b,
                        "top cancel identity or geometry changed; no touch");
                WindowInsets insets=f.decor.getRootWindowInsets();
                return insets!=null&&insets.isVisible(WindowInsets.Type.ime())==(f.ime!=null);
            });
            reads++;
            if(imeAgreement){equal=prev!=null&&prev.matches(f)?equal+1:1;prev=f;}
            else{equal=0;prev=null;}
            if(equal==3){
                need(SystemClock.uptimeMillis()<deadline,"top cancel deadline before input");
                tapRect(target);
                out.append("DRAFT_OUTER_HIT top ").append(target.toShortString()).append(" ime=").append(f.ime==null?"none":f.ime.toShortString())
                   .append(" reads=").append(reads).append(" input=down_up\n");
                return;
            }
            SystemClock.sleep(Math.min(55,Math.max(0,deadline-SystemClock.uptimeMillis())));
        }
    }
    private void outerCancel()throws Exception{
        at("editor-cancel");
        if((api>=34||(api==26&&main.getResources().getConfiguration().screenWidthDp>0&&main.getResources().getConfiguration().screenWidthDp<=360))&&TodayScreen.roomyDraftNeeded(main.getResources().getConfiguration().fontScale,main.getResources().getConfiguration().screenWidthDp)){
            Button b=ui(()->{need(dialog.isShowing()&&dialog.getWindow()!=null,"draft closed before cancel");View decor=dialog.getWindow().getDecorView();need(decor.hasWindowFocus(),"draft no longer owns input");modernOuter(decor,"保存","note-draft-commit",AlertDialog.BUTTON_POSITIVE);return modernOuter(decor,"取消","note-draft-cancel",AlertDialog.BUTTON_NEGATIVE);});
            if(Build.VERSION.SDK_INT>=34)tapTopCancel34(b);
            else{
                int[] moves={0};Frame stable=readyFrame(b,false,true,moves),now=sample(b,false);int min=Math.round(c.getResources().getDisplayMetrics().density*48f);Rect hit=hit(now,true,min);
                need(stable.matches(now)&&hit!=null,"top cancel not fully reachable before tap: "+now.diag());out.append("DRAFT_OUTER_HIT top ").append(hit.toShortString()).append(" ime=").append(now.ime==null?"none":now.ime.toShortString()).append('\n');tapRect(hit);
            }
        }else{Button b=ui(()->dialog.getButton(AlertDialog.BUTTON_NEGATIVE));need(b!=null&&ui(()->"取消".contentEquals(b.getText())),"unexpected outer cancel");click(b,false);}
        until("native dialog did not close",()->ui(()->!dialog.isShowing()?Boolean.TRUE:null));
    }
    private void measuredTap(String key,String caption)throws Exception{
        at(key);
        long deadline=Math.min(end,SystemClock.uptimeMillis()+8000);
        int min=Math.round(c.getResources().getDisplayMetrics().density*48f);int[] moves={0};
        Button b=(Button)widget(true,key,Button.class);
        Frame original=readyFrame(b,true,true,moves,deadline),candidate=original;
        for(;;){
            need(SystemClock.uptimeMillis()<deadline,"measured tap deadline before layout: "+key+" "+lastGeometry);
            String data=measureLayout(b,key,caption,candidate,min,moves[0]);
            Frame now=sample(b,true);lastGeometry=now.diag();
            need(original.sameNonIme(now)&&now.ime!=null&&!now.ime.isEmpty()&&hit(now,true,min)!=null,
                    "owned target or usable area changed; no touch: "+key+" "+lastGeometry);
            need(SystemClock.uptimeMillis()<deadline,"measured tap deadline before input: "+key+" "+lastGeometry);
            if(candidate.matches(now)){
                out.append("FONT_GEOMETRY ").append(key).append(" enabled=true rect=").append(data).append('\n');
                tapRect(now.box);return;
            }
            // Only a non-occluding keyboard change is still eligible. Observe again with the original deadline;
            // do not scroll again, reuse an old hit, hide the IME or retry any part of a sent touch.
            out.append("DRAFT_WAIT tap_ime_moved_no_touch ").append(candidate.ime.toShortString()).append(" -> ").append(now.ime.toShortString()).append('\n');
            candidate=now;SystemClock.sleep(Math.min(55,Math.max(0,deadline-SystemClock.uptimeMillis())));
        }
    }
    private void confirm(String title,boolean yes,String positive)throws Exception{String id=yes?"android:id/button1":"android:id/button2",label=yes?positive:"取消";until("exact confirmation unavailable",()->{AccessibilityNodeInfo root=ins.getUiAutomation().getRootInActiveWindow();if(root==null)return null;try{if(!PKG.contentEquals(String.valueOf(root.getPackageName())))return null;List<AccessibilityNodeInfo> titleNodes=root.findAccessibilityNodeInfosByText(title),buttons=root.findAccessibilityNodeInfosByViewId(id);try{int matches=0;for(AccessibilityNodeInfo n:titleNodes)if(n.isVisibleToUser()&&title.contentEquals(String.valueOf(n.getText())))matches++;if(matches==0)return null;need(matches==1&&buttons.size()==1,"ambiguous confirmation");AccessibilityNodeInfo b=buttons.get(0);need(PKG.contentEquals(String.valueOf(b.getPackageName()))&&b.isVisibleToUser()&&b.isEnabled()&&label.contentEquals(String.valueOf(b.getText()))&&b.performAction(AccessibilityNodeInfo.ACTION_CLICK),"confirmation action refused");return Boolean.TRUE;}finally{for(AccessibilityNodeInfo n:titleNodes)n.recycle();for(AccessibilityNodeInfo n:buttons)n.recycle();}}finally{root.recycle();}});}
    private byte[] state()throws Exception{try(AppDatabase v=AppDatabase.openSchema4(c,db)){return v.exportState();}}
    private void unchanged()throws Exception{need(Arrays.equals(before,state()),"canonical state changed");}
    private NoteDraftStore.Record draft(String expected)throws Exception{return until("draft readback mismatch",()->{NoteDraftStore.Record r=drafts.read(slot);return Objects.equals(expected,r.text)?r:null;});}
    private void statusIs(String expected)throws Exception{TextView s=(TextView)widget(true,"note-draft-status",TextView.class);until("operation did not acknowledge completion in own dialog",()->ui(()->s.isAttachedToWindow()&&expected.contentEquals(s.getText())?Boolean.TRUE:null));}
    private void textIs(String expected)throws Exception{EditText e=input();until("wrong input after action",()->ui(()->expected.contentEquals(e.getText())?Boolean.TRUE:null));}
    void run()throws Exception{
        validatePaddingLane();checkImeFrameComparison();
        api=Integer.parseInt(args.getString("expectedApi"));scale=Integer.parseInt(args.getString("fontPct"));String nonce=args.getString("fontNonce");need(nonce!=null&&nonce.matches("[0-9]+-[0-9]+-"+api+"-"+scale)&&Build.VERSION.SDK_INT==api&&(api==26||api==34)&&"ranchu".equals(Build.HARDWARE)&&PKG.equals(c.getPackageName()),"only the expected isolated emulator");db=MainActivity.draftFontDb(scale);end=SystemClock.uptimeMillis()+120000;until("applied font not observed",()->Math.abs(c.getResources().getConfiguration().fontScale*100-scale)<.5f?Boolean.TRUE:null);float f=Settings.System.getFloat(c.getContentResolver(),Settings.System.FONT_SCALE,1f),applied=c.getResources().getConfiguration().fontScale;need(Math.abs(f*100-scale)<.5f&&Math.abs(applied*100-scale)<.5f,"Android settings and applied font disagree");out.append("FONT_SCOPE api=").append(api).append(" pct=").append(scale).append(" nonce=").append(nonce).append(" settings=").append(f).append(" applied=").append(applied).append(" package=").append(PKG).append(" hardware=ranchu\n");
        long id=7100+scale;note="font-note-"+scale;block="font-text-"+scale;slot=new NoteDraftStore.Slot(id,note,block);drafts=new NoteDraftStore(c.getFilesDir().toPath().resolve("note-drafts"));need(drafts.read(slot).token.isEmpty(),"existing draft fixture preserved");Path path=c.getDatabasePath(db).toPath();Files.createDirectories(path.getParent());try(DirectoryStream<Path> side=Files.newDirectoryStream(path.getParent(),db+"-*")){need(!side.iterator().hasNext(),"existing sidecars preserved");}Files.createFile(path);try(AppDatabase v=AppDatabase.openSchema4(c,db)){v.addCategory(1,"字号");v.addActivity(id,1,0,"草稿测试");v.createNote(note,id,title);v.saveNote(note,Collections.singletonList(NoteDocument.Block.text(block,BASE,false)));before=v.exportState();}
        AccessibilityServiceInfo svc=ins.getUiAutomation().getServiceInfo();int flags=svc.flags;svc.flags=flags|AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS|AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS;ins.getUiAutomation().setServiceInfo(svc);MainActivity.isolatedDraftFontScale=scale;
        try{main=(MainActivity)ins.startActivitySync(new Intent(c,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));need(ui(()->Math.abs(main.getResources().getConfiguration().fontScale*100-scale)<.5f),"real window font differs");at("workbench-activity");click(widget(false,"activity-"+id,Button.class),false);at("activity-notes");click(widget(false,"笔记",Button.class),false);at("note-identity");TextView owner=(TextView)widget(false,"note-current",TextView.class);need(ui(()->owner.getText().toString().startsWith(title+" · ")),"long synthetic title identity");TextView selected=(TextView)widget(false,"note-selected-id",TextView.class);need(ui(()->note.contentEquals(selected.getText())),"wrong note ID");open();textIs(BASE);showIme(null);need(!ui(()->((Button)widgetUnsafe("note-draft-recover")).isEnabled())&&!ui(()->((Button)widgetUnsafe("note-draft-discard")).isEnabled()),"absent draft not disabled");unchanged();pass("runtime_font_real_ime_and_owned_long_title");
            showIme(DRAFT);measuredTap("note-draft-save","存草稿");statusIs("草稿已保存，正文未修改。");NoteDraftStore.Record saved=draft(DRAFT);need(!saved.token.isEmpty(),"no saved draft");unchanged();outerCancel();unchanged();need(saved.token.equals(draft(DRAFT).token),"cancel changed draft");open();textIs(BASE);pass("save_only_draft_cancel_and_reopen_no_auto_restore");
            showIme(UNSAVED);measuredTap("note-draft-recover","恢复草稿");confirm("恢复草稿？",false,"恢复");textIs(UNSAVED);need(saved.token.equals(draft(DRAFT).token),"recover cancel changed draft");unchanged();showIme(null);measuredTap("note-draft-recover","恢复草稿");confirm("恢复草稿？",true,"恢复");statusIs("已恢复到输入框；点击保存才会修改正文。");textIs(DRAFT);need(saved.token.equals(draft(DRAFT).token),"recover wrote draft");unchanged();pass("recover_cancel_and_confirm_change_input_only");
            showIme(null);measuredTap("note-draft-discard","丢弃草稿");confirm("丢弃本机草稿？",false,"丢弃");need(saved.token.equals(draft(DRAFT).token),"discard cancel changed draft");textIs(DRAFT);unchanged();showIme(null);measuredTap("note-draft-discard","丢弃草稿");confirm("丢弃本机草稿？",true,"丢弃");statusIs("草稿已丢弃，正文和当前输入未修改。");NoteDraftStore.Record cleared=draft(null);need(!saved.token.equals(cleared.token)&&!cleared.token.isEmpty(),"no distinct cleared draft token");textIs(DRAFT);unchanged();pass("discard_cancel_then_confirm_only_own_draft");
            outerCancel();open();textIs(BASE);need(!ui(()->((Button)widgetUnsafe("note-draft-recover")).isEnabled())&&!ui(()->((Button)widgetUnsafe("note-draft-discard")).isEnabled()),"cleared slot not disabled");outerCancel();unchanged();need(cleared.token.equals(draft(null).token),"reopen changed token");pass("canonical_body_and_tombstone_survive_editor_reopen");
        }catch(Exception|AssertionError ex){out.append("DRAFT_FIRST_FAILURE step=").append(step).append(" remainingMs=").append(Math.max(0,end-SystemClock.uptimeMillis())).append(" ").append(lastGeometry).append('\n');throw ex;
        }finally{try{if(main!=null){ins.runOnMainSync(()->{if(dialog!=null&&dialog.isShowing())dialog.dismiss();main.finish();});ins.waitForIdleSync();}}finally{MainActivity.isolatedDraftFontScale=0;MainActivity.draftFontDialog=null;svc.flags=flags;ins.getUiAutomation().setServiceInfo(svc);}}
    }
    private View widgetUnsafe(String tag){ArrayList<View> hits=new ArrayList<>();scan(dialog.getWindow().getDecorView(),tag,Button.class,hits);need(hits.size()==1,"ambiguous button");return hits.get(0);}
}

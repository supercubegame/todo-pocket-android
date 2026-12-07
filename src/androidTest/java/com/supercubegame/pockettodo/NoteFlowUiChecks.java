package com.supercubegame.pockettodo;

import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.graphics.Rect;
import android.os.*;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructStat;
import android.view.*;
import android.widget.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;

/** Real owned activity -> note rename and share UI. Explicit V12DeviceTest phase, no standalone Instrumentation. */
final class NoteFlowUiChecks implements AutoCloseable {
    static final String PKG="com.supercubegame.pockettodo.v12.preview", RUNNER="com.supercubegame.pockettodo.V12DeviceTest";
    final Instrumentation ins;final Context c;final StringBuilder log;final Path file;final long deadline;
    MainActivity app;private StructStat initial;private boolean hook,launchRequested;private NoteFlowFixture.Image original,current;
    static void need(boolean b,String s){NoteFlowFixture.need(b,s);}
    NoteFlowUiChecks(Instrumentation i,StringBuilder log){this.ins=i;this.log=log;this.c=i.getTargetContext();file=c.getDatabasePath(NoteFlowFixture.DB).toPath();deadline=SystemClock.uptimeMillis()+100000;}
    <T>T ui(Callable<T> f)throws Exception{FutureTask<T> task=new FutureTask<>(f);ins.runOnMainSync(task);try{return task.get();}catch(ExecutionException e){if(e.getCause() instanceof Error)throw(Error)e.getCause();if(e.getCause() instanceof Exception)throw(Exception)e.getCause();throw e;}}
    <T>T waitFor(String label,Callable<T> probe)throws Exception{long until=Math.min(deadline,SystemClock.uptimeMillis()+9000);do{T v=probe.call();if(v!=null)return v;SystemClock.sleep(35);}while(SystemClock.uptimeMillis()<until);throw new AssertionError("note-owner-ui: not observed: "+label);}
    private boolean ready(){return app!=null&&!app.isDestroyed()&&!app.isFinishing()&&app.getWindow().getDecorView().hasWindowFocus()&&app.shortcutTestScreen()!=null&&app.shortcutTestScreen().workAvailable();}
    void waitFocused()throws Exception{waitFor("original idle activity focus",()->ui(()->ready()?true:null));}
    private void walk(View v,String key,boolean desc,String expected,boolean action,List<View> into){
        if(v.isAttachedToWindow()&&v.isShown()&&v.isEnabled()&&(desc?key.contentEquals(String.valueOf(v.getContentDescription())):v instanceof Button&&key.contentEquals(((TextView)v).getText()))&&(expected==null||v instanceof TextView&&expected.contentEquals(((TextView)v).getText()))&&(!action||v.isClickable()))into.add(v);
        if(v instanceof ViewGroup){ViewGroup g=(ViewGroup)v;for(int k=0;k<g.getChildCount();k++)walk(g.getChildAt(k),key,desc,expected,action,into);}
    }
    private void widget(String key,boolean desc,String expected,boolean action)throws Exception{
        waitFor((action?"click ":"read ")+key+(expected==null?"":" = "+expected),()->ui(()->{
            if(!ready())return null;List<View> found=new ArrayList<>();walk(app.getWindow().getDecorView(),key,desc,expected,action,found);need(found.size()<=1,"ambiguous activity control: "+key);if(found.isEmpty())return null;
            View v=found.get(0);int w=v.getWidth(),h=v.getHeight();if(w<=0||h<=0)return null;
            Rect visible=new Rect();if(!v.getLocalVisibleRect(visible)||!visible.contains(w/2,h/2)){v.requestRectangleOnScreen(new Rect(0,0,w,h),true);return null;}
            if(action)need(v.performClick(),"control refused: "+key);return true;
        }));
    }
    void clickDesc(String key)throws Exception{widget(key,true,null,true);}void clickText(String key)throws Exception{widget(key,false,null,true);}void waitDescText(String key,String value)throws Exception{widget(key,true,value,false);}
    private void findAttached(View v,String key,boolean desc,String expected,List<View> out){
        if(v.isAttachedToWindow()&&v.isEnabled()&&(desc?key.contentEquals(String.valueOf(v.getContentDescription())):v instanceof TextView&&key.contentEquals(((TextView)v).getText()))&&(expected==null||v instanceof TextView&&expected.contentEquals(((TextView)v).getText())))out.add(v);
        if(v instanceof ViewGroup){ViewGroup g=(ViewGroup)v;for(int k=0;k<g.getChildCount();k++)findAttached(g.getChildAt(k),key,desc,expected,out);}
    }
    private View attached(String key,boolean desc,String expected){List<View> found=new ArrayList<>();findAttached(app.getWindow().getDecorView(),key,desc,expected,found);need(found.size()<=1,"ambiguous attached control: "+key);return found.isEmpty()?null:found.get(0);}
    private boolean centeredVisible(View v){if(v==null||!v.isAttachedToWindow()||!v.isShown()||v.getWidth()<=0||v.getHeight()<=0)return false;Rect r=new Rect();return v.getLocalVisibleRect(r)&&r.contains(v.getWidth()/2,v.getHeight()/2);}
    private boolean requestReveal(View v){if(v==null)return false;if(centeredVisible(v))return true;int w=v.getWidth(),h=v.getHeight();if(w<=0||h<=0)return false;v.requestRectangleOnScreen(new Rect(0,0,w,h),true);return false;}
    /** Main-thread View path for controls inside the app ScrollView. A miss is
     * observation-only; waitFor owns the bounded timeout and never asserts early. */
    void revealDesc(String key,String expected)throws Exception{waitFor("reveal "+key,()->ui(()->{if(!ready())return null;View v=attached(key,true,expected);return v!=null&&requestReveal(v)?Boolean.TRUE:null;}));}
    void revealText(String text)throws Exception{waitFor("reveal text "+text,()->ui(()->{if(!ready())return null;View v=attached(text,false,text);return v!=null&&requestReveal(v)?Boolean.TRUE:null;}));}
    View captureDescView(String key,String expected)throws Exception{return waitFor("capture "+key,()->ui(()->{if(!ready())return null;View v=attached(key,true,expected);return v!=null&&centeredVisible(v)?v:null;}));}
    void waitReplaced(View old,String key,String expected)throws Exception{waitFor("new attached "+key,()->ui(()->{if(!ready()||old==null||old.isAttachedToWindow())return null;View fresh=attached(key,true,expected);return fresh!=null&&fresh!=old&&fresh.getParent()!=null&&requestReveal(fresh)?Boolean.TRUE:null;}));}
    void step(String label){log.append("NOTE_OWNER_NATIVE ").append(label).append(" PASS\n");}
    void assertOnlyRename()throws Exception{waitFocused();NoteFlowFixture.Image actual=NoteFlowFixture.read(file);need(original.expectedRename().same(actual),"a stored cell other than the target title and single revision changed, or the expected write was absent");current=actual;}
    void assertCurrentSnapshot()throws Exception{waitFocused();need(current!=null&&current.same(NoteFlowFixture.read(file)),"supposedly read-only navigation/cancel changed stored rows");}
    void assertOriginalSnapshot()throws Exception{waitFocused();need(original!=null&&original.same(NoteFlowFixture.read(file)),"early same-title save changed a stored row");}
    static boolean free(){return !MainActivity.isolatedShortcutTest&&!MainActivity.isolatedRestoreUndoTest&&!MainActivity.isolatedScheduleBookTest&&!MainActivity.isolatedNoteDeleteTest&&!MainActivity.isolatedNoteThumbnailTest&&MainActivity.isolatedDraftFontScale==0&&!MainActivity.isolatedCategoryImpactTest&&!MainActivity.isolatedActivitySearchTest&&!MainActivity.isolatedActivityTemplateTest&&!MainActivity.isolatedStartupTest&&!MainActivity.isolatedActivationTest;}
    private void runCase(Bundle args)throws Exception{
        int api=Build.VERSION.SDK_INT;String nonce=args.getString("noteNonce");
        need((api==26||api==34)&&String.valueOf(api).equals(args.getString("expectedApi"))&&PKG.equals(c.getPackageName())&&"ranchu".equals(Build.HARDWARE),"disposable preview emulator only");
        need((PKG+".test").equals(ins.getComponentName().getPackageName())&&RUNNER.equals(ins.getComponentName().getClassName()),"wrong instrumentation component");
        need(nonce!=null&&nonce.matches("[0-9a-f]{40}-[1-9][0-9]*-[1-9][0-9]*-"+api),"new source/run/attempt/API nonce required");
        need(free(),"another fixture route already owns the process");
        log.append("NOTE_OWNER_SCOPE api=").append(api).append(" nonce=").append(nonce).append(" package=").append(PKG).append(" hardware=ranchu\n");
        NoteFlowFixture.reserve(file);initial=Os.lstat(file.toString());need(OsConstants.S_ISREG(initial.st_mode)&&initial.st_uid==android.os.Process.myUid(),"new file ownership");
        NoteFlowFixture.seed(c);original=NoteFlowFixture.read(file);original.fixture();current=original;step("owned_schema4_five_notes_ten_blocks");
        MainActivity.isolatedActivityTemplateTest=true;hook=true;launchRequested=true;
        app=(MainActivity)ins.startActivitySync(new Intent(c,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        waitFocused();need(ui(()->Files.isSameFile(file,Paths.get(app.shortcutTestScreen().db.getReadableDatabase().getPath()))),"display DB differs from seeded and independently read DB");
        EarlySameTitleUiScenario.run(this);NoteRenameUiScenario.run(this);NoteShareUiScenario.run(this);
    }
    static void run(Instrumentation i,Bundle args,StringBuilder log)throws Exception{
        try(NoteFlowUiChecks t=new NoteFlowUiChecks(i,log)){t.runCase(args);}
        log.append("NOTE_OWNER_NATIVE owned_worker_closed_fixture_retained PASS\n");
    }
    @Override public void close()throws Exception{
        try{
            if(app!=null){TodayScreen s=ui(()->app.shortcutTestScreen());ui(()->{if(!app.isFinishing()&&!app.isDestroyed())app.finish();return true;});ins.waitForIdleSync();need(s!=null&&s.awaitShortcutClose(),"workbench did not close; DB stays in place");}
            else need(!launchRequested,"partial launch, fixture preserved in place");
            if(initial!=null){StructStat now=Os.lstat(file.toString());need(OsConstants.S_ISREG(now.st_mode)&&now.st_dev==initial.st_dev&&now.st_ino==initial.st_ino&&now.st_uid==initial.st_uid,"database file replaced; preserving it in place");
                Path kept=NoteFlowFixture.retain(file);need(Files.isRegularFile(kept,LinkOption.NOFOLLOW_LINKS)&&!Files.exists(file,LinkOption.NOFOLLOW_LINKS),"fixed template path not freed");}
        }finally{if(hook)MainActivity.isolatedActivityTemplateTest=false;}
    }
}

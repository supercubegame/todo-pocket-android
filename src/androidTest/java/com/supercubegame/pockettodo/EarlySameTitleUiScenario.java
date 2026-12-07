package com.supercubegame.pockettodo;

import android.view.accessibility.AccessibilityNodeInfo;
import android.view.View;
import android.graphics.Rect;
import android.os.SystemClock;
import android.view.MotionEvent;
import java.util.ArrayList;
import java.util.List;

/**
 * Independent unchanged-title save scenario. Ordinary app controls are located
 * with NoteFlowUiChecks' main-thread View helpers; only picker/dialog windows use
 * fresh Accessibility roots.
 */
final class EarlySameTitleUiScenario {
    private static final String PKG="com.supercubegame.pockettodo.v12.preview";
    private static final String OLD="同名笔记", SECOND="sibling-72-b";
    private static void need(boolean ok,String why){if(!ok)throw new AssertionError("early same-title: "+why);}
    private interface RootAction<T>{T run(AccessibilityNodeInfo root)throws Exception;}
    private interface NodeAction<T>{T run(AccessibilityNodeInfo node)throws Exception;}

    /** Dialog/picker only: each attempt obtains and recycles a fresh root. */
    private static <T>T freshRoot(NoteFlowUiChecks t,String why,RootAction<T> action)throws Exception{
        return t.waitFor(why,()->{
            AccessibilityNodeInfo root=t.ins.getUiAutomation().getRootInActiveWindow();if(root==null)return null;
            try{return PKG.equals(String.valueOf(root.getPackageName()))?action.run(root):null;}finally{root.recycle();}
        });
    }
    private static AccessibilityNodeInfo exactText(AccessibilityNodeInfo root,String text){
        List<AccessibilityNodeInfo> all=root.findAccessibilityNodeInfosByText(text);AccessibilityNodeInfo result=null;
        try{for(AccessibilityNodeInfo n:all)if(n.isVisibleToUser()&&n.isEnabled()&&PKG.equals(String.valueOf(n.getPackageName()))&&text.equals(String.valueOf(n.getText()))){need(result==null,"ambiguous exact text "+text);result=n;}return result==null?null:AccessibilityNodeInfo.obtain(result);}
        finally{for(AccessibilityNodeInfo n:all)n.recycle();}
    }
    private static boolean windowTitle(AccessibilityNodeInfo root,String title){
        AccessibilityNodeInfo n=exactText(root,title);if(n==null)return false;
        try{return n.getWindowId()==root.getWindowId();}finally{n.recycle();}
    }
    private static final class Obs {
        String window="unknown",dialog="unknown",row="unknown",action="none"; int exact=-1;
        public String toString(){return "window="+window+" dialog="+dialog+" exact="+exact+" row="+row+" action="+action;}
    }
    private static boolean owned(AccessibilityNodeInfo n,int w){return n.getWindowId()==w&&PKG.equals(String.valueOf(n.getPackageName()))&&n.isVisibleToUser()&&n.isEnabled();}
    private static boolean kind(AccessibilityNodeInfo n,String suffix){return String.valueOf(n.getClassName()).endsWith(suffix);}
    private static Rect bounds(AccessibilityNodeInfo n){Rect b=new Rect();n.getBoundsInScreen(b);return b;}
    // Every entry is an individually acquired handle. The final entry must be the
    // nearest ListView; the click owner must be *below* it, inside the target row.
    private static final class Target implements AutoCloseable {
        final List<AccessibilityNodeInfo> path=new ArrayList<>(); final List<Rect> boxes=new ArrayList<>(); int click=-1;
        boolean same(Target o){return o!=null&&click==o.click&&path.equals(o.path)&&boxes.equals(o.boxes);}
        public void close(){for(AccessibilityNodeInfo n:path)n.recycle();}
    }
    private static Target locate(AccessibilityNodeInfo root,String text,Obs s){
        s.dialog="unknown";s.row="unknown";s.exact=-1;
        s.window=root==null?"absent":PKG.equals(String.valueOf(root.getPackageName()))?"app":"foreign";
        if(!s.window.equals("app"))return null;
        s.dialog=windowTitle(root,"选择笔记")?"yes":"no";if(!s.dialog.equals("yes"))return null;
        List<AccessibilityNodeInfo> all=root.findAccessibilityNodeInfosByText(text);
        Target t=new Target();boolean keep=false;
        try{
            AccessibilityNodeInfo label=null;s.exact=0;
            for(AccessibilityNodeInfo n:all){
                if(!PKG.equals(String.valueOf(n.getPackageName()))||!n.isVisibleToUser()||!n.isEnabled()||!text.equals(String.valueOf(n.getText())))continue;
                s.exact++;label=n;
            }
            if(s.exact==0){s.row="absent";return null;}
            need(s.exact==1,"ambiguous exact picker label");
            AccessibilityNodeInfo node=AccessibilityNodeInfo.obtain(label);
            while(node!=null){
                if(t.path.contains(node)){node.recycle();throw new AssertionError("picker parent cycle");}
                t.path.add(node);t.boxes.add(bounds(node));
                if(!owned(node,root.getWindowId())){s.row="foreign_or_inactive";return null;}
                int i=t.path.size()-1;
                if(kind(node,"ListView")){
                    if(i==0){s.row="list_is_label";return null;}
                    Rect b=t.boxes.get(0);int x=b.centerX(),y=b.centerY();
                    if(b.width()<=0||b.height()<=0||!t.boxes.get(i).contains(x,y)||!t.boxes.get(i-1).contains(x,y)
                            ||(t.click>=0&&!t.boxes.get(t.click).contains(x,y))){s.row="clipped";return null;}
                    s.row=t.click<0?"touch":"click";keep=true;return t;
                }
                if(kind(node,"DecorView"))break;
                if(t.click<0&&node.isClickable())t.click=i;
                node=node.getParent();
            }
            s.row="outside_list";return null;
        }finally{for(AccessibilityNodeInfo n:all)n.recycle();if(!keep)t.close();}
    }
    // Bit 1: exact node visited; bit 2: an overlapping visible branch or incomplete
    // tree. Android node handles compare by underlying node identity, not Java ==.
    private static int hitMask(AccessibilityNodeInfo n,AccessibilityNodeInfo exact,int x,int y){
        int mask=n.equals(exact)?1:0;
        for(int i=0;i<n.getChildCount();i++){
            AccessibilityNodeInfo child=n.getChild(i);if(child==null)return mask|2;
            try{mask|=hitMask(child,exact,x,y);}finally{child.recycle();}
        }
        if((mask&1)==0&&n.isVisibleToUser()&&bounds(n).contains(x,y))mask|=2;
        return mask;
    }
    private static void clickPickerText(NoteFlowUiChecks t,String text)throws Exception{
        Obs s=new Obs();try{
            t.waitFor("picker item "+text,()->{
                AccessibilityNodeInfo first=t.ins.getUiAutomation().getRootInActiveWindow();
                try(Target seen=locate(first,text,s)){
                    if(seen==null)return null; // Poll observations only, never repeat input.
                    AccessibilityNodeInfo fresh=t.ins.getUiAutomation().getRootInActiveWindow();
                    try{
                        if(fresh==null||!first.equals(fresh)||first.getWindowId()!=fresh.getWindowId()){
                            s.window="changed";throw new AssertionError("picker window changed before input");
                        }
                        try(Target target=locate(fresh,text,s)){
                            need(seen.same(target),"picker row or layout changed before input");
                            Rect b=target.boxes.get(0);int x=b.centerX(),y=b.centerY();
                            need(hitMask(fresh,target.path.get(0),x,y)==1,"picker label missing from fresh tree or covered");
                            if(target.click>=0){
                                s.action="click";need(target.path.get(target.click).performAction(AccessibilityNodeInfo.ACTION_CLICK),"picker row refused click");
                            }else{
                                long down=SystemClock.uptimeMillis();
                                MotionEvent press=MotionEvent.obtain(down,down,MotionEvent.ACTION_DOWN,x,y,0);
                                try{press.setSource(android.view.InputDevice.SOURCE_TOUCHSCREEN);s.action="down";
                                    need(t.ins.getUiAutomation().injectInputEvent(press,true),"picker down refused");}finally{press.recycle();}
                                MotionEvent release=MotionEvent.obtain(down,SystemClock.uptimeMillis(),MotionEvent.ACTION_UP,x,y,0);
                                try{release.setSource(android.view.InputDevice.SOURCE_TOUCHSCREEN);s.action="up";
                                    need(t.ins.getUiAutomation().injectInputEvent(release,true),"picker up refused");}finally{release.recycle();}
                            }
                            return Boolean.TRUE;
                        }
                    }finally{if(fresh!=null)fresh.recycle();}
                }finally{if(first!=null)first.recycle();}
            });
        }catch(AssertionError failure){throw new AssertionError(failure.getMessage()+" ["+s+"]",failure);}
    }
    private static void editorIdentity(NoteFlowUiChecks t,String id,int index)throws Exception{
        t.revealDesc("note-selected-id",id);t.revealDesc("note-current",OLD+" · "+index+" / 2");
    }
    private static void secondEditor(NoteFlowUiChecks t)throws Exception{
        editorIdentity(t,SECOND,2);t.revealDesc("note-text-pub2","兄弟第二篇普通正文");t.revealDesc("note-text-private2","私有正文2");
    }
    private static <T>T dialogControl(NoteFlowUiChecks t,int window,String key,boolean field,NodeAction<T> action)throws Exception{
        return freshRoot(t,"rename control "+key,root->{if((window!=-1&&root.getWindowId()!=window)||!windowTitle(root,"笔记改名"))return null;List<AccessibilityNodeInfo> all=root.findAccessibilityNodeInfosByText(key);AccessibilityNodeInfo hit=null;try{for(AccessibilityNodeInfo n:all){if(root.getWindowId()!=n.getWindowId()||!n.isVisibleToUser()||!n.isEnabled()||!PKG.equals(String.valueOf(n.getPackageName()))||!key.equals(String.valueOf(field?n.getContentDescription():n.getText())))continue;if(!(field?"android.widget.EditText":"android.widget.Button").equals(String.valueOf(n.getClassName())))continue;need(hit==null,"ambiguous dialog control "+key);hit=n;}return hit==null?null:action.run(hit);}finally{for(AccessibilityNodeInfo n:all)n.recycle();}});
    }
    private static int openRename(NoteFlowUiChecks t)throws Exception{return dialogControl(t,-1,"note-rename-title",true,n->{need(OLD.equals(String.valueOf(n.getText())),"old title not shown");return n.getWindowId();});}
    private static void saveOnce(NoteFlowUiChecks t,int window)throws Exception{dialogControl(t,window,"note-rename-title",true,n->{need(OLD.equals(String.valueOf(n.getText())),"title changed before save");return Boolean.TRUE;});dialogControl(t,window,"保存标题",false,n->{need(n.isVisibleToUser()&&n.isEnabled()&&n.isClickable(),"positive save not real visible control");need(n.performAction(AccessibilityNodeInfo.ACTION_CLICK),"positive save refused");return Boolean.TRUE;});}
    private static void detailEvidence(NoteFlowUiChecks t)throws Exception{
        t.revealDesc("note-title-sibling-72","1. "+OLD);t.waitDescText("note-title-sibling-72","1. "+OLD);
        t.revealDesc("note-activity-72","兄弟公开正文");
        t.revealDesc("note-down-sibling-72","下移");
        t.revealDesc("note-title-"+SECOND,"2. "+OLD);t.waitDescText("note-title-"+SECOND,"2. "+OLD);
        t.revealDesc("note-summary-"+SECOND,"兄弟第二篇普通正文");
        t.revealDesc("note-up-"+SECOND,"上移");
    }
    static void run(NoteFlowUiChecks t)throws Exception{
        t.clickDesc("activity-72");
        t.revealDesc("note-count-72","笔记 · 2 篇");t.waitDescText("note-count-72","笔记 · 2 篇");
        t.revealText("笔记");t.clickText("笔记");
        editorIdentity(t,"sibling-72",1);
        t.clickText("切换笔记");clickPickerText(t,"2. "+OLD);secondEditor(t);
        t.clickText("返回活动");detailEvidence(t);

        t.revealDesc("note-title-"+SECOND,"2. "+OLD);View oldHeading=t.captureDescView("note-title-"+SECOND,"2. "+OLD);
        t.clickDesc("note-title-"+SECOND);int window=openRename(t);saveOnce(t,window);
        t.waitReplaced(oldHeading,"note-title-"+SECOND,"2. "+OLD);detailEvidence(t);t.assertOriginalSnapshot();t.step("early_same_title_save_original");

        // Re-find the actual entry button after the new detail render, then verify
        // the selected target/body and return through the same production path.
        t.revealText("笔记");t.clickText("笔记");t.clickText("切换笔记");clickPickerText(t,"2. "+OLD);secondEditor(t);t.clickText("返回活动");detailEvidence(t);t.clickText("返回分类");t.waitFocused();
    }
}

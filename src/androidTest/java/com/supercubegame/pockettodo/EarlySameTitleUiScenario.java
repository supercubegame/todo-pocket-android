package com.supercubegame.pockettodo;

import android.view.accessibility.AccessibilityNodeInfo;
import android.view.View;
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
        try{for(AccessibilityNodeInfo n:all)if(n.isVisibleToUser()&&n.isEnabled()&&PKG.equals(String.valueOf(n.getPackageName()))&&text.equals(String.valueOf(n.getText()))){need(result==null,"ambiguous exact text "+text);result=AccessibilityNodeInfo.obtain(n);}return result;}
        finally{for(AccessibilityNodeInfo n:all)n.recycle();}
    }
    private static boolean windowTitle(AccessibilityNodeInfo root,String title){
        AccessibilityNodeInfo n=exactText(root,title);if(n==null)return false;
        try{return n.getWindowId()==root.getWindowId();}finally{n.recycle();}
    }
    private static boolean pickerRow(AccessibilityNodeInfo n,int window){
        String type=String.valueOf(n.getClassName());
        return n.getWindowId()==window&&PKG.equals(String.valueOf(n.getPackageName()))&&n.isVisibleToUser()
            &&n.isEnabled()&&n.isClickable()&&!type.endsWith("ListView")&&!type.endsWith("DecorView");
    }
    private static void clickPickerText(NoteFlowUiChecks t,String text)throws Exception{
        freshRoot(t,"picker item "+text,root->{
            if(!windowTitle(root,"选择笔记"))return null;
            AccessibilityNodeInfo exact=exactText(root,text);if(exact==null)return null;
            try{
                if(exact.getWindowId()!=root.getWindowId())return null;
                AccessibilityNodeInfo row=pickerRow(exact,root.getWindowId())?AccessibilityNodeInfo.obtain(exact):exact.getParent();
                if(row==null)return null;
                try{if(!pickerRow(row,root.getWindowId()))return null;
                    need(row.performAction(AccessibilityNodeInfo.ACTION_CLICK),"picker row refused "+text);return Boolean.TRUE;
                }finally{row.recycle();}
            }finally{exact.recycle();}
        });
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

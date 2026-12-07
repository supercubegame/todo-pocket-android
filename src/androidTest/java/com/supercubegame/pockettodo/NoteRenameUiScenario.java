package com.supercubegame.pockettodo;

import android.os.Bundle;
import android.view.accessibility.AccessibilityNodeInfo;
import java.util.List;

/**
 * Native rename scenario only. The parent V12 runner owns the fixture, lifecycle,
 * SQLite snapshots, deadline and cleanup; this class owns no database or runner.
 * Dialog controls are found from the app's application window, not Activity decor.
 */
final class NoteRenameUiScenario {
    private static final String PKG="com.supercubegame.pockettodo.v12.preview";

    private static void need(boolean value,String label){if(!value)throw new AssertionError(label);}

    private interface Inspect<T>{T see(AccessibilityNodeInfo root)throws Exception;}
    /** Only the active app-owned dialog. Re-fetch fresh nodes on each observation. */
    private static <T>T withDialog(NoteFlowUiChecks t,int window,String why,Inspect<T> operation)throws Exception{
        return t.waitFor(why,()->{
            AccessibilityNodeInfo root=t.ins.getUiAutomation().getRootInActiveWindow();if(root==null)return null;
            try{
                if(!PKG.equals(String.valueOf(root.getPackageName()))||(window!=-1&&window!=root.getWindowId()))return null;
                int titles=0;List<AccessibilityNodeInfo> heads=root.findAccessibilityNodeInfosByText("笔记改名");
                try{for(AccessibilityNodeInfo n:heads)if(n.isVisibleToUser()&&"笔记改名".equals(String.valueOf(n.getText())))titles++;}
                finally{for(AccessibilityNodeInfo n:heads)n.recycle();}
                need(titles<=1,"ambiguous rename dialog");return titles==1?operation.see(root):null;
            }finally{root.recycle();}
        });
    }
    private interface NodeAction<T>{T doIt(AccessibilityNodeInfo n)throws Exception;}
    private static <T>T control(AccessibilityNodeInfo root,String key,boolean field,NodeAction<T> use)throws Exception{
        List<AccessibilityNodeInfo> nodes=root.findAccessibilityNodeInfosByText(key);AccessibilityNodeInfo hit=null;
        try{
            for(AccessibilityNodeInfo n:nodes){
                if(root.getWindowId()!=n.getWindowId()||!PKG.equals(String.valueOf(n.getPackageName()))||!n.isVisibleToUser()||!n.isEnabled())continue;
                if(!key.equals(String.valueOf(field?n.getContentDescription():n.getText())))continue;
                if(!(field?"android.widget.EditText":"android.widget.Button").equals(String.valueOf(n.getClassName())))continue;
                need(hit==null,"ambiguous rename control "+key);hit=n;
            }
            return hit==null?null:use.doIt(hit);
        }finally{for(AccessibilityNodeInfo n:nodes)n.recycle();}
    }
    private static int edit(NoteFlowUiChecks t,String before,String after)throws Exception{
        int window=withDialog(t,-1,"rename opens with expected value",root->control(root,"note-rename-title",true,n->before.equals(String.valueOf(n.getText()))?root.getWindowId():null));
        withDialog(t,window,"set rename value once",root->control(root,"note-rename-title",true,n->{Bundle a=new Bundle();a.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,after);need(n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,a),"owned edit refused");return true;}));
        withDialog(t,window,"new text is visible in original dialog",root->control(root,"note-rename-title",true,n->after.equals(String.valueOf(n.getText()))?true:null));
        return window;
    }
    private static void dialogClick(NoteFlowUiChecks t,int window,String text)throws Exception{
        withDialog(t,window,"rename action "+text,root->control(root,text,false,n->{need(n.isClickable()&&n.performAction(AccessibilityNodeInfo.ACTION_CLICK),"owned rename action refused");return true;}));t.waitFocused();
    }

    static void run(NoteFlowUiChecks t)throws Exception{
        // Start on the actual activity list.
        t.clickDesc("activity-72");
        t.waitDescText("note-title-sibling-72","1. 同名笔记");
        t.clickDesc("note-title-sibling-72");
        int first=edit(t,"同名笔记","改名后的标题");
        dialogClick(t,first,"保存标题");
        t.waitDescText("note-title-sibling-72","1. 改名后的标题");
        t.assertOnlyRename();
        t.step("rename_only_target_one_revision");

        // A second real title click opens a fresh dialog. Cancellation must leave
        // the saved title and all independently snapshotted rows unchanged.
        t.clickDesc("note-title-sibling-72");
        int second=edit(t,"改名后的标题","取消后的错误标题");
        dialogClick(t,second,"取消");
        t.waitDescText("note-title-sibling-72","1. 改名后的标题");
        t.waitFocused();
        t.assertCurrentSnapshot();
        t.step("rename_cancel_no_write");

        t.clickText("返回分类");
        t.clickDesc("activity-71");
        t.waitDescText("note-title-ordinary-71","1. 同名笔记");
        t.assertCurrentSnapshot();
        t.step("same_title_sibling_still_visible");
        // Deliberately stop in activity 71 detail for the next parent scenario.
    }
}

package com.supercubegame.pockettodo;

import android.app.AlertDialog;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ListView;
import android.widget.TextView;
import java.lang.reflect.Field;
import java.util.List;

/**
 * Real-source UI scenario for the future share-note acceptance phase.
 *
 * The owner supplies the already-running activity-71 detail and all bounded
 * UI/snapshot helpers. This file deliberately does not seed data, launch an
 * instrumentation runner, or invoke a system picker/recipient.
 */
public final class NoteShareUiScenario {
    private static final String ORDINARY="ordinary-71";
    private static final String ACTIVE="active-71";
    private static final String ARCHIVED="archived-71";
    private static final String FIELD="f-active";
    private static final String ARCHIVED_FIELD="f-archived";
    private static final String ORDINARY_BODY="普通公开正文";
    private static final String ACTIVE_BODY="字段公开正文";
    private static final String ARCHIVED_BODY="归档公开正文";
    private static final String MARKDOWN_TITLE="Markdown图片包预览";
    private static final String SELECT_TITLE="勾选内容（私有项已排除）";
    private static final String CANCEL="取消";

    private NoteShareUiScenario(){}

    static void run(NoteFlowUiChecks t) throws Exception {
        // The owner starts on the real activity-71 detail; no activity or database
        // is created here. All navigation uses the source's visible labels/IDs.
        ordinarySelectCancel(t);
        ordinaryExactMarkdownCancel(t);
        fieldListBack(t);
        fieldExactMarkdownCancel(t);
        archivedRefused(t);
    }

    private static void ordinarySelectCancel(NoteFlowUiChecks t)throws Exception {
        openOrdinaryEditor(t);
        t.clickDesc("分享此笔记");
        AlertDialog dialog=waitDialog(t,SELECT_TITLE);
        Selection selection=waitSelection(t,dialog,ORDINARY_BODY);
        require(selection.count==1,"ordinary selection adapter count");
        require(selection.rowText.equals("1. 文字："+ORDINARY_BODY),"ordinary selection row text");
        require(!selection.checked,"ordinary selection starts unchecked");
        clickOwnedButton(t,dialog,CANCEL);
        waitDismissed(t,dialog,"ordinary selection cancel");
        t.waitFocused();
        t.assertCurrentSnapshot();
        t.step("ordinary_select_cancel_no_write");
    }

    private static void ordinaryExactMarkdownCancel(NoteFlowUiChecks t)throws Exception {
        // The prior cancel left the same real editor visible; reopen only through
        // its current note-share control.
        t.clickDesc("分享此笔记");
        AlertDialog dialog=waitDialog(t,SELECT_TITLE);
        Selection selection=waitSelection(t,dialog,ORDINARY_BODY);
        clickOwnedRow(t,selection);
        waitChecked(t,selection,true,"ordinary row checked");
        clickOwnedButton(t,dialog,"生成预览");
        AlertDialog preview=waitDialog(t,MARKDOWN_TITLE);
        Preview markdown=waitExactMarkdown(t,preview,ORDINARY_BODY);
        require(!markdown.contains(ACTIVE_BODY),"ordinary preview contains field body");
        require(!markdown.contains(ARCHIVED_BODY),"ordinary preview contains archived body");
        require(!markdown.contains("兄弟公开正文"),"ordinary preview contains sibling body");
        clickOwnedButton(t,preview,CANCEL);
        waitDismissed(t,preview,"ordinary preview cancel");
        t.waitFocused();
        t.assertCurrentSnapshot();
        t.step("ordinary_exact_markdown_cancel");
    }

    private static void fieldListBack(NoteFlowUiChecks t)throws Exception {
        // Leave the ordinary editor, enter the field list, return, then enter it
        // again. The selector is the field-list row, not the activity detail row.
        t.clickText("返回活动");
        t.waitFocused();
        t.clickDesc("activity-fields-71");
        t.waitFocused();
        t.waitFor("active field-list row",()->t.ui(()->findDesc(t.app.getWindow().getDecorView(),"field-notes-"+FIELD)));
        t.clickDesc("field-notes-"+FIELD);
        t.waitFocused();
        t.waitFor("field notes page",()->t.ui(()->findDesc(t.app.getWindow().getDecorView(),"field-notes-page")));
        t.clickDesc("field-notes-back");
        t.waitFocused();
        t.waitFor("field list returned",()->t.ui(()->findDesc(t.app.getWindow().getDecorView(),"field-notes-"+FIELD)));
        t.clickDesc("field-back");
        t.waitFocused();
        t.waitFor("activity detail returned",()->t.ui(()->findDesc(t.app.getWindow().getDecorView(),"activity-fields-71")));
        t.assertCurrentSnapshot();
        t.step("field_list_back_no_write");
    }

    private static void fieldExactMarkdownCancel(NoteFlowUiChecks t)throws Exception {
        t.clickDesc("activity-fields-71");
        t.waitFocused();
        t.waitFor("active field-list row",()->t.ui(()->findDesc(t.app.getWindow().getDecorView(),"field-notes-"+FIELD)));
        t.clickDesc("field-notes-"+FIELD);
        t.waitFocused();
        fieldHeading(t,"当前字段");
        t.clickDesc("field-note-"+ACTIVE);
        t.waitFocused();
        t.waitDescText("note-selected-id",ACTIVE);
        t.waitDescText("note-current","同名笔记 · 2 / 3");
        t.clickDesc("分享此笔记");
        AlertDialog dialog=waitDialog(t,SELECT_TITLE);
        Selection selection=waitSelection(t,dialog,ACTIVE_BODY);
        clickOwnedRow(t,selection);
        waitChecked(t,selection,true,"field row checked");
        clickOwnedButton(t,dialog,"生成预览");
        AlertDialog preview=waitDialog(t,MARKDOWN_TITLE);
        Preview markdown=waitExactMarkdown(t,preview,ACTIVE_BODY);
        require(!markdown.contains(ORDINARY_BODY),"field preview contains ordinary body");
        require(!markdown.contains(ARCHIVED_BODY),"field preview contains archived body");
        require(!markdown.contains("兄弟公开正文"),"field preview contains sibling body");
        clickOwnedButton(t,preview,CANCEL);
        waitDismissed(t,preview,"field preview cancel");
        t.waitFocused();
        t.assertCurrentSnapshot();
        t.step("field_exact_markdown_cancel");
    }

    private static void archivedRefused(NoteFlowUiChecks t)throws Exception {
        // Current screen is the active field editor. Return through the field
        // note page and field list, then select the archived field's note.
        t.clickText("返回活动");
        t.waitFocused();
        t.clickDesc("field-notes-back");
        t.waitFocused();
        t.waitFor("field list for archived field",()->t.ui(()->findDesc(t.app.getWindow().getDecorView(),"field-notes-"+ARCHIVED_FIELD)));
        t.clickDesc("field-notes-"+ARCHIVED_FIELD);
        t.waitFocused();
        fieldHeading(t,"归档字段 · 历史只读");
        t.clickDesc("field-note-"+ARCHIVED);
        t.waitFocused();
        t.waitDescText("note-selected-id",ARCHIVED);
        t.waitDescText("note-current","同名笔记 · 3 / 3");
        t.clickDesc("分享此笔记");
        t.waitDescText("v12-status","笔记已变更或字段关联已失效，请重新选择");
        waitNoDialog(t,SELECT_TITLE);
        t.assertCurrentSnapshot();
        t.step("archived_link_refused_no_write");
    }

    private static void fieldHeading(NoteFlowUiChecks t,String title)throws Exception{
        t.waitFor("owned field notes heading "+title,()->t.ui(()->{View root=findDesc(t.app.getWindow().getDecorView(),"field-notes-page");return root!=null&&root.isAttachedToWindow()&&root.isShown()&&hasExactText(root,title)?true:null;}));
    }

    private static void openOrdinaryEditor(NoteFlowUiChecks t)throws Exception {
        t.clickText("笔记");
        t.waitFocused();
        t.waitDescText("note-selected-id",ORDINARY);
        t.waitDescText("note-current","同名笔记 · 1 / 3");
    }

    private static AlertDialog waitDialog(NoteFlowUiChecks t,String title)throws Exception {
        return t.waitFor("dialog "+title,()->t.ui(()->{
            List<?> dialogs=shareDialogs(t.app);
            for(int n=dialogs.size()-1;n>=0;n--){
                Object value=dialogs.get(n);
                if(value instanceof AlertDialog){
                    AlertDialog dialog=(AlertDialog)value;
                    if(dialog.isShowing()&&dialog.getWindow().getDecorView().hasWindowFocus()&&hasExactText(dialog.getWindow().getDecorView(),title))return dialog;
                }
            }
            return null;
        }));
    }

    private static void waitNoDialog(NoteFlowUiChecks t,String title)throws Exception {
        t.waitFor("no dialog "+title,()->t.ui(()->{
            List<?> dialogs=shareDialogs(t.app);
            for(Object value:dialogs)if(value instanceof AlertDialog){
                AlertDialog dialog=(AlertDialog)value;
                if(dialog.isShowing())return null;
            }
            return Boolean.TRUE;
        }));
    }

    private static Selection waitSelection(NoteFlowUiChecks t,AlertDialog dialog,String body)throws Exception {
        return t.waitFor("selection row "+body,()->t.ui(()->{
            if(!dialog.isShowing()||dialog.getListView()==null)return null;
            ListView list=dialog.getListView();
            int count=list.getAdapter()==null?-1:list.getAdapter().getCount();
            if(count!=1||list.getChildCount()<1)return null;
            String rowText=null;
            for(int n=0;n<list.getChildCount();n++){
                rowText=firstText(list.getChildAt(n));
                if(rowText!=null)break;
            }
            if(rowText==null||!rowText.equals("1. 文字："+body))return null;
            return new Selection(dialog,list,0,count,rowText,list.isItemChecked(0));
        }));
    }

    private static void clickOwnedRow(NoteFlowUiChecks t,Selection selection)throws Exception {
        t.ui(()->{
            require(selection.dialog.isShowing()&&selection.dialog.getWindow().getDecorView().hasWindowFocus(),"selection dialog owns row");
            require(selection.list.isShown()&&selection.list.isEnabled(),"selection ListView visible");
            View row=selection.list.getChildAt(0);
            require(row!=null&&row.isShown()&&row.isEnabled(),"selection row visible");
            int pos=selection.position;
            require(!selection.checked && !selection.list.isItemChecked(pos)&&selection.list.getFirstVisiblePosition()==pos,"choose once from an initially clear owned row");
            require(selection.list.performItemClick(row,pos,selection.list.getAdapter().getItemId(pos)),"original row click refused");
            return true; // waitChecked verifies observed postcondition; no second click.
        });
    }

    private static void waitChecked(NoteFlowUiChecks t,Selection selection,boolean expected,String label)throws Exception {
        t.waitFor(label,()->t.ui(()->{
            if(!selection.dialog.isShowing())return null;
            return selection.list.isItemChecked(selection.position)==expected?Boolean.TRUE:null;
        }));
    }

    private static void clickOwnedButton(NoteFlowUiChecks t,AlertDialog dialog,String text)throws Exception {
        t.ui(()->{
            require(dialog.isShowing()&&dialog.getWindow().getDecorView().hasWindowFocus(),"owned dialog is showing and focused");
            Button button=null;
            if(CANCEL.equals(text))button=dialog.getButton(AlertDialog.BUTTON_NEGATIVE);
            else if("生成预览".equals(text))button=dialog.getButton(AlertDialog.BUTTON_POSITIVE);
            else throw new AssertionError("unexpected dialog button "+text);
            require(button!=null&&button.isShown()&&button.isEnabled(),"owned dialog button visible");
            require(button.getText().toString().equals(text),"owned dialog button text");
            require(button.performClick(),"owned dialog button click");
            return null;
        });
    }

    private static void waitDismissed(NoteFlowUiChecks t,AlertDialog dialog,String label)throws Exception {
        t.waitFor(label,()->t.ui(()->dialog.isShowing()?null:Boolean.TRUE));
    }

    private static Preview waitExactMarkdown(NoteFlowUiChecks t,AlertDialog dialog,String body)throws Exception {
        final String expected="# Pocket Todo\n\n"+body+"\n\n";
        return t.waitFor("exact Markdown "+body,()->t.ui(()->{
            if(!dialog.isShowing())return null;
            int exact=0;String found=null;
            if(hasExactText(dialog.getWindow().getDecorView(),MARKDOWN_TITLE)==false)return null;
            StringBuilder all=new StringBuilder();collectText(dialog.getWindow().getDecorView(),all);
            if(all.indexOf(ORDINARY_BODY)>=0&& !ORDINARY_BODY.equals(body))return null;
            if(all.indexOf(ACTIVE_BODY)>=0&& !ACTIVE_BODY.equals(body))return null;
            if(all.indexOf(ARCHIVED_BODY)>=0&& !ARCHIVED_BODY.equals(body))return null;
            if(all.indexOf("兄弟公开正文")>=0||all.indexOf("私有正文")>=0)return null;
            for(TextView text:findTexts(dialog.getWindow().getDecorView())){
                String value=String.valueOf(text.getText());
                if(value.startsWith("# Pocket Todo")){exact++;found=value;}
            }
            if(exact!=1||!expected.equals(found))return null;
            return new Preview(found);
        }));
    }

    private static List<?> shareDialogs(MainActivity app)throws Exception {
        Field field=MainActivity.class.getDeclaredField("shareDialogs");
        field.setAccessible(true);
        return (List<?>)field.get(app);
    }

    private static View findDesc(View root,String desc){
        if(desc.equals(String.valueOf(root.getContentDescription())))return root;
        if(root instanceof ViewGroup){ViewGroup group=(ViewGroup)root;for(int n=0;n<group.getChildCount();n++){View found=findDesc(group.getChildAt(n),desc);if(found!=null)return found;}}
        return null;
    }

    private static boolean hasExactText(View root,String expected){
        if(root instanceof TextView&&expected.equals(String.valueOf(((TextView)root).getText())))return true;
        if(root instanceof ViewGroup){ViewGroup group=(ViewGroup)root;for(int n=0;n<group.getChildCount();n++)if(hasExactText(group.getChildAt(n),expected))return true;}
        return false;
    }

    private static String firstText(View root){
        if(root instanceof TextView)return String.valueOf(((TextView)root).getText());
        if(root instanceof ViewGroup){ViewGroup group=(ViewGroup)root;for(int n=0;n<group.getChildCount();n++){String found=firstText(group.getChildAt(n));if(found!=null)return found;}}
        return null;
    }

    private static void collectText(View root,StringBuilder out){
        if(root instanceof TextView)out.append(String.valueOf(((TextView)root).getText())).append('\n');
        if(root instanceof ViewGroup){ViewGroup group=(ViewGroup)root;for(int n=0;n<group.getChildCount();n++)collectText(group.getChildAt(n),out);}
    }

    private static List<TextView> findTexts(View root){
        java.util.ArrayList<TextView> result=new java.util.ArrayList<>();collectTexts(root,result);return result;
    }
    private static void collectTexts(View root,List<TextView> out){
        if(root instanceof TextView)out.add((TextView)root);
        if(root instanceof ViewGroup){ViewGroup group=(ViewGroup)root;for(int n=0;n<group.getChildCount();n++)collectTexts(group.getChildAt(n),out);}
    }

    private static void require(boolean value,String message){if(!value)throw new AssertionError(message);}

    private static final class Selection {
        final AlertDialog dialog;final ListView list;final int position,count;final String rowText;final boolean checked;
        Selection(AlertDialog dialog,ListView list,int position,int count,String rowText,boolean checked){this.dialog=dialog;this.list=list;this.position=position;this.count=count;this.rowText=rowText;this.checked=checked;}
    }
    private static final class Preview {
        final String markdown;
        Preview(String markdown){this.markdown=markdown;}
        boolean contains(String value){return markdown.contains(value);}
    }
}

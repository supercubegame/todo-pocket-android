package com.supercubegame.pockettodo;

import android.app.Instrumentation;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.Build;
import android.os.Bundle;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Task 66 acceptance only. Opt-in runner; not product/UI code.
 *
 * Every case opens the real Task66SavedViewRepository against a disposable
 * task66-*.db metadata file and the real Task71Store against a separate
 * task71-*.db business file. No metadata-table DDL or query is substituted here:
 * save/list/open/remove/undo/query are all repository API calls.
 */
public final class Task66SavedViewRepositoryInstrumentation extends Instrumentation {
    private final LinkedHashMap<String,String> firstErrors=new LinkedHashMap<>();
    private final StringBuilder stream=new StringBuilder();
    private int checks;
    private String sourceHead,sourceTree,run,attempt,fixture;
    private int expectedApi;

    private interface Action { void run() throws Exception; }

    private void need(boolean value,String label) {
        if(!value)throw new AssertionError(label);
        checks++;stream.append("PASS ").append(label).append('\n');
    }

    private void caseRun(String name,Action action) {
        try { action.run(); stream.append("CASE PASS ").append(name).append('\n'); }
        catch(Throwable error) {
            firstErrors.putIfAbsent(name,error.toString());
            stream.append("CASE FAIL ").append(name).append(' ').append(error).append('\n');
        }
    }

    @Override public void onCreate(Bundle args) {
        super.onCreate(args);
        try { bind(args); runCases(getTargetContext()); }
        catch(Throwable error) {
            firstErrors.putIfAbsent("runner",error.toString());
            stream.append("RUNNER FAIL ").append(error).append('\n');
        }
        emit();start();
    }

    private String required(Bundle args,String key) {
        String value=args==null?null:args.getString(key);
        if(value==null||value.length()==0)throw new AssertionError("missing argument "+key);
        return value;
    }

    private void bind(Bundle args) {
        sourceHead=required(args,"task66SourceHead");
        sourceTree=required(args,"task66SourceTree");
        run=required(args,"task66Run");
        attempt=required(args,"task66Attempt");
        fixture=required(args,"task66Fixture");
        expectedApi=Integer.parseInt(required(args,"task66Api"));
        need(Build.VERSION.SDK_INT==expectedApi,"runtime API matches bound API");
    }

    private void runCases(Context context) {
        caseRun("initial_save_list_open_and_query",()->initialSaveListOpenQuery(context));
        caseRun("close_reopen_metadata_and_business",()->closeReopenBoth(context));
        caseRun("partial_then_full_settlement",()->partialThenFullSettlement(context));
        caseRun("stable_id_rename_old_name_reuse_and_archive",()->renameReuseArchive(context));
        caseRun("new_match_and_non_outstanding",()->newMatchAndNonOutstanding(context));
        caseRun("remove_undo_business_rows_unchanged_and_removed_reopens",()->removeUndo(context));
        stream.append("PROCESS_KILL NOT_RUN: this invocation does not force-stop or relaunch an Android process\n");
        stream.append("ACTUAL_UI NOT_RUN: repository/data contract only; no UI exercised\n");
    }

    private String businessName(String suffix) { return "task71-66-"+suffix+"-"+Build.VERSION.SDK_INT+".db"; }
    private String metadataName(String suffix) { return "task66-"+suffix+"-"+Build.VERSION.SDK_INT+".db"; }

    private Fixture openFixture(Context context,String suffix) {
        String businessName=businessName(suffix),metadataName=metadataName(suffix);
        context.deleteDatabase(businessName);context.deleteDatabase(metadataName);
        Task71Store business=Task71Store.openCandidate(context,businessName);
        Task66SavedViewRepository metadata=Task66SavedViewRepository.openCandidate(context,metadataName);
        seedBusiness(business.getWritableDatabase());
        return new Fixture(context,businessName,metadataName,business,metadata);
    }

    private static final class Fixture implements AutoCloseable {
        final Context context; final String businessName,metadataName;
        Task71Store business; Task66SavedViewRepository metadata;
        Fixture(Context context,String businessName,String metadataName,Task71Store business,Task66SavedViewRepository metadata){
            this.context=context;this.businessName=businessName;this.metadataName=metadataName;this.business=business;this.metadata=metadata;
        }
        void closeBoth(){metadata.close();business.close();}
        void reopenBoth(){business=Task71Store.openCandidate(context,businessName);metadata=Task66SavedViewRepository.openCandidate(context,metadataName);}
        @Override public void close(){try{metadata.close();}finally{business.close();context.deleteDatabase(businessName);context.deleteDatabase(metadataName);}}
    }

    private void initialSaveListOpenQuery(Context context)throws Exception {
        try(Fixture f=openFixture(context,"initial")) {
            f.metadata.save(1,10,true);
            List<Task66SavedViewRepository.SavedView> listed=f.metadata.list();
            need(listed.size()==1&&listed.get(0).viewId==1&&listed.get(0).categoryId==10&&listed.get(0).outstandingOnly,"real save/list stable metadata");
            Task66SavedViewRepository.SavedView opened=f.metadata.open(1);
            need(opened.viewId==1&&opened.categoryId==10&&opened.outstandingOnly,"real open uses stable view ID");
            List<Task66SavedViewRepository.Match> matches=f.metadata.query(f.business.getReadableDatabase(),1);
            assertMatches(matches,new long[]{100,101},new long[]{500,300},"initial real repository query");
            need(f.metadata.list().size()==1,"query does not remove metadata");
        }
    }

    private void closeReopenBoth(Context context)throws Exception {
        Fixture f=openFixture(context,"reopen");
        try {
            f.metadata.save(1,10,true);
            byte[] before=businessSnapshot(f.business.getReadableDatabase());
            f.closeBoth();
            f.reopenBoth();
            need(f.metadata.open(1).categoryId==10&&f.metadata.open(1).outstandingOnly,"metadata close/reopen retains ID and flag");
            assertMatches(f.metadata.query(f.business.getReadableDatabase(),1),new long[]{100,101},new long[]{500,300},"business close/reopen retains query");
            need(Arrays.equals(before,businessSnapshot(f.business.getReadableDatabase())),"business close/reopen retains exact rows");
        } finally {f.close();}
    }

    private void partialThenFullSettlement(Context context)throws Exception {
        try(Fixture f=openFixture(context,"settlement")) {
            f.metadata.save(1,10,true);
            receipt(f.business,"partial-40",100,"plan-100-a",40);
            List<Task66SavedViewRepository.Match> partial=f.metadata.query(f.business.getReadableDatabase(),1);
            assertMatches(partial,new long[]{100,101},new long[]{460,300},"partial receipt keeps activity match and updates live total");
            Task71Store.Balance balance=findBalance(f.business.balances(),"plan-100-a");
            checkPlanBalance(balance,300,40,260);
            receipt(f.business,"rest-260",100,"plan-100-a",260);
            checkPlanBalance(findBalance(f.business.balances(),"plan-100-a"),300,300,0);
            checkPlanBalance(findBalance(f.business.balances(),"plan-100-b"),200,0,200);
            receipt(f.business,"full-200",100,"plan-100-b",200);
            List<Task66SavedViewRepository.Match> settled=f.metadata.query(f.business.getReadableDatabase(),1);
            assertMatches(settled,new long[]{101},new long[]{300},"full settlement removes only fully settled activity");
            balance=findBalance(f.business.balances(),"plan-100-b");
            checkPlanBalance(balance,200,200,0);
        }
    }

    private void renameReuseArchive(Context context)throws Exception {
        try(Fixture f=openFixture(context,"rename")) {
            f.metadata.save(1,10,true);
            SQLiteDatabase d=f.business.getWritableDatabase();
            d.execSQL("UPDATE categories SET name=? WHERE id=?",new Object[]{"Renamed target",10});
            d.execSQL("UPDATE categories SET name=? WHERE id=?",new Object[]{"Saved rebates",20});
            List<Task66SavedViewRepository.Match> renamed=f.metadata.query(d,1);
            assertMatches(renamed,new long[]{100,101},new long[]{500,300},"rename follows category ID, not name");
            need("Renamed target".equals(renamed.get(0).categoryName),"renamed category display follows ID");
            d.execSQL("INSERT INTO activities VALUES(?,?,?,?,?)",new Object[]{103,10,null,"archived target",1});
            batch(d,"batch-plan-103");
            d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-103",103,"2028-01-05","PLANNED",500,"archived","batch-plan-103",0});
            need(f.metadata.query(d,1).size()==2,"archived activity excluded despite pending plan");
            long oldNameOnly=queryByWrongName(d,"Saved rebates");
            need(oldNameOnly==1,"wrong name selector would target different category");
            need(f.metadata.query(d,1).get(0).categoryId==10,"real repository never uses category name key");
        }
    }

    private void newMatchAndNonOutstanding(Context context)throws Exception {
        try(Fixture f=openFixture(context,"newmatch")) {
            f.metadata.save(1,10,true);f.metadata.save(2,10,false);
            receipt(f.business,"partial-newmatch",100,"plan-100-a",100);
            List<Task66SavedViewRepository.Match> outstanding=f.metadata.query(f.business.getReadableDatabase(),1);
            assertMatches(outstanding,new long[]{100,101},new long[]{400,300},"outstanding query remains live after receipt");
            SQLiteDatabase d=f.business.getWritableDatabase();
            d.execSQL("INSERT INTO activities VALUES(?,?,?,?,?)",new Object[]{104,10,null,"new matching activity",0});
            batch(d,"batch-plan-104");
            d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-104",104,"2028-01-06","PLANNED",600,"new","batch-plan-104",0});
            List<Task66SavedViewRepository.Match> later=f.metadata.query(d,1);
            assertMatches(later,new long[]{100,101,104},new long[]{400,300,600},"new matching activity appears on live query");
            List<Task66SavedViewRepository.Match> all=f.metadata.query(d,2);
            assertMatches(all,new long[]{100,101,104},new long[]{400,300,600},"non-outstanding view includes active settled or pending rows");
        }
    }

    private void removeUndo(Context context)throws Exception {
        try(Fixture f=openFixture(context,"removeundo")) {
            f.metadata.save(1,10,true);
            byte[] before=businessSnapshot(f.business.getReadableDatabase());
            need(f.metadata.remove(1),"real remove returns true");
            need(f.metadata.list().isEmpty(),"removed view hidden from list");
            boolean openedRemoved=false;try{f.metadata.open(1);}catch(IllegalArgumentException expected){openedRemoved=true;}
            need(openedRemoved,"removed view cannot open");
            need(Arrays.equals(before,businessSnapshot(f.business.getReadableDatabase())),"remove leaves exact target-only business rows");
            f.metadata.close();f.business.close();f.reopenBoth();
            need(f.metadata.list().isEmpty(),"removed state survives metadata reopen");
            need(Arrays.equals(before,businessSnapshot(f.business.getReadableDatabase())),"removed reopen leaves business rows exact");
            need(f.metadata.undo(1),"real undo returns true");
            need(f.metadata.open(1).categoryId==10,"undo restores stable category ID");
            assertMatches(f.metadata.query(f.business.getReadableDatabase(),1),new long[]{100,101},new long[]{500,300},"undo restores live query");
            need(Arrays.equals(before,businessSnapshot(f.business.getReadableDatabase())),"undo leaves exact target-only business rows");
            f.metadata.close();f.business.close();f.reopenBoth();
            need(f.metadata.open(1).categoryId==10&&f.metadata.list().size()==1,"restored state survives both reopen");
        }
    }

    private static void seedBusiness(SQLiteDatabase d) {
        d.execSQL("INSERT INTO categories VALUES(?,?,?)",new Object[]{10,"Saved rebates",0});
        d.execSQL("INSERT INTO categories VALUES(?,?,?)",new Object[]{20,"Other",1});
        d.execSQL("INSERT INTO activities VALUES(?,?,?,?,?)",new Object[]{100,10,null,"two plans",0});
        d.execSQL("INSERT INTO activities VALUES(?,?,?,?,?)",new Object[]{101,10,null,"second activity",0});
        d.execSQL("INSERT INTO activities VALUES(?,?,?,?,?)",new Object[]{200,20,null,"other category",0});
        batch(d,"batch-plan-100-a");d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-100-a",100,"2028-01-01","PLANNED",300,"plan a","batch-plan-100-a",0});
        batch(d,"batch-plan-100-b");d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-100-b",100,"2028-01-02","PLANNED",200,"plan b","batch-plan-100-b",0});
        batch(d,"batch-plan-101");d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-101",101,"2028-01-03","PLANNED",300,"plan 101","batch-plan-101",0});
        batch(d,"batch-plan-200");d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-200",200,"2028-01-04","PLANNED",400,"other","batch-plan-200",0});
    }

    private static void batch(SQLiteDatabase d,String id) { d.execSQL("INSERT INTO batches VALUES(?,?,?,?)",new Object[]{id,new byte[]{111,114,97,99,108,101},0,0}); }

    private static void receipt(Task71Store business,String event,long owner,String plan,long cents) {
        Ledger.Entry income=new Ledger.Entry("income-"+event,owner,LocalDate.of(2028,2,1),Ledger.Kind.INCOME,cents,"receipt-"+event);
        if(!business.recordReceipt(new Task71Store.Receipt(event,"batch-income-"+event,plan,income,cents)))throw new AssertionError("receipt did not commit "+event);
    }

    private void checkPlanBalance(Task71Store.Balance b,long planned,long received,long pending) {
        stream.append("TASK66_BALANCE plan=").append(b.plannedLedgerId).append(" planned=").append(b.plannedCents)
            .append(" received=").append(b.receivedCents).append(" expired=").append(b.expiredCents)
            .append(" pending=").append(b.pendingCents).append('\n');
        need(b.plannedCents==planned && b.receivedCents==received && b.expiredCents==0 && b.pendingCents==pending,
                "exact settlement balance for "+b.plannedLedgerId);
    }

    private static Task71Store.Balance findBalance(List<Task71Store.Balance> balances,String id) {
        for(Task71Store.Balance b:balances)if(id.equals(b.plannedLedgerId))return b;
        throw new AssertionError("missing balance "+id);
    }

    private static long queryByWrongName(SQLiteDatabase d,String oldName) {
        String sql="SELECT count(*) FROM activities a JOIN categories c ON c.id=a.category_id WHERE c.name=? AND a.archived=0 AND EXISTS (SELECT 1 FROM rebate_balances r WHERE r.owner_activity_id=a.id AND r.pending_cents>0)";
        try(Cursor c=d.rawQuery(sql,new String[]{oldName})){if(!c.moveToFirst())throw new AssertionError("missing wrong-name count");return c.getLong(0);}
    }

    /**
     * Test-only measured output for the unified file-backed receipt.  The
     * dispatcher includes this stream verbatim, so the host report can inspect
     * actual IDs/totals rather than trusting only CASE PASS markers.
     */
    private void assertMatches(List<Task66SavedViewRepository.Match> actual,long[] ids,long[] pending,String label) {
        StringBuilder measured=new StringBuilder("TASK66_MEASURE label=")
            .append(label.replace(' ','_').replace(",", "")).append(" count=").append(actual.size()).append(" rows=");
        for(int i=0;i<actual.size();i++) {
            if(i>0)measured.append(',');
            Task66SavedViewRepository.Match row=actual.get(i);
            measured.append(row.activityId).append(':').append(row.pendingCents);
        }
        stream.append(measured).append('\n');
        if(actual.size()!=ids.length)throw new AssertionError(label+" count="+actual.size());
        Set<Long> unique=new HashSet<>();
        for(int i=0;i<ids.length;i++) {
            Task66SavedViewRepository.Match m=actual.get(i);
            if(m.activityId!=ids[i]||m.pendingCents!=pending[i])throw new AssertionError(label+" row="+i);
            unique.add(m.activityId);
        }
        if(unique.size()!=actual.size())throw new AssertionError(label+" duplicate activity");
    }

    private static byte[] businessSnapshot(SQLiteDatabase d) {
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        for(String table:new String[]{"revision","categories","activities","batches","ledger","rebate_allocations"}) {
            try(Cursor c=d.rawQuery("SELECT * FROM "+table+" ORDER BY rowid",null)) {
                field(out, 84, table.getBytes(StandardCharsets.UTF_8));
                while(c.moveToNext()) {
                    out.write(82);
                    for(int i=0;i<c.getColumnCount();i++)writeCell(out,c,i);
                }
            }
        }
        return out.toByteArray();
    }

    private static void field(ByteArrayOutputStream out,int type,byte[] b) {
        out.write(type); int n=b.length;
        for(int shift=24;shift>=0;shift-=8) out.write(n >>> shift);
        out.write(b,0,n);
    }
    private static void writeCell(ByteArrayOutputStream out,Cursor c,int i) {
        int t=c.getType(i); byte[] b;
        switch(t) {
            case Cursor.FIELD_TYPE_NULL: b=new byte[0];break;
            case Cursor.FIELD_TYPE_INTEGER: b=java.nio.ByteBuffer.allocate(8).putLong(c.getLong(i)).array();break;
            case Cursor.FIELD_TYPE_FLOAT: b=java.nio.ByteBuffer.allocate(8).putLong(Double.doubleToRawLongBits(c.getDouble(i))).array();break;
            case Cursor.FIELD_TYPE_STRING: b=c.getString(i).getBytes(StandardCharsets.UTF_8);break;
            case Cursor.FIELD_TYPE_BLOB: b=c.getBlob(i);break;
            default: throw new AssertionError("unknown SQLite type: "+t);
        }
        field(out,t,b);
    }


    /**
     * Test-only entry used by Task6466UnifiedInstrumentation.  It deliberately
     * reuses these same acceptance cases and the same production APIs; it does
     * not create a second metadata/query implementation.
     */
    void runUnified(Context targetContext, Bundle args) {
        try {
            bind(args);
            runCases(targetContext);
        } catch(Throwable error) {
            firstErrors.putIfAbsent("runner",error.toString());
            stream.append("RUNNER FAIL ").append(error).append('\n');
        }
    }

    boolean unifiedPassed() { return firstErrors.isEmpty(); }

    String unifiedEvidence() { return buildJson(); }

    String unifiedStream() { return stream.toString(); }

    private void emit() {
        String json=buildJson();
        System.out.println(json);System.out.flush();Bundle b=new Bundle();b.putString("stream",json+"\n"+stream);b.putString("task66_android",json);sendStatus(1,b);
    }

    private String buildJson() {
        String status=firstErrors.isEmpty()?"PASS":"FAIL";
        StringBuilder json=new StringBuilder("TASK66_ANDROID {\"schema\":1,\"status\":\"").append(status)
            .append("\",\"source_head\":\"").append(escape(sourceHead)).append("\",\"source_tree\":\"").append(escape(sourceTree))
            .append("\",\"run\":\"").append(escape(run)).append("\",\"attempt\":\"").append(escape(attempt))
            .append("\",\"api\":").append(Build.VERSION.SDK_INT).append(",\"fixture\":\"").append(escape(fixture))
            .append("\",\"checks\":").append(checks).append(",\"process_kill\":\"NOT_RUN\",\"actual_ui\":\"NOT_RUN\",\"first_errors\":\"")
            .append(escape(firstErrors.toString())).append("\"}");
        return json.toString();
    }

    private static String escape(String s) {
        if (s == null) return "";
        return s.replace("\\","\\\\").replace("\"","\\\"").replace("\n","\\n");
    }
}

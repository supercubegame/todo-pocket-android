package com.supercubegame.pockettodo;

import android.app.Instrumentation;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.Bundle;
import java.time.LocalDate;
import java.util.List;

/**
 * Bounded native candidate test. It is intentionally not wired into the default
 * runner and was not executed here: no device/emulator/CI is part of this review.
 */
public final class Task71DeviceTest extends Instrumentation {
    private int checks;
    private final StringBuilder log=new StringBuilder();
    private interface Action { void run() throws Exception; }
    private void ok(boolean value,String label){if(!value)throw new AssertionError(label);checks++;log.append("PASS ").append(label).append('\n');}
    private void reject(Action action,String label)throws Exception {
        boolean rejected=false;try{action.run();}catch(IllegalArgumentException|IllegalStateException e){rejected=true;}
        ok(rejected,label);
    }
    private static Ledger.Entry income(String id,long owner,long cents){
        return new Ledger.Entry(id,owner,LocalDate.of(2024,2,1),Ledger.Kind.INCOME,cents,"receipt");
    }
    @Override public void onCreate(Bundle args){super.onCreate(args);try{runChecks();}catch(Exception e){throw new AssertionError(e);}start();}
    private void runChecks()throws Exception {
        Context c=getTargetContext();String name="task71-native-fixture.db";c.deleteDatabase(name);
        // Build a real nonempty schema3 source with stable historical plans, then
        // deliberately opt into the candidate migration.
        try(Schema3Store old=new Schema3Store(c,name)){
            SQLiteDatabase d=old.getWritableDatabase();
            d.execSQL("INSERT INTO categories VALUES(?,?,?)",new Object[]{10,"商场",0});
            d.execSQL("INSERT INTO activities VALUES(?,?,?,?,?)",new Object[]{100,10,null,"同额-A",0});
            d.execSQL("INSERT INTO activities VALUES(?,?,?,?,?)",new Object[]{200,10,null,"另一所有者",0});
            d.execSQL("INSERT INTO batches VALUES(?,?,?,?)",new Object[]{"seed-a1",new byte[]{1},1,0});
            d.execSQL("INSERT INTO batches VALUES(?,?,?,?)",new Object[]{"seed-a2",new byte[]{2},1,0});
            d.execSQL("INSERT INTO batches VALUES(?,?,?,?)",new Object[]{"seed-b",new byte[]{3},1,0});
            d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"expense",100,"2024-01-01","EXPENSE",2000,"old","seed-a1",0});
            d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-a1",100,"2024-01-02","PLANNED",600,"six","seed-a1",1});
            d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-a2",100,"2024-01-02","PLANNED",600,"six","seed-a2",0});
            d.execSQL("INSERT INTO ledger VALUES(?,?,?,?,?,?,?,?)",new Object[]{"plan-b",200,"2024-01-02","PLANNED",600,"six","seed-b",0});
        }
        try(Task71Store store=Task71Store.openCandidate(c,name)){
            ok(store.getReadableDatabase().getVersion()==5,"opt-in v3-to-v5 migration");
            ok(store.balances().size()==3,"nonempty native fixture readback");
            ok(store.recordReceipt(new Task71Store.Receipt("e400","cash400","plan-a2",income("i400",100,400),400)),"400 receipt committed");
            ok(store.recordReceipt(new Task71Store.Receipt("e100","cash100","plan-a2",income("i100",100,100),100)),"100 receipt committed");
            ok(store.expire("expired",100,"plan-a2",100),"expiry committed without cash");
            List<Task71Store.Balance> balances=store.balances();
            ok(balances.get(1).receivedCents==500&&balances.get(1).expiredCents==100&&balances.get(1).pendingCents==0,"split and expiry balance");
            reject(()->store.recordReceipt(new Task71Store.Receipt("over","cash-over","plan-a2",income("i-over",100,101),101)),"overpayment rejected");
            reject(()->store.recordReceipt(new Task71Store.Receipt("cross","cash-cross","plan-a2",income("i-cross",200,40),40)),"cross-owner rejected");
            reject(()->store.recordReceipt(new Task71Store.Receipt("mismatch","cash-mismatch","plan-a1",income("i-mismatch",100,40),30)),"amount mismatch rejected");
            reject(()->store.recordReceipt(new Task71Store.Receipt("duplicate-income","cash-duplicate", "plan-a1",income("i400",100,400),400)),"duplicate income rejected");
            reject(()->store.recordReceipt(new Task71Store.Receipt("e400","cash-event-duplicate","plan-a1",income("i-event",100,1),1)),"duplicate event rejected");
            try(Cursor c0=store.getReadableDatabase().rawQuery("SELECT count(*) FROM ledger",null)){c0.moveToFirst();ok(c0.getLong(0)==6,"negative transactions leave no stray ledger rows");}
            try(Cursor c0=store.getReadableDatabase().rawQuery("PRAGMA integrity_check",null)){c0.moveToFirst();ok("ok".equals(c0.getString(0)),"native SQLite integrity");}
        }
        c.deleteDatabase(name);log.append("CHECKS ").append(checks).append('\n');
    }
}

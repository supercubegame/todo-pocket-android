package com.supercubegame.pockettodo;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import java.util.*;
/** Explicit v1 plan/receipt key contract in existing backup-covered ledger and batches.
 * Only newly tracked single plans use this route. Free text is never a join key. */
final class TrackedRebate {
 static final String PREFIX="plan1/";
 static boolean managed(String id){return id!=null&&id.matches("plan1/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}");}
 public static final String READ = "SELECT p.id,p.activity_id,p.cents,p.cents-COALESCE((SELECT SUM(i.cents) FROM ledger i WHERE i.kind='INCOME' AND i.activity_id=p.activity_id AND i.batch_id=('linked1/' || p.id || '/' || i.id)),0) FROM ledger p JOIN activities a ON a.id=p.activity_id WHERE p.kind='PLANNED' AND a.archived=0 AND ";
 static long remaining(SQLiteDatabase db,long owner,String id){if(!managed(id))throw new IllegalArgumentException("旧预计未建立逐笔关联");try(Cursor c=db.rawQuery(READ+"p.activity_id=? AND p.id=?",new String[]{Long.toString(owner),id})){if(!c.moveToFirst())throw new IllegalStateException("预计流水已变化");long n=c.getLong(3);if(n<0)throw new IllegalStateException("关联金额异常");return n;}}
 static String category(SQLiteDatabase db,long category){Set<Long> owners=new HashSet<>();long total=0;try(Cursor c=db.rawQuery(READ+"a.category_id=?",new String[]{Long.toString(category)})){while(c.moveToNext()){if(c.getLong(2)>0&&!managed(c.getString(0)))return "尚未接入逐笔到账，待返金额未核实";long n=c.getLong(3);if(n<0)throw new IllegalStateException("关联金额异常");if(n>0){owners.add(c.getLong(1));total=Math.addExact(total,n);}}}return "匹配活动："+owners.size()+"，待返："+java.math.BigDecimal.valueOf(total,2).toPlainString()+" 元";}
}

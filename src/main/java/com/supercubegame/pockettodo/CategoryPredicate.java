package com.supercubegame.pockettodo;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
/** Display read only. A PLANNED row is not a remaining balance. */
final class CategoryPredicate {
 static final String PLANS="SELECT count(*) FROM ledger l JOIN activities a ON a.id=l.activity_id WHERE a.category_id=? AND a.archived=0 AND l.kind='PLANNED' AND l.cents>0";
 static String read(SQLiteDatabase db,long id,boolean pending){
  String[] category={Long.toString(id)};String name;
  try(Cursor c=db.rawQuery("SELECT name FROM categories WHERE id=?",category)){if(!c.moveToFirst())throw new IllegalArgumentException("分类已不存在");name=c.getString(0);}
  String head="分类："+name+"\n条件："+(pending?"只看待返":"全部活动")+"\n";
  if(!pending){try(Cursor c=db.rawQuery("SELECT count(*) FROM activities WHERE category_id=? AND archived=0",category)){c.moveToFirst();return head+"活动："+c.getLong(0);}}
  try(Cursor v=db.rawQuery("SELECT 1 FROM sqlite_master WHERE type='view' AND name='rebate_balances'",null)){if(!v.moveToFirst()){
    try(Cursor c=db.rawQuery(PLANS,category)){c.moveToFirst();return head+(c.getLong(0)==0?"匹配活动：0，待返：0.00 元":"尚未接入逐笔到账，待返金额未核实");}
  }}
  long cents=0,count=0;try(Cursor c=db.rawQuery(Task66SavedViewRepository.MATCH_QUERY,new String[]{category[0],"1"})){while(c.moveToNext()){cents=Math.addExact(cents,c.getLong(4));count++;}}
  return head+"匹配活动："+count+"，待返："+java.math.BigDecimal.valueOf(cents,2).toPlainString()+" 元";
 }
}

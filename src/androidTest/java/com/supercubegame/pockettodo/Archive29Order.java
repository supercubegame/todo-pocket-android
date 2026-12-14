package com.supercubegame.pockettodo;
import java.util.TreeMap;
final class Archive29Order {
 private final TreeMap<Integer,String> keys=new TreeMap<>();
 static String quote(String id){return "\""+id.replace("\"","\"\"")+"\"";}
 void column(String name,int ordinal){if(ordinal>0&&keys.put(ordinal,name)!=null)throw new IllegalStateException("duplicate primary key ordinal");}
 String query(String table){if(keys.isEmpty())throw new IllegalStateException("No declared primary key: "+table);StringBuilder s=new StringBuilder("SELECT * FROM ").append(quote(table)).append(" ORDER BY ");int n=0;for(java.util.Map.Entry<Integer,String> e:keys.entrySet()){if(e.getKey()!=++n)throw new IllegalStateException("Incomplete primary key: "+table);if(n>1)s.append(", ");s.append(quote(e.getValue()));}return s.toString();}
}

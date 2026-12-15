package com.supercubegame.pockettodo;
import java.util.List;
import java.nio.charset.StandardCharsets;
final class ResumeCard {
 final long id;final String title,category,signature;final int index,size;final String line;final boolean stale;
 ResumeCard(long id,String title,String category,List<String> path,String saved,int index){this.id=id;this.title=title;this.category=category;StringBuilder b=new StringBuilder();for(String s:path)b.append(s.length()).append(':').append(s);signature=MediaRepository.digest(b.toString().getBytes(StandardCharsets.UTF_8));size=path.size();stale=saved!=null&&(!signature.equals(saved)||index<0||index>size);this.index=stale?0:index;line=stale?"路径已变化，请重新设为续办":size==0?"尚未设置操作路径":index==size?"所有步骤已完成":"第 "+(index+1)+"/"+size+" 步："+path.get(index);}
 boolean canRewind(){return !stale&&index>0&&index<=size;}
 int rewindFrom(ResumeCard shown){if(!canRewind()||!same(shown))throw new IllegalStateException("路径或进度已变化");return index-1;}
 boolean canAdvance(){return !stale&&index<size;}
 boolean same(ResumeCard v){return v!=null&&id==v.id&&index==v.index&&stale==v.stale&&signature.equals(v.signature);}
}

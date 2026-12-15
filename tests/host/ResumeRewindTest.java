package com.supercubegame.pockettodo;
import java.util.*;
class ResumeRewindTest {
 static List<String> p=List.of("A","B"); static ResumeCard row(long id,int i){return new ResumeCard(id,"same","cat",p,null,i);}
 static void reject(ResumeCard now,ResumeCard shown){try{now.rewindFrom(shown);}catch(IllegalStateException e){return;}throw new AssertionError("invalid rewind accepted");}
 public static void main(String[] args){ResumeCard first=row(1,0),second=row(1,1),done=row(1,2);if(done.rewindFrom(done)!=1||second.rewindFrom(second)!=0)throw new AssertionError();reject(first,first);reject(first,second);reject(second,row(2,1));reject(done,second);reject(second,new ResumeCard(1,"same","cat",List.of("A","C"),null,1));ResumeCard stale=new ResumeCard(1,"same","cat",p,"old",1);reject(stale,stale);ResumeCard empty=new ResumeCard(1,"same","cat",List.of(),null,0);reject(empty,empty);System.out.println("2 transitions and 7 refusal cases passed");}
}

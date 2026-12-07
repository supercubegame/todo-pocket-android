#!/usr/bin/env python3
"""Real production ownership gate with controlled delayed callbacks: not Android UI."""
from pathlib import Path
import subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1];NAME='RenameCallbackGate';SOURCE=ROOT/('src/main/java/com/supercubegame/pockettodo/'+NAME+'.java');HARNESS='''package com.supercubegame.pockettodo;
public class GateWitness {static Object w=new Object();static RenameCallbackGate g(){return new RenameCallbackGate(w,3,71);}static void c(boolean ok,String msg){if(!ok)throw new AssertionError(msg);}public static void main(String[] args){
 RenameCallbackGate a=g();c(a.begin(false,true)==null&&a.begin(true,false)==null,"stale/busy no write");boolean live=a.belongs(w,3,71,true);Object t=a.begin(live,true);c(t!=null,"first submission");boolean strong=args.length>0;
 if(strong){c(a.begin(live,true)==null,"duplicate submit");c(!a.finish(new Object(),true,live),"wrong ticket");}
 c(a.finish(t,false,true),"visible failure keeps input");Object next=a.begin(true,true);c(next!=null&&next!=t,"explicit retry");if(strong)c(!a.finish(t,true,true),"late callback cannot clear newer request");c(a.finish(next,true,true)&&a.begin(true,true)==null,"success is terminal");
 if(strong){for(int i=0;i<4;i++){RenameCallbackGate old=g();Object lease=old.begin(true,true);boolean still=old.belongs(i==1?new Object():w,i==0?4:3,i==2?72:71,i!=3);c(!old.finish(lease,true,still),"stale delivery "+i);}
 RenameCallbackGate b=g();Object u=b.begin(true,true);c(!b.finish(u,false,false)&&b.begin(true,true)==null,"abandoned failure terminal");}
 System.out.println(strong?"RENAME_GUARD strong PASS":"RENAME_GUARD normal PASS");}}
'''
def run(src,tag,expected):
 with tempfile.TemporaryDirectory() as td:
  d=Path(td);(d/(NAME+'.java')).write_text(src);(d/'GateWitness.java').write_text(HARNESS);subprocess.run(['javac','-encoding','UTF-8','-d',td,d/(NAME+'.java'),d/'GateWitness.java'],check=True,capture_output=True,timeout=25)
  for args,ok in [([],True),(['strong'],expected)]:
   r=subprocess.run(['java','-cp',td,'com.supercubegame.pockettodo.GateWitness',*args],capture_output=True,text=True,timeout=10);assert (r.returncode==0)==ok and (ok or 'AssertionError:' in r.stderr),(tag,r.stderr)
def main():
 s=SOURCE.read_text();run(s,'actual',True);mutations=[('&& generation==currentGeneration',''),('window==originalWindow','true'),('&& owner==selected',''),('&& visible',''),('pending!=request','pending==null')];
 for i,(a,b) in enumerate(mutations):
  assert s.count(a)==1;run(s.replace(a,b),str(i),False)
 print('NOTE_RENAME_CALLBACK_HOST actual normal+strong passed, 5 altered Java implementations pass normal and fail strong; not Android UI')
if __name__=='__main__':main()

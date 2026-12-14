package com.supercubegame.pockettodo;
import java.util.Arrays;
import static com.supercubegame.pockettodo.Task65InkSession.*;
/** Cursor is viewport-only; only two distinct confirmed endpoints edit the page. */
final class Task65Keys {
 int x=W/2,y=H/2; Point start;
 void move(int dx,int dy){x=Math.max(0,Math.min(W-1,x+dx));y=Math.max(0,Math.min(H-1,y+dy));}
 boolean enter(Task65InkSession m,Brush b,int c,int w){Point end=m.fromView(x,y);if(start==null){start=end;return false;}Point a=start;start=null;if(a.x==end.x&&a.y==end.y)return false;m.append(new Stroke(b,c,w,Arrays.asList(a,end)));return true;}
}

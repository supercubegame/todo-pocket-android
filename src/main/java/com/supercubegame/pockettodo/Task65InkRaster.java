package com.supercubegame.pockettodo;
import java.util.List;
import static com.supercubegame.pockettodo.Task65InkSession.*;
/** Opaque, deterministic export pixels. Coordinates are in page space, never viewport space. */
public final class Task65InkRaster {
 public enum Paper { PLAIN, RULED, GRID, DOTS, KRAFT }
 private Task65InkRaster(){}
 private static int paper(Paper p,int x,int y){switch(p){case PLAIN:return 0xfffbfaf4;case RULED:return y%32==0?0xffa7c9d8:0xfffffcf6;case GRID:return x%24==0||y%24==0?0xffc5d8d2:0xfff7fbf6;case DOTS:return x%24<2&&y%24<2?0xff8995a0:0xfff6f7fb;case KRAFT:int n=(x*31+y*17+(x^y))%9;return 0xff000000|((219+n)<<16)|((192+n)<<8)|(150+n);default:throw new AssertionError();}}
 private static int blend(int bg,int ink,int a){int v=0xff000000;for(int k=0;k<=16;k+=8)v|=(((((ink>>>k)&255)*a+((bg>>>k)&255)*(255-a)+127)/255)<<k);return v;}
 public static int[] render(Paper paper,List<Stroke> strokes){int[] out=new int[W*H];for(int y=0;y<H;y++)for(int x=0;x<W;x++)out[y*W+x]=paper(paper,x,y);byte[] mask=new byte[out.length];for(Stroke s:strokes){double r=s.width*.5*(s.brush==Brush.HIGHLIGHTER?2:s.brush==Brush.MARKER?1.45:1);int lx=W,ly=H,hx=-1,hy=-1;for(int j=0;j<s.points.size();j++){Point a=s.points.get(Math.max(0,j-1)),b=s.points.get(j);double dx=b.x-a.x,dy=b.y-a.y,len=dx*dx+dy*dy;int x0=Math.max(0,(int)Math.floor(Math.min(a.x,b.x)-r-1)),x1=Math.min(W-1,(int)Math.ceil(Math.max(a.x,b.x)+r+1)),y0=Math.max(0,(int)Math.floor(Math.min(a.y,b.y)-r-1)),y1=Math.min(H-1,(int)Math.ceil(Math.max(a.y,b.y)+r+1));lx=Math.min(lx,x0);ly=Math.min(ly,y0);hx=Math.max(hx,x1);hy=Math.max(hy,y1);for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){double t=len==0?0:Math.max(0,Math.min(1,((x+.5-a.x)*dx+(y+.5-a.y)*dy)/len));double dist=Math.hypot(x+.5-a.x-t*dx,y+.5-a.y-t*dy);int opacity=s.brush==Brush.PENCIL?80+Math.floorMod(x*71+y*29,131):s.brush==Brush.MARKER?196:s.brush==Brush.HIGHLIGHTER?82:255;int alpha=(int)Math.round(Math.min(1,Math.max(0,r+.5-dist))*opacity*(s.color>>>24)/255.0);int k=y*W+x;if(alpha>(mask[k]&255))mask[k]=(byte)alpha;}}
 for(int y=ly;y<=hy;y++)for(int x=lx;x<=hx;x++){int k=y*W+x,a=mask[k]&255;if(a!=0){out[k]=blend(out[k],s.color,a);mask[k]=0;}}}return out;}
}

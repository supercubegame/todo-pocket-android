package com.supercubegame.pockettodo;

import java.util.*;

/** In-memory draft only. View actions never write to a note or grant sharing. */
public final class Task65InkSession {
    public static final int W=900,H=600;
    public enum Brush { PEN, PENCIL, MARKER, HIGHLIGHTER }
    static double drawnWidth(Brush b,double width){return width*(b==Brush.HIGHLIGHTER?2:b==Brush.MARKER?1.45:1);}
    public static final class Point {
        public final double x,y;
        public Point(double x,double y){if(!(x>=0 && x<W && y>=0 && y<H))throw new IllegalArgumentException("outside canvas");this.x=x;this.y=y;}
    }
    public static final class Stroke {
        public final Brush brush; public final int color; public final double width; public final List<Point> points;
        public Stroke(Brush b,int c,double w,List<Point> ps){Objects.requireNonNull(b);if(!(w>0 && w<=128)||ps.isEmpty()||ps.contains(null))throw new IllegalArgumentException("invalid stroke");brush=b;color=c;width=w;points=Collections.unmodifiableList(new ArrayList<>(ps));}
    }
    private final List<Stroke> original; private final ArrayList<Stroke> strokes;
    private static final class Edit {final Stroke s; final int i; final boolean add;Edit(Stroke s,int i,boolean add){this.s=s;this.i=i;this.add=add;}}
    private final Deque<Edit> undo=new ArrayDeque<>(),redo=new ArrayDeque<>();
    private int zoom=1; private double ox,oy;
    public Task65InkSession(List<Stroke> base){original=new ArrayList<>(base);if(original.contains(null))throw new IllegalArgumentException();strokes=new ArrayList<>(original);}
    public void zoom(int z){if(z!=1 && z!=2)throw new IllegalArgumentException();zoom=z;pan(0,0);}
    /** Offset is measured in viewport pixels. */
    public void pan(double dx,double dy){if(!Double.isFinite(dx)||!Double.isFinite(dy))throw new IllegalArgumentException();ox=Math.min(W*(zoom-1),Math.max(0,ox+dx));oy=Math.min(H*(zoom-1),Math.max(0,oy+dy));}
    public int zoomLevel(){return zoom;}
    public double viewX(double pageX){return pageX*zoom-ox;}
    public double viewY(double pageY){return pageY*zoom-oy;}
    public Point fromView(double x,double y){if(!(x>=0&&x<W&&y>=0&&y<H))throw new IllegalArgumentException();return new Point((x+ox)/zoom,(y+oy)/zoom);}
    public void append(Stroke s){Objects.requireNonNull(s);Edit e=new Edit(s,strokes.size(),true);apply(e,true);undo.push(e);redo.clear();}
    private void apply(Edit e,boolean forward){if(e.add==forward)strokes.add(e.i,e.s);else strokes.remove(e.i);}
    private boolean transfer(Deque<Edit> a,Deque<Edit>b,boolean f){if(a.isEmpty())return false;Edit e=a.pop();apply(e,f);b.push(e);return true;}
    public boolean undo(){return transfer(undo,redo,false);} public boolean redo(){return transfer(redo,undo,true);}
    private static double dist(Point p,Point a,Point b){double u=b.x-a.x,v=b.y-a.y,n=u*u+v*v,t=n==0?0:Math.min(1,Math.max(0,((p.x-a.x)*u+(p.y-a.y)*v)/n));return Math.hypot(p.x-a.x-t*u,p.y-a.y-t*v);}
    public boolean eraseAt(Point p,double radius){if(!(radius>=0 && Double.isFinite(radius)))throw new IllegalArgumentException();for(int i=strokes.size()-1;i>=0;i--){Stroke s=strokes.get(i);for(int j=0;j<s.points.size();j++){if(dist(p,s.points.get(Math.max(j-1,0)),s.points.get(j))<=radius+drawnWidth(s.brush,s.width)/2){Edit e=new Edit(s,i,false);apply(e,true);undo.push(e);redo.clear();return true;}}}return false;}
    public List<Stroke> snapshot(){return Collections.unmodifiableList(new ArrayList<>(strokes));}
    public void discard(){strokes.clear();strokes.addAll(original);undo.clear();redo.clear();zoom(1);}
}

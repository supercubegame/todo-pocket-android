package com.supercubegame.pockettodo;
import android.app.Activity;import android.os.Bundle;import android.content.Context;import android.graphics.Bitmap;import android.graphics.Canvas;import android.graphics.Paint;import android.graphics.RectF;import android.view.MotionEvent;import android.view.View;import android.widget.*;import java.util.*;import static com.supercubegame.pockettodo.Task65InkSession.*;
/** Isolated debug entry, no gallery, persistence or sharing. Source supplied by the caller is immutable. */
public final class Task65EditorPreview extends Activity {
 Board board; LinearLayout root; boolean eraser;
 @Override public void onCreate(Bundle b){super.onCreate(b);root=new LinearLayout(this);root.setOrientation(1);setContentView(root);LinearLayout bar=new LinearLayout(this);root.addView(bar);board=new Board(this);for(String name:new String[]{"画笔","整笔擦除","撤销","重做","放弃"}){Button btn=new Button(this);btn.setText(name);btn.setTag(name);btn.setPadding(0,0,0,0);bar.addView(btn,new LinearLayout.LayoutParams(0,-2,1));btn.setOnClickListener(v->{board.cancel();switch(name){case "画笔":eraser=false;break;case "整笔擦除":eraser=true;break;case "撤销":board.model.undo();break;case "重做":board.model.redo();break;default:leave();return;}board.paintPage();});}root.addView(board,new LinearLayout.LayoutParams(-1,0,1));}
 void leave(){board.cancel();board.model.discard();setResult(RESULT_CANCELED);finish();}
 @Override public void onBackPressed(){leave();}
 final class Board extends View {
  final Task65InkSession model=new Task65InkSession(Collections.singletonList(new Stroke(Brush.PEN,0xff803020,6,Arrays.asList(new Point(50,35),new Point(190,35))))); final ArrayList<Point> live=new ArrayList<>(); int pointer=-1; Bitmap page; final Paint tip=new Paint(Paint.ANTI_ALIAS_FLAG);Board(Context c){super(c);setContentDescription("手记画布");paintPage();}
  float scale(){return Math.min(getWidth()/(float)W,getHeight()/(float)H);}float left(){return (getWidth()-W*scale())/2;}float top(){return (getHeight()-H*scale())/2;}
  Point point(float x,float y){float k=scale();if(k<=0)return null;double a=(x-left())/k,b=(y-top())/k;return a>=0&&a<W&&b>=0&&b<H?model.fromView(a,b):null;}
  void paintPage(){Bitmap next=Bitmap.createBitmap(Task65InkRaster.render(Task65InkRaster.Paper.PLAIN,model.snapshot()),W,H,Bitmap.Config.ARGB_8888);page=next;invalidate();}
  void cancel(){pointer=-1;live.clear();invalidate();}
  @Override protected void onDraw(Canvas c){super.onDraw(c);float k=scale(),l=left(),t=top();c.drawBitmap(page,null,new RectF(l,t,l+k*W,t+k*H),null);c.save();c.translate(l,t);c.scale(k,k);tip.setColor(0xff184f71);tip.setStrokeWidth(8);tip.setStrokeCap(Paint.Cap.ROUND);for(int i=0;i<live.size();i++){Point a=live.get(Math.max(0,i-1)),b=live.get(i);c.drawLine((float)a.x,(float)a.y,(float)b.x,(float)b.y,tip);}c.restore();}
  @Override public boolean onTouchEvent(MotionEvent e){int a=e.getActionMasked();if(a==MotionEvent.ACTION_CANCEL||a==MotionEvent.ACTION_POINTER_DOWN){cancel();return true;}if(a==MotionEvent.ACTION_DOWN){cancel();Point p=point(e.getX(),e.getY());if(p==null)return false;pointer=e.getPointerId(0);live.add(p);invalidate();return true;}int i=e.findPointerIndex(pointer);if(pointer<0||i<0)return true;if(a==MotionEvent.ACTION_MOVE||a==MotionEvent.ACTION_UP){Point p=point(e.getX(i),e.getY(i));if(p==null){cancel();return true;}live.add(p);if(a==MotionEvent.ACTION_UP){if(eraser)model.eraseAt(p,3);else model.append(new Stroke(Brush.PEN,0xff184f71,8,live));cancel();paintPage();performClick();}else invalidate();}return true;}
  @Override public boolean performClick(){super.performClick();return true;}
 }
}

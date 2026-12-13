package com.supercubegame.pockettodo;
import android.app.Activity;import android.os.Bundle;import android.content.Context;import android.graphics.Bitmap;import android.graphics.Canvas;import android.graphics.Paint;import android.graphics.RectF;import android.view.MotionEvent;import android.view.View;import android.widget.*;import java.util.*;import static com.supercubegame.pockettodo.Task65InkSession.*;
/** Isolated debug entry, no gallery, persistence or sharing. Source supplied by the caller is immutable. */
public final class Task65EditorPreview extends Activity {
 Task65InkBoard board; LinearLayout root;
 @Override public void onCreate(Bundle b){super.onCreate(b);root=new LinearLayout(this);root.setOrientation(1);setContentView(root);LinearLayout bar=new LinearLayout(this);root.addView(bar);board=new Task65InkBoard(this,Collections.singletonList(new Stroke(Brush.PEN,0xff803020,6,Arrays.asList(new Point(50,35),new Point(190,35)))));for(String name:new String[]{"画笔","整笔擦除","撤销","重做","放弃"}){Button btn=new Button(this);btn.setText(name);btn.setTag(name);btn.setPadding(0,0,0,0);bar.addView(btn,new LinearLayout.LayoutParams(0,-2,1));btn.setOnClickListener(v->{board.cancel();switch(name){case "画笔":board.eraser=false;break;case "整笔擦除":board.eraser=true;break;case "撤销":board.model.undo();break;case "重做":board.model.redo();break;default:leave();return;}board.paintPage();});}root.addView(board,new LinearLayout.LayoutParams(-1,0,1));}
 void leave(){board.cancel();board.model.discard();setResult(RESULT_CANCELED);finish();}
 @Override public void onBackPressed(){leave();}
}

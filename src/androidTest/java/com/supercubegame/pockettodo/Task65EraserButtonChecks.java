package com.supercubegame.pockettodo;
import android.app.Instrumentation;
import android.os.SystemClock;
import android.view.MotionEvent;
import java.util.concurrent.atomic.AtomicReference;
final class Task65EraserButtonChecks {
    static void send(Task65EraserButton b,int action,int x){long now=SystemClock.uptimeMillis();MotionEvent e=MotionEvent.obtain(now,now,action,x,20,0);try{b.dispatchTouchEvent(e);}finally{e.recycle();}}
    static void check(boolean v){if(!v)throw new AssertionError("eraser synchronous input contract");}
    static void run(Instrumentation it,StringBuilder log){AtomicReference<Throwable> failure=new AtomicReference<>();it.runOnMainSync(()->{try{
        Task65EraserButton b=new Task65EraserButton(it.getTargetContext());b.layout(0,0,100,50);int[] n={0};b.setOnClickListener(v->n[0]++);
        send(b,0,20);check(n[0]==0);send(b,3,20);send(b,1,20);check(n[0]==0);
        send(b,0,20);send(b,2,110);send(b,1,20);check(n[0]==0);
        send(b,0,20);send(b,1,20);check(n[0]==1);send(b,1,20);check(n[0]==1);
        b.performClick();check(n[0]==2);
    }catch(Throwable t){failure.set(t);}});if(failure.get()!=null)throw new AssertionError(failure.get());log.append("INK65_ERASER release_sync_cancel_moveout_single_click PASS\n");}
}

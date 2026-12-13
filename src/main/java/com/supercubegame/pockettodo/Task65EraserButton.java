package com.supercubegame.pockettodo;
import android.content.Context;
import android.view.MotionEvent;
import android.widget.Button;
/** For the eraser alone: do not queue the mode change behind the next board input. */
final class Task65EraserButton extends Button {
    private final Task65EraserTap tap=new Task65EraserTap();
    Task65EraserButton(Context c){super(c);}
    @Override public boolean onTouchEvent(MotionEvent e){
        if(!isEnabled()){tap.cancel();setPressed(false);return super.onTouchEvent(e);}
        int a=e.getActionMasked(),id=e.getPointerId(0);float x=e.getX(),y=e.getY();
        boolean inside=x>=0&&x<getWidth()&&y>=0&&y<getHeight();
        switch(a){
            case MotionEvent.ACTION_DOWN:tap.down(id,inside);break;
            case MotionEvent.ACTION_MOVE:tap.move(id,inside);break;
            case MotionEvent.ACTION_UP:
                boolean commit=tap.up(id,inside);setPressed(false);
                if(commit)performClick(); // synchronous listener + normal accessibility click
                return true;
            default:tap.cancel();break;
        }
        setPressed(tap.armed());return true;
    }
    @Override protected void onDetachedFromWindow(){tap.cancel();setPressed(false);super.onDetachedFromWindow();}
}

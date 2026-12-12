package com.supercubegame.pockettodo;
import android.graphics.*;
import java.util.Objects;
/** Local rendering only. No I/O, owner lookup, share grant, or draft import. */
public final class Task63CardRaster {
    public static final int W=900,H=1200;
    private Task63CardRaster(){}
    public static Bitmap render(Task63LayoutPreset l,String title,String body,Bitmap picture){
        Objects.requireNonNull(l);Objects.requireNonNull(title);Objects.requireNonNull(body);Objects.requireNonNull(picture);
        Bitmap result=Bitmap.createBitmap(W,H,Bitmap.Config.ARGB_8888);Canvas c=new Canvas(result);c.drawColor(0xfff6f4e8);Paint p=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
        int ink=0xff123129;int accent=0xffe2ddc7;switch(l.palette){case LIME:accent=0xffb8de89;break;case LAKE:accent=0xff83cbd9;break;case CORAL:accent=0xffe8a28b;break;default:break;}
        boolean mid=l.align==Task63LayoutPreset.Align.CENTER;int y=110;
        for(Task63LayoutPreset.Slot slot:l.order){int height=slot==Task63LayoutPreset.Slot.TITLE?155:slot==Task63LayoutPreset.Slot.BODY?160:590;c.save();c.clipRect(60,y,840,y+height);
            if(slot==Task63LayoutPreset.Slot.IMAGE){p.setColor(ink);c.drawRect(60,y,840,y+height,p);p.setColor(accent);c.save();c.translate(450,y+240);drawPlate(c,p,l.plate);c.restore();p.setColor(-1);int x=mid?400:90;c.drawBitmap(picture,null,new Rect(x,y+460,x+100,y+560),p);}
            else{p.setColor(ink);p.setTextSize(slot==Task63LayoutPreset.Slot.TITLE?76:32);p.setTextAlign(mid?Paint.Align.CENTER:Paint.Align.LEFT);c.drawText(slot==Task63LayoutPreset.Slot.TITLE?title:body,mid?450:60,y+100,p);}c.restore();y+=height+22;
        }return result;
    }
    private static void drawPlate(Canvas c,Paint p,Task63LayoutPreset.Plate plate){p.setStrokeWidth(12);switch(plate){
        case COUPON:c.drawRoundRect(-240,-90,240,90,22,22,p);p.setColor(0xff123129);for(int x:new int[]{-240,240})c.drawCircle(x,0,32,p);for(int y=-70;y<70;y+=32)c.drawLine(140,y,140,y+14,p);break;
        case WARNING:Path path=new Path();path.moveTo(0,-146);path.lineTo(192,125);path.lineTo(-192,125);path.close();c.drawPath(path,p);p.setColor(0xff123129);c.drawLine(0,-54,0,41,p);c.drawCircle(0,78,10,p);break;
        case REBATE:for(int j=0;j<4;j++)c.drawRect(-200+j*105,56-j*58,-130+j*105,129,p);break;
        case STEPS:for(int j=0;j<3;j++){int y=-100+86*j;c.drawCircle(-174,y,20,p);c.drawRect(-112,y-10,198-j*40,y+10,p);}break;
        case STORE:c.drawRect(-185,-30,185,130,p);for(int j=0;j<5;j++)c.drawRoundRect(-210+j*84,-125,-128+j*84,-35,14,14,p);p.setColor(0xff123129);c.drawRect(40,12,128,130,p);break;
        case DEADLINE:p.setStyle(Paint.Style.STROKE);c.drawCircle(0,0,145,p);c.drawLine(0,-95,0,0,p);c.drawLine(0,0,77,55,p);p.setStyle(Paint.Style.FILL);break;
    }}
}

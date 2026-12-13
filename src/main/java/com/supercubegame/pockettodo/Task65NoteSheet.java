package com.supercubegame.pockettodo;
import android.app.*;import android.widget.*;import java.util.*;import java.util.function.Consumer;
final class Task65NoteSheet {
 static AlertDialog show(Activity activity,Consumer<List<Task65InkSession.Stroke>> save){
  LinearLayout layout=new LinearLayout(activity);layout.setOrientation(1);Task65InkBoard board=new Task65InkBoard(activity,Collections.emptyList());board.setTag("ink-note-board");LinearLayout bar=new LinearLayout(activity);layout.addView(bar);int h=(int)(activity.getResources().getDisplayMetrics().density*210+.5f);layout.addView(board,new LinearLayout.LayoutParams(-1,h));
  for(String name:new String[]{"画笔","整笔擦除","撤销","重做"}){Button b=new Button(activity);b.setText(name);b.setPadding(0,0,0,0);bar.addView(b,new LinearLayout.LayoutParams(0,-2,1));b.setOnClickListener(v->{board.cancel();switch(name){case "画笔":board.eraser=false;break;case "整笔擦除":board.eraser=true;break;case "撤销":board.model.undo();break;default:board.model.redo();}board.paintPage();});}
  Button style=new Button(activity);style.setText("样式");style.setContentDescription("手记笔色和线宽");style.setPadding(0,0,0,0);bar.addView(style,new LinearLayout.LayoutParams(0,-2,1));
  style.setOnClickListener(v->{board.cancel();String[] choices={"海蓝色","砖红色","标准线宽（8）","粗线宽（24）"};
   String current=(board.inkColor==0xff184f71?choices[0]:choices[1])+" · "+(board.inkWidth==8?choices[2]:choices[3]);
   new AlertDialog.Builder(activity).setTitle(current).setItems(choices,(dialog,i)->{if(i<2)board.inkColor=i==0?0xff184f71:0xffa84332;else board.inkWidth=i==2?8:24;board.eraser=false;board.invalidate();}).setNegativeButton("取消",null).show();});
  LinearLayout nav=new LinearLayout(activity);layout.addView(nav,1);String[] names={"2×","←","→","↑","↓"};String[] labels={"切换画布倍率","视口左移","视口右移","视口上移","视口下移"};
  Button[] buttons=new Button[5];for(int i=0;i<buttons.length;i++){final int op=i;Button b=new Button(activity);buttons[i]=b;b.setText(names[i]);b.setTag("ink-nav-"+op);b.setContentDescription(labels[i]);b.setPadding(0,0,0,0);b.setEnabled(i==0);nav.addView(b,new LinearLayout.LayoutParams(0,-2,1));b.setOnClickListener(v->{board.cancel();if(op==0){boolean enlarge=board.model.zoomLevel()==1;board.model.zoom(enlarge?2:1);b.setText(enlarge?"1×":"2×");for(int j=1;j<5;j++)buttons[j].setEnabled(enlarge);}else board.model.pan(op==1?-120:op==2?120:0,op==3?-80:op==4?80:0);board.invalidate();});}
  AlertDialog dialog=new AlertDialog.Builder(activity).setTitle("绘写手记").setMessage("仅在确认后将 PNG 作为私有图片加入当前笔记；不会替换已有内容。").setView(layout).setNegativeButton("放弃",null).setPositiveButton("加入笔记（私有）",null).create();dialog.setOnShowListener(d->{Button add=dialog.getButton(-1);add.setOnClickListener(v->{board.cancel();List<Task65InkSession.Stroke> copy=board.model.snapshot();if(copy.isEmpty()){Toast.makeText(activity,"请先落笔",Toast.LENGTH_SHORT).show();return;}add.setEnabled(false);dialog.dismiss();save.accept(copy);});});dialog.show();return dialog;
 }
}

package com.supercubegame.pockettodo;
/** Single pointer. Commit once on a valid release, never on down or cancel. */
final class Task65EraserTap {
    private int pointer=-1;
    void down(int id,boolean inside){pointer=inside?id:-1;}
    void move(int id,boolean inside){if(pointer!=id||!inside)cancel();}
    void cancel(){pointer=-1;}
    boolean armed(){return pointer>=0;}
    boolean up(int id,boolean inside){boolean ok=pointer>=0&&id==pointer&&inside;cancel();return ok;}
}

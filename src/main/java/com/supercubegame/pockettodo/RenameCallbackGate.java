package com.supercubegame.pockettodo;

/** One confirmation owns its callback. A later visit to the same activity is a different view. */
final class RenameCallbackGate {
    private final Object originalWindow;
    private final long generation,owner;
    private Object pending;
    private boolean terminal;
    RenameCallbackGate(Object window,long generation,long owner){this.originalWindow=window;this.generation=generation;this.owner=owner;}
    boolean belongs(Object window,long currentGeneration,long selected,boolean visible){
        return originalWindow!=null && window==originalWindow && generation==currentGeneration && owner==selected && visible;
    }
    Object begin(boolean current,boolean canWork){
        if(terminal||pending!=null||!current||!canWork)return null;
        pending=new Object();return pending;
    }
    boolean finish(Object request,boolean committed,boolean current){
        if(terminal||request==null||pending!=request)return false;
        pending=null; terminal=committed||!current;return current;
    }
}

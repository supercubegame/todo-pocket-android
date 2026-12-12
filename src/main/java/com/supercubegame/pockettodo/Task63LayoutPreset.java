package com.supercubegame.pockettodo;

import java.util.*;

/** Opt-in, appearance-only. No card content, owner, image or sharing state is accepted. */
public final class Task63LayoutPreset {
    public enum Plate { COUPON, WARNING, REBATE, STEPS, STORE, DEADLINE }
    public enum Align { LEFT, CENTER }
    public enum Palette { ORIGINAL, LIME, LAKE, CORAL }
    public enum Slot { TITLE, BODY, IMAGE }
    public final Plate plate;
    public final Align align;
    public final Palette palette;
    public final List<Slot> order;
    public Task63LayoutPreset(Plate plate, Align align, Palette palette, List<Slot> order) {
        this.plate=Objects.requireNonNull(plate); this.align=Objects.requireNonNull(align); this.palette=Objects.requireNonNull(palette);
        ArrayList<Slot> copy=new ArrayList<>(Objects.requireNonNull(order));
        if(copy.size()!=Slot.values().length || !copy.containsAll(Arrays.asList(Slot.values())))throw new IllegalArgumentException("Expected each slot once");
        this.order=Collections.unmodifiableList(copy);
    }
    public String encode(){return "L1|"+plate.name()+"|"+align.name()+"|"+palette.name()+"|"+order.get(0).name()+","+order.get(1).name()+","+order.get(2).name();}
    public static Task63LayoutPreset decode(String wire){
        if(wire==null || wire.length()>96)throw new IllegalArgumentException("Invalid preset length");
        String[] f=wire.split("\\|",-1);if(f.length!=5 || !"L1".equals(f[0]))throw new IllegalArgumentException("Invalid preset envelope");
        String[] slots=f[4].split(",",-1);if(slots.length!=3)throw new IllegalArgumentException("Invalid slot count");
        return new Task63LayoutPreset(Plate.valueOf(f[1]),Align.valueOf(f[2]),Palette.valueOf(f[3]),Arrays.asList(Slot.valueOf(slots[0]),Slot.valueOf(slots[1]),Slot.valueOf(slots[2])));
    }
}

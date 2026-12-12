import java.util.*;
import com.supercubegame.pockettodo.Task63LayoutPreset;
import static com.supercubegame.pockettodo.Task63LayoutPreset.*;
public class Task63LayoutPresetCheck {
 static void need(boolean v){if(!v)throw new AssertionError();}
 public static void main(String[] args){Set<String> all=new HashSet<>();
 for(Plate p:Plate.values())for(Align a:Align.values())for(Palette c:Palette.values())for(Slot x:Slot.values())for(Slot y:Slot.values())for(Slot z:Slot.values()){
 if(x==y||y==z||x==z)continue;List<Slot> slots=new ArrayList<>(Arrays.asList(x,y,z));Task63LayoutPreset l=new Task63LayoutPreset(p,a,c,slots);slots.clear();String w=l.encode();Task63LayoutPreset back=Task63LayoutPreset.decode(w);need(back.plate==p&&back.align==a&&back.palette==c&&back.order.equals(Arrays.asList(x,y,z))&&back.encode().equals(w)&&all.add(w));try{back.order.clear();throw new AssertionError();}catch(UnsupportedOperationException expected){} }
 need(all.size()==288);String base="L1|STEPS|LEFT|LAKE|TITLE,BODY,IMAGE";String[] bad={null,"",base+"|owner=17",base+"|body=private",base+"|emoji=hello",base+"|topic=old",base+"|watermark=x",base+"|image=old",base+"|share=true",base+"|",base.replace("BODY","TITLE"),base.replace(",BODY",""),base.replace("LAKE","BLUE"),base.replace("LEFT","RIGHT"),base.replace("STEPS","private"),base.replace("L1","L2"),base+"\n",base.replace("IMAGE","owner=17"),base+String.join("",Collections.nCopies(100,"x"))};
 for(String s:bad){try{Task63LayoutPreset.decode(s);throw new AssertionError("accepted: "+s);}catch(IllegalArgumentException expected){}}
 System.out.println("PASS: 288 unique appearance-only round trips; defensive-copy and immutable-order checks on each; "+bad.length+" invalid/imported payloads rejected. HOST JVM ONLY.");}
}

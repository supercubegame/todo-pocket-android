package com.supercubegame.pockettodo;

import android.content.Context;
import android.os.Build;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

/**
 * Dedicated opt-in instrumentation case source. It is intentionally not added
 * to any existing runner or default six-lane batch. A caller may invoke
 * run(context, log) from a separately selected instrumentation entry point.
 * The same candidate codec and the same relative asset golden pack are used by
 * the host smoke and this Android case; Java21 and Android ICU expectations are
 * separate manifest fields and are never assumed equal.
 */
final class Task64AndroidGraphemeChecks {
    private static final String ASSET_ROOT = "task64-v2/";
    private Task64AndroidGraphemeChecks() {}
    private static void need(boolean ok,String why){if(!ok)throw new AssertionError("task64-android: "+why);}
    private static String read(InputStream in)throws IOException{try(BufferedReader b=new BufferedReader(new InputStreamReader(in,StandardCharsets.UTF_8))){StringBuilder s=new StringBuilder();String x;while((x=b.readLine())!=null)s.append(x).append('\n');return s.toString();}}
    private static Task64PortableV2Codec.Spec spec(Context c,String path)throws IOException{return Task64PortableV2Codec.spec(new StringReader(read(c.getAssets().open(ASSET_ROOT+path))));}
    private static byte[] wire(Context c,String path)throws IOException{return Task64PortableV2Codec.unhex(read(c.getAssets().open(ASSET_ROOT+path)).trim());}
    private static Task64PortableV2Codec.Vector vector(List<Task64PortableV2Codec.Vector> all,String name){for(Task64PortableV2Codec.Vector v:all)if(v.name.equals(name))return v;throw new AssertionError("missing vector "+name);}

    static void run(Context context,StringBuilder log)throws Exception{
        need(Build.VERSION.SDK_INT>=26,"API26+ required");
        List<Task64PortableV2Codec.Vector> vectors=Task64PortableV2Codec.manifest(new InputStreamReader(context.getAssets().open(ASSET_ROOT+"manifest.txt"),StandardCharsets.UTF_8));
        Task64PortableV2Codec.GraphemeProvider provider=Task64AndroidGraphemeProvider::count;int passed=0;
        for(Task64PortableV2Codec.Vector v:vectors){
            Task64PortableV2Codec.Spec s=spec(context,v.file);Task64PortableV2Codec.Draft d=Task64PortableV2Codec.Draft.of(s.layout,s.runs.toArray(new Task64PortableV2Codec.Run[0]));
            int actual=provider.count(d.runs());need(actual==v.android,"Android ICU cluster count "+v.name+" actual="+actual+" expected="+v.android);
            if(v.accept){byte[] expected=wire(context,v.wire);byte[] actualWire=Task64PortableV2Codec.Codec.encode(d);need(Arrays.equals(expected,actualWire),"shared wire bytes "+v.name);need(Task64PortableV2Codec.Codec.decode(expected).equals(d),"decode preserves runs "+v.name);}
            else {boolean rejected=false;try{Task64PortableV2Codec.validateGraphemes(d,provider);}catch(IllegalArgumentException e){rejected=true;}need(rejected,"overflow accepted "+v.name);}
            log.append("TASK64_ANDROID_VECTOR ").append(v.name).append(" provider=ANDROID_ICU_ROOT clusters=").append(actual).append(" java21_manifest=").append(v.java21).append(" accept=").append(v.accept).append(" PASS\\n");passed++;
        }
        Task64PortableV2Codec.Vector limit=vector(vectors,"95-plus-zwj");Task64PortableV2Codec.Spec ls=spec(context,limit.file);Task64PortableV2Codec.Draft before=Task64PortableV2Codec.Draft.of(ls.layout,ls.runs.toArray(new Task64PortableV2Codec.Run[0]));byte[] old=Task64PortableV2Codec.Codec.encode(before);
        Task64PortableV2Codec.Edit rejected=Task64PortableV2Codec.Edit.replaceRunText(before,1,"‍💻x",provider);need(!rejected.accepted&&rejected.draft==before,"visible append rejected");need(Arrays.equals(old,Task64PortableV2Codec.Codec.encode(rejected.draft)),"rejected edit preserves prior bytes");log.append("TASK64_ANDROID_EDIT overflow_preserves_bytes PASS\\n");
        Task64PortableV2Codec.Vector normal=vector(vectors,"normal");byte[] malformed=Task64PortableV2Codec.rewriteBodyByte(wire(context,normal.wire),15,0xc3);boolean bad=false;try{Task64PortableV2Codec.Codec.decode(malformed);}catch(IOException e){bad=true;}need(bad,"malformed UTF-8 rejected");try{new Task64PortableV2Codec.Run(Task64PortableV2Codec.Style.PLAIN,"\ud800");throw new AssertionError("malformed UTF-16 accepted");}catch(IllegalArgumentException expected){}log.append("TASK64_ANDROID_CODEC malformed_unicode_rejected PASS\\n");
        Task64PortableV2Codec.Run[] tooMany=new Task64PortableV2Codec.Run[Task64PortableV2Codec.MAX_RUNS+1];for(int i=0;i<tooMany.length;i++)tooMany[i]=new Task64PortableV2Codec.Run(Task64PortableV2Codec.Style.PLAIN,"x");boolean countBad=false;try{Task64PortableV2Codec.Draft.of(Task64PortableV2Codec.Layout.FLOW,tooMany);}catch(IllegalArgumentException expected){countBad=true;}need(countBad,"run count limit rejected");boolean bytesBad=false;try{new Task64PortableV2Codec.Run(Task64PortableV2Codec.Style.PLAIN,new String(new char[Task64PortableV2Codec.MAX_RUN_BYTES+1]).replace('\0','x'));}catch(IllegalArgumentException expected){bytesBad=true;}need(bytesBad,"run byte limit rejected");log.append("TASK64_ANDROID_RESOURCE run_and_byte_limits_rejected PASS\\n");
        log.append("TASK64_ANDROID_RESULT vectors=").append(passed).append(" provider=ANDROID_ICU_ROOT shared_wire_fixture=PASS api26plus=true PASS\\n");
    }
}

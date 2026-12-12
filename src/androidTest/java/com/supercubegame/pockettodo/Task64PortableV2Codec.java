package com.supercubegame.pockettodo;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.CharBuffer;
import java.nio.charset.*;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.*;
import java.util.regex.*;

/**
 * Opt-in/test-only Task64 v2 candidate. This file is not referenced by the
 * ordinary editor/export path. Codec bytes are shared by the host and Android
 * instrumentation candidate; only grapheme providers differ.
 */
final class Task64PortableV2Codec {
    static final int MAX_GRAPHEMES=96, MAX_RUNS=96, MAX_RUN_BYTES=4096, MAX_BODY_BYTES=32768;
    private static final int MAGIC=0x50524432, VERSION=2, HASH_BYTES=32;
    private Task64PortableV2Codec(){}

    interface GraphemeProvider { int count(List<Run> runs); }
    enum Style { PLAIN(0), BOLD(1), HIGHLIGHT(2), BOLD_HIGHLIGHT(3);
        final int wire; Style(int w){wire=w;}
        static Style read(int w)throws IOException{for(Style x:values())if(x.wire==w)return x;throw new IOException("unknown style");}}
    enum Layout { FLOW(0), COMPACT(1);
        final int wire; Layout(int w){wire=w;}
        static Layout read(int w)throws IOException{for(Layout x:values())if(x.wire==w)return x;throw new IOException("unknown layout");}}
    static final class Run {
        final Style style; final String text;
        Run(Style style,String text){if(style==null)throw new IllegalArgumentException("style");if(text==null||text.length()==0)throw new IllegalArgumentException("empty run");utf8(text,MAX_RUN_BYTES);this.style=style;this.text=text;}
        @Override public boolean equals(Object o){return o instanceof Run&&style==((Run)o).style&&text.equals(((Run)o).text);}
        @Override public int hashCode(){return 31*style.hashCode()+text.hashCode();}
    }
    static final class Draft {
        final Layout layout; private final List<Run> runs;
        private Draft(Layout l,List<Run> r){layout=l;runs=Collections.unmodifiableList(new ArrayList<>(r));}
        static Draft of(Layout l,Run... r){if(l==null||r==null)throw new IllegalArgumentException("draft");List<Run>x=new ArrayList<>(Arrays.asList(r));validateShape(l,x);return new Draft(l,x);}
        List<Run> runs(){return runs;}
        @Override public boolean equals(Object o){return o instanceof Draft&&layout==((Draft)o).layout&&runs.equals(((Draft)o).runs);}
    }
    static final class Edit {
        final boolean accepted; final Draft draft; final String reason;
        private Edit(boolean a,Draft d,String why){accepted=a;draft=d;reason=why;}
        static Edit replaceRunText(Draft before,int index,String replacement,GraphemeProvider provider){
            if(before==null)return new Edit(false,null,"old draft");
            try{if(index<0||index>=before.runs.size())throw new IllegalArgumentException("run index");
                ArrayList<Run> next=new ArrayList<>(before.runs);next.set(index,new Run(next.get(index).style,replacement));
                Draft after=Draft.of(before.layout,next.toArray(new Run[0]));validateGraphemes(after,provider);return new Edit(true,after,"");
            }catch(RuntimeException e){return new Edit(false,before,e.getMessage()==null?"rejected":e.getMessage());}
        }
    }
    static final class Codec {
        static byte[] encode(Draft d)throws IOException{
            if(d==null)throw new IllegalArgumentException("draft");validateShape(d.layout,d.runs);
            ByteArrayOutputStream bytes=new ByteArrayOutputStream();DataOutputStream out=new DataOutputStream(bytes);
            out.writeInt(MAGIC);out.writeShort(VERSION);out.writeByte(d.layout.wire);out.writeByte(0);out.writeShort(d.runs.size());
            for(Run r:d.runs){out.writeByte(r.style.wire);byte[] b=utf8(r.text,MAX_RUN_BYTES);out.writeInt(b.length);out.write(b);}out.flush();
            byte[] body=bytes.toByteArray();if(body.length>MAX_BODY_BYTES)throw new IOException("body budget");byte[] result=Arrays.copyOf(body,body.length+HASH_BYTES);System.arraycopy(hash(body),0,result,body.length,HASH_BYTES);return result;
        }
        static Draft decode(byte[] wire)throws IOException{
            if(wire==null||wire.length<HASH_BYTES+10||wire.length>MAX_BODY_BYTES+HASH_BYTES)throw new IOException("wire budget");int n=wire.length-HASH_BYTES;byte[] body=Arrays.copyOf(wire,n);if(!MessageDigest.isEqual(hash(body),Arrays.copyOfRange(wire,n,wire.length)))throw new IOException("checksum");
            DataInputStream in=new DataInputStream(new ByteArrayInputStream(body));if(in.readInt()!=MAGIC||in.readUnsignedShort()!=VERSION)throw new IOException("header");Layout l=Layout.read(in.readUnsignedByte());if(in.readUnsignedByte()!=0)throw new IOException("reserved");int count=in.readUnsignedShort();if(count<1||count>MAX_RUNS)throw new IOException("run count");ArrayList<Run> rs=new ArrayList<>();
            for(int i=0;i<count;i++){Style s=Style.read(in.readUnsignedByte());int len=in.readInt();if(len<1||len>MAX_RUN_BYTES||len>in.available())throw new IOException("run budget");byte[] b=new byte[len];in.readFully(b);rs.add(new Run(s,decodeUtf8(b)));}if(in.read()!=-1)throw new IOException("trailing");return Draft.of(l,rs.toArray(new Run[0]));
        }
    }
    static void validateGraphemes(Draft d,GraphemeProvider provider){if(provider==null)throw new IllegalArgumentException("provider");if(provider.count(d.runs)>MAX_GRAPHEMES)throw new IllegalArgumentException("grapheme limit");}
    static String joined(List<Run> rs){StringBuilder b=new StringBuilder();for(Run r:rs){if(r==null)throw new IllegalArgumentException("null run");b.append(r.text);}return b.toString();}
    private static void validateShape(Layout l,List<Run> rs){if(l==null||rs==null||rs.isEmpty()||rs.size()>MAX_RUNS)throw new IllegalArgumentException("shape");for(Run r:rs)if(r==null)throw new IllegalArgumentException("null run");}
    private static byte[] utf8(String s,int max){try{ByteBuffer b=StandardCharsets.UTF_8.newEncoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).encode(CharBuffer.wrap(s));if(b.remaining()>max)throw new IllegalArgumentException("UTF-8 budget");byte[] out=new byte[b.remaining()];b.get(out);return out;}catch(CharacterCodingException e){throw new IllegalArgumentException("invalid UTF-16",e);}}
    private static String decodeUtf8(byte[] b)throws IOException{try{return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(b)).toString();}catch(CharacterCodingException e){throw new IOException("invalid UTF-8",e);}}
    private static byte[] hash(byte[] b){try{return MessageDigest.getInstance("SHA-256").digest(b);}catch(NoSuchAlgorithmException e){throw new AssertionError(e);}}
    /** Test helper: preserve the checksum while changing one encoded body byte. */
    static byte[] rewriteBodyByte(byte[] wire,int offset,int value){
        int n=wire.length-HASH_BYTES;if(offset<0||offset>=n)throw new IllegalArgumentException("body offset");
        byte[] out=wire.clone();out[offset]=(byte)value;System.arraycopy(hash(Arrays.copyOf(out,n)),0,out,n,HASH_BYTES);return out;
    }
    static String hex(byte[] b){StringBuilder s=new StringBuilder(b.length*2);for(byte x:b)s.append(String.format(Locale.ROOT,"%02x",x&255));return s.toString();}
    static byte[] unhex(String s){if((s.length()&1)!=0)throw new IllegalArgumentException("hex");byte[] b=new byte[s.length()/2];for(int i=0;i<b.length;i++)b[i]=(byte)Integer.parseInt(s.substring(i*2,i*2+2),16);return b;}

    static final class Vector {String name,file,wire;int java21,android;boolean accept;}
    static List<Vector> manifest(Reader reader)throws IOException{BufferedReader b=new BufferedReader(reader);ArrayList<Vector> out=new ArrayList<>();Vector v=null;String line;while((line=b.readLine())!=null){line=line.trim();if(line.isEmpty()||line.startsWith("#"))continue;int at=line.indexOf('=');if(at<1)throw new IOException("manifest field");String k=line.substring(0,at),x=line.substring(at+1);if(k.equals("vector")){if(v!=null)out.add(v);v=new Vector();v.name=x;}else if(v==null)throw new IOException("manifest before vector");else if(k.equals("file"))v.file=x;else if(k.equals("wire"))v.wire=x;else if(k.equals("java21_clusters"))v.java21=Integer.parseInt(x);else if(k.equals("android_icu_clusters"))v.android=Integer.parseInt(x);else if(k.equals("accept"))v.accept=Boolean.parseBoolean(x);else throw new IOException("unknown manifest field "+k);}if(v!=null)out.add(v);return out;}
    static final class Spec {Layout layout;ArrayList<Run> runs=new ArrayList<>();}
    static Spec spec(Reader reader)throws IOException{BufferedReader b=new BufferedReader(reader);Spec s=new Spec();String pending=null,line;while((line=b.readLine())!=null){if(line.startsWith("layout="))s.layout=Layout.valueOf(line.substring(7));else if(line.startsWith("run="))pending=line.substring(4);else if(line.startsWith("text=")){if(pending==null)throw new IOException("text without run");s.runs.add(new Run(Style.valueOf(pending),line.substring(5).replace("<SP>"," ")));pending=null;}else if(line.trim().isEmpty()){}else throw new IOException("unknown spec line");}if(pending!=null||s.layout==null||s.runs.isEmpty())throw new IOException("incomplete spec");return s;}

    /** Host-only smoke: Java21 Pattern \\X counts the same vector pack independently. */
    public static void main(String[] args)throws Exception{
        File root=new File(args.length==0?"src/androidTest/assets/task64-v2":args[0]);List<Vector> vs=manifest(new FileReader(new File(root,"manifest.txt")));int pass=0;Pattern x=Pattern.compile("\\X");
        for(Vector v:vs){Spec s=spec(new FileReader(new File(root,v.file)));Draft d=Draft.of(s.layout,s.runs.toArray(new Run[0]));int n=0;Matcher m=x.matcher(joined(d.runs));while(m.find())n++;if(n!=v.java21)throw new AssertionError(v.name+" Java21="+n+" expected="+v.java21);final int measured=n;if(v.accept){byte[] expected=unhex(read(new File(root,v.wire)));if(!Arrays.equals(expected,Codec.encode(d)))throw new AssertionError(v.name+" fixture wire mismatch");if(!Codec.decode(expected).equals(d))throw new AssertionError(v.name+" decode loss");}else{boolean rejected=false;try{validateGraphemes(d,r->measured);}catch(IllegalArgumentException e){rejected=true;}if(!rejected)throw new AssertionError(v.name+" overflow accepted");}System.out.println("TASK64_HOST_VECTOR "+v.name+" java21="+n+" android_icu_expected="+v.android+" accept="+v.accept+" PASS");pass++;}
        Vector limit=null;for(Vector v:vs)if(v.name.equals("95-plus-zwj"))limit=v;Spec ls=spec(new FileReader(new File(root,limit.file)));Draft before=Draft.of(ls.layout,ls.runs.toArray(new Run[0]));byte[] old=Codec.encode(before);Edit rejected=Edit.replaceRunText(before,1,"‍💻x",r->{Matcher q=x.matcher(joined(r));int z=0;while(q.find())z++;return z;});if(rejected.accepted||rejected.draft!=before||!Arrays.equals(old,Codec.encode(rejected.draft)))throw new AssertionError("rejected edit changed old wire");System.out.println("TASK64_HOST_EDIT overflow_preserves_bytes PASS");
        Vector normal=null;for(Vector v:vs)if(v.name.equals("normal"))normal=v;byte[] malformed=rewriteBodyByte(unhex(read(new File(root,normal.wire))),15,0xc3);boolean malformedRejected=false;try{Codec.decode(malformed);}catch(IOException e){malformedRejected=true;}if(!malformedRejected)throw new AssertionError("malformed UTF-8 accepted");try{new Run(Style.PLAIN,"\ud800");throw new AssertionError("malformed UTF-16 accepted");}catch(IllegalArgumentException expected){}System.out.println("TASK64_HOST_CODEC malformed_unicode_rejected PASS");
        Run[] tooMany=new Run[MAX_RUNS+1];for(int i=0;i<tooMany.length;i++)tooMany[i]=new Run(Style.PLAIN,"x");try{Draft.of(Layout.FLOW,tooMany);throw new AssertionError("run count accepted");}catch(IllegalArgumentException expected){}try{new Run(Style.PLAIN,new String(new char[MAX_RUN_BYTES+1]).replace('\0','x'));throw new AssertionError("run bytes accepted");}catch(IllegalArgumentException expected){}System.out.println("TASK64_HOST_RESOURCE run_and_byte_limits_rejected PASS");
        System.out.println("TASK64_HOST_RESULT vectors="+pass+" shared_wire_fixture=PASS android_icu_execution=NOT_RUN");
    }
    private static String read(File f)throws IOException{BufferedReader b=new BufferedReader(new FileReader(f));StringBuilder s=new StringBuilder();String x;while((x=b.readLine())!=null)s.append(x.trim());return s.toString();}
}

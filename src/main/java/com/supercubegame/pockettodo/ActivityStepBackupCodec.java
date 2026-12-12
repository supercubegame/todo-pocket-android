package com.supercubegame.pockettodo;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.*;
import java.security.*;
import java.util.*;

/** DB-only, opt-in wire for ActivityStepStore; media is intentionally excluded. */
public final class ActivityStepBackupCodec {
    private static final int MAGIC=0x50545342, VERSION=1, MAX_BYTES=1024*1024;
    private ActivityStepBackupCodec(){}
    public static final class Step {
        public final long activityId; public final String stepId; public final int position;
        public final String title; public final ActivityResumeSelector.Completion completion;
        public Step(long a,String id,int p,String t,ActivityResumeSelector.Completion c){
            if(a<=0||p<0||id==null||id.trim().isEmpty()||t==null||t.trim().isEmpty()||c==null)throw new IllegalArgumentException("invalid step row");
            activityId=a;stepId=id;position=p;title=t.trim();completion=c;
        }
    }
    public static final class State {
        public final long revision; public final List<Long> activityIds; public final List<Step> steps;
        public State(long r,List<Long> as,List<Step> ss){
            if(r<0||as==null||ss==null)throw new IllegalArgumentException("invalid step state");
            ArrayList<Long> p=new ArrayList<>();Set<Long> ps=new HashSet<>();
            for(Long a:as)if(a==null||a<=0||!ps.add(a))throw new IllegalArgumentException("duplicate or invalid activity parent");else p.add(a);
            Collections.sort(p);ArrayList<Step> x=new ArrayList<>(ss);x.sort(Comparator.comparingLong((Step q)->q.activityId).thenComparingInt(q->q.position));
            Set<String> keys=new HashSet<>();long owner=-1;int next=0;
            for(Step q:x){if(q==null||!ps.contains(q.activityId))throw new IllegalArgumentException("foreign step parent");if(q.activityId!=owner){owner=q.activityId;next=0;}if(q.position!=next++)throw new IllegalArgumentException("noncontiguous step positions");if(!keys.add(q.activityId+"\0"+q.stepId))throw new IllegalArgumentException("duplicate stable step identity");}
            revision=r;activityIds=Collections.unmodifiableList(p);steps=Collections.unmodifiableList(x);
        }
    }
    public static void requireCompatibleArchive(boolean targetHasCandidateSteps,boolean archiveHasCandidateSteps){if(targetHasCandidateSteps&&!archiveHasCandidateSteps)throw new IllegalArgumentException("paths-only archive would lose activity step IDs/completion");}
    public static byte[] encode(State s){if(s==null)throw new IllegalArgumentException("step state required");try{ByteArrayOutputStream b=new ByteArrayOutputStream();DataOutputStream o=new DataOutputStream(b);o.writeInt(MAGIC);o.writeInt(VERSION);o.writeLong(s.revision);o.writeInt(s.activityIds.size());for(Long a:s.activityIds)o.writeLong(a);o.writeInt(s.steps.size());for(Step q:s.steps){o.writeLong(q.activityId);utf(o,q.stepId);o.writeInt(q.position);utf(o,q.title);o.writeByte(tag(q.completion));}o.flush();byte[] body=b.toByteArray(),sum=sha(body),out=Arrays.copyOf(body,body.length+sum.length);System.arraycopy(sum,0,out,body.length,sum.length);if(out.length>MAX_BYTES)throw new IllegalArgumentException("step backup too large");return out;}catch(IOException e){throw new IllegalStateException(e);}}
    public static State decode(byte[] bytes){if(bytes==null||bytes.length<32||bytes.length>MAX_BYTES)throw new IllegalArgumentException("empty/large step backup");try{int n=bytes.length-32;byte[] body=Arrays.copyOf(bytes,n),sum=Arrays.copyOfRange(bytes,n,bytes.length);if(!MessageDigest.isEqual(sum,sha(body)))throw new IllegalArgumentException("step backup checksum failed");DataInputStream in=new DataInputStream(new ByteArrayInputStream(body));if(in.readInt()!=MAGIC||in.readInt()!=VERSION)throw new IllegalArgumentException("unsupported step backup");long rev=in.readLong();int np=count(in.readInt(),in.available());ArrayList<Long> parents=new ArrayList<>();for(int i=0;i<np;i++)parents.add(in.readLong());int nr=count(in.readInt(),in.available());ArrayList<Step> rows=new ArrayList<>();for(int i=0;i<nr;i++)rows.add(new Step(in.readLong(),text(in),in.readInt(),text(in),completion(in.readUnsignedByte())));if(in.available()!=0)throw new IllegalArgumentException("trailing step backup");State s=new State(rev,parents,rows);if(!MessageDigest.isEqual(bytes,encode(s)))throw new IllegalArgumentException("noncanonical step backup");return s;}catch(EOFException e){throw new IllegalArgumentException("truncated step backup",e);}catch(IOException e){throw new IllegalArgumentException("invalid step backup",e);}}
    /** Validate the complete incoming state before target deletion/replacement. */
    public static State validateRestore(State current,byte[] archive,boolean archiveHasCandidateSteps){if(current==null)throw new IllegalArgumentException("current state required");requireCompatibleArchive(!current.steps.isEmpty(),archiveHasCandidateSteps);State in=decode(archive);if(archiveHasCandidateSteps&&in.steps.isEmpty()&&!current.steps.isEmpty())throw new IllegalArgumentException("candidate archive omitted step rows");return in;}
    private static int count(int x,int avail){if(x<0||x>1000000||x>avail/4)throw new IllegalArgumentException("invalid count");return x;}
    private static void utf(DataOutputStream o,String s)throws IOException{byte[] b=s.getBytes(StandardCharsets.UTF_8);if(b.length>MAX_BYTES)throw new IllegalArgumentException("text too large");o.writeInt(b.length);o.write(b);}
    private static String text(DataInputStream i)throws IOException{int n=i.readInt();if(n<0||n>MAX_BYTES||n>i.available())throw new IllegalArgumentException("invalid text");byte[] b=new byte[n];i.readFully(b);try{return StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(b)).toString();}catch(CharacterCodingException e){throw new IllegalArgumentException("invalid UTF-8",e);}}
    private static int tag(ActivityResumeSelector.Completion c){return c==ActivityResumeSelector.Completion.UNKNOWN?0:c==ActivityResumeSelector.Completion.INCOMPLETE?1:2;}
    private static ActivityResumeSelector.Completion completion(int x){if(x==0)return ActivityResumeSelector.Completion.UNKNOWN;if(x==1)return ActivityResumeSelector.Completion.INCOMPLETE;if(x==2)return ActivityResumeSelector.Completion.COMPLETED;throw new IllegalArgumentException("invalid completion tag");}
    private static byte[] sha(byte[] b){try{return MessageDigest.getInstance("SHA-256").digest(b);}catch(NoSuchAlgorithmException e){throw new IllegalStateException(e);}}
}

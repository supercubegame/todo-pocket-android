package com.supercubegame.pockettodo;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;

/**
 * Bounded opt-in envelope for a real business-state archive plus stable steps.
 * The envelope is deliberately not a second business codec: the business bytes
 * are produced/validated by AppDatabase's existing state codec and the step
 * bytes by ActivityStepBackupCodec. BackupArchive remains the only ZIP/media
 * transport and MediaRepository remains the only immutable blob publisher.
 */
public final class ActivityStepFullArchive {
    static final int MAGIC = 0x50544641; // PTFA
    static final int VERSION = 1;
    static final int MAX_BYTES = 8 * 1024 * 1024;
    static final int MAX_STEPS = 1024 * 1024;
    private ActivityStepFullArchive() {}

    public static final class Decoded {
        public final byte[] businessState;
        public final byte[] stepState;
        public final ActivityStepBackupCodec.State steps;
        private Decoded(byte[] b, byte[] s, ActivityStepBackupCodec.State decoded) {
            businessState = b.clone(); stepState = s.clone(); steps = decoded;
        }
    }

    /** Canonical, checksummed envelope; no caller-owned array is retained. */
    public static byte[] encode(byte[] businessState, ActivityStepBackupCodec.State steps) {
        if (businessState == null || businessState.length == 0 || steps == null)
            throw new IllegalArgumentException("full archive state is required");
        byte[] stepBytes = ActivityStepBackupCodec.encode(steps);
        try {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            DataOutputStream out = new DataOutputStream(bytes);
            out.writeInt(MAGIC); out.writeInt(VERSION);
            out.writeInt(businessState.length); out.writeInt(stepBytes.length);
            out.write(businessState); out.write(stepBytes); out.flush();
            byte[] body = bytes.toByteArray(), digest = sha(body);
            if ((long) body.length + digest.length > MAX_BYTES)
                throw new IllegalArgumentException("full archive state exceeds budget");
            byte[] result = Arrays.copyOf(body, body.length + digest.length);
            System.arraycopy(digest, 0, result, body.length, digest.length);
            return result;
        } catch (IOException impossible) {
            throw new AssertionError(impossible);
        }
    }

    /** Decodes only canonical bytes. Business semantics are checked by the caller's codec. */
    public static Decoded decode(byte[] bytes) {
        if (bytes == null || bytes.length < 32 || bytes.length > MAX_BYTES)
            throw new IllegalArgumentException("empty/large full archive state");
        int bodyLength = bytes.length - 32;
        byte[] body = Arrays.copyOf(bytes, bodyLength);
        if (!MessageDigest.isEqual(Arrays.copyOfRange(bytes, bodyLength, bytes.length), sha(body)))
            throw new IllegalArgumentException("full archive checksum failed");
        try {
            DataInputStream in = new DataInputStream(new ByteArrayInputStream(body));
            if (in.readInt() != MAGIC || in.readInt() != VERSION)
                throw new IllegalArgumentException("unsupported full archive version");
            int businessLength = boundedLength(in.readInt(), in.available());
            int stepLength = boundedLength(in.readInt(), in.available());
            if (stepLength > MAX_STEPS || businessLength > MAX_BYTES ||
                    businessLength + (long) stepLength > in.available())
                throw new IllegalArgumentException("full archive section exceeds budget");
            byte[] business = new byte[businessLength], step = new byte[stepLength];
            in.readFully(business); in.readFully(step);
            if (in.available() != 0) throw new IllegalArgumentException("trailing full archive state");
            ActivityStepBackupCodec.State decoded = ActivityStepBackupCodec.decode(step);
            if (!Arrays.equals(bytes, encode(business, decoded)))
                throw new IllegalArgumentException("noncanonical full archive state");
            return new Decoded(business, step, decoded);
        } catch (EOFException e) {
            throw new IllegalArgumentException("truncated full archive state", e);
        } catch (IOException e) {
            throw new IllegalArgumentException("invalid full archive state", e);
        }
    }

    private static int boundedLength(int value, int available) {
        if (value <= 0 || value > MAX_BYTES || value > available) 
            throw new IllegalArgumentException("invalid full archive section length");
        return value;
    }

    private static byte[] sha(byte[] bytes) {
        try { return MessageDigest.getInstance("SHA-256").digest(bytes); }
        catch (NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
}

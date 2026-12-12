package com.supercubegame.pockettodo;

import android.content.Context;
import android.graphics.drawable.ColorDrawable;
import android.text.Editable;
import android.text.Selection;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ImageSpan;
import android.text.style.StyleSpan;
import android.text.style.URLSpan;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.widget.EditText;
import android.graphics.Typeface;
import java.util.ArrayList;
import java.util.List;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

/**
 * Opt-in Task64 input phase. It must be called on the Android UI thread by
 * Task64OptInPhase. The Chinese sequence is a test-driven InputConnection
 * session, not a claim about a genuine third-party IME UI.
 */
final class Task64InputConnectionChecks {
    private Task64InputConnectionChecks() {}

    static void run(Context targetActivityContext, StringBuilder log) throws Exception {
        need(android.os.Looper.myLooper() == android.os.Looper.getMainLooper(),
                "input checks require Android UI thread");
        Task64InputEditText field = new Task64InputEditText(targetActivityContext, 3);
        EditorInfo info = new EditorInfo();
        InputConnection connection = field.onCreateInputConnection(info);
        need(connection != null, "real EditText InputConnection unavailable");

        // Start with two committed clusters; pending Chinese composition is
        // allowed to exceed the eventual committed limit without truncation.
        field.seedCommitted("ab");
        field.setSelection(2);
        need(connection.setComposingText("拼音", 1), "pending composition refused");
        need("ab拼音".contentEquals(field.getText()), "pending composition was truncated");
        need(BaseInputConnectionCompat.composingStart(field.getText()) == 2,
                "pending composing range missing");
        log.append("TASK64_INPUT_MEASURE case=pending_chinese_composition graphemes=")
                .append(GraphemeCount.count(field.getText())).append(" selection=")
                .append(Selection.getSelectionStart(field.getText())).append(":")
                .append(Selection.getSelectionEnd(field.getText())).append(" text_sha256=")
                .append(textSha256(field.getText())).append(" provisional=true genuine_ime_ui=false\n");
        log.append("TASK64_INPUT_CASE pending_chinese_composition_not_truncated PASS\n");

        // The same test-driven session commits at the boundary: ab + 中 = 3.
        need(connection.commitText("中", 1), "boundary commit refused");
        need("ab中".contentEquals(field.getText()), "boundary commit text mismatch");
        need(GraphemeCount.count(field.getText()) == 3, "boundary is not exactly three clusters");
        log.append("TASK64_INPUT_MEASURE case=boundary_commit graphemes=")
                .append(GraphemeCount.count(field.getText())).append(" selection=")
                .append(Selection.getSelectionStart(field.getText())).append(":")
                .append(Selection.getSelectionEnd(field.getText())).append(" text_sha256=")
                .append(textSha256(field.getText())).append(" provisional=false genuine_ime_ui=false\n");
        log.append("TASK64_INPUT_CASE boundary_commit_accepts_previous_text PASS\n");

        // Seed a committed styled run, then create provisional over-limit text.
        field.seedCommitted("abc");
        Editable editable = field.getText();
        StyleSpan bold = new StyleSpan(Typeface.BOLD);
        editable.setSpan(bold, 0, 3, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        field.setSelection(3);
        field.checkpointCommitted();
        int selectionStart = Selection.getSelectionStart(editable);
        int selectionEnd = Selection.getSelectionEnd(editable);
        SpanSnapshot beforeRun = oneCommittedSpan(editable,bold,log,"before");
        need(connection.setComposingText("拼音", 1), "over-limit provisional composition refused");
        need("abc拼音".contentEquals(field.getText()), "provisional composition unexpectedly truncated");
        // Commit would create four clusters. The adapter must consume the
        // refusal and restore abc plus the old selection and exact span object.
        need(connection.commitText("界", 1), "over-limit commit was not consumed");
        need("abc".contentEquals(field.getText()),
                "commit refusal left provisional over-limit text visible");
        need(selectionStart == Selection.getSelectionStart(field.getText())
                        && selectionEnd == Selection.getSelectionEnd(field.getText()),
                "commit refusal changed selection");
        SpanSnapshot afterRun = oneCommittedSpan(field.getText(),bold,log,"after");
        need(beforeRun.sameIdentityAndRange(afterRun),
                "commit refusal changed existing style run");
        log.append("TASK64_INPUT_MEASURE case=over_limit_commit graphemes=")
                .append(GraphemeCount.count(field.getText())).append(" selection=")
                .append(Selection.getSelectionStart(field.getText())).append(":")
                .append(Selection.getSelectionEnd(field.getText())).append(" text_sha256=")
                .append(textSha256(field.getText())).append(" unchanged_bytes=true style_run_same=true genuine_ime_ui=false\n");
        log.append("TASK64_INPUT_CASE over_limit_commit_restores_last_committed_state PASS\n");

        // The source fixture is styled, but pasteSynthetic accepts text only.
        SpannableString fixture = new SpannableString("文");
        fixture.setSpan(new StyleSpan(Typeface.BOLD), 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        fixture.setSpan(new URLSpan("https://synthetic.invalid/"), 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        fixture.setSpan(new ImageSpan(new ColorDrawable(0xffff0000)), 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        field.seedCommitted("ab");
        field.setSelection(2);
        need(field.pasteSynthetic(fixture), "synthetic paste refused");
        need("ab文".contentEquals(field.getText()), "synthetic paste text mismatch");
        need(contentSpans(field.getText(),log,"paste").isEmpty(),
                "synthetic paste imported style/image/URL metadata");
        log.append("TASK64_INPUT_MEASURE case=synthetic_styled_paste graphemes=")
                .append(GraphemeCount.count(field.getText())).append(" selection=")
                .append(Selection.getSelectionStart(field.getText())).append(":")
                .append(Selection.getSelectionEnd(field.getText())).append(" inserted_spans=0 source_spans=3")
                .append(" source_kind=synthetic_fixture genuine_ime_ui=false text_sha256=")
                .append(textSha256(field.getText())).append("\n");
        log.append("TASK64_INPUT_CASE synthetic_styled_paste_plain_text_only PASS\n");

        // Explicit 96-visible-character boundary using the shared Android ICU
        // provider: 95 ASCII clusters plus one ZWJ emoji cluster.
        Task64InputEditText boundary = new Task64InputEditText(targetActivityContext, 96);
        boundary.seedCommitted(repeat('a', 95));
        boundary.setSelection(boundary.length());
        InputConnection boundaryConnection = boundary.onCreateInputConnection(new EditorInfo());
        String emoji = "👩‍💻";
        need(boundaryConnection.setComposingText(emoji, 1),
                "96-boundary composition refused");
        need(boundary.length() == 95 + emoji.length()
                        && GraphemeCount.count(boundary.getText()) == 96,
                "96-boundary composition did not remain visible");
        need(boundaryConnection.finishComposingText(),
                "finishComposingText did not accept exact 96 boundary");
        need(GraphemeCount.count(boundary.getText()) == 96
                        && BaseInputConnectionCompat.composingStart(boundary.getText()) < 0,
                "finishComposingText did not finalize exact 96 boundary");
        boundary.setSelection(boundary.length());
        need(boundaryConnection.setComposingText("界", 1),
                "97th provisional composition refused");
        need(GraphemeCount.count(boundary.getText()) == 97,
                "97th provisional composition was truncated");
        need(boundaryConnection.finishComposingText(),
                "over-limit finishComposingText was not consumed");
        need(GraphemeCount.count(boundary.getText()) == 96,
                "over-limit finishComposingText left provisional text");
        boundary.setSelection(boundary.length());
        need(boundaryConnection.setComposingText("界", 1),
                "97th commit composition refused");
        need(boundaryConnection.commitText("界", 1),
                "over-limit commitText was not consumed");
        need(GraphemeCount.count(boundary.getText()) == 96,
                "over-limit commitText left provisional text");
        log.append("TASK64_INPUT_MEASURE case=visible_96_boundary graphemes=96 finish=accepted commit=refused")
                .append(" exact_visible_clusters=true genuine_ime_ui=false text_sha256=")
                .append(textSha256(boundary.getText())).append("\n");
        log.append("TASK64_INPUT_CASE visible_96_finish_vs_commit_boundary PASS\n");
        log.append("TASK64_INPUT_SCOPE target_activity_context=true test_driven_input_connection=true third_party_chinese_ime_ui=false genuine_ime_ui=false system_clipboard_read=false PASS\n");
    }

    private static SpanSnapshot oneCommittedSpan(Spanned text,StyleSpan expected,StringBuilder log,String phase) {
        List<SpanSnapshot> spans=contentSpans(text,log,phase);
        need(spans.size()==1 && spans.get(0).object==expected && spans.get(0).start==0 && spans.get(0).end==3
                && spans.get(0).flags==Spanned.SPAN_EXCLUSIVE_EXCLUSIVE,"committed bold span identity/range/flags: "+phase+" count="+spans.size());
        return spans.get(0);
    }
    private static List<SpanSnapshot> contentSpans(Spanned text,StringBuilder log,String phase) {
        ArrayList<SpanSnapshot> out=new ArrayList<>();
        for(Object object:text.getSpans(0,text.length(),Object.class)) {
            boolean content=object instanceof android.text.style.CharacterStyle || object instanceof android.text.style.ParagraphStyle || object instanceof android.text.Annotation;
            log.append("TASK64_SPAN phase=").append(phase).append(" class=").append(object.getClass().getName())
                .append(" range=").append(text.getSpanStart(object)).append(":").append(text.getSpanEnd(object))
                .append(" flags=").append(text.getSpanFlags(object)).append(" content=").append(content).append('\n');
            if(!content) continue;
            out.add(new SpanSnapshot(object, text.getSpanStart(object), text.getSpanEnd(object),
                    text.getSpanFlags(object)));
        }
        return out;
    }

    private static String textSha256(CharSequence text) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                    .digest(text.toString().getBytes(StandardCharsets.UTF_8));
            StringBuilder out = new StringBuilder(64);
            for (byte value : digest) out.append(String.format(java.util.Locale.ROOT, "%02x", value & 255));
            return out.toString();
        } catch (Exception error) {
            throw new AssertionError(error);
        }
    }

    private static String repeat(char value, int count) {
        char[] chars = new char[count];
        java.util.Arrays.fill(chars, value);
        return new String(chars);
    }

    private static void need(boolean ok, String why) {
        if (!ok) throw new AssertionError("task64-input: " + why);
    }

    private static final class SpanSnapshot {
        final Object object; final int start; final int end; final int flags;
        SpanSnapshot(Object object, int start, int end, int flags) {
            this.object = object; this.start = start; this.end = end; this.flags = flags;
        }
        boolean sameIdentityAndRange(SpanSnapshot that) {
            return that != null && object == that.object && start == that.start
                    && end == that.end && flags == that.flags;
        }
    }

    private static final class BaseInputConnectionCompat {
        static int composingStart(Editable e) {
            return android.view.inputmethod.BaseInputConnection.getComposingSpanStart(e);
        }
    }

    private static final class GraphemeCount {
        static int count(CharSequence text) {
            ArrayList<Task64PortableV2Codec.Run> runs = new ArrayList<>();
            if (text.length() > 0) runs.add(new Task64PortableV2Codec.Run(
                    Task64PortableV2Codec.Style.PLAIN, text.toString()));
            return Task64AndroidGraphemeProvider.count(runs);
        }
    }
}

package com.supercubegame.pockettodo;

import android.content.Context;
import android.text.Editable;
import android.text.InputFilter;
import android.text.Selection;
import android.text.Spanned;
import android.view.inputmethod.BaseInputConnection;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputConnectionWrapper;
import android.widget.EditText;
import java.util.ArrayList;
import java.util.List;

/**
 * Opt-in/test-only native input adapter. It is intentionally not referenced by
 * NoteEditorScreen or any default runner. Grapheme decisions use the existing
 * Task64AndroidGraphemeProvider/Task64PortableV2Codec contract in this package;
 * this adapter has no independent segmentation implementation.
 */
final class Task64InputEditText extends EditText {
    private final Task64PortableV2Codec.GraphemeProvider graphemes;
    private final int limit;
    private boolean internalMutation;
    private CommittedState committed;

    Task64InputEditText(Context context, int limit) {
        super(context);
        if (limit < 0) throw new IllegalArgumentException("negative grapheme limit");
        this.limit = limit;
        this.graphemes = Task64AndroidGraphemeProvider::count;
        setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        setFilters(new InputFilter[]{new GuardFilter()});
        committed = captureCommitted();
    }

    /** Synthetic test fixture only; bypasses policy and establishes committed state. */
    void seedCommitted(CharSequence value) {
        mutate(() -> super.setText(value == null ? "" : value.toString(), BufferType.EDITABLE));
        setSelection(length());
        committed = captureCommitted();
    }

    /** Test fixture hook: checkpoint text/spans/selection as the last committed state. */
    void checkpointCommitted() { committed = captureCommitted(); }

    /** Supplies text directly; never reads the system clipboard. */
    boolean pasteSynthetic(CharSequence fixture) {
        String plain = fixture == null ? "" : fixture.toString();
        Editable e = getText();
        int start = Selection.getSelectionStart(e), end = Selection.getSelectionEnd(e);
        if (start < 0 || end < 0) start = end = e.length();
        if (start > end) { int t = start; start = end; end = t; }
        if (!accept(e, start, end, plain, Task64PortableV2CodecOrigin.PASTE)) return false;
        final int from = start, to = end;
        mutate(() -> e.replace(from, to, plain));
        committed = captureCommitted();
        return true;
    }

    @Override public InputConnection onCreateInputConnection(EditorInfo outAttrs) {
        InputConnection delegate = super.onCreateInputConnection(outAttrs);
        if (delegate == null) return null;
        return new InputConnectionWrapper(delegate, false) {
            @Override public boolean setComposingText(CharSequence text, int cursorPosition) {
                String value = text == null ? "" : text.toString();
                Editable e = getText();
                int[] range = composingOrSelection(e);
                // Composition is provisional: allow it without truncation. If a
                // test provider rejects for another reason, consume it unchanged.
                if (!accept(e, range[0], range[1], value, Task64PortableV2CodecOrigin.COMPOSING)) return true;
                boolean old = internalMutation;
                internalMutation = true;
                try { return super.setComposingText(text == null ? "" : text, cursorPosition); }
                finally { internalMutation = old; }
            }

            @Override public boolean finishComposingText() {
                Editable e = getText();
                int start = BaseInputConnection.getComposingSpanStart(e);
                int end = BaseInputConnection.getComposingSpanEnd(e);
                if (start >= 0 && end >= start
                        && graphemes.count(singleRun(e.toString())) > limit) {
                    restoreCommitted();
                    return true;
                }
                boolean old = internalMutation;
                internalMutation = true;
                try {
                    boolean result = super.finishComposingText();
                    if (result) committed = captureCommitted();
                    return result;
                } finally { internalMutation = old; }
            }

            @Override public boolean commitText(CharSequence text, int cursorPosition) {
                String value = text == null ? "" : text.toString();
                Editable e = getText();
                int[] range = composingOrSelection(e);
                if (!accept(e, range[0], range[1], value, Task64PortableV2CodecOrigin.COMMIT)) {
                    // A refused commit must restore the last committed snapshot,
                    // not leave the provisional composing text visible.
                    restoreCommitted();
                    return true;
                }
                boolean old = internalMutation;
                internalMutation = true;
                try {
                    boolean result = super.commitText(value, cursorPosition);
                    if (result) committed = captureCommitted();
                    return result;
                } finally { internalMutation = old; }
            }
        };
    }

    private final class GuardFilter implements InputFilter {
        @Override public CharSequence filter(CharSequence source, int start, int end,
                                              Spanned dest, int dstart, int dend) {
            if (internalMutation) return null;
            String value = source == null ? "" : source.subSequence(start, end).toString();
            return accept(dest, dstart, dend, value, Task64PortableV2CodecOrigin.TYPING)
                    ? null : "";
        }
    }

    private boolean accept(CharSequence current, int start, int end, String replacement,
                           Task64PortableV2CodecOrigin origin) {
        if (origin == Task64PortableV2CodecOrigin.COMPOSING) return true;
        if (start < 0 || end < start || end > current.length()) return false;
        StringBuilder candidate = new StringBuilder(current.length() - (end - start)
                + replacement.length());
        candidate.append(current, 0, start).append(replacement).append(current, end, current.length());
        int count = graphemes.count(singleRun(candidate.toString()));
        return count <= limit;
    }

    private List<Task64PortableV2Codec.Run> singleRun(String text) {
        ArrayList<Task64PortableV2Codec.Run> runs = new ArrayList<>();
        if (!text.isEmpty()) runs.add(new Task64PortableV2Codec.Run(
                Task64PortableV2Codec.Style.PLAIN, text));
        return runs;
    }

    private static int[] composingOrSelection(Editable e) {
        int start = BaseInputConnection.getComposingSpanStart(e);
        int end = BaseInputConnection.getComposingSpanEnd(e);
        if (start >= 0 && end >= start) return new int[]{start, end};
        start = Selection.getSelectionStart(e); end = Selection.getSelectionEnd(e);
        if (start < 0 || end < 0) start = end = e.length();
        if (start > end) { int t = start; start = end; end = t; }
        return new int[]{start, end};
    }

    private void mutate(Runnable action) {
        boolean old = internalMutation; internalMutation = true;
        try { action.run(); } finally { internalMutation = old; }
    }

    private CommittedState captureCommitted() {
        Editable e = getText();
        ArrayList<SpanState> spans = new ArrayList<>();
        for (Object span : e.getSpans(0, e.length(), Object.class)) {
            if (span == Selection.SELECTION_START || span == Selection.SELECTION_END) continue;
            int start = e.getSpanStart(span), end = e.getSpanEnd(span);
            if (start >= 0 && end >= start) spans.add(new SpanState(span, start, end, e.getSpanFlags(span)));
        }
        return new CommittedState(e.toString(), Selection.getSelectionStart(e),
                Selection.getSelectionEnd(e), spans);
    }

    private void restoreCommitted() {
        if (committed == null) return;
        mutate(() -> {
            Editable e = getText();
            e.clearSpans();
            e.replace(0, e.length(), committed.text);
            for (SpanState span : committed.spans) {
                int start = Math.min(span.start, e.length()), end = Math.min(span.end, e.length());
                if (start <= end) e.setSpan(span.object, start, end, span.flags);
            }
            int start = Math.max(0, Math.min(committed.selectionStart, e.length()));
            int end = Math.max(0, Math.min(committed.selectionEnd, e.length()));
            Selection.setSelection(e, start, end);
        });
    }

    private static final class SpanState {
        final Object object; final int start, end, flags;
        SpanState(Object object, int start, int end, int flags) {
            this.object = object; this.start = start; this.end = end; this.flags = flags;
        }
    }

    private static final class CommittedState {
        final String text; final int selectionStart, selectionEnd; final List<SpanState> spans;
        CommittedState(String text, int selectionStart, int selectionEnd, List<SpanState> spans) {
            this.text = text; this.selectionStart = selectionStart; this.selectionEnd = selectionEnd;
            this.spans = spans;
        }
    }

    enum Task64PortableV2CodecOrigin { TYPING, PASTE, COMPOSING, COMMIT }
}

package com.supercubegame.pockettodo;

import android.os.Build;
import android.icu.text.BreakIterator;
import java.util.List;
import java.util.Locale;

/**
 * Opt-in Task64 candidate provider. This is the actual Android ICU public API,
 * not a Java21 regex substitute. API26+ is an explicit execution boundary.
 */
final class Task64AndroidGraphemeProvider {
    static final String PROVIDER = "Android API26+ android.icu.text.BreakIterator ROOT";
    private Task64AndroidGraphemeProvider() {}
    static int count(List<Task64PortableV2Codec.Run> runs) {
        if (Build.VERSION.SDK_INT < 26) throw new IllegalStateException("Task64 candidate requires API26+");
        String text = Task64PortableV2Codec.joined(runs);
        BreakIterator iterator = BreakIterator.getCharacterInstance(Locale.ROOT);
        iterator.setText(text);
        int count = 0;
        while (iterator.next() != BreakIterator.DONE) count++;
        return count;
    }
}

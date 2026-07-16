package com.chatsystem.util;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

/**
 * TTS 文本分段：按句切分，避免单次合成过长被上游截断。
 */
public final class TtsTextSegmenter {

    private static final int DEFAULT_MAX_CHARS = 80;
    private static final int MIN_CHARS = 8;
    private static final Pattern SENTENCE_END = Pattern.compile("(?<=[。！？；!?;\\n…])");
    private static final Pattern SOFT_BREAK = Pattern.compile("(?<=[，、,：:])");

    private TtsTextSegmenter() {}

    public static List<String> split(String text) {
        return split(text, DEFAULT_MAX_CHARS);
    }

    public static List<String> split(String text, int maxChars) {
        String raw = text == null ? "" : text.trim();
        if (raw.isEmpty()) {
            return List.of();
        }
        int limit = Math.max(20, maxChars <= 0 ? DEFAULT_MAX_CHARS : maxChars);

        String[] pieces = SENTENCE_END.split(raw);
        List<String> chunks = new ArrayList<>();
        for (String piece : pieces) {
            String p = piece == null ? "" : piece.trim();
            if (p.isEmpty()) continue;
            if (p.length() <= limit) {
                chunks.add(p);
                continue;
            }
            String[] soft = SOFT_BREAK.split(p);
            StringBuilder buf = new StringBuilder();
            for (String part : soft) {
                String s = part == null ? "" : part.trim();
                if (s.isEmpty()) continue;
                if (buf.length() == 0) {
                    buf.append(s);
                } else if (buf.length() + s.length() <= limit) {
                    buf.append(s);
                } else {
                    hardCutInto(chunks, buf.toString(), limit);
                    buf.setLength(0);
                    buf.append(s);
                }
            }
            if (buf.length() > 0) {
                hardCutInto(chunks, buf.toString(), limit);
            }
        }
        if (chunks.isEmpty()) {
            hardCutInto(chunks, raw, limit);
        }
        return mergeShort(chunks, limit);
    }

    private static void hardCutInto(List<String> out, String text, int limit) {
        if (text.length() <= limit) {
            out.add(text);
            return;
        }
        for (int i = 0; i < text.length(); i += limit) {
            out.add(text.substring(i, Math.min(text.length(), i + limit)));
        }
    }

    private static List<String> mergeShort(List<String> chunks, int limit) {
        if (chunks.isEmpty()) return chunks;
        List<String> merged = new ArrayList<>();
        String buf = chunks.get(0);
        for (int i = 1; i < chunks.size(); i++) {
            String nxt = chunks.get(i);
            if (buf.length() < MIN_CHARS && buf.length() + nxt.length() <= limit) {
                buf = buf + nxt;
            } else {
                merged.add(buf);
                buf = nxt;
            }
        }
        merged.add(buf);
        return merged;
    }
}

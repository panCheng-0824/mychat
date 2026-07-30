package com.chatsystem.util;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;

/**
 * TTS 文本分段：按句末标点切分（。！？；!?;…）+ 软断点（，,：:），
 * 与 Python split_tts_segments 保持一致。
 */
public final class TtsTextSegmenter {

    private static final int DEFAULT_MAX_CHARS = 200;

    private TtsTextSegmenter() {}

    public static List<String> split(String text) {
        return split(text, DEFAULT_MAX_CHARS);
    }

    public static List<String> split(String text, int maxChars) {
        String raw = text == null ? "" : text.trim();
        if (raw.isEmpty()) {
            return List.of();
        }
        int limit = Math.max(40, maxChars <= 0 ? DEFAULT_MAX_CHARS : maxChars);

        // ★ 先按句末标点切开
        List<String> pieces = splitBySentenceEnd(raw);
        if (pieces.isEmpty()) {
            pieces = List.of(raw);
        }

        List<String> chunks = new ArrayList<>();
        for (String piece : pieces) {
            if (piece.length() <= limit) {
                chunks.add(piece);
            } else {
                // 超长再按软断点（，,：:）切
                List<String> soft = splitBySoftBreak(piece);
                StringBuilder buf = new StringBuilder();
                for (String part : soft.isEmpty() ? List.of(piece) : soft) {
                    if (buf.isEmpty()) {
                        buf.append(part);
                    } else if (buf.length() + part.length() <= limit) {
                        buf.append(part);
                    } else {
                        hardCutAdd(chunks, buf.toString(), limit);
                        buf.setLength(0);
                        buf.append(part);
                    }
                }
                if (!buf.isEmpty()) {
                    hardCutAdd(chunks, buf.toString(), limit);
                }
            }
        }

        return mergeShort(chunks, limit);
    }

    /** 按句末标点切分，保留标点跟在尾部 */
    private static final Pattern SENTENCE_END = Pattern.compile(
        "(?<=[。！？；!?;…\\n])");
    private static List<String> splitBySentenceEnd(String text) {
        String[] parts = SENTENCE_END.split(text);
        List<String> result = new ArrayList<>();
        for (String p : parts) {
            String trimmed = p.trim();
            if (!trimmed.isEmpty()) {
                result.add(trimmed);
            }
        }
        return result;
    }

    /** 按逗号等软断点切分 */
    private static final Pattern SOFT_BREAK = Pattern.compile(
        "(?<=[，、,：:])");
    private static List<String> splitBySoftBreak(String text) {
        String[] parts = SOFT_BREAK.split(text);
        List<String> result = new ArrayList<>();
        for (String p : parts) {
            String trimmed = p.trim();
            if (!trimmed.isEmpty()) {
                result.add(trimmed);
            }
        }
        return result;
    }

    /** 硬切：超过上限直接按字符数切 */
    private static void hardCutAdd(List<String> out, String text, int limit) {
        if (text.length() <= limit) {
            out.add(text);
        } else {
            for (int i = 0; i < text.length(); i += limit) {
                out.add(text.substring(i, Math.min(text.length(), i + limit)));
            }
        }
    }

    /** 过短片段（<8字符）向后合并 */
    private static final int MIN_CHARS = 8;
    private static List<String> mergeShort(List<String> chunks, int maxChars) {
        if (chunks.isEmpty()) return chunks;
        List<String> merged = new ArrayList<>();
        StringBuilder buf = new StringBuilder(chunks.get(0));
        for (int i = 1; i < chunks.size(); i++) {
            String next = chunks.get(i);
            if (buf.length() < MIN_CHARS && buf.length() + next.length() <= maxChars) {
                buf.append(next);
            } else {
                merged.add(buf.toString());
                buf.setLength(0);
                buf.append(next);
            }
        }
        merged.add(buf.toString());
        return merged;
    }
}

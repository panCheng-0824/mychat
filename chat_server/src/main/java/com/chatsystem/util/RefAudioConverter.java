package com.chatsystem.util;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Base64;
import java.util.concurrent.TimeUnit;

/**
 * 将任意常见音频转为 PCM16 WAV，供 oMLX Qwen3-TTS Base 克隆使用。
 * <p>oMLX 会把 ref_audio 写到固定 .wav 后缀临时文件；若内容实际是 mp3 会报
 * could not open/decode file。
 */
public final class RefAudioConverter {

    private static final Logger log = LoggerFactory.getLogger(RefAudioConverter.class);
    private static final byte[] RIFF = {'R', 'I', 'F', 'F'};
    private static final byte[] ID3 = {'I', 'D', '3'};

    private RefAudioConverter() {}

    /** 若已是 WAV 则原样返回；否则尝试 ffmpeg 转为 24kHz mono PCM16 WAV。 */
    public static byte[] ensureWav(byte[] audioBytes) {
        if (audioBytes == null || audioBytes.length == 0) {
            throw new IllegalArgumentException("参考音频为空");
        }
        if (looksLikeWav(audioBytes)) {
            return audioBytes;
        }
        return convertWithFfmpeg(audioBytes);
    }

    public static String ensureWavBase64(byte[] audioBytes) {
        return Base64.getEncoder().encodeToString(ensureWav(audioBytes));
    }

    private static boolean looksLikeWav(byte[] bytes) {
        if (bytes.length < 12) return false;
        return bytes[0] == RIFF[0] && bytes[1] == RIFF[1] && bytes[2] == RIFF[2] && bytes[3] == RIFF[3]
                && bytes[8] == 'W' && bytes[9] == 'A' && bytes[10] == 'V' && bytes[11] == 'E';
    }

    private static boolean looksLikeMp3(byte[] bytes) {
        if (bytes.length < 3) return false;
        if (bytes[0] == ID3[0] && bytes[1] == ID3[1] && bytes[2] == ID3[2]) return true;
        // MPEG frame sync 0xFFEx
        int b0 = bytes[0] & 0xFF;
        int b1 = bytes[1] & 0xFF;
        return b0 == 0xFF && (b1 & 0xE0) == 0xE0;
    }

    private static byte[] convertWithFfmpeg(byte[] audioBytes) {
        Path in = null;
        Path out = null;
        try {
            String inSuffix = looksLikeMp3(audioBytes) ? ".mp3"
                    : (hasOggHeader(audioBytes) ? ".ogg"
                    : (hasWebmHeader(audioBytes) ? ".webm" : ".bin"));
            in = Files.createTempFile("tts-ref-in-", inSuffix);
            out = Files.createTempFile("tts-ref-out-", ".wav");
            Files.write(in, audioBytes);

            ProcessBuilder pb = new ProcessBuilder(
                    resolveFfmpeg(),
                    "-y", "-hide_banner", "-loglevel", "error",
                    "-i", in.toAbsolutePath().toString(),
                    "-ac", "1",
                    "-ar", "24000",
                    "-c:a", "pcm_s16le",
                    out.toAbsolutePath().toString()
            );
            pb.redirectErrorStream(true);
            Process p = pb.start();
            String output;
            try (InputStream is = p.getInputStream()) {
                output = new String(is.readAllBytes());
            }
            boolean finished = p.waitFor(60, TimeUnit.SECONDS);
            if (!finished) {
                p.destroyForcibly();
                throw new IllegalStateException("参考音频转 WAV 超时");
            }
            if (p.exitValue() != 0) {
                log.error("ffmpeg 转码失败: exit={}, out={}", p.exitValue(), output);
                throw new IllegalStateException("参考音频转 WAV 失败，请改用 WAV 上传。详情: " + trim(output));
            }
            byte[] wav = Files.readAllBytes(out);
            if (!looksLikeWav(wav)) {
                throw new IllegalStateException("转码结果不是有效 WAV");
            }
            log.info("参考音频已转 WAV: inBytes={}, outBytes={}, suffix={}", audioBytes.length, wav.length, inSuffix);
            return wav;
        } catch (IllegalStateException | IllegalArgumentException e) {
            throw e;
        } catch (Exception e) {
            throw new IllegalStateException("参考音频转 WAV 失败（需本机安装 ffmpeg）: " + e.getMessage(), e);
        } finally {
            deleteQuietly(in);
            deleteQuietly(out);
        }
    }

    private static String resolveFfmpeg() {
        String env = System.getenv("FFMPEG_PATH");
        if (env != null && !env.isBlank()) {
            return env.trim();
        }
        // 常见路径优先，避免 PATH 不含 conda
        String[] candidates = {
                "ffmpeg",
                "/opt/homebrew/bin/ffmpeg",
                "/usr/local/bin/ffmpeg",
                System.getProperty("user.home") + "/miniconda3/bin/ffmpeg",
                System.getProperty("user.home") + "/anaconda3/bin/ffmpeg"
        };
        for (String c : candidates) {
            if ("ffmpeg".equals(c)) {
                continue; // 留给 ProcessBuilder PATH 解析
            }
            if (Files.isExecutable(Path.of(c))) {
                return c;
            }
        }
        return "ffmpeg";
    }

    private static boolean hasOggHeader(byte[] bytes) {
        return bytes.length >= 4 && bytes[0] == 'O' && bytes[1] == 'g' && bytes[2] == 'g' && bytes[3] == 'S';
    }

    private static boolean hasWebmHeader(byte[] bytes) {
        // EBML header 0x1A45DFA3
        return bytes.length >= 4
                && (bytes[0] & 0xFF) == 0x1A
                && (bytes[1] & 0xFF) == 0x45
                && (bytes[2] & 0xFF) == 0xDF
                && (bytes[3] & 0xFF) == 0xA3;
    }

    private static void deleteQuietly(Path path) {
        if (path == null) return;
        try {
            Files.deleteIfExists(path);
        } catch (IOException ignored) {
            // ignore
        }
    }

    private static String trim(String s) {
        if (s == null) return "";
        String t = s.trim();
        return t.length() > 200 ? t.substring(0, 200) : t;
    }
}

package com.chatsystem.util;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.Base64;

/**
 * 简单 WAV(PCM16) 拼接工具：用于分段 TTS 后合并为一段可播放音频。
 */
public final class WavAudioUtils {

    private WavAudioUtils() {}

    public static byte[] decodeBase64Audio(String base64) {
        if (base64 == null || base64.isBlank()) return new byte[0];
        String raw = base64.trim();
        if (raw.startsWith("data:") && raw.contains(",")) {
            raw = raw.substring(raw.indexOf(',') + 1);
        }
        return Base64.getDecoder().decode(raw);
    }

    /** 若均为 PCM16 WAV，则拼接 data chunk；否则返回 null。 */
    public static byte[] concatWavPcm16(byte[]... wavFiles) {
        if (wavFiles == null || wavFiles.length == 0) return null;
        int channels = -1;
        int sampleRate = -1;
        int bits = -1;
        ByteArrayOutputStream pcm = new ByteArrayOutputStream();
        for (byte[] wav : wavFiles) {
            if (wav == null || wav.length < 44) return null;
            if (!isRiffWave(wav)) return null;
            int ch = u16(wav, 22);
            int sr = u32(wav, 24);
            int bps = u16(wav, 34);
            if (channels < 0) {
                channels = ch;
                sampleRate = sr;
                bits = bps;
            } else if (ch != channels || sr != sampleRate || bps != bits) {
                return null;
            }
            if (bits != 16) return null;
            int dataOffset = findDataChunk(wav);
            if (dataOffset < 0) return null;
            int dataSize = u32(wav, dataOffset + 4);
            int dataStart = dataOffset + 8;
            if (dataStart + dataSize > wav.length) {
                dataSize = wav.length - dataStart;
            }
            pcm.write(wav, dataStart, Math.max(0, dataSize));
        }
        byte[] pcmBytes = pcm.toByteArray();
        return wrapPcm16Wav(pcmBytes, sampleRate, channels);
    }

    public static byte[] wrapPcm16Wav(byte[] pcm, int sampleRate, int channels) {
        int dataLen = pcm == null ? 0 : pcm.length;
        byte[] out = new byte[44 + dataLen];
        // RIFF header
        System.arraycopy("RIFF".getBytes(), 0, out, 0, 4);
        writeU32(out, 4, 36 + dataLen);
        System.arraycopy("WAVE".getBytes(), 0, out, 8, 4);
        System.arraycopy("fmt ".getBytes(), 0, out, 12, 4);
        writeU32(out, 16, 16);
        writeU16(out, 20, 1); // PCM
        writeU16(out, 22, channels);
        writeU32(out, 24, sampleRate);
        writeU32(out, 28, sampleRate * channels * 2);
        writeU16(out, 32, channels * 2);
        writeU16(out, 34, 16);
        System.arraycopy("data".getBytes(), 0, out, 36, 4);
        writeU32(out, 40, dataLen);
        if (dataLen > 0) {
            System.arraycopy(pcm, 0, out, 44, dataLen);
        }
        return out;
    }

    private static boolean isRiffWave(byte[] wav) {
        return wav.length >= 12
                && wav[0] == 'R' && wav[1] == 'I' && wav[2] == 'F' && wav[3] == 'F'
                && wav[8] == 'W' && wav[9] == 'A' && wav[10] == 'V' && wav[11] == 'E';
    }

    private static int findDataChunk(byte[] wav) {
        int pos = 12;
        while (pos + 8 <= wav.length) {
            String id = new String(Arrays.copyOfRange(wav, pos, pos + 4));
            int size = u32(wav, pos + 4);
            if ("data".equals(id)) return pos;
            pos += 8 + size;
            if (size % 2 == 1) pos += 1; // pad
        }
        return -1;
    }

    private static int u16(byte[] b, int off) {
        return ByteBuffer.wrap(b, off, 2).order(ByteOrder.LITTLE_ENDIAN).getShort() & 0xffff;
    }

    private static int u32(byte[] b, int off) {
        return ByteBuffer.wrap(b, off, 4).order(ByteOrder.LITTLE_ENDIAN).getInt();
    }

    private static void writeU16(byte[] b, int off, int v) {
        b[off] = (byte) (v & 0xff);
        b[off + 1] = (byte) ((v >> 8) & 0xff);
    }

    private static void writeU32(byte[] b, int off, int v) {
        b[off] = (byte) (v & 0xff);
        b[off + 1] = (byte) ((v >> 8) & 0xff);
        b[off + 2] = (byte) ((v >> 16) & 0xff);
        b[off + 3] = (byte) ((v >> 24) & 0xff);
    }
}

package com.chatsystem.dto.voice;

/**
 * 流式 ASR —— 返回增量/最终识别结果。
 */
public class VoiceRealtimeAsrResp {
    private String text;
    private boolean partial;
    private long latencyMs;

    public String getText() { return text; }
    public void setText(String text) { this.text = text; }

    public boolean isPartial() { return partial; }
    public void setPartial(boolean partial) { this.partial = partial; }

    public long getLatencyMs() { return latencyMs; }
    public void setLatencyMs(long latencyMs) { this.latencyMs = latencyMs; }
}

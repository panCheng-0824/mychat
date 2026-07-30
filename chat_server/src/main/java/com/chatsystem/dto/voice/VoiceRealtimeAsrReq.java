package com.chatsystem.dto.voice;

import com.fasterxml.jackson.annotation.JsonProperty;

/**
 * 流式 ASR —— 发送增量音频请求。
 */
public class VoiceRealtimeAsrReq {

    @JsonProperty("agent_id")
    private int agent_id;

    @JsonProperty("audio_base64")
    private String audio_base64;

    /** true=用户停止录音，返回最终结果；false=中间增量，返回部分结果 */
    @JsonProperty("is_final")
    private boolean is_final;

    public int getAgentId() { return agent_id; }
    public void setAgentId(int agent_id) { this.agent_id = agent_id; }

    public String getAudioBase64() { return audio_base64; }
    public void setAudioBase64(String audio_base64) { this.audio_base64 = audio_base64; }

    public boolean isFinal() { return is_final; }
    public void setFinal(boolean is_final) { this.is_final = is_final; }
}

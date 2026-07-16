import client from './client';
import axios from 'axios';

export interface VoiceAsrResult {
  text: string;
  latency_ms?: number;
}

export interface VoiceTtsResult {
  audio_base64: string;
  content_type: string;
  latency_ms?: number;
}

function apiErrorMessage(e: unknown, fallback: string): string {
  if (axios.isAxiosError(e)) {
    const data = e.response?.data as { message?: string } | undefined;
    if (data?.message) return data.message;
    if (e.message) return e.message;
  }
  if (e instanceof Error && e.message) return e.message;
  return fallback;
}

export async function transcribeVoice(agentId: number, audioBase64: string): Promise<VoiceAsrResult> {
  try {
    const { data } = await client.post(
      '/voice/asr',
      { agent_id: agentId, audio_base64: audioBase64 },
      { timeout: 240000 },
    );
    if (data.code !== 200) throw new Error(data.message || '语音识别失败');
    const payload = data.data || {};
    return {
      text: payload.text || payload.outputText || '',
      latency_ms: payload.latency_ms ?? payload.latencyMs,
    };
  } catch (e) {
    throw new Error(apiErrorMessage(e, '语音识别失败'));
  }
}

export async function synthesizeVoice(agentId: number, text: string): Promise<VoiceTtsResult> {
  try {
    const { data } = await client.post(
      '/voice/tts',
      { agent_id: agentId, text },
      { timeout: 240000 },
    );
    if (data.code !== 200) throw new Error(data.message || '语音合成失败');
    const payload = data.data || {};
    return {
      audio_base64: payload.audio_base64 || payload.audioBase64 || '',
      content_type: payload.content_type || payload.contentType || 'audio/mpeg',
      latency_ms: payload.latency_ms ?? payload.latencyMs,
    };
  } catch (e) {
    throw new Error(apiErrorMessage(e, '语音合成失败'));
  }
}

/** 是否包含中文字符（用于 TTS 过滤） */
export function hasChinese(text: string): boolean {
  return /[\u4e00-\u9fff]/.test(text);
}

/**
 * 流式语音 API —— 边录边识别，不等用户说完就出结果
 *
 * 对比旧版 useVoiceChat（等全部录完再上传）：
 *   - 实时性：每 800ms 上传一次增量音频 → 0.5~1s 出首字
 *   - 旧版：录完全部 → 上传 → 等待 → 3~5s 后才看到文字
 */
import client from './client';

export interface VoiceRealtimeAsrResult {
  text: string;
  partial: boolean;  // true=中间结果, false=最终结果
  latency_ms?: number;
}

/**
 * 上传一段音频片段并获取增量识别结果。
 * @param agentId 角色 ID
 * @param audioWavBase64 WAV audio (data URL or raw base64)
 * @param isFinal 是否为最后一块（用户停止录音）
 */
export async function transcribeRealtime(
  agentId: number,
  audioWavBase64: string,
  isFinal: boolean,
): Promise<VoiceRealtimeAsrResult> {
  // 去掉 data URL 前缀，只保留 pure base64
  let b64 = audioWavBase64;
  const commaIdx = b64.indexOf(',');
  if (commaIdx > 0) b64 = b64.substring(commaIdx + 1);

  const { data } = await client.post(
    '/voice/realtime/asr',
    {
      agent_id: agentId,
      audio_base64: b64,
      is_final: isFinal,
    },
    { timeout: 120000 },
  );
  if (data.code !== 200) throw new Error(data.message || '语音识别失败');
  const payload = data.data || {};
  return {
    text: payload.text || payload.outputText || '',
    partial: payload.partial ?? !isFinal,
    latency_ms: payload.latency_ms ?? payload.latencyMs,
  };
}

/**
 * 流式 TTS：通过 SSE 逐段接收音频并播放。
 * 返回 AbortController 用于取消。
 * onSegment 回调参数：(audioBase64, contentType, segmentText)
 * segmentText 由后端分段后随音频一起推送，前端直接用做字幕。
 */
export function streamTts(
  agentId: number,
  text: string,
  onSegment: (audioBase64: string, contentType: string, segmentText: string) => void,
  onDone: () => void,
  onError: (err: string) => void,
): AbortController {
  const controller = new AbortController();
  const token = localStorage.getItem('auth_token') || '';

  const url = `/api/voice/realtime/tts/stream?agent_id=${agentId}&text=${encodeURIComponent(text)}`;

  fetch(url, {
    headers: { Authorization: `Bearer ${token}` },
    signal: controller.signal,
  })
    .then(async (response) => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const reader = response.body?.getReader();
      if (!reader) throw new Error('No response body');
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        // SSE 格式: "data:{json}\n\n"
        const lines = buffer.split('\n\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed || !trimmed.startsWith('data:')) continue;
          const jsonStr = trimmed.substring(5).trim();
          if (jsonStr === '[DONE]') {
            onDone();
            return;
          }
          try {
            const event = JSON.parse(jsonStr);
            if (event.audio_base64) {
              onSegment(event.audio_base64,
                event.content_type || 'audio/wav',
                event.segment_text || '');
            }
            if (event.error) {
              onError(event.error);
            }
          } catch {
            // skip malformed event
          }
        }
      }
      onDone();
    })
    .catch((err) => {
      if (err.name !== 'AbortError') {
        onError(err.message || 'TTS 流式传输失败');
      }
    });

  return controller;
}

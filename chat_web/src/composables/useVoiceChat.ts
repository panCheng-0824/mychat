import { ref, watch, type Ref } from 'vue';
import type { Agent } from '../types';
import { transcribeVoice, synthesizeVoice, hasChinese } from '../api/voice';
import { splitTtsSegments } from '../utils/ttsSegment';
import { toast } from './useToast';
import { blobToWavDataUrl, pcmBase64ToWavDataUrl } from '../utils/audioWav';

const LS_ASR = 'free_chat_voice_asr';
const LS_TTS = 'free_chat_voice_tts';
const LS_ASR_AUTO_SEND = 'free_chat_voice_asr_auto_send';

export function useVoiceChat(options: {
  freeChatAgent: Ref<Agent | null>;
  onSend: (text: string) => void;
  onFillInput: (text: string) => void;
}) {
  const asrEnabled = ref(localStorage.getItem(LS_ASR) === '1');
  const ttsEnabled = ref(localStorage.getItem(LS_TTS) === '1');
  const asrAutoSend = ref(localStorage.getItem(LS_ASR_AUTO_SEND) === '1');

  const isRecording = ref(false);
  const isTranscribing = ref(false);
  const isSynthesizing = ref(false);
  const isPlaying = ref(false);

  let mediaRecorder: MediaRecorder | null = null;
  let mediaStream: MediaStream | null = null;
  let audioChunks: Blob[] = [];
  let recordMime = 'audio/webm';
  let currentAudio: HTMLAudioElement | null = null;
  const ttsQueue: string[] = [];
  let ttsProcessing = false;

  watch(asrEnabled, v => {
    localStorage.setItem(LS_ASR, v ? '1' : '0');
    if (!v && isRecording.value) stopRecording();
  });
  watch(ttsEnabled, v => localStorage.setItem(LS_TTS, v ? '1' : '0'));
  watch(asrAutoSend, v => localStorage.setItem(LS_ASR_AUTO_SEND, v ? '1' : '0'));

  const canUseAsr = () => !!options.freeChatAgent.value?.asrModelConfigId;
  const canUseTts = () => !!options.freeChatAgent.value?.ttsModelConfigId;

  /** 兜底：把分段 JSON 转成纯文本 */
  function unwrapAsrText(raw: string): string {
    const trimmed = raw.trim();
    if (!trimmed.startsWith('[')) return trimmed;
    try {
      const segments = JSON.parse(trimmed) as unknown;
      if (!Array.isArray(segments)) return trimmed;
      const parts: string[] = [];
      for (const item of segments) {
        if (!item || typeof item !== 'object') continue;
        const map = item as Record<string, unknown>;
        const content = map.Content ?? map.content ?? map.text ?? map.Text;
        if (typeof content === 'string' && content.trim()) {
          parts.push(content.trim());
        }
      }
      return parts.join('') || trimmed;
    } catch {
      return trimmed;
    }
  }

  function stopPlayback() {
    if (currentAudio) {
      currentAudio.pause();
      currentAudio = null;
    }
    isPlaying.value = false;
    ttsQueue.length = 0;
    ttsProcessing = false;
  }

  async function blobToDataUrl(blob: Blob): Promise<string> {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(new Error('读取录音失败'));
      reader.readAsDataURL(blob);
    });
  }

  /** 优先转成 16kHz WAV；解码失败时回退原始 data URL */
  async function prepareAsrAudio(blob: Blob): Promise<string> {
    try {
      const wavUrl = await blobToWavDataUrl(blob);
      console.log('[voice] ASR 已转 WAV', { srcMime: blob.type, srcSize: blob.size, wavLen: wavUrl.length });
      return wavUrl;
    } catch (e) {
      console.warn('[voice] WAV 转换失败，回退原始格式', e);
      return blobToDataUrl(blob);
    }
  }

  function pickMimeType(): string {
    if (MediaRecorder.isTypeSupported('audio/webm;codecs=opus')) return 'audio/webm;codecs=opus';
    if (MediaRecorder.isTypeSupported('audio/webm')) return 'audio/webm';
    if (MediaRecorder.isTypeSupported('audio/mp4')) return 'audio/mp4';
    return '';
  }

  async function startRecording() {
    if (!asrEnabled.value || !canUseAsr()) {
      toast.error('请先开启语音识别并确保角色已绑定 ASR 模型');
      return;
    }
    if (isRecording.value || isTranscribing.value) return;
    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          channelCount: 1,
        },
      });
      audioChunks = [];
      recordMime = pickMimeType();
      mediaRecorder = recordMime
        ? new MediaRecorder(mediaStream, { mimeType: recordMime })
        : new MediaRecorder(mediaStream);
      recordMime = mediaRecorder.mimeType || recordMime || 'audio/webm';

      mediaRecorder.ondataavailable = e => {
        if (e.data && e.data.size > 0) audioChunks.push(e.data);
      };
      mediaRecorder.onerror = () => {
        toast.error('录音失败，请重试');
        cleanupRecorder();
      };
      mediaRecorder.onstop = async () => {
        const chunks = [...audioChunks];
        const mime = recordMime.split(';')[0] || 'audio/webm';
        cleanupRecorder();
        const blob = new Blob(chunks, { type: mime });
        if (blob.size < 500) {
          toast.error('录音太短，请再说长一点');
          return;
        }
        await transcribeAndApply(blob);
      };
      // 定时切片，避免 stop 时拿不到数据
      mediaRecorder.start(250);
      isRecording.value = true;
    } catch (e) {
      console.error('[voice] 录音失败', e);
      cleanupRecorder();
      toast.error('无法访问麦克风，请检查浏览器权限');
    }
  }

  function cleanupRecorder() {
    isRecording.value = false;
    if (mediaStream) {
      mediaStream.getTracks().forEach(t => t.stop());
      mediaStream = null;
    }
    mediaRecorder = null;
    audioChunks = [];
  }

  function stopRecording() {
    if (!mediaRecorder || mediaRecorder.state === 'inactive') {
      cleanupRecorder();
      return;
    }
    try {
      if (mediaRecorder.state === 'recording') {
        mediaRecorder.requestData();
      }
      mediaRecorder.stop();
    } catch (e) {
      console.error('[voice] 停止录音失败', e);
      cleanupRecorder();
    }
  }

  /** 点击切换：开麦录音 / 关麦并识别 */
  async function toggleRecording() {
    if (isTranscribing.value) return;
    if (isRecording.value) {
      stopRecording();
      return;
    }
    await startRecording();
  }

  async function transcribeAndApply(blob: Blob) {
    const agent = options.freeChatAgent.value;
    if (!agent?.id) {
      toast.error('未找到当前 AI 角色');
      return;
    }
    if (!agent.asrModelConfigId) {
      toast.error('该角色未绑定 ASR 模型');
      return;
    }
    isTranscribing.value = true;
    try {
      const dataUrl = await prepareAsrAudio(blob);
      console.log('[voice] ASR 上传', { agentId: agent.id, mime: blob.type, size: blob.size });
      const result = await transcribeVoice(agent.id, dataUrl);
      const text = (result.text || '').trim();
      if (!text) {
        toast.error('未识别到有效语音，请再说一次');
        return;
      }
      // 若仍是分段 JSON，说明后端未规范化，前端再兜底一次
      const plain = unwrapAsrText(text);
      if (!plain) {
        toast.error('未识别到有效语音，请再说一次');
        return;
      }
      if (asrAutoSend.value) {
        options.onSend(plain);
      } else {
        options.onFillInput(plain);
        toast.success('已识别并填入输入框');
      }
    } catch (e) {
      console.error('[voice] ASR 失败', e);
      toast.error(e instanceof Error ? e.message : '语音识别失败');
    } finally {
      isTranscribing.value = false;
    }
  }

  async function playTtsForText(text: string) {
    if (!canUseTts()) {
      console.warn('[voice] TTS 跳过：角色未绑定 TTS 模型');
      return;
    }
    if (!ttsEnabled.value) {
      console.warn('[voice] TTS 跳过：请在工具栏开启「语音合成」开关');
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) return;
    if (!hasChinese(trimmed)) {
      console.warn('[voice] TTS 跳过：回复不含中文，当前仅朗读中文');
      return;
    }
    const segments = splitTtsSegments(trimmed);
    console.log('[voice] TTS 分段入队', { textLen: trimmed.length, segments: segments.length });
    for (const seg of segments) {
      ttsQueue.push(seg);
    }
    if (!ttsProcessing) processTtsQueue();
  }

  function normalizePlayableMime(contentType?: string): string {
    const raw = (contentType || 'audio/mpeg').split(';')[0].trim().toLowerCase();
    if (!raw || raw === 'application/octet-stream') return 'audio/mpeg';
    if (raw === 'audio/mp3') return 'audio/mpeg';
    if (raw === 'audio/wave' || raw === 'audio/x-wav') return 'audio/wav';
    return raw;
  }

  async function processTtsQueue() {
    if (ttsProcessing) return;
    ttsProcessing = true;
    const agent = options.freeChatAgent.value;
    if (!agent?.ttsModelConfigId) {
      ttsQueue.length = 0;
      ttsProcessing = false;
      toast.error('该角色未绑定 TTS 模型');
      return;
    }
    while (ttsQueue.length > 0) {
      const text = ttsQueue.shift()!;
      isSynthesizing.value = true;
      try {
        console.log('[voice] TTS 请求', { agentId: agent.id, textLen: text.length });
        const result = await synthesizeVoice(agent.id, text);
        if (!result.audio_base64) {
          toast.error('语音合成未返回音频数据');
          continue;
        }
        const mime = normalizePlayableMime(result.content_type);
        const src = `data:${mime};base64,${result.audio_base64}`;
        await playAudio(src);
      } catch (e) {
        console.error('[voice] TTS 失败', e);
        toast.error(e instanceof Error ? e.message : '语音合成失败');
      } finally {
        isSynthesizing.value = false;
      }
    }
    ttsProcessing = false;
  }

  function playAudio(src: string): Promise<void> {
    return new Promise((resolve, reject) => {
      if (currentAudio) {
        currentAudio.pause();
        currentAudio = null;
      }
      const audio = new Audio(src);
      currentAudio = audio;
      isPlaying.value = true;
      audio.onended = () => {
        isPlaying.value = false;
        currentAudio = null;
        resolve();
      };
      audio.onerror = () => {
        isPlaying.value = false;
        currentAudio = null;
        reject(new Error('音频播放失败'));
      };
      audio.play().catch(reject);
    });
  }

  function onAgentReplyDone(content: string) {
    void playTtsForText(content);
  }

  /**
   * 播放 agent 已合成的 PCM（方案一主路径：浏览器播音；OAC 仅口型）。
   * 不依赖「语音合成」开关 —— 音频已在服务端生成，只负责出声。
   */
  async function playServerPcm(audioBase64: string, sampleRate = 24000) {
    const trimmed = (audioBase64 || '').trim();
    if (!trimmed) {
      console.warn('[voice] playServerPcm 跳过：空音频');
      return;
    }
    try {
      console.log('[voice] 播放服务端 PCM 降级音频', { sampleRate, b64Len: trimmed.length });
      const src = pcmBase64ToWavDataUrl(trimmed, sampleRate);
      await playAudio(src);
    } catch (e) {
      console.error('[voice] 服务端 PCM 播放失败', e);
      toast.error(e instanceof Error ? e.message : '语音播放失败');
    }
  }

  function cleanup() {
    if (isRecording.value) {
      // 离开页面时丢弃录音，不触发识别
      if (mediaRecorder && mediaRecorder.state !== 'inactive') {
        mediaRecorder.onstop = null;
        try { mediaRecorder.stop(); } catch { /* ignore */ }
      }
      cleanupRecorder();
    }
    stopPlayback();
  }

  return {
    asrEnabled,
    ttsEnabled,
    asrAutoSend,
    isRecording,
    isTranscribing,
    isSynthesizing,
    isPlaying,
    canUseAsr,
    canUseTts,
    startRecording,
    stopRecording,
    toggleRecording,
    onAgentReplyDone,
    playServerPcm,
    stopPlayback,
    cleanup,
  };
}

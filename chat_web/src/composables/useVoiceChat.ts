import { ref, watch, type Ref } from 'vue';
import type { Agent } from '../types';
import { transcribeVoice, synthesizeVoice, hasChinese } from '../api/voice';
import { splitTtsSegments } from '../utils/ttsSegment';
import { toast } from './useToast';
import { blobToWavDataUrl, pcmBase64ToWavDataUrl } from '../utils/audioWav';

const LS_ASR = 'free_chat_voice_asr';
const LS_TTS = 'free_chat_voice_tts';
const LS_ASR_AUTO_SEND = 'free_chat_voice_asr_auto_send';

/** 清洗 LLM 输出文本，供 TTS 分段使用：
 *  - 去除表情符号（[星星眼] 等中括号表情 + Unicode emoji）
 *  - 去除 Markdown 格式（粗体/斜体/代码/标题/列表/链接）
 *  - 去除 HTML 标签、URL、思考标签
 */
function cleanTtsText(text: string): string {
  if (!text) return text;
  let cleaned = text;
  // 1. 代码块 ```...```
  cleaned = cleaned.replace(/```[\s\S]*?```/g, '');
  // 2. 行内代码 `code`
  cleaned = cleaned.replace(/`([^`]+)`/g, '$1');
  // 3. Markdown 链接 [text](url) → 保留 text
  cleaned = cleaned.replace(/\[([^\]]+)](\s*\([^)]+\))?/g, '$1');
  // 4. 原始 URL → [链接]
  cleaned = cleaned.replace(/https?:\/\/\S+/g, '[链接]');
  // 5. HTML 标签
  cleaned = cleaned.replace(/<[^>]+>/g, '');
  // 6. 思考标签 <thinking>...</thinking> / 【思考】...【/思考】
  cleaned = cleaned.replace(/<\/?(thinking|Think|思考|thought)>/g, '');
  cleaned = cleaned.replace(/【\/?思考】|\[\/?思考]/g, '');
  // 7. Markdown 粗体/斜体/删除线
  cleaned = cleaned.replace(/\*\*(.+?)\*\*|\*(.+?)\*/g, '$1$2');
  cleaned = cleaned.replace(/~~(.+?)~~/g, '$1');
  // 8. Markdown 标题 #
  cleaned = cleaned.replace(/^#{1,6}\s+/gm, '');
  // 9. 列表符 - * +
  cleaned = cleaned.replace(/^[-*+]\s+/gm, '');
  // 10. 有序列表 1. 2)
  cleaned = cleaned.replace(/^\d+[.)]\s+/gm, '');
  // 11. 表情
  cleaned = cleaned.replace(/\[[\u4e00-\u9fff\w]{1,8}]/g, '');
  cleaned = cleaned.replace(/[\u{1F300}-\u{1F9FF}\u{2600}-\u{27BF}\u{1F600}-\u{1F64F}\u{1F680}-\u{1F6FF}\u{200D}\u{FE0F}]/gu, '');
  // 12. 分割线 ------- =======
  cleaned = cleaned.replace(/^[-=_*#~]{3,}\s*$/gm, '');
  // 13. 多余空白
  cleaned = cleaned.replace(/\s{2,}/g, ' ');
  cleaned = cleaned.replace(/\n{2,}/g, '\n');
  cleaned = cleaned.replace(/^[，、,]+/, '').trim();
  // 14. 纯空白行
  cleaned = cleaned.replace(/^\s*$/gm, '');
  cleaned = cleaned.replace(/\n{3,}/g, '\n\n');
  return cleaned.trim();
}

export function useVoiceChat(options: {
  freeChatAgent: Ref<Agent | null>;
  onSend: (text: string) => void;
  onFillInput: (text: string) => void;
  onLog?: (type: 'asr' | 'tts', level: 'info' | 'warn' | 'error', msg: string, ms?: number) => void;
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

  // ── 音频分析 ────────────────────────────────────────────
  /** 麦克风 5 段频谱 [0..1] */
  const micBars = ref<number[]>([0, 0, 0, 0, 0]);
  /** 麦克风 RMS 音量 [0..1] */
  const micLevel = ref(0);
  /** TTS 输出音量 [0..1] */
  const ttsLevel = ref(0);
  const isMuted = ref(false);
  let micCtx: AudioContext | null = null;
  let micAnalyser: AnalyserNode | null = null;
  let micRafId = 0;
  let ttsLevelTimer: ReturnType<typeof setInterval> | null = null;

  function startMicAnalysis(stream: MediaStream) {
    stopMicAnalysis();
    try {
      micCtx = new AudioContext();
      const src = micCtx.createMediaStreamSource(stream);
      micAnalyser = micCtx.createAnalyser();
      micAnalyser.fftSize = 256;
      micAnalyser.smoothingTimeConstant = 0.7;
      src.connect(micAnalyser);
      const buf = new Uint8Array(micAnalyser.frequencyBinCount);
      const totalBins = buf.length; // 128
      const tick = () => {
        if (!micAnalyser) return;
        micAnalyser.getByteFrequencyData(buf);
        // RMS
        let sum = 0;
        for (let i = 0; i < totalBins; i++) sum += buf[i];
        micLevel.value = Math.min(1, sum / totalBins / 128);
        // 5 log-spaced bands
        const bands = [0, 0, 0, 0, 0];
        const boundaries = [0, 4, 10, 24, 54, totalBins];
        for (let b = 0; b < 5; b++) {
          let s = 0, c = 0;
          for (let i = boundaries[b]; i < boundaries[b + 1]; i++) { s += buf[i]; c++; }
          bands[b] = c > 0 ? Math.min(1, s / c / 200) : 0;
        }
        micBars.value = bands;
        micRafId = requestAnimationFrame(tick);
      };
      tick();
    } catch (e) { console.warn('[voice] 频谱分析启动失败', e); }
  }

  function stopMicAnalysis() {
    if (micRafId) { cancelAnimationFrame(micRafId); micRafId = 0; }
    if (micAnalyser) { micAnalyser.disconnect(); micAnalyser = null; }
    if (micCtx && micCtx.state !== 'closed') { micCtx.close().catch(() => {}); micCtx = null; }
    micBars.value = [0, 0, 0, 0, 0];
    micLevel.value = 0;
  }

  /** TTS 播放时用简易分析器追踪音量 */
  function startTtsLevel(audio: HTMLAudioElement) {
    stopTtsLevel();
    let ctx: AudioContext | null = null;
    let analyser: AnalyserNode | null = null;
    let raf = 0;
    const onStart = () => {
      try {
        ctx = new AudioContext();
        analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        analyser.smoothingTimeConstant = 0.5;
        const src = ctx.createMediaElementSource(audio);
        src.connect(analyser);
        analyser.connect(ctx.destination);
        const buf = new Uint8Array(analyser.frequencyBinCount);
        const tick = () => {
          if (audio.paused || audio.ended) return;
          analyser!.getByteFrequencyData(buf);
          let sum = 0;
          for (const v of buf) sum += v;
          ttsLevel.value = Math.min(1, sum / buf.length / 128);
          raf = requestAnimationFrame(tick);
        };
        tick();
      } catch { /* 某些浏览器可能不支持 */ }
    };
    const onEnd = () => {
      cancelAnimationFrame(raf);
      analyser?.disconnect();
      ctx?.close().catch(() => {});
      ttsLevel.value = 0;
    };
    audio.addEventListener('play', onStart, { once: true });
    audio.addEventListener('ended', onEnd, { once: true });
    audio.addEventListener('pause', onEnd, { once: true });
    // 保存引用用于 stop
    (audio as any).__ttsEnd = onEnd;
  }

  function stopTtsLevel() {
    if (currentAudio && (currentAudio as any).__ttsEnd) {
      (currentAudio as any).__ttsEnd();
      delete (currentAudio as any).__ttsEnd;
    }
    if (ttsLevelTimer) { clearInterval(ttsLevelTimer); ttsLevelTimer = null; }
    ttsLevel.value = 0;
  }

  // ── 静音 ────────────────────────────────────────────────
  function toggleMute() {
    isMuted.value = !isMuted.value;
    if (mediaStream) {
      mediaStream.getAudioTracks().forEach(t => { t.enabled = !isMuted.value; });
    }
  }

  // ── 预设回写 ────────────────────────────────────────────
  watch(asrEnabled, v => {
    localStorage.setItem(LS_ASR, v ? '1' : '0');
    if (!v && isRecording.value) stopRecording();
  });
  watch(ttsEnabled, v => localStorage.setItem(LS_TTS, v ? '1' : '0'));
  watch(asrAutoSend, v => localStorage.setItem(LS_ASR_AUTO_SEND, v ? '1' : '0'));

  const canUseAsr = () => !!options.freeChatAgent.value?.asrModelConfigId;
  const canUseTts = () => !!options.freeChatAgent.value?.ttsModelConfigId;

  /** 兜底：把分段 JSON 转成纯文本，过滤静音占位符 */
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
          const text = content.trim();
          if (!isSilenceToken(text)) {
            parts.push(text);
          }
        }
      }
      return parts.join('') || trimmed;
    } catch { return trimmed; }
  }

  /** 过滤 ASR 模型返回的静音占位符 */
  function isSilenceToken(text: string): boolean {
    if (!text) return false;
    const t = text.trim().toLowerCase();
    return t === 'silence'
      || t === '<silence>' || t === '[silence]' || t === '(silence)'
      || t === '<unk>' || t === '[noise]' || t === '<noise>';
  }

  function stopPlayback() {
    stopTtsLevel();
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
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      });
      // 启动频谱分析
      startMicAnalysis(mediaStream);
      audioChunks = [];
      recordMime = pickMimeType();
      mediaRecorder = recordMime
        ? new MediaRecorder(mediaStream, { mimeType: recordMime })
        : new MediaRecorder(mediaStream);
      recordMime = mediaRecorder.mimeType || recordMime || 'audio/webm';

      mediaRecorder.ondataavailable = e => {
        if (e.data && e.data.size > 0) audioChunks.push(e.data);
      };
      mediaRecorder.onerror = () => { toast.error('录音失败，请重试'); cleanupRecorder(); };
      mediaRecorder.onstop = async () => {
        const chunks = [...audioChunks];
        const mime = recordMime.split(';')[0] || 'audio/webm';
        stopMicAnalysis();
        cleanupRecorder();
        const blob = new Blob(chunks, { type: mime });
        if (blob.size < 500) { toast.error('录音太短，请再说长一点'); options.onLog?.('asr', 'warn', '录音太短', 0); return; }
        options.onLog?.('asr', 'info', `音频 ${(blob.size / 1024).toFixed(1)}KB`);
        await transcribeAndApply(blob);
      };
      mediaRecorder.start(250);
      isRecording.value = true;
      options.onLog?.('asr', 'info', '录音中');
    } catch (e) {
      console.error('[voice] 录音失败', e);
      stopMicAnalysis();
      cleanupRecorder();
      options.onLog?.('asr', 'error', '麦克风拒绝');
      toast.error('无法访问麦克风，请检查浏览器权限');
    }
  }

  function cleanupRecorder() {
    isRecording.value = false;
    if (mediaStream) { mediaStream.getTracks().forEach(t => t.stop()); mediaStream = null; }
    mediaRecorder = null;
    audioChunks = [];
  }

  function stopRecording() {
    if (!mediaRecorder || mediaRecorder.state === 'inactive') { cleanupRecorder(); stopMicAnalysis(); return; }
    try {
      if (mediaRecorder.state === 'recording') mediaRecorder.requestData();
      mediaRecorder.stop();
    } catch (e) { console.error('[voice] 停止录音失败', e); cleanupRecorder(); stopMicAnalysis(); }
  }

  async function toggleRecording() {
    if (isTranscribing.value) return;
    if (isRecording.value) { stopRecording(); return; }
    await startRecording();
  }

  async function transcribeAndApply(blob: Blob) {
    const agent = options.freeChatAgent.value;
    if (!agent?.id) { toast.error('未找到当前 AI 角色'); return; }
    if (!agent.asrModelConfigId) { toast.error('该角色未绑定 ASR 模型'); return; }
    isTranscribing.value = true;
    const t0 = performance.now();
    options.onLog?.('asr', 'info', '转写中');
    try {
      const dataUrl = await prepareAsrAudio(blob);
      const result = await transcribeVoice(agent.id, dataUrl);
      const ms = Math.round(performance.now() - t0);
      const text = (result.text || '').trim();
      if (!text) { toast.error('未识别到有效语音，请再说一次'); options.onLog?.('asr', 'warn', '未识别到文本', ms); return; }
      const plain = unwrapAsrText(text);
      if (!plain) { toast.error('未识别到有效语音，请再说一次'); options.onLog?.('asr', 'warn', 'JSON解析无文本', ms); return; }
      options.onLog?.('asr', 'info', `识别: "${plain.substring(0, 30)}${plain.length > 30 ? '…' : ''}"`, ms);
      if (asrAutoSend.value) { options.onSend(plain); }
      else { options.onFillInput(plain); toast.success('已识别并填入输入框'); }
    } catch (e) {
      console.error('[voice] ASR 失败', e);
      const ms = Math.round(performance.now() - t0);
      options.onLog?.('asr', 'error', e instanceof Error ? e.message : '识别失败', ms);
      toast.error(e instanceof Error ? e.message : '语音识别失败');
    } finally { isTranscribing.value = false; }
  }

  async function playTtsForText(text: string) {
  if (!canUseTts()) return;
  if (!ttsEnabled.value) return;
  const trimmed = cleanTtsText(text);
  if (!trimmed) return;
    if (!hasChinese(trimmed)) return;
    const segments = splitTtsSegments(trimmed);
    for (const seg of segments) ttsQueue.push(seg);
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
    if (!agent?.ttsModelConfigId) { ttsQueue.length = 0; ttsProcessing = false; return; }
    while (ttsQueue.length > 0) {
      const text = ttsQueue.shift()!;
      isSynthesizing.value = true;
      const textPreview = text.length > 20 ? text.substring(0, 20) + '…' : text;
      options.onLog?.('tts', 'info', `合成 "${textPreview}"`);
      const t0 = performance.now();
      try {
        const result = await synthesizeVoice(agent.id, text);
        const ms = Math.round(performance.now() - t0);
        if (!result.audio_base64) { toast.error('语音合成未返回音频数据'); options.onLog?.('tts', 'warn', '无音频数据', ms); continue; }
        const mime = normalizePlayableMime(result.content_type);
        const src = `data:${mime};base64,${result.audio_base64}`;
        options.onLog?.('tts', 'info', '播报中', ms);
        await playAudio(src);
        options.onLog?.('tts', 'info', '播报完成');
      } catch (e) {
        console.error('[voice] TTS 失败', e);
        const ms = Math.round(performance.now() - t0);
        options.onLog?.('tts', 'error', e instanceof Error ? e.message : '合成失败', ms);
        toast.error(e instanceof Error ? e.message : '语音合成失败');
      } finally { isSynthesizing.value = false; }
    }
    ttsProcessing = false;
  }

  function playAudio(src: string): Promise<void> {
    return new Promise((resolve, reject) => {
      stopTtsLevel();
      if (currentAudio) { currentAudio.pause(); currentAudio = null; }
      const audio = new Audio(src);
      currentAudio = audio;
      isPlaying.value = true;
      startTtsLevel(audio);
      audio.onended = () => { isPlaying.value = false; currentAudio = null; stopTtsLevel(); resolve(); };
      audio.onerror = () => { isPlaying.value = false; currentAudio = null; stopTtsLevel(); reject(new Error('音频播放失败')); };
      audio.play().catch(reject);
    });
  }

  function onAgentReplyDone(content: string) { void playTtsForText(content); }

  async function playServerPcm(audioBase64: string, sampleRate = 24000) {
    const trimmed = (audioBase64 || '').trim();
    if (!trimmed) return;
    try {
      const src = pcmBase64ToWavDataUrl(trimmed, sampleRate);
      await playAudio(src);
    } catch (e) { console.error('[voice] 服务端 PCM 播放失败', e); }
  }

  function cleanup() {
    stopMicAnalysis();
    stopTtsLevel();
    if (isRecording.value) {
      if (mediaRecorder && mediaRecorder.state !== 'inactive') {
        mediaRecorder.onstop = null;
        try { mediaRecorder.stop(); } catch { /* ignore */ }
      }
      cleanupRecorder();
    }
    stopPlayback();
  }

  return {
    asrEnabled, ttsEnabled, asrAutoSend,
    isRecording, isTranscribing, isSynthesizing, isPlaying,
    micBars, micLevel, ttsLevel, isMuted,
    canUseAsr, canUseTts,
    startRecording, stopRecording, toggleRecording, toggleMute,
    onAgentReplyDone, playServerPcm, stopPlayback, cleanup,
  };
}

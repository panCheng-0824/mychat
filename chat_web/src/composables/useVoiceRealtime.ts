/**
 * useVoiceRealtime —— 实时 ASR（静音检测自动停止 + 一次性转写）+ 流式 TTS
 *
 * ASR：  点击球体 → MediaRecorder 录音 → 静音检测达标后自动停止
 *         → 上传完整录音 → 一次性转写 → 结果自动发送
 * TTS：  优先使用服务端 sync_reply 预合成 PCM；否则前端调 /tts/stream
 *         → 停止录音后上传完整音频 → final 结果自动发送
 * TTS：  全部文字 → 后端逐段 SSE 推送 → 收到一段播一段
 *
 * 与 useVoiceChat 旧版区别：
 *   旧：录完全部 → 停录 → 整段上传 → 等 3~5s
 *   新：说话过程中实时上传累积音频 → 0.5~1s 看到部分文字
 */
import { ref, watch, type Ref } from 'vue';
import type { Agent } from '../types';
import { transcribeRealtime, streamTts } from '../api/voiceRealtime';
import { hasChinese } from '../api/voice';
import { toast } from './useToast';
import { blobToWavDataUrl, pcmBase64ToWavDataUrl } from '../utils/audioWav';

const LS_ASR = 'free_chat_voice_asr';
const LS_TTS = 'free_chat_voice_tts';
const LS_ASR_AUTO_SEND = 'free_chat_voice_asr_auto_send';

// TTS 文本清洗统一由后端 VoiceService.cleanTtsText() 处理，前端不再重复清洗

export function useVoiceRealtime(options: {
  freeChatAgent: Ref<Agent | null>;
  onSend: (text: string) => void;
  onFillInput: (text: string) => void;
  /** 实时显示部分识别结果（说话中逐字更新） */
  onPartialAsrResult?: (partialText: string) => void;
  /** TTS 分段字幕：每播放一段时回调文本内容供界面展示 */
  onTtsSegment?: (segmentText: string) => void;
  /** 调试日志回调 */
  onLog?: (type: 'asr' | 'tts', level: 'info' | 'warn' | 'error', msg: string, ms?: number) => void;
  /** 静音检测阈值 0~1，micLevel 低于此值视为安静（默认 0.08） */
  silenceThreshold?: Ref<number>;
  /** 连续安静多久触发自动停止，毫秒（默认 1200） */
  silenceDurationMs?: Ref<number>;
  /** 最少说多久才允许进入静音倒计时，毫秒（默认 200） */
  minSpeechActiveMs?: Ref<number>;
  /** ASR 无有效结果时的兜底提示语（由 TTS 播报，可配置） */
  fallbackText?: Ref<string>;
  /** ASR 失败兜底：将兜底文字作为用户消息发送给 AI（触发对话+视频） */
  onSendFallback?: (text: string) => void;
  /** ASR 失败兜底素材：返回 true 表示已播放绑定素材并接管兜底 */
  onFallbackMaterial?: (text: string) => boolean | Promise<boolean>;
  /** TTS 播报音量 0~2（默认 1） */
  ttsVolume?: Ref<number>;
}) {
  const asrEnabled = ref(localStorage.getItem(LS_ASR) !== '0');
  const ttsEnabled = ref(localStorage.getItem(LS_TTS) !== '0');
  const asrAutoSend = ref(localStorage.getItem(LS_ASR_AUTO_SEND) === '1');

  const isRecording = ref(false);
  const isTranscribing = ref(false);
  const isSynthesizing = ref(false);
  const isPlaying = ref(false);

  // ── 录音 ────────────────────────────────────────────────
  let mediaRecorder: MediaRecorder | null = null;
  let mediaStream: MediaStream | null = null;
  /** 从录音开始到现在的所有 Blob 块 */
  let audioChunks: Blob[] = [];
  let recordMime = 'audio/webm';

  // ── TTS ─────────────────────────────────────────────────
  let currentAudio: HTMLAudioElement | null = null;
  let ttsAbortController: AbortController | null = null;
  /** TTS 播放链：按序串行播放，不允许多段音频同时播放 */
  let _ttsPlayChain: Promise<void> | null = null;

  // ── 音频分析（麦克风频谱） ──────────────────────────────
  const micBars = ref<number[]>([0, 0, 0, 0, 0]);
  const micLevel = ref(0);
  const ttsLevel = ref(0);
  const isMuted = ref(false);
  let micCtx: AudioContext | null = null;
  let micAnalyser: AnalyserNode | null = null;
  let micRafId = 0;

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
      const totalBins = buf.length;
      const tick = () => {
        if (!micAnalyser) return;
        micAnalyser.getByteFrequencyData(buf);
        let sum = 0;
        for (let i = 0; i < totalBins; i++) sum += buf[i];
        micLevel.value = Math.min(1, sum / totalBins / 128);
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
    } catch { /* 静默 */ }
  }

  function stopMicAnalysis() {
    if (micRafId) { cancelAnimationFrame(micRafId); micRafId = 0; }
    if (micAnalyser) { micAnalyser.disconnect(); micAnalyser = null; }
    if (micCtx && micCtx.state !== 'closed') { micCtx.close().catch(() => {}); micCtx = null; }
    micBars.value = [0, 0, 0, 0, 0];
    micLevel.value = 0;
  }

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
      } catch { /* 某些浏览器限制 */ }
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
  }

  function stopTtsLevel() { ttsLevel.value = 0; }

  // =================================================================
  //  静音自动停止（不需要点停止按钮）
  //
  //  监听 micLevel，连续 N 秒低于阈值 → 自动 stopRecording()
  //  用户只需点一次 orb 开始，说完自动识别
  // =================================================================
  const SILENCE_THRESHOLD = options.silenceThreshold ?? ref(0.08);
  const SILENCE_DURATION_MS = options.silenceDurationMs ?? ref(1200);
  const MIN_SPEECH_ACTIVE_MS = options.minSpeechActiveMs ?? ref(200);

  /**
   * 倒计时进度 0~1：
   *   0     = 正在说话，无倒计时
   *   0~1   = 安静中倒计时，1 表示即将触发停止
   *   只在 speechActiveStarted 后才开始计时
   */
  const silenceCountdown = ref(0);

  let silenceStart: number | null = null;     // 安静开始的 timestamp
  let speechActiveMs = 0;                     // 当前这段话说了多少 ms
  let speechActiveStarted = false;            // 是否曾检测到说话
  let silenceCheckRaf = 0;
  let _lastCountdownLog = 0;                  // 限频日志

  /** 帧级静音检测，由 micLevel 的 watcher 每帧驱动 */
  function checkSilence() {
    if (!isRecording.value) { silenceCountdown.value = 0; return; }
    if (isMuted.value) { silenceCountdown.value = 0; return; }

    const now = performance.now();

    if (micLevel.value >= SILENCE_THRESHOLD.value) {
      // 有声音 → 记录说话时长，重置安静计时
      if (!speechActiveStarted) {
        speechActiveMs += 16; // ~一帧
        if (speechActiveMs >= MIN_SPEECH_ACTIVE_MS.value) {
          speechActiveStarted = true;
          console.log('[v-realtime] 检测到有效语音，开始监听静音');
        }
      }
      silenceStart = null;
      silenceCountdown.value = 0; // ★ 倒计时归零
    } else {
      // 安静
      if (speechActiveStarted) {
        if (!silenceStart) {
          silenceStart = now;
          console.log('[v-realtime] 静音开始，启动倒计时', { threshold: SILENCE_THRESHOLD.value, level: micLevel.value });
        }
        const elapsed = now - silenceStart;
        silenceCountdown.value = Math.min(1, elapsed / SILENCE_DURATION_MS.value); // ★ 倒计时 0→1

        // 限频日志：每秒打印一次倒计时进度
        if (now - _lastCountdownLog > 800) {
          _lastCountdownLog = now;
          console.log('[v-realtime] 倒计时中', { progress: (silenceCountdown.value * 100).toFixed(0) + '%', elapsed: Math.round(elapsed) + 'ms' });
        }

        if (elapsed >= SILENCE_DURATION_MS.value) {
          // ★ 倒计时满 → 自动停止
          console.log('[v-realtime] 静音检测触发自动停止', { silenceMs: Math.round(elapsed) });
          silenceCountdown.value = 0;
          stopRecording();
          return;
        }
      }
    }
    silenceCheckRaf = requestAnimationFrame(checkSilence);
  }

  function toggleMute() {
    isMuted.value = !isMuted.value;
    if (mediaStream) {
      mediaStream.getAudioTracks().forEach(t => { t.enabled = !isMuted.value; });
    }
  }

  // ── 预设回写 ──
  watch(asrEnabled, v => {
    localStorage.setItem(LS_ASR, v ? '1' : '0');
    if (!v && isRecording.value) stopRecording();
  });
  watch(ttsEnabled, v => localStorage.setItem(LS_TTS, v ? '1' : '0'));
  watch(asrAutoSend, v => localStorage.setItem(LS_ASR_AUTO_SEND, v ? '1' : '0'));

  const canUseAsr = () => !!options.freeChatAgent.value?.asrModelConfigId;
  const canUseTts = () => !!options.freeChatAgent.value?.ttsModelConfigId;

  // ── 音频播放 ──
  function stopPlayback() {
    ttsAbortController?.abort();
    ttsAbortController = null;
    _ttsPlayChain = null;
    if (currentAudio) { currentAudio.pause(); currentAudio = null; }
    isPlaying.value = false;
  }

  function playAudioSegment(src: string): Promise<void> {
    return new Promise((resolve) => {
      stopTtsLevel();
      if (currentAudio) { currentAudio.pause(); currentAudio = null; }
      const audio = new Audio(src);
      audio.volume = Math.min(1, Math.max(0, options.ttsVolume?.value ?? 1));
      currentAudio = audio;
      isPlaying.value = true;
      startTtsLevel(audio);
      audio.onended = () => { if (currentAudio === audio) { currentAudio = null; isPlaying.value = false; stopTtsLevel(); } resolve(); };
      audio.onerror = (e) => {
        console.error('[v-realtime] 音频播放失败', e, src.substring(0, 50));
        options.onLog?.('tts', 'error', `播放失败: ${audio.error?.message || '未知错误'}`);
        currentAudio = null; isPlaying.value = false; stopTtsLevel(); resolve();
      };
      audio.play().catch((e) => {
        console.error('[v-realtime] audio.play() 失败', e);
        options.onLog?.('tts', 'error', `play() 失败: ${e?.message || '未知'}`);
        resolve();
      });
    });
  }

  // =================================================================
  //  ASR：停止录音后一次性上传完整音频
  //
  //  录音过程中不发起 HTTP 请求，由静音检测或手动触发停止。
  //  停止后把整个录音 Blob 转 WAV 发给后端做一次转写。
  // =================================================================

  async function uploadAccumulatedAudio(isFinal: boolean) {
    if (audioChunks.length === 0 || !canUseAsr()) return;
    const agent = options.freeChatAgent.value;
    if (!agent?.id) return;

    const blob = new Blob(audioChunks, { type: recordMime.split(';')[0] || 'audio/webm' });
    try {
      isTranscribing.value = true;
      const t0 = performance.now();
      const wavUrl = await blobToWavDataUrl(blob);
      const result = await transcribeRealtime(agent.id, wavUrl, isFinal);
      isTranscribing.value = false;
      const elapsed = Math.round(performance.now() - t0);

      const text = (result.text || '').trim();
      if (text) {
        options.onLog?.('asr', 'info', `识别: "${text}"`, elapsed);
        handleAsrResult(text);
      } else {
        options.onLog?.('asr', 'warn', '未识别到文本', elapsed);
        if (isFinal) {
          void playFallbackTts();
        }
      }
    } catch (e) {
      isTranscribing.value = false;
      console.error('[v-realtime] ASR 上传失败', e);
      if (isFinal) {
        void playFallbackTts();
      }
    }
  }

  function handleAsrResult(text: string) {
    if (!text) {
      void playFallbackTts();
      return;
    }
    // 清除实时显示
    options.onPartialAsrResult?.('');
    if (asrAutoSend.value) {
      options.onSend(text);
    } else {
      options.onFillInput(text);
      toast.success('已识别并填入输入框');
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
        stopMicAnalysis();
        await uploadAccumulatedAudio(true);
        cleanupRecorder();
      };

      mediaRecorder.start(250);
      options.onLog?.('asr', 'info', '录音开始');

      isRecording.value = true;

      // ★ 启动静音检测
      speechActiveMs = 0;
      speechActiveStarted = false;
      silenceStart = null;
      if (silenceCheckRaf) cancelAnimationFrame(silenceCheckRaf);
      silenceCheckRaf = requestAnimationFrame(checkSilence);
    } catch (e) {
      console.error('[v-realtime] 录音失败', e);
      stopMicAnalysis();
      cleanupRecorder();
      toast.error('无法访问麦克风，请检查浏览器权限');
    }
  }

  function cleanupRecorder() {
    isRecording.value = false;
    // ★ 停止静音检测
    if (silenceCheckRaf) { cancelAnimationFrame(silenceCheckRaf); silenceCheckRaf = 0; }
    speechActiveStarted = false;
    speechActiveMs = 0;
    silenceStart = null;
    silenceCountdown.value = 0;
    if (mediaStream) { mediaStream.getTracks().forEach(t => t.stop()); mediaStream = null; }
    mediaRecorder = null;
    audioChunks = [];
  }

  function stopRecording() {
    if (!mediaRecorder || mediaRecorder.state === 'inactive') {
      stopMicAnalysis();
      cleanupRecorder();
      return;
    }
    try {
      if (mediaRecorder.state === 'recording') mediaRecorder.requestData();
      mediaRecorder.stop();
    } catch (e) {
      console.error('[v-realtime] 停止录音失败', e);
      stopMicAnalysis();
      cleanupRecorder();
    }
  }

  async function toggleRecording() {
    if (isTranscribing.value) return;
    if (isRecording.value) { stopRecording(); return; }
    await startRecording();
  }

  // ── 流式 TTS（SSE 逐段推送 + 字幕同步） ──

  async function playTtsForText(text: string) {
    if (!canUseTts()) { options.onLog?.('tts', 'warn', '角色未绑定TTS模型'); return; }
    if (!ttsEnabled.value) { options.onLog?.('tts', 'warn', 'TTS未开启'); return; }
    if (!text || !hasChinese(text)) return;

    const agent = options.freeChatAgent.value;
    if (!agent?.id) return;

    stopPlayback();
    isSynthesizing.value = true;

    // ★ 后端 SSE 逐段推送音频 + segment_text，前端直接用后端分段结果做字幕
    // ★ 文本清洗由后端 VoiceService.cleanTtsText() 统一处理，确保字幕与音频一致
    options.onLog?.('tts', 'info', `发起流式 TTS`);
    ttsAbortController = streamTts(
      agent.id,
      text,
      async (audioBase64, contentType, segmentText) => {
        // ★ 等待上一段播放完再播当前段，保证顺序不重叠
        if (_ttsPlayChain) await _ttsPlayChain;
        const mime = contentType.includes('wav') ? 'audio/wav' : 'audio/mpeg';
        const src = `data:${mime};base64,${audioBase64}`;

        // ★ 显示当前段字幕（来自后端分段结果，精确同步）
        if (segmentText) {
          options.onTtsSegment?.(segmentText);
          options.onLog?.('tts', 'info', `播报: "${segmentText.substring(0, 20)}${segmentText.length > 20 ? '…' : ''}"`);
        }
        const p = playAudioSegment(src);
        _ttsPlayChain = p.catch(() => {});
        return p;
      },
      () => {
        isSynthesizing.value = false;
        options.onTtsSegment?.(''); // 清除字幕
      },
      (err) => {
        isSynthesizing.value = false;
        options.onTtsSegment?.('');
        toast.error(err);
      },
    );
  }

  function onAgentReplyDone(content: string) { void playTtsForText(content); }

  /** ASR 无有效结果的兜底：TTS 播报 + 发送给 AI（触发对话/视频） */
  async function playFallbackTts(): Promise<void> {
    const text = options.fallbackText?.value?.trim();
    const materialHandled = await options.onFallbackMaterial?.(text || '');
    if (materialHandled) return;
    if (!text) {
      options.onLog?.('asr', 'warn', 'ASR无结果且未配置兜底提示语');
      return;
    }
    options.onLog?.('asr', 'info', `ASR无结果，兜底发送: "${text}"`);
    // TTS 播报兜底提示（浏览器播给用户听）
    if (ttsEnabled.value) {
      await playTtsForText(text);
    }
    // 发送兜底消息给 AI（触发对话 + LiveAct 视频）
    options.onSendFallback?.(text);
  }

  async function playServerPcm(audioBase64: string, sampleRate = 24000) {
    const trimmed = (audioBase64 || '').trim();
    if (!trimmed) return;
    try { await playAudioSegment(pcmBase64ToWavDataUrl(trimmed, sampleRate)); } catch { /* 静默 */ }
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
    micBars, micLevel, ttsLevel, isMuted, silenceCountdown,
    canUseAsr, canUseTts,
    startRecording, stopRecording, toggleRecording, toggleMute,
    onAgentReplyDone, playTtsForText, playServerPcm, playFallbackTts, stopPlayback, cleanup,
  };
}

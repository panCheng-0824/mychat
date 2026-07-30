<script setup lang="ts">
/**
 * RealtimeVoiceView — 完整复刻 s2s demo 交互:
 *   · mic-gate(静音+噪音弧) · orb · stop-btn 三段式布局
 *   · caption muted 态 · subcaption 提示 · tool-toast 状态条
 *   · 粒子环绕 · 悬停磁性 · 点击涟漪 · 状态爆发 · 电影字幕
 */
import { ref, computed, watch, onMounted, onBeforeUnmount, nextTick, type CSSProperties, type Ref } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import Hls from 'hls.js';
import client from '../api/client';
import { useVoiceRealtime } from '../composables/useVoiceRealtime';
import RealtimeOrb from '../components/RealtimeOrb.vue';
import type { OrbState } from '../components/RealtimeOrb.vue';
import ProcessTrace, { type ProcessTraceEntry } from '../components/ProcessTrace.vue';
import type { Agent, ApiResponse } from '../types';
import { toast } from '../composables/useToast';

const router = useRouter();
const route = useRoute();

// ── 群聊上下文 ─────────────────────────────────────────
const groupId = computed(() => (route.query.groupId as string) || '');
const groupName = ref('');
const agents = ref<Agent[]>([]);
const myPersonaId = ref<number | null>(null);
const myPersonaName = ref('我');
const loaded = ref(false);
const loadError = ref('');
const dhPreviewUrl = ref(''); // 绑定数字人的预览图
const hasDigitalHuman = computed(() => {
  if (liveactEnabled.value && showLiveactVideo.value) return true;
  if (voiceDisplayMode.value === 'local_video' && dhId.value) return true;
  return !!dhPreviewUrl.value && showDhPreview.value;
});
// LiveAct 实时视频流
const liveactStreamUrl = ref(''); // HLS 流地址（有值则展示视频，无值则展示图片）
const showLiveactVideo = ref(false); // 是否正在展示 LiveAct 视频
let hlsInstance: Hls | null = null;
const liveactVideoRef = ref<HTMLVideoElement | null>(null);
const showMaterialVideo = ref(false);
const materialVideoRef = ref<HTMLVideoElement | null>(null);
let materialHls: Hls | null = null;
let _materialVideoSeq = 0;
// 关键帧冻结：视频段切换之间显示最后一帧，避免空白
const frozenFrameUrl = ref('');
// 本地视频（页面设置中选择展示本地视频时使用）
const dhId = computed(() => freeChatAgent.value?.digitalHumanId?.trim() || '');
let dhLocalHls: Hls | null = null;
let _localVideoSeq = 0; // 防并发重入
let _localVideoUrl = '';
const dhLocalVideoRef = ref<HTMLVideoElement | null>(null);
// 页面展示模式：图片 / 本地视频（两者二选一）
const voiceDisplayMode = ref<'image' | 'local_video'>(
  (localStorage.getItem('voice_display_mode') as 'image' | 'local_video') || 'image',
);
// LiveAct 模式：api（走 GPU） / local（本地 ts 拼视频）
const liveactMode = ref<'api' | 'local'>(
  (localStorage.getItem('voice_liveact_mode') as 'api' | 'local') || 'api',
);
let _activeLiveactMode: 'api' | 'local' | null = null;

// ── 素材选择器（三合一：本地视频 / API idle / 本地拼接，均为多选） ──
const dhLocalRecords = ref<any[]>([]);
const dhLocalRecordsLoading = ref(false);

/** 从 localStorage 读取多选 ID 数组 */
function loadRecordIds(key: string): number[] {
  try {
    const raw = localStorage.getItem(key);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? normalizeRecordIds(parsed) : [];
  } catch { return []; }
}
/** 写入 localStorage */
function saveRecordIds(key: string, ids: number[]) {
  const normalizedIds = normalizeRecordIds(ids);
  if (normalizedIds.length) localStorage.setItem(key, JSON.stringify(normalizedIds));
  else localStorage.removeItem(key);
}

/** 本地视频展示模式：播放哪些记录（空=本地缓存） */
const dhLocalVideoRecordIds = ref<number[]>(loadRecordIds('voice_dh_local_video_records'));
/** ASR 兜底提示语：绑定素材视频（0=走文本 TTS） */
const dhFallbackMaterialRecordId = ref(Number(localStorage.getItem('voice_dh_fallback_material_record_id') || 0));
/** 入场招呼：绑定素材视频（0=走文本 TTS） */
const dhGreetingMaterialRecordId = ref(Number(localStorage.getItem('voice_dh_greeting_material_record_id') || 0));
/** API 模式段间过渡开关：关闭时保留选择但不播放 idle 视频 */
const dhApiIdleEnabled = ref(localStorage.getItem('voice_dh_api_idle_enabled') !== 'false');
/** API 模式段间过渡：播放哪些记录做 idle 循环（空=冻结关键帧） */
const dhApiIdleRecordIds = ref<number[]>(loadRecordIds('voice_dh_api_idle_records'));
/** 本地拼接模式：用哪些记录的 TS 素材拼接（空=本地缓存） */
const dhLocalStitchRecordIds = ref<number[]>(loadRecordIds('voice_dh_local_stitch_records'));

function canPlayApiIdleVideo() {
  return dhApiIdleEnabled.value && dhApiIdleRecordIds.value.length > 0;
}

/** 多选下拉展开状态 */
const multiSelectOpen = ref<Record<string, boolean>>({});

let _msOutsideHandler: ((e: MouseEvent) => void) | null = null;

function toggleMultiSelect(key: string) {
  const wasOpen = multiSelectOpen.value[key];
  // 关闭所有下拉
  multiSelectOpen.value = {};
  if (!wasOpen) {
    multiSelectOpen.value[key] = true;
    // 延迟绑定 outside click（避免 toggle 事件冒泡立即触发关闭）
    setTimeout(() => {
      _msOutsideHandler = (e: MouseEvent) => {
        const target = e.target as HTMLElement;
        if (!target.closest('.multi-select-wrap')) {
          closeAllMultiSelect();
        }
      };
      document.addEventListener('click', _msOutsideHandler);
    }, 0);
  } else {
    closeAllMultiSelect();
  }
}
function closeMultiSelect(_key?: string) {
  closeAllMultiSelect();
}
function closeAllMultiSelect() {
  multiSelectOpen.value = {};
  if (_msOutsideHandler) {
    document.removeEventListener('click', _msOutsideHandler);
    _msOutsideHandler = null;
  }
}

function normalizeRecordIds(ids: unknown[]): number[] {
  const nums = ids
    .map(id => Number(id))
    .filter(id => Number.isFinite(id) && id > 0);
  return Array.from(new Set(nums));
}

/** 获取选中记录的显示文本 */
function selectedRecordsLabel(ids: number[], records: any[]): string {
  const normalizedIds = normalizeRecordIds(ids);
  if (normalizedIds.length === 0) return '';
  const names = normalizedIds.map(id => records.find(r => Number(r.id) === id)?.record_name || '未命名');
  return names.slice(0, 2).join('、') + (normalizedIds.length > 2 ? ` 等 ${normalizedIds.length} 项` : '');
}

// Escape 键关闭所有多选下拉
function onMultiSelectEscape(e: KeyboardEvent) {
  if (e.key === 'Escape') closeAllMultiSelect();
}

// idle 过渡视频
const showIdleVideo = ref(false);
const idleVideoRef = ref<HTMLVideoElement | null>(null);
let idleHls: Hls | null = null;
let _idleVideoSeq = 0;
// 动态预览样式
const dhImgStyle = computed<CSSProperties>(() => ({
  opacity: dhOpacity.value / 100,
  transform: `scale(${dhScale.value / 100})`,
  maskImage: `linear-gradient(to left, rgba(0,0,0,${dhMaskRight.value / 100}) 0%, rgba(0,0,0,${dhMaskMid.value / 100}) 40%, transparent 100%)`,
  WebkitMaskImage: `linear-gradient(to left, rgba(0,0,0,${dhMaskRight.value / 100}) 0%, rgba(0,0,0,${dhMaskMid.value / 100}) 40%, transparent 100%)`,
  filter: `brightness(${dhBrightness.value / 100}) saturate(1.2) contrast(1.05)`,
  mixBlendMode: dhBlendMode.value === 'none' ? 'normal' : dhBlendMode.value,
}));

// 数字人容器羽化遮罩：CSS 变量驱动 ::before 伪元素暗角
const dhContainerStyle = computed(() => ({
  '--dh-feather': String(dhFeather.value / 100),
}));

// ── 数字人面板宽度拖拽 ──────────────────────────────────
const dhPanelWidth = ref(Number(localStorage.getItem('voice_dh_panel_width') || 42));
const dhResizing = ref(false);
let _dhResizeStartX = 0;
let _dhResizeStartWidth = 0;

function onDhResizeStart(e: MouseEvent | TouchEvent) {
  dhResizing.value = true;
  const clientX = 'touches' in e ? e.touches[0].clientX : e.clientX;
  _dhResizeStartX = clientX;
  _dhResizeStartWidth = dhPanelWidth.value;
  document.addEventListener('mousemove', onDhResizeMove);
  document.addEventListener('mouseup', onDhResizeEnd);
  document.addEventListener('touchmove', onDhResizeMove);
  document.addEventListener('touchend', onDhResizeEnd);
}

function onDhResizeMove(e: MouseEvent | TouchEvent) {
  if (!dhResizing.value) return;
  const clientX = 'touches' in e ? (e as TouchEvent).touches[0].clientX : (e as MouseEvent).clientX;
  const deltaX = _dhResizeStartX - clientX;
  const rootEl = document.querySelector('.voice-root') as HTMLElement | null;
  const rootWidth = rootEl?.clientWidth || window.innerWidth;
  const deltaPct = (deltaX / rootWidth) * 100;
  dhPanelWidth.value = Math.max(12, Math.min(65, _dhResizeStartWidth + deltaPct));
}

function onDhResizeEnd() {
  dhResizing.value = false;
  localStorage.setItem('voice_dh_panel_width', String(Math.round(dhPanelWidth.value)));
  document.removeEventListener('mousemove', onDhResizeMove);
  document.removeEventListener('mouseup', onDhResizeEnd);
  document.removeEventListener('touchmove', onDhResizeMove);
  document.removeEventListener('touchend', onDhResizeEnd);
}

// ── LiveAct 视频流 ──────────────────────────────────────

/** 截取 video 当前帧为 Base64，用于段间冻结过渡 */
function captureFrame(videoEl: HTMLVideoElement): string | null {
  if (!videoEl || videoEl.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return null;
  try {
    const w = videoEl.videoWidth || 640;
    const h = videoEl.videoHeight || 360;
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.drawImage(videoEl, 0, 0, w, h);
    return canvas.toDataURL('image/jpeg', 0.85);
  } catch (e) {
    console.warn('[Voice:liveact] 📸 截帧失败:', e);
    return null;
  }
}

function muteVideo(videoEl: HTMLVideoElement) {
  videoEl.muted = true;
  videoEl.defaultMuted = true;
  videoEl.volume = 0;
}

function playVideo(videoEl: HTMLVideoElement, label: string) {
  videoEl.play().catch(e => {
    if ((e as DOMException)?.name === 'AbortError') return;
    console.warn(`[${label}] 播放失败:`, e);
  });
}

function selectedRecordName(id: number): string {
  if (!id) return '不绑定';
  return dhLocalRecords.value.find((r: any) => Number(r.id) === id)?.record_name || '未命名';
}

async function playMaterialVideo(recordId: number, label: string, captionText = ''): Promise<boolean> {
  const id = Number(recordId) || 0;
  if (!id || !dhId.value) return false;
  const streamUrl = mergedStreamUrl([id]);
  if (!streamUrl) return false;

  const seq = ++_materialVideoSeq;
  stopPlayback();
  stopIdleVideo(false, false);
  stopLocalVideo();
  stopLiveactStream();
  showMaterialVideo.value = true;
  if (captionText.trim()) newSub('assistant', captionText.trim());

  await nextTick();
  if (seq !== _materialVideoSeq) return true;
  const videoEl = materialVideoRef.value;
  if (!videoEl) {
    console.warn(`[Voice:material] ${label} 视频元素未找到`);
    stopMaterialVideo();
    return true;
  }

  videoEl.loop = false;
  videoEl.muted = false;
  videoEl.defaultMuted = false;
  videoEl.volume = Math.min(1, Math.max(0, liveactVolume.value));
  const token = localStorage.getItem('auth_token') || '';
  const finish = () => stopMaterialVideo(true);
  videoEl.onended = finish;

  console.log(`[Voice:material] ▶ 播放${label}素材:`, streamUrl.substring(0, 120));
  if (Hls.isSupported()) {
    materialHls = new Hls({
      enableWorker: true,
      lowLatencyMode: false,
      maxBufferLength: 30,
      xhrSetup: (xhr) => xhr.setRequestHeader('Authorization', `Bearer ${token}`),
    });
    materialHls.loadSource(streamUrl);
    materialHls.attachMedia(videoEl);
    materialHls.on(Hls.Events.MANIFEST_PARSED, () => {
      if (seq !== _materialVideoSeq) return;
      playVideo(videoEl, 'Voice:material');
    });
    materialHls.on(Hls.Events.ERROR, (_event, data) => {
      if (data.fatal) {
        console.warn('[Voice:material] HLS 致命错误，停止', data.details || data.type);
        stopMaterialVideo(true);
      }
    });
  } else if (videoEl.canPlayType('application/vnd.apple.mpegurl')) {
    videoEl.src = streamUrl;
    playVideo(videoEl, 'Voice:material');
  }
  return true;
}

function stopMaterialVideo(restoreLocal = true) {
  _materialVideoSeq++;
  const wasShowing = showMaterialVideo.value;
  showMaterialVideo.value = false;
  if (materialHls) {
    materialHls.destroy();
    materialHls = null;
  }
  const videoEl = materialVideoRef.value;
  if (videoEl) {
    videoEl.onended = null;
    videoEl.pause();
    videoEl.removeAttribute('src');
    videoEl.load();
  }
  if (restoreLocal && wasShowing && voiceDisplayMode.value === 'local_video' && dhId.value && !showLiveactVideo.value && !showIdleVideo.value) {
    nextTick(() => startLocalVideo());
  }
}

/** 开始播放 LiveAct HLS 视频流，同时隐藏预览图 */
function playLiveactStream(streamUrl: string) {
  if (!streamUrl) return;
  console.log('[Voice:liveact] ▶ 开始加载 HLS:', streamUrl.substring(0, 100) + '...');

  // ★ 停止 idle 过渡视频
  stopIdleVideo();
  stopMaterialVideo(false);

  // ★ 关键帧过渡：先截取旧视频的最后一帧作为冻结画面
  const oldVideo = liveactVideoRef.value || dhLocalVideoRef.value || idleVideoRef.value;
  const frame = oldVideo ? captureFrame(oldVideo) : null;
  if (frame) {
    frozenFrameUrl.value = frame;
    console.log('[Voice:liveact] 🖼 冻结关键帧已捕获');
  }

  // 再停止旧流和本地静态视频
  stopLiveactStream();
  stopLocalVideo();
  liveactStreamUrl.value = streamUrl;
  showLiveactVideo.value = true;

  const token = localStorage.getItem('auth_token') || '';

  // 等 DOM 更新后挂载 hls.js
  nextTick(() => {
    const videoEl = liveactVideoRef.value;
    if (!videoEl) {
      console.warn('[Voice:liveact] ❌ 未找到 dh-ambient-video 元素');
      pushLog('llm', 'error', '⚠️ 视频容器元素未找到');
      showLiveactVideo.value = false;
      return;
    }
    console.log('[Voice:liveact] 📦 视频元素已找到, HLS 支持:', Hls.isSupported(), '原生:', videoEl.canPlayType('application/vnd.apple.mpegurl'));
    const effectiveMode = _activeLiveactMode || liveactMode.value;
    console.log(`[Voice:liveact] 🔧 当前模式: ${effectiveMode}, 将${effectiveMode === 'local' ? '静音视频(TTS音频前端播)' : '播放视频音轨'}`);

    // ★ 新人视频开始播放后淡出冻结帧
    const fadeOutFrozenFrame = () => {
      if (frozenFrameUrl.value) {
        console.log('[Voice:liveact] 🎞 新视频开始播放，淡出冻结帧');
        frozenFrameUrl.value = ''; // 触发 CSS transition 淡出
      }
    };

    if (Hls.isSupported()) {
      hlsInstance = new Hls({
        enableWorker: true,
        lowLatencyMode: false,
        // 增大缓冲，避免 GPU 生成慢导致频繁卡顿
        maxBufferLength: 30,
        maxMaxBufferLength: 60,
        startLevel: -1,
        xhrSetup: (xhr) => {
          xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        },
      });
      hlsInstance.loadSource(streamUrl);
      hlsInstance.attachMedia(videoEl);
      hlsInstance.on(Hls.Events.MANIFEST_PARSED, () => {
        console.log('[Voice:liveact] ✅ 清单解析成功，开始播放');
        pushLog('llm', 'info', '🎬 视频清单已加载，开始播放');
        videoEl.play().catch(e => {
          if ((e as DOMException)?.name === 'AbortError') return;
          console.warn('[Voice:liveact] ⚠️ 自动播放被浏览器阻止:', (e as Error).message);
          pushLog('llm', 'warn', '⚠️ 视频自动播放被阻止，请手动点击');
        });
        // 应用 LiveAct 音量控制（本地模式视频无声，TTS 音频前端单独播）
        if (effectiveMode === 'local' || !laStreamAudio.value) {
          muteVideo(videoEl);
        } else {
          videoEl.muted = false;
          videoEl.defaultMuted = false;
          videoEl.volume = liveactVolume.value;
        }
        // ★ 视频开始播放后延迟淡出冻结帧（等 video 帧真正渲染）
        setTimeout(fadeOutFrozenFrame, 200);
      });
      hlsInstance.on(Hls.Events.ERROR, (_event, data) => {
        console.error('[Voice:liveact] ❌ HLS 错误:', data.type, data.details, 'fatal:', data.fatal);
        pushLog('llm', 'error', `⚠️ HLS错误: ${data.type} ${data.details || ''}`);
        if (data.fatal) {
          // 不立即关闭，等 done 事件自然结束；或在下一轮对话时替换
          hlsInstance?.destroy();
          hlsInstance = null;
          // 留 3 秒后重试
          setTimeout(() => {
            if (liveactStreamUrl.value && !hlsInstance) {
              console.log('[Voice:liveact] 🔄 重试加载 HLS 流');
              pushLog('llm', 'warn', '🔄 重试加载视频流');
              // 重新调用 playLiveactStream 会创建新实例
              playLiveactStream(liveactStreamUrl.value);
            }
          }, 3000);
        }
      });
      hlsInstance.on(Hls.Events.LEVEL_LOADED, (_event, data) => {
        console.log('[Voice:liveact] 📊 分片加载: level=', data.level, data.details.live ? 'live' : 'vod');
      });
    } else if (videoEl.canPlayType('application/vnd.apple.mpegurl')) {
      // Safari 原生 HLS 支持
      console.log('[Voice:liveact] ✅ Safari 原生 HLS');
      videoEl.src = streamUrl;
      if (effectiveMode === 'local' || !laStreamAudio.value) {
        muteVideo(videoEl);
      } else {
        videoEl.muted = false;
        videoEl.defaultMuted = false;
        videoEl.volume = liveactVolume.value;
      }
      playVideo(videoEl, 'Voice:liveact');
      // Safari 原生播放没有 MANIFEST_PARSED 事件，用 loadeddata 兜底
      videoEl.addEventListener('loadeddata', () => setTimeout(fadeOutFrozenFrame, 200), { once: true });
    } else {
      console.warn('[Voice:liveact] ❌ 浏览器不支持 HLS 播放');
      pushLog('llm', 'error', '⚠️ 浏览器不支持 HLS 视频');
      stopLiveactStream();
    }
  });
}

/** 停止 LiveAct 视频流，切回预览图 */
function stopLiveactStream() {
  console.log('[Voice:liveact] ⏹ 停止视频流');
  // 先置 null 再 destroy，防止 ERROR 回调重入
  const inst = hlsInstance;
  hlsInstance = null;
  if (inst) {
    inst.destroy();
  }
  showLiveactVideo.value = false;
  liveactStreamUrl.value = '';
}

// ── m3u8 拼接工具 ────────────────────────────────────────

/**
 * 合并多选素材的 HLS 流 URL（通过后端代理，解决 CORS 和绝对路径问题）。
 * 后端在 liveactMergedM3u8 中拼合 m3u8，TS 引用带 rec 参数，走同一端点代理。
 */
function mergedStreamUrl(ids: number[]): string {
  const normalizedIds = normalizeRecordIds(ids);
  if (!normalizedIds.length || !dhId.value) return '';
  return `/api/digital-humans/${dhId.value}/liveact/merged-stream/${normalizedIds.join(',')}/live.m3u8`;
}

/** 开始播放本地视频 HLS 流（页面设置中选择"本地视频"模式时） */
async function startLocalVideo() {
  if (!dhId.value) return;
  if (showLiveactVideo.value) return;
  if (showIdleVideo.value || showMaterialVideo.value) return;
  const seq = ++_localVideoSeq;

  // ★ 多选素材拼接：后端代理合并 m3u8 + TS，解决 CORS
  let streamUrl: string;
  if (dhLocalVideoRecordIds.value.length > 0) {
    const merged = mergedStreamUrl(dhLocalVideoRecordIds.value);
    streamUrl = merged || `/api/digital-humans/${dhId.value}/liveact/local-stream/live.m3u8`;
  } else {
    streamUrl = `/api/digital-humans/${dhId.value}/liveact/local-stream/live.m3u8`;
  }

  await nextTick();
  // ★ 若期间又触发了新一次 startLocalVideo，当前调用放弃
  if (seq !== _localVideoSeq) return;

  const videoEl = dhLocalVideoRef.value;
  if (!videoEl) return;

  if (_localVideoUrl === streamUrl && (dhLocalHls || videoEl.src)) {
    muteVideo(videoEl);
    playVideo(videoEl, 'Voice:local-video');
    return;
  }

  stopLocalVideo(false);

  videoEl.loop = true;
  videoEl.onended = () => {
    videoEl.currentTime = 0;
    playVideo(videoEl, 'Voice:local-video');
  };
  muteVideo(videoEl);
  const token = localStorage.getItem('auth_token') || '';
  _localVideoUrl = streamUrl;

  console.log('[Voice:local-video] ▶ 加载本地视频:', streamUrl.substring(0, 120));

  if (Hls.isSupported()) {
    dhLocalHls = new Hls({
      enableWorker: true,
      lowLatencyMode: false,
      maxBufferLength: 30,
      xhrSetup: (xhr) => {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      },
    });
    dhLocalHls.loadSource(streamUrl);
    dhLocalHls.attachMedia(videoEl);
    dhLocalHls.on(Hls.Events.MANIFEST_PARSED, () => {
      if (seq !== _localVideoSeq) return;
      playVideo(videoEl, 'Voice:local-video');
    });
    dhLocalHls.on(Hls.Events.BUFFER_EOS, () => {
      // 本地视频循环播放，不主动暂停
      console.log('[Voice:local-video] 🔄 一轮播放完毕，自动循环');
    });
    dhLocalHls.on(Hls.Events.ERROR, (_event, data) => {
      if (data.fatal) {
        dhLocalHls?.destroy();
        dhLocalHls = null;
      }
    });
  } else if (videoEl.canPlayType('application/vnd.apple.mpegurl')) {
    videoEl.src = streamUrl;
    videoEl.addEventListener('ended', () => {
      videoEl.currentTime = 0;
      playVideo(videoEl, 'Voice:local-video');
    });
    playVideo(videoEl, 'Voice:local-video');
  }
}

/** 停止本地视频，销毁 HLS 实例 */
function stopLocalVideo(invalidate = true) {
  if (invalidate) _localVideoSeq++;
  _localVideoUrl = '';
  if (dhLocalHls) {
    dhLocalHls.destroy();
    dhLocalHls = null;
  }
  const videoEl = dhLocalVideoRef.value;
  if (videoEl) {
    videoEl.onended = null;
    videoEl.pause();
    videoEl.removeAttribute('src');
    videoEl.load();
  }
}

// ── API 模式 idle 过渡视频 ──────────────────────────────────

/** 开始播放 idle 过渡视频（API 模式段间等待用，支持多选拼接） */
async function playIdleVideo() {
  if (!canPlayApiIdleVideo()) return;
  if (showLiveactVideo.value) return;
  if (showMaterialVideo.value) return;

  const streamUrl = mergedStreamUrl(dhApiIdleRecordIds.value) || '';
  if (!streamUrl) {
    console.warn('[Voice:idle] 无可用的 m3u8 地址');
    stopIdleVideo();
    return;
  }

  const seq = ++_idleVideoSeq;
  stopLocalVideo();
  stopIdleVideo(false, false);
  showIdleVideo.value = true;
  await nextTick();
  if (seq !== _idleVideoSeq || showLiveactVideo.value) return;

  const videoEl = idleVideoRef.value;
  if (!videoEl) {
    console.warn('[Voice:idle] idle 视频元素未找到');
    stopIdleVideo();
    return;
  }

  videoEl.loop = true;
  videoEl.onended = () => {
    videoEl.currentTime = 0;
    playVideo(videoEl, 'Voice:idle');
  };
  muteVideo(videoEl);

  const token = localStorage.getItem('auth_token') || '';

  console.log('[Voice:idle] 🔄 播放过渡视频:', dhApiIdleRecordIds.value.length, '条记录');

  if (Hls.isSupported()) {
    idleHls = new Hls({
      enableWorker: true,
      lowLatencyMode: false,
      maxBufferLength: 10,
      xhrSetup: (xhr) => {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      },
    });
    idleHls.loadSource(streamUrl);
    idleHls.attachMedia(videoEl);
    idleHls.on(Hls.Events.MANIFEST_PARSED, () => {
      if (seq !== _idleVideoSeq || showLiveactVideo.value) return;
      muteVideo(videoEl);
      playVideo(videoEl, 'Voice:idle');
    });
    idleHls.on(Hls.Events.ERROR, (_event, data) => {
      if (data.fatal) {
        console.warn('[Voice:idle] HLS 致命错误，停止');
        stopIdleVideo();
      }
    });
  } else if (videoEl.canPlayType('application/vnd.apple.mpegurl')) {
    videoEl.src = streamUrl;
    playVideo(videoEl, 'Voice:idle');
  }
}

/** 停止 idle 过渡视频 */
function stopIdleVideo(invalidate = true, restoreLocal = true) {
  if (invalidate) _idleVideoSeq++;
  const wasShowingIdle = showIdleVideo.value;
  showIdleVideo.value = false;
  if (idleHls) {
    idleHls.destroy();
    idleHls = null;
  }
  const videoEl = idleVideoRef.value;
  if (videoEl) {
    videoEl.onended = null;
    videoEl.pause();
    videoEl.removeAttribute('src');
    videoEl.load();
  }
  if (restoreLocal && wasShowingIdle && voiceDisplayMode.value === 'local_video' && dhId.value && !showLiveactVideo.value && !showMaterialVideo.value) {
    nextTick(() => startLocalVideo());
  }
}

// ★ 三保险：推送视频一旦出现，强制清理 idle（模板 !showLiveactVideo 为第一层，playLiveactStream 手动 stopIdleVideo 为第二层）
watch(showLiveactVideo, (v) => {
  if (v) stopIdleVideo();
});

async function loadAll() {
  if (!groupId.value) { loadError.value = '缺少群聊ID'; return; }
  try {
    // 群信息和 persona 分开请求，一个失败不影响另一个
    const [gr, pr] = await Promise.allSettled([
      client.get<ApiResponse<{ name?: string }>>(`/groups/${groupId.value}`),
      client.get<ApiResponse<{ personas?: Agent[]; active_agent_id?: number }>>(`/groups/${groupId.value}/my-persona`),
    ]);
    if (gr.status === 'fulfilled' && gr.value.data.code === 200 && gr.value.data.data) {
      groupName.value = gr.value.data.data.name || '';
    } else {
      console.warn('[Voice] 获取群信息失败');
    }
    if (pr.status === 'fulfilled' && pr.value.data.code === 200 && pr.value.data.data) {
      const d = pr.value.data.data;
      myPersonaId.value = d.active_agent_id ?? null;
      const personas = (d.personas || []).map(normalizeAgent);
      const active = personas.find(p => p.id === myPersonaId.value);
      myPersonaName.value = active ? (active.nickname || active.name) : '我';
    }
    const mr = await client.get<ApiResponse<Agent[]>>(`/groups/${groupId.value}/members`);
    if (mr.data.code === 200 && Array.isArray(mr.data.data)) {
      agents.value = mr.data.data.map(normalizeAgent);
      console.log('[Voice] agents loaded:', agents.value.length, 'freeChatAgent:', freeChatAgent.value?.name,
        'asrModelConfigId:', freeChatAgent.value?.asrModelConfigId,
        'ttsModelConfigId:', freeChatAgent.value?.ttsModelConfigId,
        'avatarEngine:', freeChatAgent.value?.avatarEngine,
        'digitalHumanId:', freeChatAgent.value?.digitalHumanId);
    }
    // 加载绑定数字人的预览图
    const dhId = freeChatAgent.value?.digitalHumanId?.trim();
    console.log('[Voice] freeChatAgent:', freeChatAgent.value?.name, 'digitalHumanId:', dhId || '(无)');
    if (dhId) {
      try {
        const dhRes = await client.get<ApiResponse<{ previewUrl?: string; preview_url?: string }>>(`/digital-humans/${dhId}`);
        if (dhRes.data.code === 200 && dhRes.data.data) {
          dhPreviewUrl.value = dhRes.data.data.previewUrl || dhRes.data.data.preview_url || '';
          console.log('[Voice] digital human preview:', dhPreviewUrl.value || '(空)');
        } else {
          console.warn('[Voice] digital human API 返回异常:', dhRes.data);
        }
      } catch (e) { console.warn('[Voice] 加载数字人预览失败', e); }
    } else {
      console.log('[Voice] 未绑定数字人，不展示预览');
    }
    loaded.value = true;
  } catch (e) { console.error('[Voice]', e); loadError.value = '加载群聊信息失败'; }
}

function normalizeAgent(a: any): Agent {
  const raw = a as unknown as Record<string, unknown>;
  const result = {
    ...a,
    id: Number(a.id ?? raw.id ?? 0),
    name: a.name || String(raw.name || ''),
    nickname: a.nickname || String(raw.nickname || ''),
    avatar: a.avatar || String(raw.avatar || ''),
    gender: a.gender || String(raw.gender || ''),
    birthDate: a.birthDate || String(raw.birth_date || ''),
    personality: a.personality || String(raw.personality || ''),
    systemPrompt: a.systemPrompt || String(raw.system_prompt || ''),
    charType: (a.charType || raw.char_type || 'AI') as 'AI' | 'USER',
    modelConfigId: a.modelConfigId ?? (raw.model_config_id as number | null) ?? null,
    asrModelConfigId: a.asrModelConfigId ?? (raw.asr_model_config_id as number | null) ?? null,
    ttsModelConfigId: a.ttsModelConfigId ?? (raw.tts_model_config_id as number | null) ?? null,
    ttsSpeaker: a.ttsSpeaker ?? String(raw.tts_speaker || ''),
    live2dModel: a.live2dModel || String(raw.live2d_model || raw.live2dModel || ''),
    avatarEngine: a.avatarEngine || String(raw.avatar_engine || raw.avatarEngine || 'live2d'),
    digitalHumanId: a.digitalHumanId || String(raw.digital_human_id || raw.digitalHumanId || ''),
    liteavatarName: a.liteavatarName || String(raw.liteavatar_name || raw.liteavatarName || ''),
    tags: typeof a.tags === 'string' ? (a.tags as string).split(/[,，]/).map((t: string) => t.trim()).filter(Boolean) : (a.tags || []),
    hobbies: typeof a.hobbies === 'string' ? (a.hobbies as string).split(/[,，]/).map((t: string) => t.trim()).filter(Boolean) : (a.hobbies || []),
  } as Agent;
  // 调试日志：打印每个成员的 ASR/TTS 模型配置
  console.log('[Voice normalizeAgent] agent:', result.name, 'charType:', result.charType,
    'asrModelConfigId:', result.asrModelConfigId, 'ttsModelConfigId:', result.ttsModelConfigId,
    'raw_asr:', raw.asr_model_config_id, 'raw_tts:', raw.tts_model_config_id);
  return result;
}

const freeChatAgent = computed<Agent | null>(() =>
  agents.value.find(a => a.charType !== 'USER') || null,
);

// 日志中使用的昵称
const agentNickname = computed(() => {
  const a = freeChatAgent.value;
  return a ? (a.nickname || a.name || 'AI角色') : 'AI角色';
});
const userNickname = computed(() => myPersonaName.value || '我');

// ── 语音 ────────────────────────────────────────────────
const debugLogs = ref<{ id: number; ts: number; type: 'asr' | 'tts' | 'llm'; level: 'info' | 'warn' | 'error'; msg: string; ms?: number }[]>([]);
let _logSeq = 0;
function pushLog(type: 'asr' | 'tts' | 'llm', level: 'info' | 'warn' | 'error', msg: string, ms?: number) {
  debugLogs.value.push({ id: ++_logSeq, ts: Date.now(), type, level, msg, ms });
  if (debugLogs.value.length > 80) debugLogs.value.splice(0, debugLogs.value.length - 80);
}

// ★ 实时 ASR 部分识别结果
const partialAsrText = ref('');

// ── 静音灵敏度 ──────────────────────────────────────────
const silenceThreshold = ref(Number(localStorage.getItem('voice_silence_threshold') || 0.08));
const silenceThresholdMulti = computed({
  get: () => Math.round(silenceThreshold.value * 100),
  set: (v: number) => { silenceThreshold.value = v / 100; },
});
const silenceDurationMs = ref(Number(localStorage.getItem('voice_silence_duration') || 1200));
const minSpeechActiveMs = ref(Number(localStorage.getItem('voice_min_speech_active') || 200));
// ASR 兜底提示语：识别失败时由 TTS 播报
const fallbackText = ref(localStorage.getItem('voice_asr_fallback_text') || '小猫没有听清楚你说什么呢');
// 入场招呼：进入页面时由 TTS 播报
const greetingText = ref(localStorage.getItem('voice_greeting_text') || '你好，有什么可以帮你的？');

// 音量控制
const ttsVolume = ref(Number(localStorage.getItem('voice_tts_volume') || 100) / 100);
const bgmVolume = ref(Number(localStorage.getItem('voice_bgm_volume') || 70) / 100);
const liveactVolume = ref(Number(localStorage.getItem('voice_liveact_volume') || 60) / 100);

// 滑块用 0~200 整数映射到 0~2 的小数
const ttsVolumeRaw = computed({ get: () => Math.round(ttsVolume.value * 100), set: (v) => { ttsVolume.value = v / 100; } });
const bgmVolumeRaw = computed({ get: () => Math.round(bgmVolume.value * 100), set: (v) => { bgmVolume.value = v / 100; } });
const liveactVolumeRaw = computed({ get: () => Math.round(liveactVolume.value * 100), set: (v) => { liveactVolume.value = v / 100; } });

// 录音时背景音乐降音
function dimMusic() {
  document.dispatchEvent(new CustomEvent('voice-music-dim', { detail: { volume: bgmVolume.value * 0.5 } }));
}
function restoreMusic() {
  document.dispatchEvent(new CustomEvent('voice-music-restore', { detail: { volume: bgmVolume.value } }));
}

const voice = useVoiceRealtime({
  freeChatAgent,
  silenceThreshold,
  silenceDurationMs,
  minSpeechActiveMs,
  fallbackText,
  ttsVolume,
  onSend: (t) => { void sendMsg(t); },
  onSendFallback: (t) => { void sendMsg(t); },
  onFallbackMaterial: (text) => playMaterialVideo(dhFallbackMaterialRecordId.value, 'ASR兜底', text),
  onFillInput: (t) => { void sendMsg(t); },
  onPartialAsrResult: (text) => { partialAsrText.value = text; },
  onTtsSegment: (text) => {
    if (text) {
      // ★ TTS 已播报 → 才展示对应字幕
      newSub('assistant', text);
    }
  },
  onLog: (type, level, msg, ms) => {
    const prefix = type === 'asr' ? userNickname.value : type === 'tts' ? agentNickname.value : '';
    pushLog(type, level, prefix ? `${prefix} ${msg}` : msg, ms);
  },
});
const {
  asrEnabled, ttsEnabled,
  isRecording, isTranscribing, isSynthesizing, isPlaying,
  micBars, micLevel, ttsLevel, isMuted, silenceCountdown,
  canUseAsr, toggleRecording, toggleMute, onAgentReplyDone,
  playTtsForText, playServerPcm: voicePlayServerPcm,
  stopPlayback, cleanup,
} = voice;

// 录音 / TTS 播报时背景音乐降音（降至设定值的一半）
watch([isRecording, isPlaying], ([rec, play]) => {
  if (rec || play) dimMusic(); else restoreMusic();
});

// 背景音乐音量：通知 App.vue 全局音频元素
watch(bgmVolume, (v) => {
  document.dispatchEvent(new CustomEvent('voice-bgm-volume', { detail: { volume: v } }));
});
// LiveAct 视频音量
watch(liveactVolume, (v) => {
  const el = liveactVideoRef.value;
  if (el) el.volume = v;
});

// 监听展示模式切换，自动加载/销毁本地视频
let _dhRecordsLoadedFor = '';
watch([voiceDisplayMode, dhId], ([mode, id], oldValue) => {
  const oldId = oldValue?.[1];
  if (!id) {
    _dhRecordsLoadedFor = '';
    dhLocalRecords.value = [];
    stopLocalVideo();
    stopIdleVideo();
    return;
  }
  if (id && id !== oldId && _dhRecordsLoadedFor !== id) {
    void loadDhRecords(id);
    return;
  }
  if (mode === 'local_video' && id) {
    if (_dhRecordsLoadedFor !== id) void loadDhRecords(id);
    else nextTick(() => startLocalVideo());
  } else {
    stopLocalVideo();
  }
}, { immediate: true });

// 监听三合一记录选择变化，重新加载视频（loadDhRecords 恢复时跳过防抖）
let _dhRecordsSyncing = false;
watch(dhLocalVideoRecordIds, () => {
  if (_dhRecordsSyncing) return;
  if (voiceDisplayMode.value === 'local_video' && dhId.value) {
    nextTick(() => startLocalVideo());
  }
}, { deep: true });
watch(dhApiIdleRecordIds, () => {
  if (_dhRecordsSyncing) return;
  if (liveactMode.value === 'api' && showIdleVideo.value && !showLiveactVideo.value && dhApiIdleEnabled.value) {
    nextTick(() => playIdleVideo());
  }
}, { deep: true });
watch(dhApiIdleEnabled, (enabled) => {
  if (!enabled) stopIdleVideo();
  else if (liveactMode.value === 'api' && showIdleVideo.value && !showLiveactVideo.value) nextTick(() => playIdleVideo());
});
watch(liveactMode, (mode) => {
  if (mode !== 'api') stopIdleVideo();
  if (dhId.value && _dhRecordsLoadedFor !== dhId.value) void loadDhRecords(dhId.value);
});

/** 加载某数字人的生成记录列表（供三个素材选择器共享，按 dhId 过滤） */
async function loadDhRecords(dhIdStr: string) {
  if (!dhIdStr) return;
  dhLocalRecordsLoading.value = true;
  try {
    const { data } = await client.get(`/digital-humans/${dhIdStr}/liveact/records`);
    dhLocalRecords.value = (data as any)?.data || [];
    _dhRecordsLoadedFor = dhIdStr;

    // 恢复三个偏好（过滤掉已不存在的记录 ID）
    const restoreIds = (key: string, target: Ref<number[]>) => {
      const ids = loadRecordIds(key);
      target.value = ids.filter(id => dhLocalRecords.value.some((r: any) => Number(r.id) === id));
    };
    _dhRecordsSyncing = true;
    restoreIds('voice_dh_local_video_records', dhLocalVideoRecordIds);
    restoreIds('voice_dh_api_idle_records', dhApiIdleRecordIds);
    restoreIds('voice_dh_local_stitch_records', dhLocalStitchRecordIds);
    const hasFallbackMaterial = dhLocalRecords.value.some((r: any) => Number(r.id) === dhFallbackMaterialRecordId.value);
    const hasGreetingMaterial = dhLocalRecords.value.some((r: any) => Number(r.id) === dhGreetingMaterialRecordId.value);
    if (dhFallbackMaterialRecordId.value && !hasFallbackMaterial) dhFallbackMaterialRecordId.value = 0;
    if (dhGreetingMaterialRecordId.value && !hasGreetingMaterial) dhGreetingMaterialRecordId.value = 0;
    _dhRecordsSyncing = false;

    // 偏好恢复后，若当前为本地视频模式则启动视频
    if (voiceDisplayMode.value === 'local_video') {
      nextTick(() => startLocalVideo());
    }
  } catch (e: unknown) {
    console.error('[Voice:local-video] 加载生成记录失败:', e);
    dhLocalRecords.value = [];
  } finally {
    dhLocalRecordsLoading.value = false;
  }
}

// ── 频谱条 → CSS 变量 ───────────────────────────────────
watch(micBars, (bars) => {
  const d = document.documentElement;
  d.style.setProperty('--bar0', String(bars[0] || 0));
  d.style.setProperty('--bar1', String(bars[1] || 0));
  d.style.setProperty('--bar2', String(bars[2] || 0));
  d.style.setProperty('--bar3', String(bars[3] || 0));
  d.style.setProperty('--bar4', String(bars[4] || 0));
}, { immediate: true });

// ── 实时音量 → CSS 变量（驱动双进度条） ────────────────────
watch(micLevel, (lv) => {
  document.documentElement.style.setProperty('--mic-level', lv.toFixed(4));
}, { immediate: true });
watch(silenceThreshold, (st) => {
  document.documentElement.style.setProperty('--silence-threshold-pct', (st * 100).toFixed(1));
}, { immediate: true });

// ── 噪音门弧线参数（mic-gate-arc SVG） ──────────────────
// 弧线从 135° 到 405° (即 3/4 圈)，micLevel 驱动填充长度
const gateFillDasharray = computed(() => {
  const r = 42; const circumference = 2 * Math.PI * r;
  const ratio = micLevel.value; // 0..1
  const filled = circumference * (ratio * 0.75); // 最多 75% 弧长
  return `${filled} ${circumference - filled}`;
});
const gateHandleAngle = computed(() => {
  // 从 135° 顺时针到 315° (270° 范围对应 0..1)
  return 135 + micLevel.value * 270;
});
const gateHandleX = computed(() => 50 + 42 * Math.cos(gateHandleAngle.value * Math.PI / 180));
const gateHandleY = computed(() => 50 + 42 * Math.sin(gateHandleAngle.value * Math.PI / 180));
const gateOpen = computed(() => micLevel.value > 0.05);

// ── SSE ─────────────────────────────────────────────────
let sseAbort: AbortController | null = null;
let sseUnmounted = false;
const isSending = ref(false);
const streamingText = ref('');
let _streamTtsHandled = false; // tts_segment 已处理时跳过 done 的 playTtsForText 兜底
let _segmentText = ''; // 当前段累积文本（分段逐字展示）

async function sendMsg(text: string) {
  if (!groupId.value || !text.trim()) return;
  cancelAutoRelisten();
  closeSse();
  newSub('user', text);
  streamingText.value = '';
  _segmentText = '';
  _streamTtsHandled = false;
  _activeLiveactMode = null;
  laVoiceStage.value = 'idle';
  laVoiceChunks.value = { generated: 0, total: 0 };
  if (laVoiceWaitTimer) { clearInterval(laVoiceWaitTimer); laVoiceWaitTimer = null; }
  laVoiceWaitSeconds.value = 0;
  isSending.value = true;
  pushLog('llm', 'info', `${userNickname.value} 发消息 (${text.length}字)`);
  try {
    // 构建请求体：带上当前 AI 角色绑定的数字人信息，让后端知道是否要生成视频
    const payload: Record<string, unknown> = { content: text };
    const agent = freeChatAgent.value;
    console.log('[Voice:liveact] 发送消息，agent:', agent?.name,
      'engine:', agent?.avatarEngine,
      'dhId:', agent?.digitalHumanId,
      'fps:', laFps.value, 'mainPrompt:', laMainPrompt.value?.substring(0, 30));
    if (agent?.avatarEngine === 'liveact' && agent?.digitalHumanId) {
      payload.digital_human_id = agent.digitalHumanId;
      payload.avatar_engine = 'liveact';

      // 页面设置选"本地视频" → 自动启用 LiveAct 本地模式（逐段 TTS+视频，时长对齐）
      const isLocalVideoMode = voiceDisplayMode.value === 'local_video';
      payload.avatar_drive = isLocalVideoMode || liveactEnabled.value;
      payload.liveact_mode = isLocalVideoMode ? 'local' : liveactMode.value;
      _activeLiveactMode = payload.liveact_mode as 'api' | 'local';
      payload.la_fps = laFps.value;
      payload.la_main_prompt = laMainPrompt.value;
      payload.la_prompt_json = laPromptJson.value;
      payload.la_stream_audio = laStreamAudio.value;
      // ★ 本地拼接模式：传递所选素材记录 ID 列表
      if (payload.liveact_mode === 'local' && dhLocalStitchRecordIds.value.length > 0) {
        payload.la_stitch_record_ids = dhLocalStitchRecordIds.value;
      }
      if (payload.liveact_mode === 'api' && canPlayApiIdleVideo()) {
        void playIdleVideo();
      }
      console.log('[Voice:liveact] ✅ 已注入 LiveAct 参数到请求体:', {
        digital_human_id: agent.digitalHumanId,
        fps: laFps.value,
        main_prompt: laMainPrompt.value?.substring(0, 30),
        stream_audio: laStreamAudio.value,
        mode: payload.liveact_mode,
        avatar_drive: payload.avatar_drive,
        isLocalVideo: voiceDisplayMode.value === 'local_video',
      });
      console.log(`[Voice:liveact] 🚀 API模式发送请求: mode=${payload.liveact_mode}, avatar_drive=${payload.avatar_drive}`);
      pushLog('llm', 'info', `🎬 ${agentNickname.value} 请求 LiveAct 视频 (数字人: ${agent.digitalHumanId}, FPS:${laFps.value})`);
    } else {
      console.log('[Voice:liveact] ⚠️ 不触发 LiveAct: engine=', agent?.avatarEngine, 'dhId=', agent?.digitalHumanId);
    }
    const res = await client.post(`/groups/${groupId.value}/message`, payload);
    const data = (res as any)?.data?.data || (res as any)?.data || {};
    connectSse(data.run_id || data.message_id || '', text);
  } catch (e) { isSending.value = false; pushLog('llm', 'error', `${userNickname.value} 发送失败`); console.error('[Voice]', e); toast.error('发送失败'); }
}

function connectSse(runId: string, message: string) {
  closeSse(); if (sseUnmounted) return;
  const p = new URLSearchParams({ message, run_id: runId || '', k: '10', sender_name: myPersonaName.value });
  const token = localStorage.getItem('auth_token') || '';
  const ctrl = new AbortController(); sseAbort = ctrl;
  fetch(`/api/groups/${groupId.value}/stream?${p.toString()}`, {
    headers: { Authorization: `Bearer ${token}` }, signal: ctrl.signal,
  }).then(async (resp) => {
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const t0 = performance.now();
    pushLog('llm', 'info', `${agentNickname.value} 已连接`);
    const reader = resp.body?.getReader();
    if (!reader) { finishTurn(); return; }
    const dec = new TextDecoder(); let buf = ''; let evt = ''; let chunkCount = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) { pushLog('llm', 'info', `${agentNickname.value} 完成 (${chunkCount} chunks)`); finishTurn(); return; }
      buf += dec.decode(value, { stream: true });
      const lines = buf.split('\n'); buf = lines.pop() || '';
      for (const l of lines) {
        const t = l.trim(); if (!t) continue;
        if (t.startsWith('event:')) { evt = t.substring(6).trim(); continue; }
        if (t.startsWith('data:')) { handleSse(evt, t.substring(5).trim(), chunkCount++, t0); evt = ''; continue; }
        if (t.startsWith(':')) continue; buf += l + '\n';
      }
    }
  }).catch((err) => {
    if ((err as Error).name === 'AbortError') return;
    pushLog('llm', 'error', `${agentNickname.value} SSE异常: ${(err as Error).message}`);
    console.error('[Voice] SSE', err); isSending.value = false;
    if (!sseUnmounted) toast.error('连接中断');
  });
}

/** 处理 SSE 事件：按 type 分类 — chunk 为流式正文，tool/process/web/memory/sync 为思考日志 */
function handleSse(name: string, jsonStr: string, chunkIndex: number, t0: number) {
  if (name === 'ping') return;
  try {
    const evt = JSON.parse(jsonStr);
    if (name === 'error') {
      pushLog('llm', 'error', `${agentNickname.value} 对话出错: ${evt.error || ''}`);
      finishTurn(); toast.error(evt.error || '对话出错'); return;
    }

    const evtType = (evt.type || '').toString();
    // ★ 所有 SSE 事件入站日志 (console)
    const consoleLabel = name || evtType;
    if (consoleLabel && evtType !== 'chunk') { // chunk 太频繁，跳过 console
      const preview = JSON.stringify(evt).substring(0, 160);
      console.log(`[Voice:sse] ← ${consoleLabel}`, preview);
    }

    // ── 思考日志：tool_call / tool_result / process / web_sources / memory_refs / scrape_job ──
    if (evtType === 'tool_call') {
      const tool = evt.tool_name || evt.tool || 'unknown';
      const args = evt.arguments || evt.args || '';
      const argsPreview = typeof args === 'string' ? args.substring(0, 50) : JSON.stringify(args).substring(0, 50);
      pushLog('llm', 'info', `${agentNickname.value} 调用工具 ${tool}${argsPreview ? ' ' + argsPreview : ''}`);
      return;
    }
    if (evtType === 'tool_result') {
      const tool = evt.tool_name || evt.result_of || 'unknown';
      const ok = evt.success !== false && evt.error == null;
      const preview = typeof evt.result === 'string' ? evt.result.substring(0, 50) : (evt.summary || '');
      pushLog('llm', ok ? 'info' : 'warn', `${agentNickname.value} 工具结果 ${tool}${preview ? ' ' + preview : ''}`);
      return;
    }
    if (evtType === 'process') {
      const phase = evt.phase || evt.step || evt.status || '';
      const content = evt.content || '';
      const extra = evt.extra || {};
      const msg = content ? `[${phase}] ${content}` : (phase || '处理中');
      pushLog('llm', 'info', `${agentNickname.value} ${msg}`);
      // ★ 跟踪 LiveAct 进度状态
      if (extra.liveact_stage) {
        laVoiceStage.value = extra.liveact_stage as any;
        laVoiceChunks.value = {
          generated: Number(extra.generated_chunks || 0),
          total: Number(extra.total_chunks || 0),
        };
      }
      // ★ LiveAct 相关步骤输出到 console，便于排查
      if (phase === 'liveact' || phase === 'tts' || phase === 'error') {
        console.log(`[Voice:${phase}] ${agentNickname.value} — ${content}`, extra);
      }
      return;
    }
    if (evtType === 'web_sources') {
      const n = evt.count ?? (Array.isArray(evt.sources) ? evt.sources.length : '?');
      pushLog('llm', 'info', `${agentNickname.value} 检索 ${n} 条资料`);
      return;
    }
    if (evtType === 'memory_refs') {
      const n = evt.count ?? (Array.isArray(evt.refs) ? evt.refs.length : '?');
      pushLog('llm', 'info', `${agentNickname.value} 回忆 ${n} 条记忆`);
      return;
    }
    if (evtType === 'scrape_job') {
      const url = evt.url || evt.target || '';
      pushLog('llm', 'info', `${agentNickname.value} 抓取 ${url}`);
      return;
    }

    // ── LiveAct 视频流就绪（Python 端已保证 generated >= total/2）──
    if (evtType === 'liveact_stream' || evtType === 'liveact_stream_ready') {
      const streamUrl = evt.stream_url || evt.streamUrl || evt.url || '';
      const generated = evt.generated ?? evt.generated_chunks ?? '';
      const total = evt.total ?? evt.total_chunks ?? '';
      const totalNum = Number(total) || 0;
      laVoiceStage.value = 'streaming';
      laVoiceChunks.value = { generated: Number(generated) || 0, total: totalNum };
      console.log(`[Voice:liveact] ✅ 视频流就绪 — ${agentNickname.value} | ${generated}${total ? '/' + total : ''}帧 | url=${streamUrl} | 当前模式=${liveactMode.value}`);
      if (!streamUrl) {
        pushLog('llm', 'warn', `⚠️ ${agentNickname.value} liveact_stream 未带 stream_url`);
        return;
      }
      pushLog('llm', 'info', `🎬 ${agentNickname.value} 视频流就绪${generated ? ' · ' + generated + '帧' : ''}`);
      playLiveactStream(streamUrl);
      return;
    }
    if (evtType === 'liveact_stream_done') {
      const info = evt.content || evt.message || '';
      const generated = evt.generated_chunks || 0;
      laVoiceStage.value = 'done';
      laVoiceChunks.value = { generated: Number(generated), total: laVoiceChunks.value.total };
      console.log(`[Voice:liveact] 🏁 视频流结束 — ${agentNickname.value}${info ? ' | ' + info : ''}`);
      pushLog('llm', 'info', `🏁 ${agentNickname.value} 视频流结束${info ? ' · ' + info : ''}`);
      // ★ API 模式 + idle 素材：播放过渡视频替代冻结帧
      if (_activeLiveactMode === 'api' && canPlayApiIdleVideo()) {
        // 只有确实要播 idle 时才隐藏主视频，否则会在关闭段间过渡后把推送视频提前关掉
        showLiveactVideo.value = false;
        console.log('[Voice:liveact] 🎬 启动 idle 过渡视频');
        nextTick(() => playIdleVideo());
      } else if (voiceDisplayMode.value === 'local_video' && dhId.value) {
        showLiveactVideo.value = false;
        nextTick(() => startLocalVideo());
      } else if (_activeLiveactMode !== 'api') {
        showLiveactVideo.value = false;
      }
      return;
    }

    // ── 流式 chunk（增量文本） ──
    if (evtType === 'chunk') {
      const c = evt.content || '';
      if (c) {
        if (chunkIndex === 0) pushLog('llm', 'info', `${agentNickname.value} 首token`);
        streamingText.value += c;
        _segmentText += c;
        // ★ 字幕由 TTS 分段回调驱动，不在 chunk 阶段提前展示
        updateHistory('assistant', streamingText.value);
        if (/[。！？!?\n]/.test(_segmentText.slice(-3))) {
          _segmentText = '';
          lastAssistantSubId = 0;
        }
      }
      return;
    }

    // ── tts_segment：Path B 流式 TTS，Python 端逐段合成并推送 ──
    if (evtType === 'tts_segment') {
      const audioBase64 = String(evt.audio_base64 || '');
      const sampleRate = Number(evt.sample_rate) || 24000;
      const segText = String(evt.segment_text || '');
      const segIndex = Number(evt.segment_index) || 0;
      const segTotal = Number(evt.segment_total) || 0;

      _streamTtsHandled = true;

      if (audioBase64 && segText) {
        // 有音频 + 字幕 → 入播放队列（音频与字幕同步消费）
        let audioSrc = '';
        try {
          const wavB64 = _pcmBase64ToWavBase64(audioBase64, sampleRate);
          audioSrc = `data:audio/wav;base64,${wavB64}`;
        } catch {
          pushLog('tts', 'warn', `段 ${segIndex + 1}/${segTotal} PCM 转换失败`);
          return;
        }
        pushLog('tts', 'info', `入队段 ${segIndex + 1}/${segTotal || '?'}`);
        enqueuePlayback({
          index: segIndex,
          total: segTotal,
          text: segText,
          audioSrc,
        });
      } else if (segText) {
        // LiveAct 模式：不含音频（视频流自带音轨），仅展示分段字幕
        newSub('assistant', segText);
        streamingText.value = segText;
      }
      return;
    }

    // ── 兼容旧协议：无 type 但有 content → 按 chunk 处理 ──
    if (!evtType && evt.content) {
      const c = evt.content || '';
      if (c) {
        if (chunkIndex === 0) pushLog('llm', 'info', `${agentNickname.value} 首token`);
        streamingText.value += c;
        _segmentText += c;
        // ★ 字幕由 TTS 分段回调驱动
        updateHistory('assistant', streamingText.value);
        if (/[。！？!?\n]/.test(_segmentText.slice(-3))) {
          _segmentText = '';
          lastAssistantSubId = 0;
        }
      }
      return;
    }

    // ── done ──
    if (name === 'done' || evtType === 'done') {
      const totalMs = Math.round(performance.now() - t0);
      const txt = streamingText.value;
      console.log('[TRACE-DEBUG] done event | streamingText final | len=' + txt.length + ' | text=' + JSON.stringify(txt));
      // 结束后残留段也完成，清空为下轮准备
      _segmentText = '';
      lastAssistantSubId = 0;
      finishTurn();
      if (txt.trim()) {
        pushLog('llm', 'info', `${agentNickname.value} 回复 (${txt.length}字 ${totalMs}ms)`, totalMs);
        // ★ tts_segment 已处理音频时跳过 done 的兜底 TTS
        if (!_streamTtsHandled) {
          onAgentReplyDone(txt);
        }
        pushHistory('assistant', txt);
        scheduleAutoRelisten();
      } else {
        pushLog('llm', 'warn', `${agentNickname.value} 流结束无内容`);
      }
      return;
    }

    // ── round_end / summary → 静默 ──
    if (evtType === 'round_end' || evtType === 'summary') return;

    // ── 未识别事件 ──
    pushLog('llm', 'info', `${agentNickname.value} ${evtType || name || '未识别'}`);
  } catch {}
}

function finishTurn() { isSending.value = false; closeSse(); _segmentText = ''; lastAssistantSubId = 0; }
function closeSse() { sseAbort?.abort(); sseAbort = null; }

// ── 结束对话 ─────────────────────────────────────────────
function resetConversation() {
  cancelAutoRelisten();
  closeSse();
  cleanup();
  stopPlayback();
  stopIdleVideo();
  stopLiveactStream();
  isSending.value = false;
  streamingText.value = '';
  // 清屏
  subtitles.value = [];
  clearPlaybackQueue();
  history.value = [];
  toast.success('对话已结束');
}

// ── 连续对话 ─────────────────────────────────────────────
let autoRelistenTimer: ReturnType<typeof setTimeout> | null = null;
const autoListenDelay = 1500;

function scheduleAutoRelisten() {
  cancelAutoRelisten();
  // 文字输入框打开时不自动开麦，用户可能在打字
  if (showTextInput.value) return;
  autoRelistenTimer = setTimeout(() => {
    if (!isRecording.value && !isSending.value && !isTranscribing.value) {
      void autoStartListening();
    }
  }, autoListenDelay);
}

function cancelAutoRelisten() {
  if (autoRelistenTimer) { clearTimeout(autoRelistenTimer); autoRelistenTimer = null; }
}

watch(isPlaying, (v, was) => {
  if (was && !v && !isRecording.value && !isSending.value) {
    scheduleAutoRelisten();
  }
});

async function autoStartListening() {
  if (!canUseAsr() || isRecording.value || isSending.value || isTranscribing.value) return;
  await toggleRecording();
}

// ── 电影级字幕 ───────────────────────────────────────────
interface SubLine { id: number; role: 'user' | 'assistant'; text: string }
const subtitles = ref<SubLine[]>([]);
let subSeq = 0;
let lastAssistantSubId = 0;

function newSub(role: 'user' | 'assistant', text: string) {
  const sl: SubLine = { id: ++subSeq, role, text };
  if (role === 'assistant') lastAssistantSubId = sl.id;
  subtitles.value.push(sl);
  while (subtitles.value.length > 200) subtitles.value.shift();
  autoScrollSubtitle();
}

let userScrolledUp = false;
const subtitleStageRef = ref<HTMLElement>();

function autoScrollSubtitle() {
  if (userScrolledUp) return;
  nextTick(() => {
    const el = subtitleStageRef.value;
    if (el) el.scrollTop = el.scrollHeight;
  });
}

function onSubtitleWheel() {
  const el = subtitleStageRef.value;
  if (!el) return;
  // 用户滚到距底部 40px 内则认为在看最新，取消手动模式
  userScrolledUp = el.scrollHeight - el.scrollTop - el.clientHeight > 40;
}

function updateSub(role: 'user' | 'assistant', text: string) {
  if (role === 'assistant' && lastAssistantSubId) {
    const idx = subtitles.value.findIndex(s => s.id === lastAssistantSubId);
    if (idx >= 0) {
      subtitles.value[idx].text = text;
      console.log('[TRACE-SUB] updateSub idx=' + idx + ' len=' + text.length + ' text=' + JSON.stringify(text).substring(0, 120));
      return;
    }
  }
  newSub(role, text);
  console.log('[TRACE-SUB] newSub role=' + role + ' len=' + text.length + ' text=' + JSON.stringify(text).substring(0, 120));
}

/**
 * 将 PCM s16le base64 转为 WAV base64（纯浏览器端，无额外依赖）。
 *
 * 前端播放队列需要 WAV Data URL 才能用 Audio() 播放，
 * 此函数在入队前将后端推送的原始 PCM 包装为完整 WAV。
 *
 * @param pcmBase64 - PCM s16le 原始字节的 base64 编码
 * @param sampleRate - 采样率（Hz），默认 24000
 * @returns WAV 文件的 base64 字符串
 */
function _pcmBase64ToWavBase64(pcmBase64: string, sampleRate = 24000): string {
  const pcm = atob(pcmBase64);
  const len = pcm.length;
  const headerLen = 44;
  const buf = new ArrayBuffer(headerLen + len);
  const view = new DataView(buf);

  // WAV header
  const writeStr = (off: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + len, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);       // PCM
  view.setUint16(22, 1, true);       // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true); // byte rate
  view.setUint16(32, 2, true);       // block align
  view.setUint16(34, 16, true);      // bits per sample
  writeStr(36, 'data');
  view.setUint32(40, len, true);

  // PCM data
  const pcmView = new Uint8Array(buf, headerLen);
  for (let i = 0; i < len; i++) {
    pcmView[i] = pcm.charCodeAt(i);
  }

  // ArrayBuffer → base64
  const bytes = new Uint8Array(buf);
  let b64 = '';
  for (let i = 0; i < bytes.byteLength; i++) {
    b64 += String.fromCharCode(bytes[i]);
  }
  return btoa(b64);
}

// ── 播放队列（TTS 分段串行播放，字幕与音频严格同步）───

/** 播放队列中的单条记录：按 segment_index 排序，串行消费 */
interface PlaybackItem {
  index: number;   // segment_index，保序用
  total: number;   // segment_total
  text: string;    // 分段文本（用于字幕展示）
  /** 音频数据 URL（已转 WAV） */
  audioSrc: string;
}

const playbackQueue = ref<PlaybackItem[]>([]);
let _playbackRunning = false;

/**
 * 将 TTS 分段加入播放队列。
 *
 * 按 segment_index 升序插入，保证即使网络乱序推送，消费时仍是正确顺序。
 * 如果当前没有正在播放，立即启动串行 Worker。
 */
function enqueuePlayback(item: PlaybackItem) {
  // 按 segment_index 排序插入
  const idx = playbackQueue.value.findIndex(p => p.index > item.index);
  if (idx === -1) {
    playbackQueue.value.push(item);
  } else {
    playbackQueue.value.splice(idx, 0, item);
  }
  if (!_playbackRunning) {
    _playbackRunning = true;
    workPlayback();
  }
}

/**
 * 串行播放 Worker：
 *   1. 从队列头部取出分段
 *   2. 在底部字幕区展示该段文本
 *   3. 播放对应音频
 *   4. 播完后继续下一个
 *   5. 队列清空后重置 _playbackRunning
 *
 * 保证：字幕文本出现在屏幕上的时刻 = 该段音频开始播放的时刻。
 */
async function workPlayback() {
  while (playbackQueue.value.length > 0) {
    const item = playbackQueue.value.shift()!;

    // 1. 先展示字幕（音频播放同步开始）
    newSub('assistant', item.text);

    // 2. 播放音频，等待完成
    try {
      await new Promise<void>((resolve, reject) => {
        const audio = new Audio(item.audioSrc);
        const onEnd = () => { cleanup(); resolve(); };
        const onErr = () => { cleanup(); reject(new Error('播放失败')); };
        const cleanup = () => {
          audio.removeEventListener('ended', onEnd);
          audio.removeEventListener('error', onErr);
        };
        audio.addEventListener('ended', onEnd);
        audio.addEventListener('error', onErr);
        audio.play().catch(onErr);
      });
    } catch {
      // 播放失败静默跳过，继续下一段
    }
  }
  _playbackRunning = false;
}

/**
 * 清空播放队列（结束对话时调用）。
 */
function clearPlaybackQueue() {
  playbackQueue.value = [];
  _playbackRunning = false;
}

// ── 文字兜底输入 ─────────────────────────────────────────
const textInputValue = ref('');
const textInputRef = ref<HTMLInputElement | null>(null);
const showTextInput = ref(false);
function toggleTextInput() {
  showTextInput.value = !showTextInput.value;
  if (showTextInput.value) {
    setTimeout(() => textInputRef.value?.focus(), 100);
  }
}
function submitTextInput() {
  const t = textInputValue.value.trim();
  if (!t || isSending.value) return;
  textInputValue.value = '';
  // 不清空 showTextInput，留着下一轮直接输入
  void sendMsg(t);
}

// ── 对话历史（流式更新） ─────────────────────────────
const panelOpen = ref(false);
interface HistItem { id: number; role: 'user' | 'assistant'; text: string }
const history = ref<HistItem[]>([]);
let hSeq = 0;
let lastAsstHistId = 0;
function pushHistory(role: 'user' | 'assistant', text: string) {
  if (!text.trim()) return;
  const h = { id: ++hSeq, role, text };
  if (role === 'assistant') lastAsstHistId = h.id;
  history.value.push(h);
}
/** 流式更新 AI 回复（原地替换最后一条 assistant，不重复 push） */
function updateHistory(role: 'user' | 'assistant', text: string) {
  if (role === 'assistant' && lastAsstHistId) {
    const idx = history.value.findIndex(h => h.id === lastAsstHistId);
    if (idx >= 0) { history.value[idx].text = text; return; }
  }
  pushHistory(role, text);
}

// ── Settings ─────────────────────────────────────────────
const settingsOpen = ref(false);
// 设置弹窗关闭时同时关闭所有多选下拉
watch(settingsOpen, (v) => { if (!v) closeAllMultiSelect(); });
const settingsTab = ref<'asr_tts' | 'liveact' | 'display' | 'page'>('asr_tts');

// ★ 新增开关
const showTextBtn = ref(localStorage.getItem('voice_show_text_btn') !== 'false');  // 是否展示文字输入按钮
const liveactEnabled = ref(localStorage.getItem('voice_liveact_enabled') !== 'false');  // 是否启用 LiveAct
const showDhPreview = ref(localStorage.getItem('voice_show_dh_preview') !== 'false');  // 是否展示人物预览图
const voiceFullscreen = ref(localStorage.getItem('voice_fullscreen') === 'true');  // 是否全屏（隐藏左侧菜单）
const showVoiceLogs = ref(localStorage.getItem('voice_show_logs') !== 'false');  // 是否展示日志面板
const showVoiceLyrics = ref(localStorage.getItem('voice_show_lyrics') !== 'false');  // 是否展示歌词

// LiveAct 生成参数
const laMainPrompt = ref(localStorage.getItem('voice_la_main_prompt') || '一个人在说话');
/** 可视化编辑提示词列表 */

function initLaPromptItems(): { from: number; to: number; text: string }[] {
  try {
    const raw = localStorage.getItem('voice_la_prompt_items');
    if (raw) return JSON.parse(raw);
  } catch {}
  const old = localStorage.getItem('voice_la_prompt_json');
  if (old && old.startsWith('[')) {
    try {
      const arr = JSON.parse(old);
      if (Array.isArray(arr) && arr.length) {
        if (Array.isArray(arr[0]) && arr[0].length === 3) {
          return arr.map((a: any[]) => ({ from: Number(a[0]) || 0, to: Number(a[1]) || 2, text: String(a[2] || '') }));
        }
        if (typeof arr[0] === 'object' && !Array.isArray(arr[0])) {
          return arr.map((o: any, i: number) => ({ from: i * 2, to: i * 2 + 2, text: o.prompt || o.text || '' }));
        }
        if (Array.isArray(arr[0]) && arr[0].length === 2) {
          return arr.map((a: any[], i: number) => ({ from: i * 2, to: i * 2 + 2, text: String(a[1] || '') }));
        }
      }
    } catch {}
  }
  return [{ from: 0, to: 2, text: '' }];
}
const laPromptItems = ref<{ from: number; to: number; text: string }[]>(initLaPromptItems());
const laPromptJson = computed(() => {
  const valid = laPromptItems.value.filter(p => p.text.trim());
  return valid.length ? JSON.stringify(valid.map(p => [p.from, p.to, p.text.trim()])) : '';
});
const laFps = ref(Number(localStorage.getItem('voice_la_fps') || 20));
const laStreamAudio = ref(localStorage.getItem('voice_la_stream_audio') === 'true');

// 数字人预览图调节
const dhOpacity = ref(Number(localStorage.getItem('voice_dh_opacity') || 32));
const dhScale = ref(Number(localStorage.getItem('voice_dh_scale') || 80));
const dhMaskRight = ref(Number(localStorage.getItem('voice_dh_mask_right') || 70));
const dhMaskMid = ref(Number(localStorage.getItem('voice_dh_mask_mid') || 35));
const dhBrightness = ref(Number(localStorage.getItem('voice_dh_brightness') || 120));
const dhFeather = ref(Number(localStorage.getItem('voice_dh_feather') || 0));
const dhBlendMode = ref<'none' | 'darken' | 'multiply'>(
  (localStorage.getItem('voice_dh_blend_mode') as any) || 'none',
);  // 混合模式：无 / darken(白底抠图) / multiply(透明底)

// ── LiveAct 语音模式进度 ──
const laVoiceStage = ref<'idle' | 'tts' | 'submitted' | 'streaming' | 'done' | 'timeout' | 'error'>('idle');
const laVoiceChunks = ref({ generated: 0, total: 0 });
const laVoiceWaitSeconds = ref(0); // 预加载倒计时秒数
let laVoiceWaitTimer: ReturnType<typeof setInterval> | null = null;
const laVoiceProgress = computed(() => {
  switch (laVoiceStage.value) {
    case 'idle': return 0;
    case 'tts': return 15;
    case 'submitted': {
      const { generated, total } = laVoiceChunks.value;
      if (total > 0) return Math.min(35, Math.round((generated / total) * 35));
      return 30;
    }
    case 'streaming':
      if (laVoiceChunks.value.total > 0) {
        return 35 + Math.round((laVoiceChunks.value.generated / laVoiceChunks.value.total) * 55);
      }
      return 50;
    case 'done': return 100;
    case 'timeout': return 30;
    case 'error': return 0;
    default: return 0;
  }
});
const laVoiceStageLabel = computed(() => {
  switch (laVoiceStage.value) {
    case 'idle': return '';
    case 'tts': return '🎙 合成语音中…';
    case 'submitted': {
      const { generated, total } = laVoiceChunks.value;
      return `📤 生成中 ${generated}${total ? '/' + total : ''} 帧`;
    }
    case 'streaming': {
      const { generated, total } = laVoiceChunks.value;
      return `🎬 视频播放中 ${generated}${total ? '/' + total : ''} 帧`;
    }
    case 'done': {
      const { generated } = laVoiceChunks.value;
      return `✅ 生成完成${generated ? ' · ' + generated + '帧' : ''}`;
    }
    case 'timeout': return '⏱ 生成超时';
    case 'error': return '⚠️ 出错';
    default: return '';
  }
});
function onToggleAsr(e: Event) { asrEnabled.value = (e.target as HTMLInputElement).checked; }
function onToggleTts(e: Event) { ttsEnabled.value = (e.target as HTMLInputElement).checked; }

function saveSettings() {
  localStorage.setItem('voice_silence_threshold', String(silenceThreshold.value));
  localStorage.setItem('voice_silence_duration', String(silenceDurationMs.value));
  localStorage.setItem('voice_min_speech_active', String(minSpeechActiveMs.value));
  localStorage.setItem('voice_dh_opacity', String(dhOpacity.value));
  localStorage.setItem('voice_dh_scale', String(dhScale.value));
  localStorage.setItem('voice_dh_mask_right', String(dhMaskRight.value));
  localStorage.setItem('voice_dh_mask_mid', String(dhMaskMid.value));
  localStorage.setItem('voice_dh_brightness', String(dhBrightness.value));
  localStorage.setItem('voice_dh_feather', String(dhFeather.value));
  localStorage.setItem('voice_dh_blend_mode', dhBlendMode.value);
  localStorage.setItem('voice_asr_fallback_text', fallbackText.value);
  localStorage.setItem('voice_greeting_text', greetingText.value);
  localStorage.setItem('voice_dh_fallback_material_record_id', String(dhFallbackMaterialRecordId.value || 0));
  localStorage.setItem('voice_dh_greeting_material_record_id', String(dhGreetingMaterialRecordId.value || 0));
  localStorage.setItem('voice_tts_volume', String(Math.round(ttsVolume.value * 100)));
  localStorage.setItem('voice_bgm_volume', String(Math.round(bgmVolume.value * 100)));
  localStorage.setItem('voice_liveact_volume', String(Math.round(liveactVolume.value * 100)));
  localStorage.setItem('voice_la_main_prompt', laMainPrompt.value);
  localStorage.setItem('voice_la_prompt_items', JSON.stringify(laPromptItems.value));
  localStorage.setItem('voice_la_prompt_json', laPromptJson.value);
  localStorage.setItem('voice_la_fps', String(laFps.value));
  localStorage.setItem('voice_la_stream_audio', laStreamAudio.value ? 'true' : 'false');
  localStorage.setItem('voice_dh_api_idle_enabled', dhApiIdleEnabled.value ? 'true' : 'false');
  localStorage.setItem('voice_show_text_btn', showTextBtn.value ? 'true' : 'false');
  localStorage.setItem('voice_liveact_enabled', liveactEnabled.value ? 'true' : 'false');
  localStorage.setItem('voice_liveact_mode', liveactMode.value);
  localStorage.setItem('voice_show_dh_preview', showDhPreview.value ? 'true' : 'false');
  localStorage.setItem('voice_show_logs', showVoiceLogs.value ? 'true' : 'false');
  localStorage.setItem('voice_show_lyrics', showVoiceLyrics.value ? 'true' : 'false');
  localStorage.setItem('voice_display_mode', voiceDisplayMode.value);
  const prevFullscreen = localStorage.getItem('voice_fullscreen') === 'true';
  localStorage.setItem('voice_fullscreen', voiceFullscreen.value ? 'true' : 'false');
  if (prevFullscreen !== voiceFullscreen.value) {
    document.dispatchEvent(new CustomEvent('voice-fullscreen-changed', { detail: voiceFullscreen.value }));
  }
  settingsOpen.value = false;
  toast.success('设置已保存');
}

// ── 派生 ─────────────────────────────────────────────────
const isLive = computed(() => isRecording.value || isPlaying.value || isSending.value || isTranscribing.value);
const orbState = computed<OrbState>(() => {
  if (isSending.value || isTranscribing.value || isSynthesizing.value) return 'processing';
  if (isPlaying.value) return 'ai-speaking';
  if (isRecording.value) return isMuted.value ? 'idle' : 'listening';
  return 'idle';
});

// ── 提示词编辑器操作（RealtimeVoiceView） ──────────────

function addVoicePromptItem() {
  const items = laPromptItems.value;
  const last = items[items.length - 1];
  items.push({ from: last ? last.to : 0, to: last ? last.to + 2 : 2, text: '' });
}
function removeVoicePromptItem(idx: number) {
  if (laPromptItems.value.length <= 1) return;
  laPromptItems.value.splice(idx, 1);
}
let _voiceDragIdx = -1;
function onVoicePromptDragStart(e: DragEvent, idx: number) {
  _voiceDragIdx = idx;
  if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move';
}
function onVoicePromptDragOver(e: DragEvent, _idx: number) { e.dataTransfer!.dropEffect = 'move'; }
function onVoicePromptDrop(e: DragEvent, idx: number) {
  if (_voiceDragIdx >= 0 && _voiceDragIdx !== idx) {
    const items = laPromptItems.value;
    const moved = items.splice(_voiceDragIdx, 1)[0];
    items.splice(idx, 0, moved);
  }
  _voiceDragIdx = -1;
}

const orbDisabled = computed(() => isTranscribing.value || isSending.value);
const orbAudioLevel = computed(() =>
  orbState.value === 'ai-speaking' ? ttsLevel.value :
  orbState.value === 'listening' ? micLevel.value : 0,
);

async function onOrbClick() {
  if (!canUseAsr()) { toast.error('请先绑定 ASR 模型'); return; }
  await toggleRecording();
}
function goBack() {
  // ★ 先关闭所有面板/弹窗，确保 position:fixed 遮罩不会残留
  panelOpen.value = false;
  settingsOpen.value = false;
  if (isRecording.value) toggleRecording();
  router.push('/chat');
}

// ── 入场招呼：加载完成后自动播报 ─────────────────────────
let _greetingPlayed = false;
watch([loaded, () => agents.value.length], ([ld, len]) => {
  if (ld && len > 0 && !_greetingPlayed && greetingText.value.trim()) {
    _greetingPlayed = true;
    pushLog('llm', 'info', `播报入场招呼`);
    if (dhGreetingMaterialRecordId.value) {
      void playMaterialVideo(dhGreetingMaterialRecordId.value, '入场招呼', greetingText.value);
    } else {
      void playTtsForText(greetingText.value);
    }
  }
});
onBeforeUnmount(() => {
  sseUnmounted = true; closeSse(); cancelAutoRelisten();
  panelOpen.value = false;
  settingsOpen.value = false;
  if (laVoiceWaitTimer) { clearInterval(laVoiceWaitTimer); laVoiceWaitTimer = null; }
  stopMaterialVideo(false);
  stopIdleVideo();
  stopLiveactStream();
  stopLocalVideo();
  stopMusicLyricsSync();
  // ★ 拖拽手柄清理
  document.removeEventListener('mousemove', onDhResizeMove);
  document.removeEventListener('mouseup', onDhResizeEnd);
  document.removeEventListener('touchmove', onDhResizeMove);
  document.removeEventListener('touchend', onDhResizeEnd);
  document.removeEventListener('music-track-changed', onMusicTrackChanged as EventListener);
  document.removeEventListener('keydown', onMultiSelectEscape);
  cleanup();
  restoreMusic(); // 离开语音页面恢复背景音乐音量
  const d = document.documentElement;
  d.style.removeProperty('--bar0'); d.style.removeProperty('--bar1');
  d.style.removeProperty('--bar2'); d.style.removeProperty('--bar3');
  d.style.removeProperty('--bar4');
});

// ════════════════════════════════════════════════════════
// 背景音乐歌词展示（仅语音模式下展示）
// ════════════════════════════════════════════════════════

interface LyricLine {
  time: number;   // 秒
  text: string;
}

const currentLyricLines = ref<LyricLine[]>([]);
const currentLyricIndex = ref(-1);
const showLyrics = ref(false);
const lyricSongName = ref('');
const lyricArtist = ref('');
let _lyricSyncTimer: ReturnType<typeof setInterval> | null = null;

/** 解析 LRC 歌词格式 */
function parseLrc(lrcText: string): LyricLine[] {
  const lines: LyricLine[] = [];
  const regex = /\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)/;
  const rawLines = lrcText.split('\n');

  for (const raw of rawLines) {
    const match = raw.match(regex);
    if (match) {
      const min = parseInt(match[1], 10);
      const sec = parseInt(match[2], 10);
      const ms = match[3] ? parseInt(match[3].padEnd(3, '0'), 10) / 1000 : 0;
      const time = min * 60 + sec + ms;
      const text = (match[4] || '').trim();
      if (text) {
        lines.push({ time, text });
      }
    } else {
      // 非 LRC 格式：按纯文本行处理，每行间隔 5 秒
      const text = raw.trim();
      if (text) {
        lines.push({ time: lines.length * 5, text });
      }
    }
  }
  return lines.sort((a, b) => a.time - b.time);
}

/** 开始同步歌词 */
function startMusicLyricsSync(lyrics: string, songName: string, artist: string) {
  stopMusicLyricsSync();
  const lines = parseLrc(lyrics);
  if (lines.length === 0) {
    currentLyricLines.value = [];
    showLyrics.value = false;
    return;
  }
  currentLyricLines.value = lines;
  currentLyricIndex.value = -1;
  lyricSongName.value = songName;
  lyricArtist.value = artist;
  showLyrics.value = true;

  // 定时同步歌词位置
  _lyricSyncTimer = setInterval(() => {
    const audio = document.querySelector('audio') as HTMLAudioElement | null;
    if (!audio || audio.paused) return;
    const ct = audio.currentTime;
    // 找到当前应该显示的歌词行
    let idx = -1;
    for (let i = 0; i < lines.length; i++) {
      if (lines[i].time <= ct) {
        idx = i;
      } else {
        break;
      }
    }
    currentLyricIndex.value = idx;
  }, 100);
}

/** 停止歌词同步 */
function stopMusicLyricsSync() {
  if (_lyricSyncTimer) {
    clearInterval(_lyricSyncTimer);
    _lyricSyncTimer = null;
  }
  showLyrics.value = false;
  currentLyricLines.value = [];
  currentLyricIndex.value = -1;
}

/** 滚动到当前歌词行 */
function scrollLyricIntoView(el: HTMLElement) {
  el.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

/** 监听全局 music-track-changed 事件 */
function onMusicTrackChanged(e: CustomEvent) {
  const { musicName, artist, lyrics } = e.detail || {};
  if (lyrics && lyrics.trim()) {
    startMusicLyricsSync(lyrics, musicName || '', artist || '');
  } else {
    stopMusicLyricsSync();
  }
}

onMounted(() => {
  loadAll();
  document.addEventListener('music-track-changed', onMusicTrackChanged as EventListener);
  document.addEventListener('keydown', onMultiSelectEscape);

  // 如果当前已有音乐在播放，向 App.vue 请求当前歌曲信息
  const audio = document.querySelector('audio') as HTMLAudioElement | null;
  if (audio && !audio.paused) {
    document.dispatchEvent(new CustomEvent('music-track-query'));
  }
});

</script>

<template>
  <div class="voice-page page-content">
    <div class="voice-root" :class="{ live: isLive }">
    <!-- 数字人预览图：右侧背景融入 -->
      <div
        v-if="hasDigitalHuman"
        class="dh-resize-handle"
        :class="{ 'dh-resize-handle--active': dhResizing }"
        :style="{ right: dhPanelWidth + '%' }"
        @mousedown="onDhResizeStart"
        @touchstart.prevent="onDhResizeStart"
      >
        <div class="dh-resize-handle__grip" />
      </div>
      <div v-if="hasDigitalHuman" class="dh-ambient" :style="{ ...dhContainerStyle, width: dhPanelWidth + '%' }">
      <!-- LiveAct 实时视频流（说话时覆盖，最高优先级） -->
      <video
        v-if="(liveactEnabled || voiceDisplayMode === 'local_video') && showLiveactVideo"
        ref="liveactVideoRef"
        class="dh-ambient-video"
        :style="dhImgStyle"
        autoplay
        playsinline
      ></video>
      <!-- 绑定素材视频：ASR 兜底 / 入场招呼，播放素材原音频 -->
      <video
        v-else-if="showMaterialVideo"
        ref="materialVideoRef"
        class="dh-ambient-video"
        :style="dhImgStyle"
        autoplay
        playsinline
      ></video>
      <!-- API 模式段间过渡：idle 循环视频（替代冻结帧） -->
      <video
        v-else-if="showIdleVideo"
        ref="idleVideoRef"
        class="dh-ambient-video"
        :style="dhImgStyle"
        autoplay
        playsinline
        muted
        loop
      ></video>
      <!-- 本地视频模式：播放本地 HLS 流替代图片 -->
      <video
        v-else-if="voiceDisplayMode === 'local_video' && dhId"
        ref="dhLocalVideoRef"
        class="dh-ambient-video"
        :style="dhImgStyle"
        autoplay
        playsinline
        muted
      ></video>
      <!-- 图片模式：展示预览图片 -->
      <img v-else-if="showDhPreview" :src="dhPreviewUrl" alt="数字人" class="dh-ambient-img" :style="dhImgStyle" />
      <!-- 关键帧冻结：段间过渡覆盖层，显示上一段视频的最后一帧 -->
      <Transition name="frozen">
        <img
          v-if="frozenFrameUrl"
          :src="frozenFrameUrl"
          class="dh-frozen-frame"
          :style="dhImgStyle"
        />
      </Transition>
      <!-- LiveAct 生成进度条覆盖层 -->
      <div v-if="laVoiceStage !== 'idle'" class="dh-liveact-progress" :class="{ 'dh-liveact-progress--done': laVoiceStage === 'done' }">
        <div class="dh-liveact-progress__bar-track">
          <div class="dh-liveact-progress__bar-fill" :style="{ width: laVoiceProgress + '%' }" />
        </div>
        <span class="dh-liveact-progress__label">{{ laVoiceStageLabel }}</span>
      </div>
    </div>
    <!-- Topbar -->
    <header class="topbar">
      <button class="voice-btn" @click="goBack">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <line x1="19" y1="12" x2="5" y2="12" /><polyline points="12 19 5 12 12 5" />
        </svg>
        <span>返回</span>
      </button>
      <div class="topbar-center">
        <span class="topbar-title">{{ groupName || '语音对话' }}</span>
      </div>
      <div class="topbar-actions">
        <button class="icon-btn" :class="{ active: panelOpen }" @click="panelOpen = !panelOpen" title="对话记录">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
          </svg>
          <span v-if="!panelOpen && history.length" class="chat-badge visible" />
        </button>
        <button class="icon-btn" @click="settingsOpen = true" title="设置">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c0 .66.39 1.25 1 1.51H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
        </button>
      </div>
    </header>

    <!-- ★ Stage: mic-gate + orb + stop-btn 三段式布局 -->
    <main class="stage">
      <div class="orb-wrap" :class="{ live: isLive }">
        <!-- 左侧：mic-gate（静音按钮 + 噪音门弧线） -->
        <div class="mic-gate" :class="{ 'gate-open': gateOpen }">
          <svg class="mic-gate-arc" viewBox="0 0 100 100" aria-hidden="true">
            <!-- 轨道 -->
            <path
              class="mga-track"
              :d="`M ${50 + 42 * Math.cos(135 * Math.PI / 180)} ${50 + 42 * Math.sin(135 * Math.PI / 180)} A 42 42 0 1 1 ${50 + 42 * Math.cos(315 * Math.PI / 180)} ${50 + 42 * Math.sin(315 * Math.PI / 180)}`"
              fill="none"
            />
            <!-- 填充（随 micLevel 增长） -->
            <path
              class="mga-fill"
              :d="`M ${50 + 42 * Math.cos(135 * Math.PI / 180)} ${50 + 42 * Math.sin(135 * Math.PI / 180)} A 42 42 0 1 1 ${50 + 42 * Math.cos(315 * Math.PI / 180)} ${50 + 42 * Math.sin(315 * Math.PI / 180)}`"
              fill="none"
              :stroke-dasharray="gateFillDasharray"
            />
            <!-- 手柄小球 -->
            <circle
              class="mga-handle"
              :cx="gateHandleX"
              :cy="gateHandleY"
              r="3"
            />
            <!-- 拖拽热区：弧形但不参与拖拽(mychat 简化) -->
            <path
              class="mga-hit"
              :d="`M ${50 + 42 * Math.cos(135 * Math.PI / 180)} ${50 + 42 * Math.sin(135 * Math.PI / 180)} A 42 42 0 1 1 ${50 + 42 * Math.cos(315 * Math.PI / 180)} ${50 + 42 * Math.sin(315 * Math.PI / 180)}`"
              fill="none"
            />
          </svg>
          <button
            class="side-btn mic-btn"
            :class="{ muted: isMuted }"
            :disabled="!isLive"
            @click="toggleMute()"
            title="静音"
            aria-label="静音"
          >
            <svg class="mic-on" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 10a7 7 0 0 0 14 0" /><line x1="12" y1="19" x2="12" y2="22" />
            </svg>
            <svg class="mic-off" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
              <line x1="2" y1="2" x2="22" y2="22" /><path d="M9 5a3 3 0 0 1 6 0v4" /><path d="M9 10v1a3 3 0 0 0 5.1 2.1" /><path d="M19 10a7 7 0 0 1-1.24 3.97" /><path d="M5 10a7 7 0 0 0 11 5.67" /><line x1="12" y1="19" x2="12" y2="22" />
            </svg>
          </button>
        </div>

        <RealtimeOrb :state="orbState" :disabled="orbDisabled" :audioLevel="orbAudioLevel" :countdown="silenceCountdown" @click="onOrbClick" />

        <!-- 打字按钮 + 输入框（垂直堆叠） -->
        <div v-if="showTextBtn" class="type-area">
          <button
            class="side-btn type-btn"
            :class="{ active: showTextInput }"
            @click="toggleTextInput"
            title="文字输入"
            aria-label="文字输入"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="4 7 4 4 20 4 20 7"/><line x1="9" y1="20" x2="15" y2="20"/><line x1="12" y1="4" x2="12" y2="20"/>
            </svg>
          </button>
          <Transition name="type-input">
            <div v-if="showTextInput" class="voice-type-box">
              <div class="voice-type-box__row">
                <input
                  ref="textInputRef"
                  v-model="textInputValue"
                  type="text"
                  class="voice-type-box__field"
                  placeholder="说点什么…"
                  :disabled="isSending"
                  @keydown.enter="submitTextInput"
                  @keydown.escape="showTextInput = false"
                />
                <button
                  class="voice-type-box__send"
                  :disabled="!textInputValue.trim() || isSending"
                  @click="submitTextInput"
                >
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/>
                  </svg>
                </button>
              </div>
            </div>
          </Transition>
        </div>

        <!-- 右侧：结束按钮 -->
        <button
          class="side-btn stop-btn"
          :disabled="!isLive && history.length === 0"
          @click="resetConversation"
          title="结束对话"
          aria-label="结束对话"
        >
          <svg viewBox="0 0 24 24" fill="currentColor">
            <rect x="6" y="6" width="12" height="12" rx="2" />
          </svg>
        </button>
      </div>

      <!-- ★ 实时 ASR 部分结果：说话时逐字显示 -->
      <div v-if="partialAsrText && isRecording" class="partial-asr">{{ partialAsrText }}</div>

      <!-- ★ 背景音乐歌词展示（仅语音模式，音乐播放时显示） -->
      <div v-if="showVoiceLyrics && showLyrics && currentLyricLines.length" class="music-lyrics-stage">
        <div class="music-lyrics-header">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>
          </svg>
          <span class="music-lyrics-song">{{ lyricSongName }}</span>
          <span v-if="lyricArtist" class="music-lyrics-artist">— {{ lyricArtist }}</span>
        </div>
        <div class="music-lyrics-scroll" ref="lyricsScrollRef">
          <div
            v-for="(line, idx) in currentLyricLines"
            :key="idx"
            class="music-lyrics-line"
            :class="{
              'music-lyrics-line--active': idx === currentLyricIndex,
              'music-lyrics-line--past': idx < currentLyricIndex,
              'music-lyrics-line--future': idx > currentLyricIndex,
            }"
            :ref="(el: any) => { if (idx === currentLyricIndex && el) scrollLyricIntoView(el); }"
          >
            <span class="music-lyrics-text">{{ line.text }}</span>
          </div>
        </div>
      </div>
    </main>

    <!-- ★ 电影级底部字幕 -->
    <div
      v-if="subtitles.length"
      ref="subtitleStageRef"
      class="subtitle-stage"
      @wheel.passive="onSubtitleWheel"
    >
      <div v-for="s in subtitles" :key="s.id" class="subtitle-card" :class="[s.role, { 'is-active': s.id === subtitles[subtitles.length - 1]?.id }]">
        <div class="subtitle-inner">
          <span class="subtitle-label">{{ s.role === 'user' ? (myPersonaName || '我') : (agentNickname) }}</span>
          <span class="subtitle-body">{{ s.text }}</span>
          <span v-if="s.role === 'assistant' && isSending && s.id === subtitles[subtitles.length - 1]?.id" class="subtitle-cursor" />
        </div>
      </div>
    </div>

    <footer v-if="!subtitles.length" class="footer">orb 语音模式<template v-if="asrEnabled"> · ASR</template><template v-if="ttsEnabled"> · TTS</template></footer>
  </div>

  <!-- 对话历史面板 -->
  <div class="chat-panel" :class="{ open: panelOpen }">
    <div class="chat-panel-backdrop" @click="panelOpen = false" />
    <div class="chat-panel-inner">
      <header class="chat-panel-header">
        <h3>对话记录</h3>
        <button class="icon-btn" @click="panelOpen = false">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" /></svg>
        </button>
      </header>
      <div class="chat-history">
        <div v-if="!history.length" class="chat-empty">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
          <span class="chat-empty-title">暂无对话</span>
        </div>
        <div v-for="m in history" :key="m.id" class="hist-msg" :class="m.role">
          <span class="hist-role">{{ m.role === 'user' ? (myPersonaName || '我') : (agentNickname) }}</span>
          <div class="hist-body">{{ m.text }}</div>
        </div>
      </div>
    </div>
  </div>

  <!-- Settings Modal -->
  <div class="modal-overlay" :class="{ open: settingsOpen }" @click.self="settingsOpen = false">
    <div class="modal-panel">
      <header class="modal-header">
        <h3>语音设置</h3>
        <button class="icon-btn" @click="settingsOpen = false">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" /></svg>
        </button>
      </header>

      <!-- Tab 切换栏 -->
      <nav class="settings-tabs">
        <button class="settings-tab" :class="{ 'settings-tab--active': settingsTab === 'asr_tts' }" @click="settingsTab = 'asr_tts'">
          语音识别
        </button>
        <button class="settings-tab" :class="{ 'settings-tab--active': settingsTab === 'liveact' }" @click="settingsTab = 'liveact'">
          LiveAct
        </button>
        <button class="settings-tab" :class="{ 'settings-tab--active': settingsTab === 'display' }" @click="settingsTab = 'display'">
          预览调节
        </button>
        <button class="settings-tab" :class="{ 'settings-tab--active': settingsTab === 'page' }" @click="settingsTab = 'page'">
          页面设置
        </button>
      </nav>

      <div class="modal-body">
        <!-- ======== Tab 1: 语音识别 ======== -->
        <div v-show="settingsTab === 'asr_tts'" class="settings-tab-panel">
          <!-- 开关 -->
          <div class="settings-section">
            <div class="settings-section__title">功能开关</div>
            <div class="toggle-row-2col">
              <label class="toggle-label">
                <span>ASR 语音识别</span>
                <input type="checkbox" :checked="asrEnabled" @change="onToggleAsr" />
              </label>
              <label class="toggle-label">
                <span>TTS 语音播报</span>
                <input type="checkbox" :checked="ttsEnabled" @change="onToggleTts" />
              </label>
            </div>
          </div>

          <!-- 音量控制 -->
          <div class="settings-section">
            <div class="settings-section__title">音量控制</div>
            <label class="field">
              <span>TTS 播报音量 {{ Math.round(ttsVolume * 100) }}%</span>
              <input type="range" min="10" max="200" step="5" v-model.number="ttsVolumeRaw" />
            </label>
            <label class="field">
              <span>背景音乐音量 {{ Math.round(bgmVolume * 100) }}%</span>
              <input type="range" min="0" max="100" step="5" v-model.number="bgmVolumeRaw" />
              <small>录音时自动降至当前值的一半，停止录音后恢复</small>
            </label>
            <label class="field">
              <span>LiveAct 视频音量 {{ Math.round(liveactVolume * 100) }}%</span>
              <input type="range" min="0" max="200" step="5" v-model.number="liveactVolumeRaw" />
            </label>
          </div>

          <!-- 提示语 -->
          <div class="settings-section">
            <div class="settings-section__title">提示语</div>
            <div class="toggle-row-2col">
              <label class="field">
                <span>ASR 兜底提示语</span>
                <input type="text" v-model="fallbackText" maxlength="100" placeholder="如：小猫没有听清楚你说什么呢" class="field-input" />
              </label>
              <label class="field">
                <span>入场招呼</span>
                <input type="text" v-model="greetingText" maxlength="100" placeholder="如：你好，有什么可以帮你的？" class="field-input" />
              </label>
              <label class="field">
                <span>ASR 兜底素材视频</span>
                <select v-model.number="dhFallbackMaterialRecordId" class="field-input">
                  <option :value="0">不绑定（使用文本 TTS）</option>
                  <option v-for="r in dhLocalRecords" :key="'fallback-' + r.id" :value="Number(r.id)">
                    {{ r.record_name || '未命名' }} · {{ r.chunk_count }}分片
                  </option>
                </select>
                <small>绑定后 ASR 无结果时播放素材原视频和原音频，不再合成兜底 TTS。</small>
              </label>
              <label class="field">
                <span>入场招呼素材视频</span>
                <select v-model.number="dhGreetingMaterialRecordId" class="field-input">
                  <option :value="0">不绑定（使用文本 TTS）</option>
                  <option v-for="r in dhLocalRecords" :key="'greeting-' + r.id" :value="Number(r.id)">
                    {{ r.record_name || '未命名' }} · {{ r.chunk_count }}分片
                  </option>
                </select>
                <small>绑定后进入语音模式时播放素材原视频和原音频，不再合成入场 TTS。</small>
              </label>
            </div>
            <div v-if="dhId && !dhLocalRecords.length && !dhLocalRecordsLoading" style="margin-top:8px;font-size:12px;color:var(--text-muted)">
              暂无可绑定素材，请先保存 LiveAct 生成记录。
            </div>
          </div>

          <!-- 静音检测 -->
          <div class="settings-section">
            <div class="settings-section__title">静音检测</div>
            <label class="field">
              <span>静音灵敏度 {{ (silenceThreshold * 100).toFixed(0) }}%</span>
              <div class="sensitivity-row">
                <input type="range" min="1" max="50" step="1" v-model.number="silenceThresholdMulti" />
                <span class="mic-live" :class="{ active: isRecording }">当前 {{ (micLevel * 100).toFixed(1) }}%</span>
              </div>
              <div class="dual-bar">
                <div class="dual-bar__label">阈值</div>
                <div class="dual-bar__track"><div class="dual-bar__fill dual-bar__fill--threshold" /><span class="dual-bar__val">{{ (silenceThreshold * 100).toFixed(0) }}%</span></div>
                <div class="dual-bar__label">当前</div>
                <div class="dual-bar__track"><div class="dual-bar__fill dual-bar__fill--live" /><span class="dual-bar__val" :class="{ over: micLevel >= silenceThreshold }">{{ (micLevel * 100).toFixed(1) }}% {{ micLevel >= silenceThreshold ? '说话中' : '安静' }}</span></div>
              </div>
              <small>下条超过上条 = 正在说话。低于上条持续 → 触发自动发送。</small>
            </label>
            <label class="field">
              <span>静音等待 {{ (silenceDurationMs / 1000).toFixed(1) }}s</span>
              <input type="range" min="400" max="3000" step="100" v-model.number="silenceDurationMs" />
              <small>连续安静多久后自动发送，设短响应快但容错低。</small>
            </label>
            <label class="field">
              <span>最小说话 {{ minSpeechActiveMs }}ms</span>
              <input type="range" min="0" max="1000" step="50" v-model.number="minSpeechActiveMs" />
              <small>至少说多久才进入倒计时，防止咳嗽/杂音误触发。0 = 任何声音后都可停止。</small>
            </label>
          </div>
        </div>

        <!-- ======== Tab 2: LiveAct 生成参数 ======== -->
        <div v-show="settingsTab === 'liveact'" class="settings-tab-panel">
          <!-- 基本开关 -->
          <div class="settings-section">
            <div class="settings-section__title">基本设置</div>
            <div class="toggle-row-2col">
              <label class="toggle-label">
                <span>启用 LiveAct 数字人</span>
                <input type="checkbox" :checked="liveactEnabled" @change="liveactEnabled = ($event.target as HTMLInputElement).checked" />
              </label>
              <label class="toggle-label">
                <span>视频包含音频轨</span>
                <input type="checkbox" :checked="laStreamAudio" @change="laStreamAudio = ($event.target as HTMLInputElement).checked" />
              </label>
            </div>
            <small style="display:block;margin-top:6px">关闭 LiveAct 后右侧不展示数字人视频，仅保留预览图片。音频轨开启后 HLS 流包含音频。</small>
          </div>

          <!-- 生成模式 & 素材 -->
          <div class="settings-section">
            <div class="settings-section__title">生成模式</div>
            <div class="toggle-row">
              <label class="toggle-label">
                <span>API（GPU 实时生成）</span>
                <input type="radio" value="api" v-model="liveactMode" />
              </label>
              <label class="toggle-label">
                <span>本地（缓存 TS 拼合）</span>
                <input type="radio" value="local" v-model="liveactMode" />
              </label>
            </div>

            <!-- API 模式：段间过渡素材 -->
            <div v-if="liveactMode === 'api' && dhId && dhLocalRecords.length > 0" class="multi-select-wrap" style="margin-top:10px">
              <label class="toggle-label" style="margin-bottom:8px">
                <span>启用段间过渡</span>
                <input type="checkbox" v-model="dhApiIdleEnabled" />
              </label>
              <div class="multi-select-trigger" :class="{ 'multi-select-trigger--disabled': !dhApiIdleEnabled }" @click.stop="dhApiIdleEnabled && toggleMultiSelect('api_idle')">
                <span v-if="!dhApiIdleEnabled" class="multi-select-placeholder">已关闭</span>
                <span v-else-if="dhApiIdleRecordIds.length === 0" class="multi-select-placeholder">冻结关键帧（默认）</span>
                <span v-else class="multi-select-count">{{ selectedRecordsLabel(dhApiIdleRecordIds, dhLocalRecords) }}</span>
                <span class="multi-select-arrow" :class="{ 'multi-select-arrow--open': multiSelectOpen['api_idle'] }">▾</span>
              </div>
              <Transition name="ms-drop">
                <div v-if="dhApiIdleEnabled && multiSelectOpen['api_idle']" class="multi-select-dropdown">
                <div class="multi-select-actions">
                  <button class="btn-ghost btn-sm" @click="dhApiIdleRecordIds = []; saveRecordIds('voice_dh_api_idle_records', []); closeMultiSelect('api_idle')">清空</button>
                  <button class="btn-ghost btn-sm" @click="dhApiIdleRecordIds = dhLocalRecords.map(r => r.id); saveRecordIds('voice_dh_api_idle_records', dhApiIdleRecordIds); closeMultiSelect('api_idle')">全选</button>
                </div>
                <label v-for="r in dhLocalRecords" :key="r.id" class="multi-select-item">
                  <input type="checkbox" :value="r.id" v-model="dhApiIdleRecordIds"
                    @change="saveRecordIds('voice_dh_api_idle_records', dhApiIdleRecordIds)" />
                  <span>{{ r.record_name || '未命名' }}</span>
                  <span class="multi-select-meta">{{ r.chunk_count }}分片</span>
                </label>
              </div>
              </Transition>
            </div>

            <!-- 本地模式：拼接素材 -->
            <div v-if="liveactMode === 'local' && dhId && dhLocalRecords.length > 0" class="multi-select-wrap" style="margin-top:10px">
              <label style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
                <span style="font-size:12px;color:var(--text-muted);white-space:nowrap">🔗 拼接素材</span>
              </label>
              <div class="multi-select-trigger" @click.stop="toggleMultiSelect('local_stitch')">
                <span v-if="dhLocalStitchRecordIds.length === 0" class="multi-select-placeholder">本地缓存（默认）</span>
                <span v-else class="multi-select-count">{{ selectedRecordsLabel(dhLocalStitchRecordIds, dhLocalRecords) }}</span>
                <span class="multi-select-arrow" :class="{ 'multi-select-arrow--open': multiSelectOpen['local_stitch'] }">▾</span>
              </div>
              <Transition name="ms-drop">
                <div v-if="multiSelectOpen['local_stitch']" class="multi-select-dropdown">
                <div class="multi-select-actions">
                  <button class="btn-ghost btn-sm" @click="dhLocalStitchRecordIds = []; saveRecordIds('voice_dh_local_stitch_records', []); closeMultiSelect('local_stitch')">清空</button>
                  <button class="btn-ghost btn-sm" @click="dhLocalStitchRecordIds = dhLocalRecords.map(r => r.id); saveRecordIds('voice_dh_local_stitch_records', dhLocalStitchRecordIds); closeMultiSelect('local_stitch')">全选</button>
                </div>
                <label v-for="r in dhLocalRecords" :key="r.id" class="multi-select-item">
                  <input type="checkbox" :value="r.id" v-model="dhLocalStitchRecordIds"
                    @change="saveRecordIds('voice_dh_local_stitch_records', dhLocalStitchRecordIds)" />
                  <span>{{ r.record_name || '未命名' }}</span>
                  <span class="multi-select-meta">{{ r.chunk_count }}分片 · {{ (r.duration_sec||0).toFixed(1) }}s</span>
                </label>
              </div>
              </Transition>
            </div>
          </div>

          <!-- 生成参数 -->
          <div class="settings-section">
            <div class="settings-section__title">生成参数</div>
            <label class="field">
              <span>主提示词</span>
              <input type="text" v-model="laMainPrompt" maxlength="200" placeholder="如：一个人在说话" class="field-input" />
            </label>
            <label class="field">
              <span>编辑提示词 (prompt_json)</span>
              <div class="prompt-editor">
                <div v-for="(item, idx) in laPromptItems" :key="idx" class="prompt-editor__row">
                  <span class="prompt-editor__drag" title="拖拽排序"
                    draggable="true"
                    @dragstart="onVoicePromptDragStart($event, idx)"
                    @dragover.prevent="onVoicePromptDragOver($event, idx)"
                    @drop="onVoicePromptDrop($event, idx)"
                  >⠿</span>
                  <input type="number" v-model.number="item.from" class="prompt-editor__time" min="0" step="0.5" />
                  <span class="prompt-editor__sep">~</span>
                  <input type="number" v-model.number="item.to" class="prompt-editor__time" min="0" step="0.5" />
                  <span class="prompt-editor__sep">s</span>
                  <input v-model="item.text" :placeholder="'如：微笑、点头'" class="prompt-editor__input"
                    @keydown.enter.prevent="addVoicePromptItem" />
                  <button class="prompt-editor__remove" @click="removeVoicePromptItem(idx)"
                    :disabled="laPromptItems.length <= 1" title="删除此行">✕</button>
                </div>
                <button class="prompt-editor__add" @click="addVoicePromptItem">+ 添加时段提示词</button>
              </div>
              <small>每行定义一段时间的表情/动作，空文本不提交。⠿ 拖拽排序。格式: [[from,to,text]]</small>
            </label>
            <label class="field">
              <span>帧率 {{ laFps }}</span>
              <input type="range" min="5" max="30" step="1" v-model.number="laFps" />
              <small>推荐 20。越高越流畅，但 GPU 耗时更长。</small>
            </label>
          </div>
        </div>

        <!-- ======== Tab 3: 预览调节 ======== -->
        <div v-show="settingsTab === 'display'" class="settings-tab-panel">
          <div class="settings-section">
            <div class="settings-section__title">预览图设置</div>
            <div class="toggle-row-2col" style="margin-bottom:6px">
              <label class="toggle-label">
                <span>展示预览图</span>
                <input type="checkbox" :checked="showDhPreview" @change="showDhPreview = ($event.target as HTMLInputElement).checked" />
              </label>
              <label class="field">
                <span style="font-size:11px">底色混合</span>
                <select v-model="dhBlendMode" class="field-input" style="padding:6px 8px;font-size:12px">
                  <option value="none">无混合</option>
                  <option value="darken">darken（白底）</option>
                  <option value="multiply">multiply（透明）</option>
                </select>
              </label>
            </div>
            <p v-if="!dhPreviewUrl" style="color:var(--text-muted);font-size:12px;padding:4px 0">当前角色未绑定数字人，以下设置无效果。</p>
            <div class="toggle-row-2col">
              <label class="field">
                <span>透明度 {{ dhOpacity }}%</span>
                <input type="range" min="5" max="80" v-model.number="dhOpacity" />
              </label>
              <label class="field">
                <span>大小 {{ dhScale }}%</span>
                <input type="range" min="40" max="120" step="5" v-model.number="dhScale" />
              </label>
            </div>
            <div class="toggle-row-2col">
              <label class="field">
                <span>右侧浓度 {{ dhMaskRight }}%</span>
                <input type="range" min="10" max="100" v-model.number="dhMaskRight" />
              </label>
              <label class="field">
                <span>中间浓度 {{ dhMaskMid }}%</span>
                <input type="range" min="0" max="90" v-model.number="dhMaskMid" />
              </label>
            </div>
            <div class="toggle-row-2col">
              <label class="field">
                <span>亮度 {{ dhBrightness }}%</span>
                <input type="range" min="50" max="200" v-model.number="dhBrightness" />
              </label>
              <label class="field">
                <span>边缘羽化 {{ dhFeather }}%</span>
                <input type="range" min="0" max="60" step="5" v-model.number="dhFeather" />
              </label>
            </div>
          </div>
        </div>

        <!-- ======== Tab 4: 页面设置 ======== -->
        <div v-show="settingsTab === 'page'" class="settings-tab-panel">
          <div class="settings-section">
            <div class="settings-section__title">页面开关</div>
            <div class="toggle-row-2col">
              <label class="toggle-label">
                <span>展示文字按钮</span>
                <input type="checkbox" :checked="showTextBtn" @change="showTextBtn = ($event.target as HTMLInputElement).checked" />
              </label>
              <label class="toggle-label">
                <span>全屏模式</span>
                <input type="checkbox" :checked="voiceFullscreen" @change="voiceFullscreen = ($event.target as HTMLInputElement).checked" />
              </label>
              <label class="toggle-label">
                <span>展示歌词</span>
                <input type="checkbox" :checked="showVoiceLyrics" @change="showVoiceLyrics = ($event.target as HTMLInputElement).checked" />
              </label>
              <label class="toggle-label">
                <span>展示日志</span>
                <input type="checkbox" :checked="showVoiceLogs" @change="showVoiceLogs = ($event.target as HTMLInputElement).checked" />
              </label>
            </div>
            <small style="display:block;margin-top:6px">全屏后左侧导航菜单栏彻底隐藏</small>
          </div>

          <div class="settings-section">
            <div class="settings-section__title">数字人展示模式</div>
            <div class="toggle-row">
              <label class="toggle-label">
                <span>展示图片</span>
                <input type="radio" value="image" v-model="voiceDisplayMode" />
              </label>
              <label class="toggle-label">
                <span>本地视频</span>
                <input type="radio" value="local_video" v-model="voiceDisplayMode" />
              </label>
            </div>
            <small style="display:block;margin-top:6px">选择本地视频后，右侧将播放缓存的数字人视频替代静态图片</small>
            <!-- 生成记录多选器 -->
            <div v-if="voiceDisplayMode === 'local_video' && dhId && dhLocalRecords.length > 0" class="multi-select-wrap" style="margin-top:10px">
              <label style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
                <span style="font-size:12px;color:var(--text-muted);white-space:nowrap">▶ 播放记录</span>
              </label>
              <div class="multi-select-trigger" @click.stop="toggleMultiSelect('local_video')">
                <span v-if="dhLocalVideoRecordIds.length === 0" class="multi-select-placeholder">默认（本地缓存）</span>
                <span v-else class="multi-select-count">{{ selectedRecordsLabel(dhLocalVideoRecordIds, dhLocalRecords) }}</span>
                <span class="multi-select-arrow" :class="{ 'multi-select-arrow--open': multiSelectOpen['local_video'] }">▾</span>
              </div>
              <Transition name="ms-drop">
                <div v-if="multiSelectOpen['local_video']" class="multi-select-dropdown">
                <div class="multi-select-actions">
                  <button class="btn-ghost btn-sm" @click="dhLocalVideoRecordIds = []; saveRecordIds('voice_dh_local_video_records', []); closeMultiSelect('local_video')">清空</button>
                  <button class="btn-ghost btn-sm" @click="dhLocalVideoRecordIds = dhLocalRecords.map(r => r.id); saveRecordIds('voice_dh_local_video_records', dhLocalVideoRecordIds); closeMultiSelect('local_video')">全选</button>
                </div>
                <label v-for="r in dhLocalRecords" :key="r.id" class="multi-select-item">
                  <input type="checkbox" :value="r.id" v-model="dhLocalVideoRecordIds"
                    @change="saveRecordIds('voice_dh_local_video_records', dhLocalVideoRecordIds)" />
                  <span>{{ r.record_name || '未命名' }}</span>
                  <span class="multi-select-meta">{{ r.chunk_count }}分片 · {{ r.created_at?.slice(0,16) || '' }}</span>
                </label>
              </div>
              </Transition>
            </div>
            <div v-else-if="voiceDisplayMode === 'local_video' && dhId && !dhLocalRecords.length && !dhLocalRecordsLoading" style="margin-top:8px;font-size:12px;color:var(--text-muted)">
              ⚠ 暂无可选记录，请先在数字人管理中生成并保存到 MinIO
            </div>
          </div>
        </div>
      </div>
      <footer class="modal-footer">
        <button class="btn primary" @click="saveSettings">保存</button>
      </footer>
    </div>
  </div>

  <!-- 实时日志面板：左下角，floating 模式可折叠 -->
  <ProcessTrace
    v-if="showVoiceLogs"
    variant="floating"
    :entries="debugLogs.map(l => ({ id: l.id, ts: l.ts, source: l.type, level: l.level, text: l.msg, ms: l.ms }))"
    title="日志"
    empty-hint="等待事件…"
    @clear="debugLogs = []"
  />
</div>
</template>

<style scoped>
.voice-page { flex:1; min-height:0; min-width:0; display:flex; flex-direction:column; overflow:hidden; }
.voice-root {
  /* 映射到全局主题变量，其他语音样式无需修改 */
  --bg:var(--bg-deep); --bg-elev:var(--bg-elevated); --bg-elev-2:var(--bg-surface);
  --border:var(--border); --border-strong:var(--border-light);
  --text:var(--text-primary); --text-dim:var(--text-secondary); --text-faint:var(--text-muted);
  --accent:var(--accent); --voice-user:#22d3ee; --voice-assistant:var(--accent);
  --voice-error:var(--error);
  --radius-sm:8px; --radius-md:14px;
  --font-mono:"Geist Mono",ui-monospace,SFMono-Regular,monospace;
  flex:1; min-height:0; position:relative;
  display:grid; grid-template-rows:auto 1fr auto;
  background:radial-gradient(ellipse at 50% 20%,rgba(var(--accent-rgb),.08) 0%,var(--bg) 60%);
  color:var(--text);
  font-family:Inter,system-ui,-apple-system,sans-serif;
  -webkit-font-smoothing:antialiased;
}

/* ── 数字人预览图：右侧背景融入 ────────────── */
.dh-ambient {
  position: absolute; right: 0; top: 0; bottom: 0;
  /* width 由 JS 动态设置（dhPanelWidth） */
  pointer-events: none; z-index: 10;
  overflow: hidden;
}

/* ── 数字人面板拖拽拉手 ────────────── */
.dh-resize-handle {
  position: absolute; top: 0; bottom: 0;
  /* right 通过 :style 动态绑定 dhPanelWidth */
  width: 30px;
  margin-left: -15px;
  z-index: 3;
  cursor: col-resize;
  display: flex; align-items: center; justify-content: center;
  pointer-events: auto;
  opacity: 0.35;
  transition: opacity 0.25s;
}
.dh-resize-handle:hover {
  opacity: 1;
}
.dh-resize-handle__grip {
  width: 4px; height: 40px;
  border-radius: 2px;
  background: rgba(255,255,255,0.2);
  transition: all 0.25s;
}
.dh-resize-handle:hover .dh-resize-handle__grip {
  width: 5px; height: 56px;
  background: var(--accent);
  opacity: 0.6;
}
.dh-resize-handle--active .dh-resize-handle__grip {
  width: 5px; height: 64px;
  background: var(--accent);
  opacity: 0.8;
}
/* 拖拽中全屏透明蒙层，防止 iframe/video 吞事件 */
.dh-resize-handle--active::after {
  content: ''; position: fixed; inset: 0; z-index: 9999; cursor: col-resize;
}
.dh-ambient-img {
  position: absolute; inset: 0;
  width: 100%; height: 100%;
  object-fit: cover; object-position: center top;
  transition: opacity .3s ease;
}
/* LiveAct 视频：与图片共用相同的布局和滤镜样式 */
.dh-ambient-video {
  position: absolute; inset: 0;
  width: 100%; height: 100%;
  object-fit: cover; object-position: center top;
  transition: opacity .3s ease;
  background: #000; /* 视频未加载时黑底 */
}
/* 关键帧冻结：段间过渡覆盖层，截取上一段视频最后一帧，新视频淡入后消失 */
.dh-frozen-frame {
  position: absolute; inset: 0; z-index: 1;
  width: 100%; height: 100%;
  object-fit: cover; object-position: center top;
  opacity: 1;
  pointer-events: none;
}
/* Vue Transition: frozen 帧淡出 */
.frozen-enter-active { transition: opacity .3s ease; }
.frozen-leave-active { transition: opacity .3s ease; }
.frozen-enter-from,
.frozen-leave-to { opacity: 0; }
/* 数字人滑块 */
.dh-sliders {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 16px;
  margin-top: 12px;
}
.dh-sliders legend {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-dim);
  letter-spacing: .06em;
  text-transform: uppercase;
  padding: 0 8px;
}
.dh-sliders input[type="range"] {
  width: 100%;
  height: 6px;
  -webkit-appearance: none;
  appearance: none;
  background: var(--border-strong);
  border-radius: 3px;
  outline: none;
  margin: 6px 0;
}
.dh-sliders input[type="range"]::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 16px; height: 16px;
  border-radius: 50%;
  background: var(--accent);
  cursor: pointer;
}
.dh-ambient::before {
  content: '';
  position: absolute; inset: 0; z-index: 1;
  pointer-events: none;
  opacity: var(--dh-feather, 0);
  background: radial-gradient(
    ellipse 65% 65% at 50% 50%,
    transparent 0%,
    transparent 40%,
    rgba(0,0,0,0.75) 100%
  );
  transition: opacity .3s ease;
}
.dh-ambient::after {
  content: '';
  position: absolute; inset: 0;
  background: radial-gradient(ellipse at 80% 30%, rgba(var(--accent-rgb),.06) 0%, transparent 70%);
  pointer-events: none;
}

/* LiveAct 生成进度条（语音模式数字人区域覆盖层） */
.dh-liveact-progress {
  position: absolute; left: 12px; right: 12px; bottom: 16px; z-index: 2;
  pointer-events: none;
  display: flex; flex-direction: column; gap: 6px;
  opacity: .8;
}
.dh-liveact-progress--done {
  animation: dh-progress-fadeout .8s ease 2s forwards;
}
@keyframes dh-progress-fadeout {
  to { opacity: 0; transform: translateY(8px); }
}
.dh-liveact-progress__bar-track {
  width: 100%; height: 4px;
  background: rgba(255,255,255,.08);
  border-radius: 2px;
  overflow: hidden;
}
.dh-liveact-progress__bar-fill {
  height: 100%; border-radius: 2px;
  background: linear-gradient(90deg, rgba(var(--accent-rgb, 99 102 241), .5), rgba(34,211,238,.35));
  transition: width .6s ease;
}
.dh-liveact-progress__label {
  font-size: 11px; color: rgba(255,255,255,.8);
  text-shadow: 0 1px 4px rgba(0,0,0,.5);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

/* ── Topbar ────────────────────────────────────── */
.topbar { display:flex; align-items:flex-start; justify-content:space-between; padding:18px 28px; position:relative; }
.topbar-center { position:absolute; left:50%; top:18px; transform:translateX(-50%); }
.topbar-title { font-weight:600; font-size:14px; letter-spacing:.01em; color:var(--text-dim); }
.topbar-actions { display:flex; gap:8px; }
.voice-btn,.icon-btn {
  display:inline-flex; align-items:center; gap:6px;
  padding:7px 12px; border-radius:var(--radius-sm);
  border:1px solid var(--border); background:var(--bg-elev);
  color:var(--text-dim); font-size:13px; cursor:pointer;
  transition:background .15s,color .15s,border-color .15s; touch-action:manipulation;
}
.voice-btn:hover,.icon-btn:hover { background:var(--bg-elev-2); color:var(--text); border-color:var(--border-strong); }
.icon-btn { padding:7px; }
.icon-btn.active { color:var(--text); border-color:var(--border-strong); }
#chat-btn-voice { position:relative; }
.chat-badge {
  position:absolute; top:4px; right:4px; width:7px; height:7px;
  border-radius:50%; background:var(--text); border:1.5px solid var(--bg-elev);
  opacity:0; transform:scale(0); transition:opacity .2s,transform .2s; pointer-events:none;
}
.chat-badge.visible { opacity:1; transform:scale(1); }

/* ── Stage ─────────────────────────────────────── */
.stage { display:flex; flex-direction:column; align-items:center; justify-content:center; gap:12px; padding:24px 24px 32px; min-height:0; }

/* ★ orb-wrap：mic-gate + orb + stop-btn ───────── */
.orb-wrap { display:flex; align-items:center; justify-content:center; gap:clamp(18px,3vw,32px); }

/* ★ mic-gate（静音按钮 + 噪音门弧线） ──────────── */
.mic-gate {
  position:relative; flex:none;
  display:inline-flex; align-items:center; justify-content:center;
}
.mic-gate-arc {
  position:absolute; left:50%; top:50%;
  width:80px; height:80px;
  transform:translate(-50%,-50%);
  pointer-events:none;
  opacity:0; transition:opacity .25s;
}
.orb-wrap.live .mic-gate-arc { opacity:1; }
.mga-track { stroke:rgba(255,255,255,.1); stroke-width:1.5; stroke-linecap:round; }
.mga-fill { stroke:#22d3ee; stroke-width:2; stroke-linecap:round; opacity:.85; transition:stroke-dashoffset .06s linear; }
.mga-handle {
  fill:var(--text); stroke:none;
  transition:fill .2s,filter .2s;
}
.mic-gate.gate-open .mga-handle {
  fill:#22d3ee;
  filter:drop-shadow(0 0 3px #22d3ee);
}
.mga-hit { stroke:transparent; stroke-width:16; pointer-events:none; cursor:pointer; touch-action:none; }
.orb-wrap.live .mga-hit { pointer-events:stroke; }

.mic-btn { position:relative; z-index:1; }

/* ── side-btn（通用侧边按钮） ──────────────────── */
.side-btn {
  flex:none; width:48px; height:48px; border-radius:50%;
  border:1px solid var(--border-strong);
  background:color-mix(in srgb,var(--bg-elev-2) 80%,var(--bg-elevated));
  color:var(--text);
  display:inline-flex; align-items:center; justify-content:center;
  cursor:pointer; touch-action:manipulation;
  box-shadow:0 6px 16px rgba(0,0,0,.35),inset 0 1px 0 rgba(255,255,255,.06);
  transition:opacity .25s,transform .25s,background .15s,color .15s,border-color .15s;
  opacity:0; transform:scale(.55);
}
.side-btn:not([disabled]) { opacity:1; transform:scale(1); }
.side-btn:hover { background:color-mix(in srgb,var(--bg-elev-2) 60%,var(--bg-elevated)); border-color:var(--text-dim); }
.side-btn svg { width:20px; height:20px; flex:none; }
.side-btn .mic-off { display:none; }
.side-btn.muted { color:#fff; border-color:var(--voice-error); background:color-mix(in srgb,var(--voice-error) 70%,var(--bg-deep)); }
.side-btn.muted .mic-on { display:none; }
.side-btn.muted .mic-off { display:block; }

/* ★ stop-btn 红色悬停 ──────────────────────────── */
.stop-btn:not([disabled]):hover {
  color:#fff;
  border-color:color-mix(in srgb,var(--voice-error) 60%,var(--border-strong));
  background:color-mix(in srgb,var(--voice-error) 25%,var(--bg-elev-2));
}

/* ★ 实时 ASR 部分识别结果 ──────────────────────── */
.partial-asr {
  max-width: 90vw; margin-top: 0; padding: 8px 16px;
  font-family: var(--font-mono);
  font-size: 12px; font-weight: 500; letter-spacing: .04em;
  color: var(--text-dim); text-align: center;
  background: color-mix(in srgb, var(--bg-elev-2) 70%, transparent);
  border-radius: 8px; border: 1px solid var(--border);
  animation: partialFade .2s ease-out;
}
@keyframes partialFade { from{opacity:0;transform:translateY(-4px)} to{opacity:1;transform:translateY(0)} }

/* ★ TTS 分段字幕：播放音频时展示对应文字，最多3行滚动 ──────────── */
/* ── Footer ────────────────────────────────────── */
.footer { padding:14px 28px; font-size:12px; color:var(--text-faint); text-align:center; }

/* 文字兜底输入（orb 下方紧凑框，向上浮起） */
.voice-type-box {
  position: absolute; top: 100%; left: -40px;
  z-index: 10;
  margin-top: 8px;
  width: 280px;
}
.voice-type-box__row {
  display: flex; align-items: center; gap: 6px;
  padding: 6px 6px 6px 14px;
  width: 100%;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  box-shadow: 0 2px 8px rgba(0,0,0,.15);
}
.voice-type-box__field {
  flex: 1; min-width: 0;
  font-family: inherit; font-size: 14px; color: var(--text);
  background: transparent; border: none; outline: none;
  padding: 6px 0;
}
.voice-type-box__field::placeholder { color: var(--text-muted); }
.voice-type-box__field:disabled { opacity: .4; }
.voice-type-box__send {
  flex-shrink: 0; width: 34px; height: 34px;
  display: flex; align-items: center; justify-content: center;
  border-radius: var(--radius-sm);
  background: var(--accent); color: #fff; border: none;
  cursor: pointer;
}
.voice-type-box__send:disabled { opacity: .3; cursor: not-allowed; }

/* 输入框过渡动画 */
.type-input-enter-active { animation: typeIn .2s ease-out; }
.type-input-leave-active { animation: typeOut .15s ease-in; }
@keyframes typeIn { from { opacity: 0; transform: translateY(-10px); } to { opacity: 1; transform: translateY(0); } }
@keyframes typeOut { from { opacity: 1; transform: translateY(0); } to { opacity: 0; transform: translateY(-10px); } }

/* 打字按钮激活态 */
.type-area {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
}
.side-btn.type-btn.active {
  background: var(--accent);
  color: #fff;
  border-color: var(--accent);
  transform: scale(1);
}

/* ── 电影级底部字幕 ────────────────────────────── */
.subtitle-stage {
  position:fixed; bottom:60px; left:12px; right:min(20vw, 110px);
  margin:0 auto;
  width:100%; max-width:780px;
  z-index:1001; pointer-events:none;
  background: transparent;
  padding:clamp(10px,2.5vh,20px) clamp(20px,6vw,48px) clamp(8px,2vh,16px);
  display:flex; flex-direction:column; align-items:center; gap:2px;
  max-height:28vh; overflow-y:auto; overflow-x:hidden;
  scrollbar-width:thin; scrollbar-color:rgba(255,255,255,.12) transparent;
}
.subtitle-stage::-webkit-scrollbar { width:4px; }
.subtitle-stage::-webkit-scrollbar-track { background:transparent; }
.subtitle-stage::-webkit-scrollbar-thumb { background:rgba(255,255,255,.12); border-radius:2px; }
.subtitle-card { width:100%; max-width:820px; animation:subEnter .35s cubic-bezier(.34,1.56,.64,1) both; }
.subtitle-inner { display:flex; align-items:baseline; gap:clamp(6px,1.2vw,10px); padding:3px 0; justify-content:center; }
.subtitle-label {
  flex:none; font-family:var(--font-mono); font-size:8px; font-weight:600;
  letter-spacing:.12em; text-transform:uppercase; padding:2px 6px; border-radius:4px;
  border:1px solid color-mix(in srgb,currentColor 28%,transparent);
  background:color-mix(in srgb,currentColor 10%,var(--bg));
  backdrop-filter:blur(6px); -webkit-backdrop-filter:blur(6px);
}
.subtitle-body {
  font-family:"PingFang SC","Noto Sans SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",system-ui,-apple-system,sans-serif;
  font-size:clamp(11px,1.3vw,14px); font-weight:500; line-height:1.45; letter-spacing:.02em;
  color:var(--text-secondary); text-shadow:0 1px 4px rgba(0,0,0,.55),0 0 20px rgba(0,0,0,.25); word-break:break-word;
  opacity:.45; transition:opacity .3s,color .3s,font-weight .3s,font-size .3s;
}
/* 非活跃字幕缩小展示 */
.subtitle-card:not(.is-active) .subtitle-label { font-size:7px; opacity:.5; transition:font-size .3s,opacity .3s; }
.subtitle-card:not(.is-active) .subtitle-inner { padding:1px 0; transition:padding .3s; }
/* 活跃字幕高亮 — 参考歌词交互 */
.subtitle-card.is-active .subtitle-body {
  font-size:clamp(14px,1.8vw,18px); color:var(--accent); font-weight:700; opacity:1;
  text-shadow:0 1px 6px rgba(0,0,0,.6),0 0 24px rgba(var(--accent-rgb,100,140,255),.35);
}
.subtitle-card.is-active .subtitle-label { opacity:1; }
.subtitle-card.user .subtitle-body { color:var(--text-secondary); }
.subtitle-card.user .subtitle-label { color:var(--voice-user); }
.subtitle-card.assistant .subtitle-label { color:var(--voice-assistant); }
.subtitle-card.is-active.user .subtitle-body { color:var(--text); }
.subtitle-cursor {
  flex:none; width:3px; height:1.1em; background:var(--voice-assistant);
  border-radius:2px; animation:subBlink .7s step-end infinite; margin-left:2px; align-self:center;
}
@keyframes subEnter { from{opacity:0;transform:translateY(14px) scale(.98)} to{opacity:1;transform:translateY(0) scale(1)} }

@keyframes subBlink { 0%,100%{opacity:1} 50%{opacity:0} }

/* ── 对话历史 ──────────────────────────────────── */
.chat-panel { position:fixed; inset:0; z-index:2000; pointer-events:none; }
.chat-panel-backdrop { position:absolute; inset:0; background:rgba(var(--bg-deep-rgb),.65); backdrop-filter:blur(6px); -webkit-backdrop-filter:blur(6px); opacity:0; transition:opacity .25s; }
.chat-panel.open .chat-panel-backdrop { opacity:1; pointer-events:auto; }
.chat-panel-inner { position:absolute; top:0; right:0; bottom:0; width:min(360px,90vw); background:var(--bg-elev); border-left:1px solid var(--border); display:flex; flex-direction:column; transform:translateX(100%); transition:transform .28s cubic-bezier(.32,.72,0,1); pointer-events:auto; box-shadow:-8px 0 32px rgba(0,0,0,.35); }
.chat-panel.open .chat-panel-inner { transform:translateX(0); }
.chat-panel-header { display:flex; align-items:center; justify-content:space-between; padding:18px 20px; border-bottom:1px solid var(--border); flex:none; }
.chat-panel-header h3 { margin:0; font-size:14px; font-weight:600; letter-spacing:.01em; }
.chat-history {
  flex:1; overflow-y:auto; padding:16px 20px;
  display:flex; flex-direction:column; gap:10px;
}
.chat-history::-webkit-scrollbar { width:3px; }
.chat-history::-webkit-scrollbar-thumb { background:var(--border-strong); border-radius:3px; }
.chat-empty { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:6px; color:var(--text-faint); padding:48px 0; opacity:.65; }
.chat-empty svg { margin-bottom:6px; opacity:.8; }
.chat-empty-title { font-family:var(--font-mono); font-size:11px; font-weight:500; letter-spacing:.14em; text-transform:uppercase; }
.chat-empty-hint { font-size:12px; color:var(--text-faint); opacity:.7; }
.hist-msg { display:flex; flex-direction:column; gap:3px; max-width:88%; }
.hist-msg.user { align-self:flex-start; }
.hist-msg.assistant { align-self:flex-end; }
.hist-role { font-family:var(--font-mono); font-size:10px; font-weight:500; letter-spacing:.1em; text-transform:uppercase; color:var(--text-faint); padding:0 2px; }
.hist-msg.user .hist-role { color:color-mix(in srgb,var(--voice-user) 75%,var(--text-faint)); }
.hist-msg.assistant .hist-role { color:color-mix(in srgb,var(--voice-assistant) 75%,var(--text-faint)); }
.hist-body { padding:9px 12px; border-radius:var(--radius-md); font-size:13px; line-height:1.5; border:1px solid var(--border); background:var(--bg-elev-2); word-break:break-word; }

/* ── Settings Modal ────────────────────────────── */
.modal-overlay { position:fixed; inset:0; z-index:3000; display:flex; align-items:center; justify-content:center; background:rgba(var(--bg-deep-rgb),.75); backdrop-filter:blur(4px); -webkit-backdrop-filter:blur(4px); opacity:0; pointer-events:none; transition:opacity .25s; }
.modal-overlay.open { opacity:1; pointer-events:auto; }
.modal-panel { background:var(--bg-elev); border:1px solid var(--border); border-radius:var(--radius-md); box-shadow:0 10px 40px rgba(0,0,0,.35); width:min(620px,95vw); padding:24px 0 0; display:flex; flex-direction:column; gap:0; transform:translateY(8px); transition:transform .25s; max-height:85vh; }
.modal-overlay.open .modal-panel { transform:translateY(0); }
.modal-header { display:flex; align-items:center; justify-content:space-between; padding:0 24px 16px; }
.modal-header h3 { margin:0; font-size:16px; font-weight:600; letter-spacing:.02em; }
.modal-body { display:flex; flex-direction:column; gap:16px; padding:0 24px 16px; overflow-y:auto; max-height:55vh; }
.modal-footer { padding:16px 24px 24px; border-top:1px solid var(--border-light); display:flex; justify-content:flex-end; }

/* ── Tab 导航（胶囊式） ──────────────────────── */
.settings-tabs {
  display: flex;
  gap: 6px;
  padding: 2px 20px 18px;
  flex-shrink: 0;
  border-bottom: 1px solid var(--border-light);
}
.settings-tab {
  padding: 7px 16px;
  border: none;
  border-radius: 20px;
  background: transparent;
  color: var(--text-muted);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}
.settings-tab:hover {
  background: var(--bg-surface);
  color: var(--text-primary);
}
.settings-tab--active {
  background: color-mix(in srgb, var(--accent) 15%, var(--bg-elevated));
  color: var(--accent);
  font-weight: 600;
}
.settings-tab-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* ── 设置分节卡片 ──────────────────────────── */
.settings-section {
  padding: 2px 0 8px;
}
.settings-section__title {
  font-size: 11px;
  font-weight: 700;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: .06em;
  margin: 0 0 10px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--border-light);
}

/* ── 设置中紧凑版 prompt-editor ───────────── */
.settings-tab-panel .prompt-editor__row {
  gap: 6px; padding: 4px 0;
}
.settings-tab-panel .prompt-editor__time {
  width: 38px; padding: 4px 2px; font-size: 10px;
}
.settings-tab-panel .prompt-editor__input {
  padding: 4px 6px; font-size: 11px;
}
.settings-tab-panel .prompt-editor__remove {
  width: 20px; height: 20px; font-size: 12px;
}
.settings-tab-panel .prompt-editor__drag { font-size: 13px; }
.settings-tab-panel .prompt-editor__add {
  font-size: 11px; padding: 5px 10px; margin-top: 4px;
}
.settings-tab-panel .prompt-editor {
  gap: 2px;
}

/* ── 设置中的多选组件优化 ────────────────── */
.multi-select-wrap {
  position: relative;
}
.multi-select-trigger {
  display: flex; align-items: center; gap: 8px;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: rgba(255,255,255,0.04);
  cursor: pointer;
  font-size: 13px;
  transition: border-color 0.15s, background 0.15s;
  min-height: 38px;
}
.multi-select-trigger:hover {
  border-color: var(--accent);
  background: rgba(255,255,255,0.06);
}
.multi-select-trigger--disabled,
.multi-select-trigger--disabled:hover {
  cursor: default;
  border-color: var(--border-light);
  background: rgba(255,255,255,0.025);
  opacity: 0.65;
}
.multi-select-placeholder { color: var(--text-muted); flex: 1; }
.multi-select-count { color: var(--accent); font-weight: 500; flex: 1; }
.multi-select-arrow {
  color: var(--text-muted); font-size: 10px; transition: transform 0.2s;
}
.multi-select-arrow--open {
  transform: rotate(180deg);
}
/* 下拉展开/收起动画 */
.ms-drop-enter-active,
.ms-drop-leave-active {
  transition: opacity 0.15s ease, transform 0.15s ease;
}
.ms-drop-enter-from,
.ms-drop-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
.multi-select-dropdown {
  position: absolute; top: 100%; left: 0; right: 0;
  z-index: 100; margin-top: 4px;
  max-height: 200px; overflow-y: auto;
  background: rgba(30,30,40,0.92);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  box-shadow: 0 8px 24px rgba(0,0,0,0.3);
  padding: 6px;
}
.multi-select-actions {
  display: flex; gap: 6px; padding: 4px 2px 6px;
  border-bottom: 1px solid rgba(255,255,255,0.06); margin-bottom: 4px;
}
.multi-select-item {
  display: flex; align-items: center; gap: 8px;
  padding: 7px 8px; border-radius: 6px;
  font-size: 13px; cursor: pointer;
  transition: background 0.1s;
  color: var(--text-primary);
}
.multi-select-item:hover { background: rgba(255,255,255,0.06); }
.multi-select-item input[type="checkbox"] {
  width: 15px; height: 15px; accent-color: var(--accent); flex-shrink: 0;
}
.multi-select-meta {
  margin-left: auto; font-size: 11px; color: var(--text-muted); flex-shrink: 0;
}

/* ── 两列布局（Toggle 开关行） ──────────── */
.toggle-row-2col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

/* ── textarea 基类 ────────────────────────────── */
.field-textarea {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  color: var(--text-primary);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: 13px;
  resize: vertical;
  outline: none;
  transition: border-color 0.2s;
}
.field-textarea::placeholder { color: var(--text-muted); }
.field-textarea:focus { border-color: var(--accent); }

/* ── toggle-label block 变体（整行） ──────────── */
.toggle-label--block {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 0;
}
.toggle-row {
  display: flex; gap: 16px;
  padding: 10px 0;
  border-bottom: 1px solid var(--border);
}
.toggle-label {
  display: flex; align-items: center; gap: 8px;
  font-size: 13px; font-weight: 600; color: var(--text);
  cursor: pointer;
  user-select: none;
}
.toggle-label input[type="checkbox"] {
  width: 16px; height: 16px;
  accent-color: var(--accent);
  cursor: pointer;
}

.field { display:flex; flex-direction:column; gap:6px; font-size:13px; }
.field>span { color:var(--text); font-weight:600; font-size:12px; letter-spacing:.04em; text-transform:uppercase; }
.field select,.field textarea,.field-input { font-family:inherit; font-size:14px; color:var(--text); background:var(--bg); border:1px solid var(--border); border-radius:var(--radius-sm); padding:10px 12px; outline:none; resize:vertical; }
.field select:focus,.field textarea:focus,.field-input:focus { border-color:var(--text-dim); }
.field small { color:var(--text-faint); font-size:12px; line-height:1.4; }
/* 灵敏度行：滑块 + 实时读数 */
.sensitivity-row { display:flex; align-items:center; gap:10px; }
.sensitivity-row input[type="range"] { flex:1; accent-color:var(--accent); }
.mic-live {
  font-family:var(--font-mono); font-size:12px; color:var(--text-faint);
  min-width: 72px; text-align:right; transition:color .2s;
}
.mic-live.active { color:var(--voice-user); }

/* ── 双条对比（阈值 vs 实时音量） ───────────── */
.dual-bar { display:flex; flex-direction:column; gap:6px; margin-top:6px; }
.dual-bar__label { font-size:10px; color:var(--text-faint); font-weight:500; letter-spacing:.06em; text-transform:uppercase; }
.dual-bar__track {
  position:relative; height:10px; border-radius:5px;
  background:rgba(255,255,255,0.06);
  /* overflow 去掉，让 fill 的圆角自然显示 */
}
.dual-bar__fill {
  height:100%; min-width:2px;
  border-radius:5px;
  transition:width .12s ease;
}
/* 阈值条：由 --silence-threshold-pct 驱动（如 "8.0"） */
.dual-bar__fill--threshold {
  background:var(--accent); opacity:.35;
  width:calc(var(--silence-threshold-pct, 8) * 1%);
}
/* 实时条：由 --mic-level 驱动（0~1），上限 100% */
.dual-bar__fill--live {
  background:var(--voice-user); opacity:.5;
  width:calc(min(var(--mic-level, 0) * 200, 100) * 1%);
}
.dual-bar__val {
  position:absolute; right:6px; top:50%; transform:translateY(-50%);
  font-family:var(--font-mono); font-size:10px; color:var(--text-faint); pointer-events:none;
}
.dual-bar__val.over { color:var(--voice-user); font-weight:600; }

.btn { padding:10px 20px; border-radius:var(--radius-sm); border:1px solid var(--border-strong); background:var(--bg-elev-2); color:var(--text); font-weight:600; font-size:13px; cursor:pointer; transition:background .15s,border-color .15s; }
.btn:hover { border-color:var(--text); }
.btn.primary { background:var(--text); border-color:var(--text); color:var(--bg); }
.btn.primary:hover { background:#fff; border-color:#fff; }


/* ════════════════════════════════════════════════════════
   背景音乐歌词展示（语音模式专用）
   ════════════════════════════════════════════════════════ */
.music-lyrics-stage {
  position: absolute; left: 24px; top: 42%;
  transform: translateY(-50%);
  width: min(300px, 35vw);
  max-height: 320px;
  display: flex; flex-direction: column;
  pointer-events: none; z-index: 10;
  animation: lyricsFadeIn .4s ease-out;
}
@keyframes lyricsFadeIn {
  from { opacity: 0; transform: translateY(calc(-50% + 10px)); }
  to { opacity: 1; transform: translateY(-50%); }
}

.music-lyrics-header {
  display: flex; align-items: center; gap: 6px;
  padding: 8px 14px;
  margin-bottom: 8px;
  border-radius: 10px;
  background: color-mix(in srgb, var(--accent) 12%, rgba(var(--bg-deep-rgb), .7));
  border: 1px solid color-mix(in srgb, var(--accent) 20%, transparent);
  backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px);
  color: var(--accent);
  flex-shrink: 0;
}
.music-lyrics-song {
  font-size: 13px; font-weight: 700;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.music-lyrics-artist {
  font-size: 12px; font-weight: 400;
  color: var(--text-muted);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}

.music-lyrics-scroll {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-width: none;
  -ms-overflow-style: none;
  mask-image: linear-gradient(to bottom, transparent 0%, rgba(0,0,0,1) 10%, rgba(0,0,0,1) 90%, transparent 100%);
  -webkit-mask-image: linear-gradient(to bottom, transparent 0%, rgba(0,0,0,1) 10%, rgba(0,0,0,1) 90%, transparent 100%);
}
.music-lyrics-scroll::-webkit-scrollbar { display: none; }

.music-lyrics-line {
  padding: 5px 0;
  opacity: .35;
  transition: opacity .35s ease, font-size .35s ease, color .35s ease;
}
.music-lyrics-line--past {
  opacity: .15;
  color: var(--text-faint);
}
.music-lyrics-line--active {
  opacity: 1;
}
.music-lyrics-line--future {
  opacity: .25;
}

.music-lyrics-text {
  display: inline;
  font-size: 14px;
  line-height: 1.7;
  font-weight: 500;
  color: var(--text-secondary);
  transition: all .35s ease;
}
.music-lyrics-line--active .music-lyrics-text {
  font-size: 18px;
  font-weight: 700;
  color: var(--accent);
  text-shadow: 0 0 20px color-mix(in srgb, var(--accent) 40%, transparent);
}

@media (max-width: 768px) {
  .music-lyrics-stage {
    left: 8px;
    width: min(220px, 28vw);
    max-height: 240px;
  }
  .music-lyrics-line--active .music-lyrics-text {
    font-size: 15px;
  }
  .music-lyrics-text {
    font-size: 12px;
  }
}

/* ── 提示词可视化编辑器 ────────────── */
.prompt-editor {
  display: flex; flex-direction: column; gap: 6px;
}
.prompt-editor__row {
  display: flex; align-items: center; gap: 6px;
}
.prompt-editor__drag {
  cursor: grab; font-size: 16px; color: var(--text-muted);
  user-select: none; padding: 2px 4px; line-height: 1;
  transition: color 0.15s;
}
.prompt-editor__drag:hover { color: var(--accent); }
.prompt-editor__drag:active { cursor: grabbing; }
.prompt-editor__input {
  flex: 1; padding: 6px 8px; border: 1px solid var(--border-light);
  border-radius: var(--radius-sm); background: var(--bg-surface);
  color: var(--text-primary); font-size: 12px; box-sizing: border-box;
  transition: border-color 0.15s;
}
.prompt-editor__input:focus {
  border-color: var(--accent); outline: none;
}
.prompt-editor__remove {
  flex-shrink: 0; width: 26px; height: 26px; border: none; border-radius: 50%;
  background: transparent; color: var(--text-muted); font-size: 14px;
  cursor: pointer; display: flex; align-items: center; justify-content: center;
  transition: all 0.15s;
}
.prompt-editor__remove:hover:not(:disabled) {
  background: rgba(214,69,69,0.12); color: #d64545;
}
.prompt-editor__remove:disabled { opacity: 0.25; cursor: not-allowed; }
.prompt-editor__add {
  width: 100%; padding: 5px 0; border: 1px dashed var(--border);
  border-radius: var(--radius-sm); background: transparent;
  color: var(--accent); font-size: 12px; cursor: pointer;
  transition: all 0.15s;
}
.prompt-editor__add:hover {
  background: rgba(var(--accent-rgb, 99,102,241), 0.08);
  border-color: var(--accent);
}

</style>

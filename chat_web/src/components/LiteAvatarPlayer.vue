<script setup lang="ts">
/**
 * LiteAvatar 精简播放器 —— 嵌入 OAC /display。
 * 打开时先把该角色绑定的数字人切换为 OAC 当前形象，再连接展示页。
 * 左下角简约展示：状态 / 配置 / 链接（小字）。
 */
import { computed, ref, watch, onMounted, onUnmounted } from 'vue';
import type { Agent } from '../types';
import client from '../api/client';
import {
  LIP_ARM_EVENT,
  notifyLipReady,
} from '../composables/lipSyncPlaybackGate';

const props = defineProps<{
  agent: Agent;
  speaking?: boolean;
  immersive?: boolean;
  lightsOff?: boolean;
}>();

const oacBase = (import.meta.env.VITE_OAC_URL as string) || 'http://localhost:8282';
const switching = ref(false);
const switchError = ref('');
const frameNonce = ref(0);
const panelCollapsed = ref(false);

interface DhStatus {
  name?: string;
  code?: string;
  avatar_name?: string;
  avatarName?: string;
  resource_status?: string;
  resourceStatus?: string;
  is_online?: boolean;
  isOnline?: boolean;
  resource_exists?: boolean;
  resourceExists?: boolean;
  resource_status?: string;
  resourceStatus?: string;
  oac_up?: boolean;
  oacUp?: boolean;
  oac_base_url?: string;
  oacBaseUrl?: string;
  oac_active_avatar?: string | null;
  oacActiveAvatar?: string | null;
  oac_sessions?: string[];
  oacSessions?: string[];
  inject_ready?: boolean;
  injectReady?: boolean;
  injector_loaded?: boolean;
  injectorLoaded?: boolean;
  inject_state?: string;
  injectState?: string;
  inject_hint?: string;
  injectHint?: string;
  display_url?: string;
  displayUrl?: string;
  health_url?: string;
  healthUrl?: string;
  sessions_url?: string;
  sessionsUrl?: string;
  last_error?: string;
  lastError?: string;
}

const dhStatus = ref<DhStatus | null>(null);
const statusError = ref('');
const lastPolledAt = ref('');
let pollTimer: ReturnType<typeof setInterval> | null = null;

const digitalHumanId = computed(
  () => (props.agent.digitalHumanId || (props.agent as { digital_human_id?: string }).digital_human_id || '').trim(),
);

const liteavatarName = computed(
  () =>
    (props.agent.liteavatarName || (props.agent as { liteavatar_name?: string }).liteavatar_name || '').trim(),
);

const playerUrl = computed(
  () =>
    `${oacBase.replace(/\/$/, '')}/display?v=dh-instance-2&embedded=1&dh=${encodeURIComponent(digitalHumanId.value || 'default')}&n=${frameNonce.value}`,
);

const frameRef = ref<HTMLIFrameElement | null>(null);

function postToFrame(payload: Record<string, unknown>) {
  const win = frameRef.value?.contentWindow;
  if (!win) return false;
  win.postMessage(payload, '*');
  return true;
}

/** 把关灯状态同步到 OAC display */
function postLightsToFrame() {
  postToFrame({ type: 'liteavatar-lights', off: !!props.lightsOff });
}

/** 通知 display 开始侦测口型变化 */
function postArmLipWatch() {
  const ok = postToFrame({ type: 'liteavatar-arm-lip-watch', at: Date.now() });
  console.log('[LiteAvatarPlayer] arm lip watch → iframe', { ok });
}

function onArmLipEvent() {
  postArmLipWatch();
}

function onFrameMessage(event: MessageEvent) {
  const data = event.data;
  if (!data || typeof data !== 'object') return;
  // 同源或 OAC 源均可；由 type 过滤
  if (data.type === 'liteavatar-lip-ready') {
    console.log('[LiteAvatarPlayer] iframe 报告口型就绪', data);
    notifyLipReady(String(data.reason || 'iframe'));
  }
}

watch(
  () => props.lightsOff,
  () => postLightsToFrame(),
);

const injectState = computed(() => {
  const s = dhStatus.value;
  const raw = (s?.inject_state || s?.injectState || '').trim();
  if (raw) return raw;
  if (!(s?.oac_up ?? s?.oacUp)) return 'oac_down';
  if (s?.inject_ready ?? s?.injectReady) return 'ready';
  if (s && (s.injector_loaded === false || s.injectorLoaded === false)) return 'injector_missing';
  if (s?.oac_up ?? s?.oacUp) return 'waiting_webrtc';
  return 'unknown';
});

const injectReady = computed(() => injectState.value === 'ready');

const oacUp = computed(() => {
  const s = dhStatus.value;
  if (!s) return false;
  return !!(s.oac_up ?? s.oacUp);
});

const injectorLoaded = computed(() => {
  const s = dhStatus.value;
  if (!s) return false;
  if (typeof s.injector_loaded === 'boolean' || typeof s.injectorLoaded === 'boolean') {
    return !!(s.injector_loaded ?? s.injectorLoaded);
  }
  return injectState.value !== 'injector_missing';
});

const sessions = computed(() => {
  const s = dhStatus.value;
  const list = s?.oac_sessions ?? s?.oacSessions ?? [];
  return Array.isArray(list) ? list.map(String) : [];
});

const injectHint = computed(() => {
  const s = dhStatus.value;
  return (s?.inject_hint || s?.injectHint || '').trim();
});

const statusLabel = computed(() => {
  if (switching.value) return '切换形象中';
  if (switchError.value) return '上线失败';
  switch (injectState.value) {
    case 'ready':
      return `可注入 · ${sessions.value.length}`;
    case 'waiting_webrtc':
      return 'WebRTC 未连';
    case 'offline':
      return '实例未注册';
    case 'injector_missing':
      return 'Injector 未加载';
    case 'oac_down':
      return 'OAC 离线';
    default:
      return oacUp.value ? '状态未知' : 'OAC 离线';
  }
});

const injectLabel = computed(() => {
  switch (injectState.value) {
    case 'ready':
      return `就绪 (${sessions.value.length})`;
    case 'waiting_webrtc':
      return '等 WebRTC';
    case 'offline':
      return '未上线';
    case 'injector_missing':
      return 'Handler 未加载';
    case 'oac_down':
      return 'OAC 离线';
    default:
      return '未知';
  }
});

const statusTone = computed(() => {
  if (switchError.value || injectState.value === 'oac_down' || injectState.value === 'offline') return 'err';
  if (injectState.value === 'ready') return 'ok';
  if (switching.value || injectState.value === 'waiting_webrtc' || injectState.value === 'injector_missing') {
    return 'warn';
  }
  return 'warn';
});

function shortUrl(url: string, max = 42) {
  if (!url) return '-';
  return url.length > max ? `${url.slice(0, max - 1)}…` : url;
}

async function ensureBoundAvatarOnline() {
  const id = digitalHumanId.value;
  if (!id) {
    switchError.value = '该角色未绑定数字人';
    return;
  }
  if (switching.value) return;
  switching.value = true;
  switchError.value = '';
  try {
    // 已在 OAC 实例表上线则跳过，避免聊天页每次 mount 再跑耗时 online，
    // 也避免 frameNonce++ 重载 iframe 占满 concurrent_limit（双窗口会互相挤掉）。
    try {
      const { data: statusData } = await client.get(`/digital-humans/${id}/status`);
      const st = (statusData as { data?: Record<string, unknown> })?.data
        ?? (statusData as Record<string, unknown>);
      if (st?.instance_online === true || st?.is_online === true) {
        dhStatus.value = st as typeof dhStatus.value;
        return;
      }
    } catch {
      // status 失败时仍尝试 online
    }

    const { data } = await client.post(`/digital-humans/${id}/online`, null, {
      timeout: 180000,
    });
    const payload = (data as { data?: Record<string, unknown>; message?: string })?.data
      ?? (data as Record<string, unknown>);
    if (payload?.auto_download_started) {
      switchError.value = String(payload.message || '资源下载中，完成后将自动重试上线…');
      await waitResourceReadyAndRetryOnline(id);
      return;
    }
    // 仅首次真正上线后刷新 iframe，让 display 带上最新 dh
    frameNonce.value += 1;
    await refreshStatus();
  } catch (e: unknown) {
    const err = e as { response?: { data?: { message?: string } }; message?: string };
    const raw = err?.response?.data?.message || err?.message || '切换数字人形象失败';
    if (/上限|max_instances|concurrency|No available|无空闲|已满/i.test(String(raw))) {
      switchError.value =
        `${raw}。当前最多同时展示 2 路数字人：请关闭其他窗口的数字人画面，或先在数字人管理页下线不用的实例。`;
    } else {
      switchError.value = String(raw);
    }
  } finally {
    switching.value = false;
  }
}

/** 自动下载触发后轮询 status，资源就绪再重试上线 */
async function waitResourceReadyAndRetryOnline(id: string) {
  const maxAttempts = 60;
  for (let i = 0; i < maxAttempts; i++) {
    await new Promise((r) => setTimeout(r, 3000));
    try {
      const { data } = await client.get(`/digital-humans/${id}/status`);
      const payload = (data as { data?: DhStatus & { resource_status?: string; resourceStatus?: string } })?.data
        ?? (data as DhStatus & { resource_status?: string; resourceStatus?: string });
      dhStatus.value = payload || null;
      const rs = String(payload?.resource_status || payload?.resourceStatus || '');
      if (rs === 'ready' || payload?.resource_exists || (payload as { resourceExists?: boolean })?.resourceExists) {
        switchError.value = '';
        switching.value = true;
        await client.post(`/digital-humans/${id}/online`, null, { timeout: 180000 });
        // 下载完成后才首次建连，刷新 iframe
        frameNonce.value += 1;
        await refreshStatus();
        return;
      }
      if (rs === 'error') {
        switchError.value = '自动下载失败，请到数字人管理页查看';
        return;
      }
      switchError.value = `资源下载中…（${i + 1}/${maxAttempts}）`;
    } catch (e: unknown) {
      const err = e as { message?: string };
      switchError.value = err?.message || '等待下载时出错';
    }
  }
  switchError.value = '等待资源下载超时，请稍后重试上线';
}

async function refreshStatus() {
  const id = digitalHumanId.value;
  if (!id) {
    dhStatus.value = null;
    return;
  }
  try {
    const { data } = await client.get(`/digital-humans/${id}/status`);
    const payload = (data as { data?: DhStatus })?.data ?? (data as DhStatus);
    dhStatus.value = payload || null;
    statusError.value = '';
    lastPolledAt.value = new Date().toLocaleTimeString();
  } catch (e: unknown) {
    const err = e as { message?: string };
    statusError.value = err?.message || '状态拉取失败';
  }
}

function startPoll() {
  stopPoll();
  void refreshStatus();
  pollTimer = setInterval(() => {
    void refreshStatus();
  }, 5000);
}

function stopPoll() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

onMounted(() => {
  window.addEventListener(LIP_ARM_EVENT, onArmLipEvent as EventListener);
  window.addEventListener('message', onFrameMessage);
  void ensureBoundAvatarOnline();
  startPoll();
});

onUnmounted(() => {
  window.removeEventListener(LIP_ARM_EVENT, onArmLipEvent as EventListener);
  window.removeEventListener('message', onFrameMessage);
  stopPoll();
});

watch(digitalHumanId, () => {
  void ensureBoundAvatarOnline();
  void refreshStatus();
});
</script>

<template>
  <div
    class="liteavatar-player"
    :class="{
      'liteavatar-player--immersive': immersive,
      'liteavatar-player--speaking': speaking,
      'liteavatar-player--lights-off': lightsOff,
    }"
  >
    <div v-if="switching" class="liteavatar-player__status">正在切换数字人形象…</div>
    <div v-else-if="switchError" class="liteavatar-player__status liteavatar-player__status--error">
      {{ switchError }}
    </div>
    <iframe
      v-else
      ref="frameRef"
      class="liteavatar-player__frame"
      :src="playerUrl"
      title="LiteAvatar"
      allow="autoplay; encrypted-media"
      @load="postLightsToFrame"
    />

    <!-- 简约状态条：小字，不抢画面 -->
    <aside
      class="dh-meta"
      :class="{ 'dh-meta--collapsed': panelCollapsed }"
      @pointerdown.stop
    >
      <button
        type="button"
        class="dh-meta__toggle"
        :title="panelCollapsed ? '展开状态' : '收起状态'"
        @click="panelCollapsed = !panelCollapsed"
      >
        <span class="dh-meta__dot" :class="`dh-meta__dot--${statusTone}`" />
        <span>{{ statusLabel }}</span>
        <span class="dh-meta__chev">{{ panelCollapsed ? '▴' : '▾' }}</span>
      </button>

      <div v-if="!panelCollapsed" class="dh-meta__body">
        <div class="dh-meta__row">
          <span class="dh-meta__k">角色</span>
          <span class="dh-meta__v">{{ agent.nickname || agent.name }}</span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">引擎</span>
          <span class="dh-meta__v">liteavatar</span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">数字人</span>
          <span class="dh-meta__v" :title="digitalHumanId">{{ digitalHumanId || '-' }}</span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">avatar</span>
          <span class="dh-meta__v" :title="liteavatarName || (dhStatus?.avatar_name || dhStatus?.avatarName || '')">
            {{ liteavatarName || dhStatus?.avatar_name || dhStatus?.avatarName || '-' }}
          </span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">资源</span>
          <span class="dh-meta__v">{{ dhStatus?.resource_status || dhStatus?.resourceStatus || '-' }}</span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">OAC</span>
          <span class="dh-meta__v">{{ oacUp ? '在线' : '离线' }}</span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">Injector</span>
          <span class="dh-meta__v" :class="injectorLoaded ? 'dh-meta__v--ok' : 'dh-meta__v--warn'">
            {{ injectorLoaded ? '已加载' : '未加载' }}
          </span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">WebRTC</span>
          <span class="dh-meta__v" :class="sessions.length ? 'dh-meta__v--ok' : 'dh-meta__v--warn'">
            {{ sessions.length ? `已连接 (${sessions.length})` : (oacUp ? '未连接' : '不可用') }}
          </span>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">inject</span>
          <span class="dh-meta__v" :class="injectReady ? 'dh-meta__v--ok' : 'dh-meta__v--warn'">
            {{ injectLabel }}
          </span>
        </div>
        <div v-if="sessions.length" class="dh-meta__row">
          <span class="dh-meta__k">session</span>
          <span class="dh-meta__v" :title="sessions.join(', ')">{{ shortUrl(sessions[0], 28) }}</span>
        </div>
        <div v-if="injectHint" class="dh-meta__hint">{{ injectHint }}</div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">活跃形象</span>
          <span class="dh-meta__v" :title="String(dhStatus?.oac_active_avatar || dhStatus?.oacActiveAvatar || '')">
            {{ dhStatus?.oac_active_avatar || dhStatus?.oacActiveAvatar || '-' }}
          </span>
        </div>
        <div class="dh-meta__sep" />
        <div class="dh-meta__row">
          <span class="dh-meta__k">展示</span>
          <a class="dh-meta__link" :href="playerUrl" target="_blank" rel="noopener noreferrer" :title="playerUrl">
            {{ shortUrl(playerUrl) }}
          </a>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">控制面</span>
          <a
            class="dh-meta__link"
            :href="dhStatus?.health_url || dhStatus?.healthUrl || `${oacBase}/control/health`"
            target="_blank"
            rel="noopener noreferrer"
            :title="dhStatus?.health_url || dhStatus?.healthUrl || `${oacBase}/control/health`"
          >
            {{ shortUrl(dhStatus?.oac_base_url || dhStatus?.oacBaseUrl || oacBase) }}
          </a>
        </div>
        <div class="dh-meta__row">
          <span class="dh-meta__k">sessions</span>
          <a
            class="dh-meta__link"
            :href="dhStatus?.sessions_url || dhStatus?.sessionsUrl || `${oacBase}/control/sessions`"
            target="_blank"
            rel="noopener noreferrer"
          >
            /control/sessions
          </a>
        </div>
        <div v-if="statusError" class="dh-meta__hint dh-meta__hint--err">{{ statusError }}</div>
        <div v-else-if="lastPolledAt" class="dh-meta__hint">刷新 {{ lastPolledAt }}</div>
      </div>
    </aside>
  </div>
</template>

<style scoped>
.liteavatar-player {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 280px;
  overflow: hidden;
  background: #000;
}
.liteavatar-player--immersive {
  min-height: 100%;
}
.liteavatar-player__frame {
  width: 100%;
  height: 100%;
  border: 0;
  background: #000;
}
.liteavatar-player__status {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  padding: 16px;
  color: rgba(255, 255, 255, 0.8);
  font-size: 13px;
  text-align: center;
}
.liteavatar-player__status--error {
  color: #ff8a8a;
}

.dh-meta {
  position: absolute;
  left: 8px;
  bottom: 8px;
  z-index: 4;
  max-width: min(280px, calc(100% - 16px));
  border-radius: 8px;
  background: rgba(8, 10, 14, 0.72);
  border: 1px solid rgba(255, 255, 255, 0.12);
  backdrop-filter: blur(8px);
  color: rgba(255, 255, 255, 0.78);
  font-size: 10px;
  line-height: 1.35;
  pointer-events: auto;
}
.liteavatar-player--lights-off .dh-meta {
  opacity: 0.55;
}
.liteavatar-player--lights-off .dh-meta:hover {
  opacity: 1;
}
.dh-meta__toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 5px 8px;
  border: 0;
  background: transparent;
  color: inherit;
  font-size: 10px;
  cursor: pointer;
  text-align: left;
}
.dh-meta__chev {
  margin-left: auto;
  opacity: 0.55;
  font-size: 9px;
}
.dh-meta__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
  background: #888;
}
.dh-meta__dot--ok { background: #3dd68c; box-shadow: 0 0 6px rgba(61, 214, 140, 0.55); }
.dh-meta__dot--warn { background: #f5a524; }
.dh-meta__dot--err { background: #ff6b6b; }
.dh-meta__body {
  padding: 0 8px 7px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.dh-meta__row {
  display: grid;
  grid-template-columns: 52px 1fr;
  gap: 6px;
  align-items: baseline;
}
.dh-meta__k {
  color: rgba(255, 255, 255, 0.42);
  font-size: 9px;
  letter-spacing: 0.02em;
}
.dh-meta__v {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 10px;
  color: rgba(255, 255, 255, 0.82);
}
.dh-meta__v--ok { color: #7dffa8; }
.dh-meta__v--warn { color: #ffd28a; }
.dh-meta__link {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 9px;
  color: #9ecbff;
  text-decoration: none;
}
.dh-meta__link:hover {
  text-decoration: underline;
}
.dh-meta__sep {
  height: 1px;
  margin: 4px 0;
  background: rgba(255, 255, 255, 0.1);
}
.dh-meta__hint {
  margin-top: 3px;
  font-size: 9px;
  color: rgba(255, 255, 255, 0.38);
}
.dh-meta__hint--err {
  color: #ff9b9b;
}
</style>

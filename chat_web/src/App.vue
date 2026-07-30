<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from './stores/authStore';
import { useRouter, useRoute } from 'vue-router';
import ModeSelector from './components/ModeSelector.vue';
import ToastHost from './components/ToastHost.vue';
import { useCursorTrail } from './composables/useCursorTrail';
import { toast } from './composables/useToast';
import { listUserMusic, getPlayMode, type UserMusicItem } from './api/userMusic';

const auth = useAuthStore();
const router = useRouter();
const route = useRoute();

const SIDEBAR_WIDTH_KEY = 'sidebar-width';
const SIDEBAR_MIN = 56;
const SIDEBAR_MAX = 280;
const SIDEBAR_SNAP_COLLAPSED = 56;
const SIDEBAR_SNAP_EXPANDED = 220;
const SIDEBAR_LABEL_THRESHOLD = 100;

const sidebarWidth = ref(SIDEBAR_MIN);
const isDragging = ref(false);
const sidebarExpanded = computed(() => sidebarWidth.value > SIDEBAR_LABEL_THRESHOLD);
const voiceFullscreenActive = ref(localStorage.getItem('voice_fullscreen') === 'true');

onMounted(() => {
  const stored = parseInt(localStorage.getItem(SIDEBAR_WIDTH_KEY) || '', 10);
  if (!Number.isNaN(stored) && stored >= SIDEBAR_MIN && stored <= SIDEBAR_MAX) {
    sidebarWidth.value = stored;
  } else if (localStorage.getItem('sidebar-expanded') === '1') {
    sidebarWidth.value = SIDEBAR_SNAP_EXPANDED;
  }

  // 加载用户音乐列表
  loadUserMusicList();

  // 响应语音页面查询当前歌曲信息
  document.addEventListener('music-track-query', () => {
    if (userMusicList.value.length > 0 && currentTrackIndex >= 0) {
      const track = userMusicList.value[currentTrackIndex];
      if (track) {
        document.dispatchEvent(new CustomEvent('music-track-changed', {
          detail: { musicName: track.musicName, artist: track.artist, lyrics: track.lyrics }
        }));
      }
    }
  });

  // 本地音乐变化时重新加载（新增/删除/切换背景音乐）
  document.addEventListener('music-changed', loadUserMusicList);

  // ★ 语音全屏模式切换
  document.addEventListener('voice-fullscreen-changed', ((e: CustomEvent) => {
    voiceFullscreenActive.value = !!e.detail;
  }) as EventListener);
});

function saveSidebarWidth() {
  localStorage.setItem(SIDEBAR_WIDTH_KEY, String(sidebarWidth.value));
  localStorage.setItem('sidebar-expanded', sidebarWidth.value > SIDEBAR_LABEL_THRESHOLD ? '1' : '0');
}

function snapSidebarWidth(width: number) {
  if (width < 88) return SIDEBAR_SNAP_COLLAPSED;
  if (width > 180) return SIDEBAR_SNAP_EXPANDED;
  return width < 134 ? SIDEBAR_SNAP_COLLAPSED : SIDEBAR_SNAP_EXPANDED;
}

function startSidebarResize(e: MouseEvent) {
  e.preventDefault();
  isDragging.value = true;
  const startX = e.clientX;
  const startW = sidebarWidth.value;

  document.body.style.cursor = 'col-resize';
  document.body.style.userSelect = 'none';

  function onMove(ev: MouseEvent) {
    sidebarWidth.value = Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, startW + ev.clientX - startX));
  }

  function onUp() {
    isDragging.value = false;
    sidebarWidth.value = snapSidebarWidth(sidebarWidth.value);
    saveSidebarWidth();
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
    window.removeEventListener('mousemove', onMove);
    window.removeEventListener('mouseup', onUp);
  }

  window.addEventListener('mousemove', onMove);
  window.addEventListener('mouseup', onUp);
}

function toggleSidebarByHandle() {
  sidebarWidth.value = sidebarExpanded.value ? SIDEBAR_SNAP_COLLAPSED : SIDEBAR_SNAP_EXPANDED;
  saveSidebarWidth();
}

// 全站鼠标流星拖尾（移动端/减弱动效自动降级）
useCursorTrail();

const showAccount = ref(false);

// 音乐播放状态
const isPlaying = ref(false);
const currentMusicUrl = ref('');
const currentSongName = ref('');
const audioEl = ref<HTMLAudioElement | null>(null);
let currentTrackIndex = -1;
const userMusicList = ref<UserMusicItem[]>([]);
const currentPlayMode = ref<'list' | 'single' | 'random'>('list');
let _preDimVolume: number | null = null; // 录音降音前的原始音量

// 语音模块音量事件
document.addEventListener('voice-music-dim', ((e: CustomEvent) => {
  const audio = audioEl.value;
  if (!audio || audio.paused) return;
  // 记录当前音量（如果还没记录过），再降为指定值
  if (_preDimVolume === null) _preDimVolume = audio.volume;
  audio.volume = e.detail.volume;
}) as EventListener);
document.addEventListener('voice-music-restore', ((e: CustomEvent) => {
  const audio = audioEl.value;
  if (!audio) return;
  audio.volume = _preDimVolume ?? e.detail.volume ?? 0.7;
  _preDimVolume = null;
}) as EventListener);
document.addEventListener('voice-bgm-volume', ((e: CustomEvent) => {
  const audio = audioEl.value;
  if (!audio) return;
  audio.volume = e.detail.volume;
  _preDimVolume = null; // 用户手动改音量后重置
}) as EventListener);

// 用户音乐列表

/** 加载用户音乐列表 */
async function loadUserMusicList() {
  try {
    const [list, mode] = await Promise.all([listUserMusic(), getPlayMode()]);
    // 全局播放器只加载背景音乐
    userMusicList.value = list.filter(s => s.background);
    currentPlayMode.value = mode;
    if (userMusicList.value.length > 0) {
      currentTrackIndex = 0;
      currentMusicUrl.value = userMusicList.value[0].musicUrl;
      currentSongName.value = userMusicList.value[0].musicName;
    } else {
      currentMusicUrl.value = '';
      currentSongName.value = '';
      currentTrackIndex = -1;
    }
  } catch {
    currentMusicUrl.value = '';
    userMusicList.value = [];
  }
}

/** 开关音乐播放 */
function toggleMusic() {
  if (userMusicList.value.length === 0) {
    toast.warning('还没有添加背景音乐，请先去点歌台添加');
    return;
  }
  const audio = audioEl.value;
  if (!audio) {
    toast.error('音频播放器未就绪，请刷新页面');
    return;
  }

  if (isPlaying.value) {
    // 暂停
    audio.pause();
    isPlaying.value = false;
    console.log('[Music] 已暂停');
  } else {
    // 播放当前曲目
    if (currentTrackIndex < 0 || currentTrackIndex >= userMusicList.value.length) {
      currentTrackIndex = 0;
    }
    // 再次校验：currentTrackIndex 是否有效，且 musicUrl 不为空
    const target = userMusicList.value[currentTrackIndex];
    if (!target || !target.musicUrl) {
      console.warn('[Music] 当前曲目无有效音频地址，自动下一首', target);
      playNextTrack();
      return;
    }
    playTrackAtIndex(currentTrackIndex);
  }
}

/** 播放指定索引的曲目 */
function playTrackAtIndex(index: number) {
  const list = userMusicList.value;
  if (index < 0 || index >= list.length) return;
  const track = list[index];
  if (!track || !track.musicUrl) {
    console.warn('[Music] 跳过无效曲目：musicUrl 为空，自动下一首', track);
    playNextTrack();
    return;
  }
  currentTrackIndex = index;
  currentMusicUrl.value = track.musicUrl;
  currentSongName.value = track.musicName;

  const audio = audioEl.value;
  if (!audio) return;

  // 同一首歌续播，不改 src（保留进度）；切歌才重新加载
  // audio.src getter 返回的是绝对 URL，需要规范化后比较
  const absoluteSrc = audio.src;
  const resolvedUrl = new URL(track.musicUrl, window.location.href).href;
  if (!absoluteSrc || absoluteSrc !== resolvedUrl) {
    console.log('[Music] 切换音频源:', track.musicUrl);
    audio.src = track.musicUrl;
  }

  // 验证媒体是否可解码（如果之前加载失败，会有 error 状态）
  if (audio.error) {
    console.warn('[Music] 音频元素有历史错误状态，重新加载:', audio.error.message);
    audio.load();
  }

  audio.play().then(() => {
    isPlaying.value = true;
    audio.volume = _preDimVolume ?? 0.7;
    console.log('[Music] 开始播放:', track.musicName);
    // 通知全局当前播放的歌曲（供歌词展示使用）
    document.dispatchEvent(new CustomEvent('music-track-changed', {
      detail: { musicName: track.musicName, artist: track.artist, lyrics: track.lyrics }
    }));
  }).catch((e: Error) => {
    isPlaying.value = false;
    console.error('[Music] 播放失败:', e.message, '| URL:', track.musicUrl);
    if (e.name === 'NotAllowedError') {
      console.warn('[Music] 浏览器阻止了自动播放，需要用户交互');
    } else if (e.name === 'NotSupportedError') {
      console.warn('[Music] 不支持的音频格式:', track.musicUrl);
    }
    // 检查 MediaError 信息
    if (audio.error) {
      const mc = audio.error.code;
      const codes: Record<number, string> = { 1: 'MEDIA_ERR_ABORTED', 2: 'MEDIA_ERR_NETWORK', 3: 'MEDIA_ERR_DECODE', 4: 'MEDIA_ERR_SRC_NOT_SUPPORTED' };
      console.warn('[Music] MediaError code:', mc, codes[mc] || '未知错误');
    }
    // ★ 出错自动跳到下一首，不弹 toast
    setTimeout(() => playNextTrack(), 500);
  });
}

/** 播放下一个曲目 */
function playNextTrack() {
  const list = userMusicList.value;
  if (list.length === 0) return;

  if (currentPlayMode.value === 'single') {
    // 单曲循环：重播当前
    playTrackAtIndex(currentTrackIndex);
  } else if (currentPlayMode.value === 'random') {
    // 随机播放
    const next = Math.floor(Math.random() * list.length);
    playTrackAtIndex(next);
  } else {
    // 列表循环
    const next = (currentTrackIndex + 1) % list.length;
    playTrackAtIndex(next);
  }
}


/** 音频加载/播放出错：自动跳到下一首 */
function onAudioError() {
  isPlaying.value = false;
  const audio = audioEl.value;
  const mc = audio?.error?.code;
  const codes: Record<number, string> = { 1: 'MEDIA_ERR_ABORTED', 2: 'MEDIA_ERR_NETWORK', 3: 'MEDIA_ERR_DECODE', 4: 'MEDIA_ERR_SRC_NOT_SUPPORTED' };
  console.warn('[Music] 播放出错, code:', mc, codes[mc ?? -1] || '未知', '| URL:', currentMusicUrl.value);
  // ★ 自动跳到下一首，不弹 toast
  setTimeout(() => playNextTrack(), 500);
}

function handleLogout() {
  auth.logout();
  router.push('/login');
}
</script>

<template>
  <!-- 未登录：全屏展示登录/注册 -->
  <div id="app" v-if="!auth.isLoggedIn">
    <router-view v-slot="{ Component }">
      <transition name="page" mode="out-in">
        <component :is="Component" :key="route.fullPath" />
      </transition>
    </router-view>
  </div>

  <!-- 已登录：三栏布局 -->
  <div id="app-layout" v-else>
    <!-- 左侧全局导航 -->
    <aside
      v-if="!voiceFullscreenActive"
      class="sidebar"
      :class="{ 'sidebar--expanded': sidebarExpanded, 'sidebar--dragging': isDragging }"
      :style="{ width: `${sidebarWidth}px` }"
      aria-label="主导航"
    >
      <div class="sidebar__header">
        <div class="sidebar__brand">
          <span class="brand-icon" title="潼潼的工作室">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
            </svg>
          </span>
          <span class="brand-text">潼潼的工作室</span>
        </div>
      </div>

      <nav class="sidebar__nav">
        <router-link to="/chat" class="nav-item" active-class="nav-item--active" title="聊天屋">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
          </svg>
          <span class="nav-item__label">聊天屋</span>
        </router-link>
        <router-link to="/agents" class="nav-item" active-class="nav-item--active" title="角色">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>
          </svg>
          <span class="nav-item__label">角色</span>
        </router-link>
        <router-link to="/my" class="nav-item" active-class="nav-item--active" title="我的">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>
          </svg>
          <span class="nav-item__label">我的</span>
        </router-link>
        <router-link to="/models" class="nav-item" active-class="nav-item--active" title="模型">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2a4 4 0 0 1 4 4c0 1.95-1.4 3.58-3.25 3.93L12 22l-.75-12.07A4.001 4.001 0 0 1 12 2z"/>
          </svg>
          <span class="nav-item__label">模型</span>
        </router-link>
        <router-link to="/groups/create" class="nav-item" active-class="nav-item--active" title="新建群">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/>
          </svg>
          <span class="nav-item__label">新建群</span>
        </router-link>
        <router-link to="/memory" class="nav-item" active-class="nav-item--active" title="记忆">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2z"/>
            <path d="M12 16v-4M12 8h.01"/>
            <rect x="4" y="4" width="16" height="16" rx="2" stroke-width="1.2" stroke-dasharray="3 3" opacity="0.5"/>
          </svg>
          <span class="nav-item__label">记忆</span>
        </router-link>
        <router-link to="/scrapling" class="nav-item" active-class="nav-item--active" title="抓取">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/>
            <path d="M2 12h4M18 12h4M12 2v4M12 18v4"/>
            <path d="m8 8 2 2M14 14l2 2M16 8l-2 2M8 16l2-2"/>
          </svg>
          <span class="nav-item__label">抓取</span>
        </router-link>
        <router-link to="/music" class="nav-item" active-class="nav-item--active" title="点歌台">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>
          </svg>
          <span class="nav-item__label">点歌台</span>
        </router-link>
        <router-link to="/digital-humans" class="nav-item" active-class="nav-item--active" title="数字人">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="8" r="4"/><path d="M4 20c0-4 4-6 8-6s8 2 8 6"/>
          </svg>
          <span class="nav-item__label">数字人</span>
        </router-link>
      </nav>

      <div class="sidebar__bottom">
        <div class="sidebar__mode" title="主题">
          <ModeSelector :compact="!sidebarExpanded" />
        </div>

        <div
          class="sidebar__user"
          @mouseenter="showAccount = true"
          @mouseleave="showAccount = false"
        >
          <!-- 播放中：波纹，暂停/无音乐：无波纹 + 暂停符号 -->
          <button
            class="user-orb"
            :class="{
              'user-orb--playing': isPlaying,
              'user-orb--paused': !isPlaying && userMusicList.length > 0,
              'user-orb--no-music': userMusicList.length === 0
            }"
            :title="isPlaying ? `正在播放: ${currentSongName} — 点击暂停` : userMusicList.length > 0 ? `已暂停: ${currentSongName} — 点击播放` : '未添加音乐'"
            @click.stop="toggleMusic"
          >
            <span class="user-orb__core" />
            <template v-if="!isPlaying && userMusicList.length > 0">
              <!-- 暂停图标 -->
              <svg class="user-orb__pause" width="12" height="12" viewBox="0 0 24 24" fill="currentColor">
                <rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>
              </svg>
            </template>
            <template v-if="isPlaying || userMusicList.length === 0">
              <span class="user-orb__ring user-orb__ring--1" />
              <span class="user-orb__ring user-orb__ring--2" />
              <span class="user-orb__ring user-orb__ring--3" />
            </template>
          </button>
          <span class="user-name" :class="{ 'user-name--visible': showAccount }">{{ auth.username || '用户' }}</span>
          <button class="btn-logout" @click="handleLogout" title="退出登录">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>
            </svg>
          </button>
        </div>
      </div>

      <!-- 右缘拖拽把手 -->
      <div
        class="sidebar__resizer"
        title="拖动调整宽度，双击收起/展开"
        @mousedown="startSidebarResize"
        @dblclick="toggleSidebarByHandle"
      >
        <span class="sidebar__resizer-grip" aria-hidden="true" />
      </div>
    </aside>

    <!-- 右侧内容区 -->
    <main class="main-area">
      <div class="main-shell">
        <router-view v-slot="{ Component }">
          <transition name="page" mode="out-in">
            <component :is="Component" :key="route.fullPath" class="page-content" data-lenis-prevent />
          </transition>
        </router-view>
      </div>
    </main>
  </div>

  <!-- 全局背景音乐播放器 -->
  <audio
    ref="audioEl"
    crossorigin="anonymous"
    preload="auto"
    @loadeddata="console.log('[Music] 音频数据已加载')"
    @ended="playNextTrack"
    @error="onAudioError"
  />

  <!-- 全局 Toast 通知 -->
  <ToastHost />
</template>

<style>
/* ---- 全局 ---- */
html, body, #app, #app-layout { height: 100%; margin: 0; overflow: hidden; }
#app-layout {
  display: flex;
  gap: var(--shell-gap);
  padding: var(--shell-pad);
  background:
    radial-gradient(ellipse 90% 55% at 8% -12%, rgba(var(--accent-rgb), 0.07), transparent 58%),
    radial-gradient(ellipse 70% 45% at 100% 100%, rgba(var(--accent-rgb), 0.04), transparent 50%),
    var(--bg-deep);
  min-height: 0;
  box-sizing: border-box;
}

/* ---- L3 页面转场 ---- */
.page-enter-active,
.page-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease;
}
.page-enter-from {
  opacity: 0;
  transform: translateY(8px);
}
.page-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

/* ---- 侧栏：贴边可拖拽展开 ---- */
.sidebar {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  background: rgba(var(--bg-primary-rgb), 0.88);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid rgba(var(--border-rgb), 0.42);
  border-radius: var(--shell-radius);
  box-shadow: var(--shadow-sm), var(--highlight-top);
  transition: width 0.22s ease;
  overflow: hidden;
  position: relative;
}

.sidebar--dragging {
  transition: none;
}

.sidebar--expanded {
  align-items: stretch;
}

.sidebar--expanded .sidebar__header {
  flex-direction: row;
  align-items: center;
  justify-content: flex-start;
  padding: 12px 14px 8px;
}

.sidebar__header {
  width: 100%;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 12px 0 8px;
  box-sizing: border-box;
}

.sidebar__brand {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-width: 0;
}

.sidebar--expanded .sidebar__brand {
  flex: 1;
  justify-content: flex-start;
}

/* ---- 右缘拖拽把手 ---- */
.sidebar__resizer {
  position: absolute;
  top: 50%;
  right: -6px;
  transform: translateY(-50%);
  width: 12px;
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: col-resize;
  z-index: 20;
  touch-action: none;
}

.sidebar__resizer-grip {
  width: 4px;
  height: 36px;
  border-radius: 4px;
  background: var(--border-light);
  box-shadow: 0 0 0 1px rgba(var(--border-rgb), 0.35);
  transition: background 0.15s ease, height 0.15s ease, box-shadow 0.15s ease;
}

.sidebar__resizer:hover .sidebar__resizer-grip,
.sidebar--dragging .sidebar__resizer-grip {
  height: 44px;
  background: var(--accent);
  box-shadow: 0 0 12px var(--accent-glow);
}

.brand-text {
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  opacity: 0;
  width: 0;
  transition: opacity 0.18s ease;
}

.sidebar--expanded .brand-text {
  opacity: 1;
  width: auto;
}

.brand-icon {
  width: 34px;
  height: 34px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  border-radius: var(--radius-sm);
  color: #fff;
  flex-shrink: 0;
}

/* ---- 导航 ---- */
.sidebar__nav {
  flex: 1;
  width: 100%;
  padding: 4px 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
}

.sidebar--expanded .sidebar__nav {
  align-items: stretch;
  padding: 4px 8px;
}

.nav-item {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  padding: 0;
  border-radius: var(--radius-sm);
  text-decoration: none;
  color: var(--text-secondary);
  transition: background 0.15s ease, color 0.15s ease, width 0.22s ease;
  position: relative;
  flex-shrink: 0;
}

.sidebar--expanded .nav-item {
  width: 100%;
  height: auto;
  justify-content: flex-start;
  gap: 10px;
  padding: 10px 12px;
  box-sizing: border-box;
}

.nav-item:hover {
  background: var(--glass);
  color: var(--text-primary);
}
.nav-item--active {
  background: var(--accent-soft);
  color: var(--accent);
  box-shadow: inset 0 0 0 1px rgba(var(--accent-rgb), 0.12);
}

.nav-item__label {
  display: none;
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sidebar--expanded .nav-item__label {
  display: block;
}

/* ---- 侧栏底部 ---- */
.sidebar__bottom {
  width: 100%;
  border-top: 1px solid rgba(var(--border-rgb), 0.32);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 10px 0 12px;
  flex-shrink: 0;
}

.sidebar--expanded .sidebar__bottom {
  align-items: stretch;
  padding: 10px 12px 12px;
}

.sidebar__mode {
  display: flex;
  justify-content: center;
}

.sidebar--expanded .sidebar__mode {
  justify-content: flex-start;
}

.sidebar__user {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  position: relative;
}

.sidebar--expanded .sidebar__user {
  flex-direction: row;
  align-items: center;
  gap: 10px;
}

.user-name {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
  white-space: nowrap;
  overflow: hidden;
  max-width: 0;
  opacity: 0;
  transition: max-width .25s, opacity .2s, margin .25s;
}
.user-name--visible {
  max-width: 80px;
  opacity: 1;
}

/* 退出按钮 — 独立可见，悬停到账号区域时滑入 */
.btn-logout {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  border: 1px solid rgba(var(--border-rgb), .35);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  flex-shrink: 0;
  opacity: 0;
  transform: translateX(-6px);
  transition: opacity .2s, transform .2s, color .15s, background .15s;
}
.sidebar__user:hover .btn-logout {
  opacity: 1;
  transform: translateX(0);
}
.btn-logout:hover {
  color: var(--error);
  border-color: var(--error);
  background: rgba(var(--error-rgb, 239, 68, 68), .08);
}
.user-orb {
  position: relative;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: none;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  box-shadow: 0 0 16px var(--accent-glow), inset 0 2px 0 rgba(255,255,255,.25);
  cursor: pointer;
  transition: transform .15s, box-shadow .3s;
}
.user-orb--playing {
  box-shadow: 0 0 24px var(--accent-glow), 0 0 48px color-mix(in srgb, var(--accent) 60%, transparent), inset 0 2px 0 rgba(255,255,255,.25);
}
.user-orb--paused {
  box-shadow: 0 0 8px rgba(var(--border-rgb), .3), inset 0 2px 0 rgba(255,255,255,.15);
  background: linear-gradient(135deg, rgba(var(--border-rgb), .5), rgba(var(--border-rgb), .35));
}
.user-orb--no-music {
  cursor: default;
}
.user-orb:hover { transform: scale(1.08); }
.user-orb:active { transform: scale(.95); }

.user-orb__core {
  position: absolute;
  inset: 6px;
  border-radius: 50%;
  background: rgba(255,255,255,.35);
  z-index: 2;
}
.user-orb--paused .user-orb__core {
  background: rgba(255,255,255,.2);
}
.user-orb__pause {
  position: absolute; z-index: 3;
  color: rgba(255,255,255,.9);
  pointer-events: none;
}

/* 波纹光圈 */
.user-orb__ring {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  border: 1.5px solid var(--accent);
  opacity: 0;
  animation: orb-ripple 2.4s ease-out infinite;
  pointer-events: none;
}
.user-orb--paused .user-orb__ring {
  display: none;
}
.user-orb__ring--1 { animation-delay: 0s; }
.user-orb__ring--2 { animation-delay: 0.8s; }
.user-orb__ring--3 { animation-delay: 1.6s; }

@keyframes orb-ripple {
  0% { opacity: .85; transform: scale(.85); }
  100% { opacity: 0; transform: scale(1.8); }
}

/* 保留旧头像类（其他地方可能引用） */
.user-avatar {
  width: 32px;
  height: 32px;
  border-radius: var(--radius-full);
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  flex-shrink: 0;
  cursor: default;
}


/* ---- 主区域 ---- */
.main-area {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  position: relative;
}

.main-shell {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: rgba(var(--bg-primary-rgb), 0.94);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border: 1px solid rgba(var(--border-rgb), 0.42);
  border-radius: var(--shell-radius);
  box-shadow: var(--shadow-md), var(--highlight-top);
}

/* 路由页面占满主壳层 */
.page-content {
  flex: 1;
  min-height: 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow-x: hidden;
}
.page-content:not(.chat-layout):not(.group-create) {
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
.page-content.chat-layout,
.page-content.group-create {
  flex-direction: row;
  overflow: hidden;
}

@media (max-width: 768px) {
  .page-content.chat-layout {
    flex-direction: column;
  }
}

/* ---- 响应式：移动端底部 Tab ---- */
@media (max-width: 768px) {
  #app-layout {
    padding: 0;
    gap: 0;
    background: var(--bg-deep);
  }

  .sidebar,
  .sidebar--expanded {
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    top: auto;
    width: 100%;
    height: 60px;
    flex-direction: row;
    align-items: center;
    z-index: 1100;
    border-right: none;
    border-top: 1px solid var(--border);
    padding: 0;
  }
  .sidebar__header,
  .sidebar__resizer,
  .sidebar__bottom,
  .brand-text,
  .user-name { display: none; }
  .sidebar__nav {
    flex: 1;
    flex-direction: row;
    justify-content: space-around;
    align-items: center;
    padding: 0 6px;
    gap: 0;
    overflow: visible;
  }
  .nav-item,
  .sidebar--expanded .nav-item {
    width: auto;
    height: auto;
    flex-direction: column;
    gap: 3px;
    padding: 6px 10px;
    font-size: 10px;
    border-radius: var(--radius-sm);
  }
  .nav-item svg { width: 22px; height: 22px; }
  .nav-item__label,
  .sidebar--expanded .nav-item__label { display: block; font-size: 10px; font-weight: 500; }
  .nav-item--active::before { display: none; }

  .main-area { padding-bottom: 64px; }

  .main-shell {
    border-radius: 0;
    border: none;
    box-shadow: none;
    background: var(--bg-primary);
    backdrop-filter: none;
  }
}
</style>

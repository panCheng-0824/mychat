<script setup lang="ts">
import { ref, computed, onMounted } from 'vue';
import { useAuthStore } from './stores/authStore';
import { useRouter, useRoute } from 'vue-router';
import ModeSelector from './components/ModeSelector.vue';
import ToastHost from './components/ToastHost.vue';
import { useCursorTrail } from './composables/useCursorTrail';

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

onMounted(() => {
  const stored = parseInt(localStorage.getItem(SIDEBAR_WIDTH_KEY) || '', 10);
  if (!Number.isNaN(stored) && stored >= SIDEBAR_MIN && stored <= SIDEBAR_MAX) {
    sidebarWidth.value = stored;
    return;
  }
  if (localStorage.getItem('sidebar-expanded') === '1') {
    sidebarWidth.value = SIDEBAR_SNAP_EXPANDED;
  }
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
      class="sidebar"
      :class="{ 'sidebar--expanded': sidebarExpanded, 'sidebar--dragging': isDragging }"
      :style="{ width: `${sidebarWidth}px` }"
      aria-label="主导航"
    >
      <div class="sidebar__header">
        <div class="sidebar__brand">
          <span class="brand-icon" title="智能聊天群">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
            </svg>
          </span>
          <span class="brand-text">智能群聊</span>
        </div>
      </div>

      <nav class="sidebar__nav">
        <router-link to="/chat" class="nav-item" active-class="nav-item--active" title="群聊">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
          </svg>
          <span class="nav-item__label">群聊</span>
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

        <div class="sidebar__user">
          <span class="user-avatar" :title="auth.username || '用户'">{{ auth.username?.charAt(0)?.toUpperCase() }}</span>
          <span class="user-name">{{ auth.username || '用户' }}</span>
          <button class="btn-logout" @click="handleLogout" title="退出登录">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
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
}

.sidebar--expanded .sidebar__user {
  flex-direction: row;
  align-items: center;
  gap: 10px;
}

.user-name {
  display: none;
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sidebar--expanded .user-name {
  display: block;
}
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
.btn-logout {
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  width: 36px;
  height: 36px;
  border-radius: var(--radius-sm);
  transition: all 0.15s ease;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.btn-logout:hover {
  color: var(--pink);
  background: var(--pink-soft);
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
    z-index: 100;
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

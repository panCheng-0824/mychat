<script setup lang="ts">
import { useAuthStore } from './stores/authStore';
import { useRouter, useRoute } from 'vue-router';
import ModeSelector from './components/ModeSelector.vue';
import ToastHost from './components/ToastHost.vue';

const auth = useAuthStore();
const router = useRouter();
const route = useRoute();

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
    <aside class="sidebar">
      <div class="sidebar__brand">
        <span class="brand-icon">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
          </svg>
        </span>
        <span class="brand-text">智能聊天群</span>
      </div>

      <nav class="sidebar__nav">
        <router-link to="/chat" class="nav-item" active-class="nav-item--active">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
          </svg>
          <span class="nav-item__label">群聊</span>
        </router-link>
        <router-link to="/agents" class="nav-item" active-class="nav-item--active">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>
          </svg>
          <span class="nav-item__label">角色</span>
        </router-link>
        <router-link to="/my" class="nav-item" active-class="nav-item--active">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>
          </svg>
          <span class="nav-item__label">我的</span>
        </router-link>
        <router-link to="/models" class="nav-item" active-class="nav-item--active">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2a4 4 0 0 1 4 4c0 1.95-1.4 3.58-3.25 3.93L12 22l-.75-12.07A4.001 4.001 0 0 1 12 2z"/>
          </svg>
          <span class="nav-item__label">模型</span>
        </router-link>
        <router-link to="/groups/create" class="nav-item" active-class="nav-item--active">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/>
          </svg>
          <span class="nav-item__label">新建群</span>
        </router-link>
        <router-link to="/memory" class="nav-item" active-class="nav-item--active">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2z"/>
            <path d="M12 16v-4M12 8h.01"/>
            <rect x="4" y="4" width="16" height="16" rx="2" stroke-width="1.2" stroke-dasharray="3 3" opacity="0.5"/>
          </svg>
          <span class="nav-item__label">记忆</span>
        </router-link>
      </nav>

      <div class="sidebar__bottom">
        <!-- 模式选择器 -->
        <div class="sidebar__mode">
          <span class="sidebar__mode-label">主题</span>
          <ModeSelector />
        </div>

        <!-- 用户信息 -->
        <div class="sidebar__user">
          <span class="user-avatar">{{ auth.username?.charAt(0)?.toUpperCase() }}</span>
          <span class="user-name">{{ auth.username }}</span>
          <button class="btn-logout" @click="handleLogout" title="退出登录">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/>
            </svg>
          </button>
        </div>
      </div>
    </aside>

    <!-- 右侧内容区 -->
    <main class="main-area">
      <router-view v-slot="{ Component }">
        <transition name="page" mode="out-in">
          <component :is="Component" :key="route.fullPath" />
        </transition>
      </router-view>
    </main>
  </div>

  <!-- 全局 Toast 通知 -->
  <ToastHost />
</template>

<style>
/* ---- 全局 ---- */
html, body, #app, #app-layout { height: 100%; margin: 0; overflow: hidden; }
#app-layout { display: flex; background: var(--bg-deep); }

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

/* ---- 侧栏 ---- */
.sidebar {
  width: 260px; flex-shrink: 0;
  display: flex; flex-direction: column;
  background: var(--bg-primary);
  border-right: 1px solid var(--border);
}

.sidebar__brand {
  padding: 22px 20px 18px;
  display: flex; align-items: center; gap: 10px;
}
.brand-icon {
  width: 36px; height: 36px;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  border-radius: var(--radius-sm);
  color: #fff;
  flex-shrink: 0;
}
.brand-text {
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}

/* ---- 导航 ---- */
.sidebar__nav {
  flex: 1;
  padding: 6px 10px;
  display: flex; flex-direction: column; gap: 2px;
}

.nav-item {
  display: flex; align-items: center; gap: 12px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  text-decoration: none;
  color: var(--text-secondary);
  font-size: 13.5px; font-weight: 500;
  transition: all 0.15s ease;
  position: relative;
  letter-spacing: 0.01em;
}
.nav-item:hover {
  background: var(--glass);
  color: var(--text-primary);
}
.nav-item--active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}
.nav-item--active::before {
  content: '';
  position: absolute; left: 0; top: 50%; transform: translateY(-50%);
  width: 3px; height: 18px;
  background: var(--accent);
  border-radius: 0 3px 3px 0;
}
.nav-item__label {
  white-space: nowrap;
}

/* ---- 侧栏底部 ---- */
.sidebar__bottom {
  border-top: 1px solid var(--border);
}

.sidebar__mode {
  padding: 14px 16px 12px;
  display: flex; align-items: center; justify-content: space-between;
  gap: 10px;
}
.sidebar__mode-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.06em;
}

.sidebar__user {
  padding: 0 16px 14px;
  display: flex; align-items: center; gap: 10px;
}
.user-avatar {
  width: 30px; height: 30px; border-radius: var(--radius-full);
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  color: #fff;
  display: flex; align-items: center; justify-content: center;
  font-size: 13px; font-weight: 700;
  flex-shrink: 0;
}
.user-name {
  flex: 1;
  font-size: 13px;
  color: var(--text-primary);
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.btn-logout {
  background: none; border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 5px;
  border-radius: var(--radius-xs);
  transition: all 0.15s ease;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.btn-logout:hover {
  color: var(--pink);
  background: var(--pink-soft);
}

/* ---- 主区域 ---- */
.main-area {
  flex: 1;
  display: flex; flex-direction: column;
  overflow: hidden;
  background: var(--bg-deep);
  position: relative;
}

/* ---- 响应式 ---- */
@media (max-width: 1024px) {
  .sidebar {
    width: 64px;
  }
  .brand-text,
  .nav-item__label,
  .sidebar__mode-label,
  .user-name,
  .btn-logout { display: none; }
  .sidebar__brand { padding: 16px 12px 14px; justify-content: center; }
  .brand-icon { width: 32px; height: 32px; }
  .sidebar__nav { padding: 4px 8px; align-items: center; }
  .nav-item { justify-content: center; padding: 10px; }
  .nav-item--active::before { left: -4px; }
  .sidebar__mode { justify-content: center; padding: 10px 8px; }
  .sidebar__user { justify-content: center; padding: 0 8px 12px; }
}

@media (max-width: 768px) {
  #app-layout { flex-direction: column; }
  .sidebar {
    position: fixed; bottom: 0; left: 0; right: 0; top: auto;
    width: 100%; height: 60px;
    flex-direction: row; align-items: center;
    z-index: 100;
    border-right: none;
    border-top: 1px solid var(--border);
    padding: 0;
  }
  .sidebar__brand,
  .sidebar__bottom { display: none; }
  .sidebar__nav {
    flex: 1; flex-direction: row;
    justify-content: space-around;
    padding: 0 6px;
    gap: 0;
  }
  .nav-item {
    flex-direction: column; gap: 3px;
    padding: 6px 12px;
    font-size: 10px;
    border-radius: var(--radius-sm);
  }
  .nav-item svg { width: 22px; height: 22px; }
  .nav-item__label { display: block; }
  .nav-item--active::before { display: none; }

  .main-area { padding-bottom: 64px; }
}
</style>

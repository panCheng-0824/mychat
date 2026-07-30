/**
 * Vue Router - 含认证守卫
 */
import { createRouter, createWebHistory } from 'vue-router';

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'Login', component: () => import('../views/LoginView.vue') },
    { path: '/register', name: 'Register', component: () => import('../views/RegisterView.vue') },
    {
      path: '/chat',
      name: 'Chat',
      component: () => import('../views/ChatView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/agents',
      name: 'Agents',
      component: () => import('../views/AgentManagerView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/my',
      name: 'MyPersona',
      component: () => import('../views/MyPersonaView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/models',
      name: 'Models',
      component: () => import('../views/ModelConfigView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/groups/create',
      name: 'GroupCreate',
      component: () => import('../views/GroupCreateView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/memory',
      name: 'Memory',
      component: () => import('../views/MemoryView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/scrapling',
      name: 'Scrapling',
      component: () => import('../views/ScraplingView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/voice',
      name: 'Voice',
      component: () => import('../views/RealtimeVoiceView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/music',
      name: 'Music',
      component: () => import('../views/MusicView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/digital-humans',
      name: 'DigitalHumans',
      component: () => import('../views/DigitalHumanManagerView.vue'),
      meta: { requiresAuth: true },
    },
    { path: '/', redirect: '/chat' },
  ],
});

/** 全局导航守卫：未登录重定向到登录页 */
router.beforeEach((to, _from, next) => {
  // Pinia 需要在 app.use(pinia) 之后才能使用，这里用 localStorage 直接判断
  const token = localStorage.getItem('auth_token');
  if (to.meta.requiresAuth && !token) {
    next('/login');
  } else if ((to.path === '/login' || to.path === '/register') && token) {
    next('/chat');
  } else {
    next();
  }
});

export default router;

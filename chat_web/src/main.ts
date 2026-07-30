/**
 * 潼潼的工作室 - Vue 应用入口
 * L3 沉浸体验 — GSAP + Lenis 平滑滚动
 */
import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import Lenis from 'lenis';
import router from './router';
import App from './App.vue';
import './style.css';
import './assets/animations.css';
import './assets/app-shell.css';
import './assets/card-grid.css';

// GSAP 插件注册
gsap.registerPlugin(ScrollTrigger);

// Lenis 平滑滚动（移动端自动降级）
if (typeof window !== 'undefined' && window.innerWidth >= 768) {
  const lenis = new Lenis({
    duration: 1.2,
    easing: (t: number) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
    smoothWheel: true,
  });

  function raf(time: number) {
    lenis.raf(time);
    requestAnimationFrame(raf);
  }
  requestAnimationFrame(raf);

  // 暴露 lenis 供页面级 ScrollTrigger 使用
  (window as any).__lenis = lenis;
}

const app = createApp(App);

/** 全局 Pinia 状态管理 */
app.use(createPinia());

/** 全局路由 */
app.use(router);

app.mount('#app');

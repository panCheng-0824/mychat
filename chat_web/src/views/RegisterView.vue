<script setup lang="ts">
import { ref, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '../stores/authStore';
import client from '../api/client';

const router = useRouter();
const auth = useAuthStore();
const username = ref('');
const password = ref('');
const confirm = ref('');
const error = ref('');
const loading = ref(false);
const mounted = ref(false);
onMounted(() => { requestAnimationFrame(() => { mounted.value = true; }); });

async function handleRegister() {
  error.value = '';
  if (password.value !== confirm.value) { error.value = '两次密码不一致'; return; }
  if (password.value.length < 3) { error.value = '密码至少3位'; return; }
  loading.value = true;
  try {
    const res = await client.post('/auth/register', { username: username.value, password: password.value });
    if (res.data.code === 200) {
      auth.setAuth(res.data.data.token, res.data.data.username);
      router.push('/chat');
    } else {
      error.value = res.data.message;
    }
  } catch (e: any) {
    error.value = e?.response?.data?.message || '注册失败';
  } finally { loading.value = false; }
}
</script>

<template>
  <div class="auth-page">
    <!-- 动态氛围 blob 背景 -->
    <div class="auth-bg">
      <div class="auth-bg__blob auth-bg__blob--1"></div>
      <div class="auth-bg__blob auth-bg__blob--2"></div>
      <div class="auth-bg__noise"></div>
    </div>

    <div class="auth-card" :class="{ 'auth-card--in': mounted }">
      <div class="auth-card__icon">
        <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><line x1="20" y1="8" x2="20" y2="14"/><line x1="23" y1="11" x2="17" y2="11"/>
        </svg>
      </div>
      <h1 class="auth-card__title">
        <span v-for="(char, i) in '创建账号'.split('')" :key="i"
              class="auth-card__char"
              :style="{ animationDelay: (0.3 + i * 0.06) + 's' }">{{ char }}</span>
      </h1>
      <p class="auth-card__subtitle">加入潼潼的工作室</p>
      <form @submit.prevent="handleRegister">
        <div class="field"><input v-model="username" placeholder="用户名" required autofocus autocomplete="username" /></div>
        <div class="field"><input v-model="password" type="password" placeholder="密码（至少3位）" required autocomplete="new-password" /></div>
        <div class="field"><input v-model="confirm" type="password" placeholder="确认密码" required autocomplete="new-password" /></div>
        <p v-if="error" class="error">{{ error }}</p>
        <button type="submit" class="btn-submit" :disabled="loading">
          <span v-if="!loading">注册</span>
          <span v-else class="btn-submit__loading"><span class="spinner"></span> 注册中...</span>
        </button>
      </form>
      <p class="switch">已有账号？<router-link to="/login">去登录</router-link></p>
    </div>
  </div>
</template>

<style scoped>
.auth-page {
  display: flex; align-items: center; justify-content: center;
  min-height: 100vh;
  background: var(--bg-deep);
  position: relative;
  overflow: hidden;
}
.auth-bg {
  position: absolute; inset: 0;
  pointer-events: none;
  z-index: 0;
}
.auth-bg__blob {
  position: absolute;
  border-radius: 50%;
  filter: blur(80px);
  opacity: 0.12;
}
.auth-bg__blob--1 {
  width: 500px; height: 500px;
  background: var(--accent);
  top: -150px; right: -100px;
  animation: blobFloat 18s ease-in-out infinite;
}
.auth-bg__blob--2 {
  width: 400px; height: 400px;
  background: var(--accent-secondary);
  bottom: -120px; left: -80px;
  animation: blobFloat 22s ease-in-out infinite reverse;
}
.auth-bg__noise {
  position: absolute; inset: 0;
  background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.04'/%3E%3C/svg%3E");
  background-size: 128px 128px;
}
.auth-card {
  position: relative; z-index: 1;
  width: 400px; max-width: 90vw;
  padding: 44px 36px;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  text-align: center;
  box-shadow: var(--shadow-float), var(--highlight-top);
  opacity: 0;
  transform: translateY(20px);
  transition: opacity 0.6s var(--ease-out), transform 0.6s var(--ease-out);
}
.auth-card--in {
  opacity: 1;
  transform: translateY(0);
}
.auth-card__icon {
  width: 56px; height: 56px;
  margin: 0 auto 20px;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  border-radius: var(--radius-md);
  color: #fff;
  box-shadow: 0 0 24px var(--accent-glow);
}
.auth-card__title {
  font-size: var(--fs-3xl); font-weight: var(--fw-black);
  color: var(--text-primary);
  margin-bottom: 8px;
  letter-spacing: var(--tracking-tight);
  line-height: var(--leading-tight);
  display: flex; justify-content: center; gap: 1px;
}
.auth-card__char {
  display: inline-block;
  opacity: 0;
  animation: charIn 0.4s var(--ease-spring) forwards;
}
@keyframes charIn {
  from { opacity: 0; transform: translateY(10px); }
  to { opacity: 1; transform: translateY(0); }
}
.auth-card__subtitle {
  color: var(--text-muted);
  font-size: 13.5px;
  margin-bottom: 32px;
}
.field { margin-bottom: 14px; }
.field input {
  width: 100%; padding: 12px 16px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 14.5px;
  outline: none;
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.field input::placeholder { color: var(--text-muted); }
.field input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.error { color: var(--error); font-size: 13px; margin-bottom: 12px; }
.btn-submit {
  width: 100%; padding: 12px;
  border: none;
  border-radius: var(--radius-md);
  background: var(--accent);
  color: #fff;
  font-family: var(--font-sans);
  font-size: 15px; font-weight: 600;
  cursor: pointer;
  transition: all 0.2s var(--ease-out);
  box-shadow: 0 0 20px var(--accent-glow);
  display: flex; align-items: center; justify-content: center; gap: 8px;
}
.btn-submit:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 0 28px var(--accent-glow), 0 4px 16px rgba(var(--accent-rgb), 0.3);
}
.btn-submit:active:not(:disabled) {
  transform: translateY(0) scale(0.98);
}
.btn-submit:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-submit__loading { display: flex; align-items: center; gap: 8px; }
.spinner {
  width: 16px; height: 16px;
  border: 2px solid rgba(255,255,255,0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}
.switch { margin-top: 22px; font-size: 13px; color: var(--text-muted); }
.switch a {
  color: var(--accent);
  text-decoration: none;
  font-weight: 600;
  transition: opacity 0.15s ease;
}
.switch a:hover { opacity: 0.8; }
</style>

/**
 * 认证状态管理
 */
import { defineStore } from 'pinia';
import { ref, computed } from 'vue';

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('auth_token') || '');
  const username = ref(localStorage.getItem('auth_username') || '');

  const isLoggedIn = computed(() => !!token.value);

  function setAuth(t: string, name: string) {
    token.value = t;
    username.value = name;
    localStorage.setItem('auth_token', t);
    localStorage.setItem('auth_username', name);
  }

  function logout() {
    token.value = '';
    username.value = '';
    localStorage.removeItem('auth_token');
    localStorage.removeItem('auth_username');
  }

  return { token, username, isLoggedIn, setAuth, logout };
});

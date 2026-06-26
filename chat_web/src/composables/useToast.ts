/**
 * useToast — 轻量全局 Toast 通知
 *
 * 用法：
 *   import { toast } from '../composables/useToast'
 *   toast.success('保存成功')
 *   toast.error('保存失败')
 *
 * 宿主组件 <ToastHost /> 在 App.vue 中挂载一次即可。
 */
import { ref } from 'vue';

export type ToastType = 'success' | 'error' | 'info';

export interface ToastItem {
  id: number;
  type: ToastType;
  message: string;
}

const toasts = ref<ToastItem[]>([]);
let seed = 0;

function push(type: ToastType, message: string, duration = 3000): number {
  const id = ++seed;
  toasts.value.push({ id, type, message });
  if (duration > 0) {
    setTimeout(() => remove(id), duration);
  }
  return id;
}

function remove(id: number): void {
  const i = toasts.value.findIndex((t) => t.id === id);
  if (i !== -1) toasts.value.splice(i, 1);
}

/** 全局单例：在任意脚本中直接调用 */
export const toast = {
  success: (message: string, duration?: number) => push('success', message, duration),
  error: (message: string, duration?: number) => push('error', message, duration),
  info: (message: string, duration?: number) => push('info', message, duration),
};

/** 供宿主组件读取列表 / 手动移除 */
export function useToast() {
  return { toasts, remove };
}

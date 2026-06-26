/**
 * useModal — 弹窗通用交互（Esc 关闭 + 背景滚动锁定）
 *
 * 用法：
 *   const showForm = ref(false)
 *   function closeForm() { showForm.value = false }
 *   useModal(showForm, closeForm)
 *
 * - 弹窗打开时：监听 Esc 关闭，并暂停 Lenis 平滑滚动（避免背景滚动）
 * - 弹窗关闭/组件卸载时：自动清理
 * - 多个弹窗叠加时用引用计数，最后一个关闭才恢复滚动
 */
import { watch, onUnmounted, type Ref } from 'vue';

let lockCount = 0;

function lockScroll(): void {
  lockCount++;
  if (lockCount === 1) {
    (window as any).__lenis?.stop?.();
  }
}

function unlockScroll(): void {
  lockCount = Math.max(0, lockCount - 1);
  if (lockCount === 0) {
    (window as any).__lenis?.start?.();
  }
}

export function useModal(isOpen: Ref<boolean>, onClose: () => void): void {
  let active = false;

  function onKeydown(e: KeyboardEvent): void {
    if (e.key === 'Escape') onClose();
  }

  function activate(): void {
    if (active) return;
    active = true;
    lockScroll();
    window.addEventListener('keydown', onKeydown);
  }

  function deactivate(): void {
    if (!active) return;
    active = false;
    unlockScroll();
    window.removeEventListener('keydown', onKeydown);
  }

  watch(isOpen, (v) => (v ? activate() : deactivate()), { immediate: true });
  onUnmounted(deactivate);
}

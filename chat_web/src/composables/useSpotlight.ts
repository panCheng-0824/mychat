/**
 * SpotlightCard composable — 鼠标跟随聚光灯
 * 在卡片容器上移动鼠标时，::before 伪元素的 radial-gradient 跟随鼠标
 * 使用方式: <div ref="el" class="spotlight-card" @mousemove="onMove" @mouseleave="onLeave">
 */
import { ref } from 'vue'

export function useSpotlight() {
  const el = ref<HTMLElement | null>(null)
  let raf = 0

  function onMove(e: MouseEvent) {
    if (!el.value) return
    cancelAnimationFrame(raf)
    raf = requestAnimationFrame(() => {
      if (!el.value) return
      const rect = el.value.getBoundingClientRect()
      const x = ((e.clientX - rect.left) / rect.width) * 100
      const y = ((e.clientY - rect.top) / rect.height) * 100
      el.value.style.setProperty('--mx', `${x}%`)
      el.value.style.setProperty('--my', `${y}%`)
    })
  }

  function onLeave() {
    if (!el.value) return
    cancelAnimationFrame(raf)
    el.value.style.setProperty('--mx', '50%')
    el.value.style.setProperty('--my', '50%')
  }

  return { el, onMove, onLeave }
}

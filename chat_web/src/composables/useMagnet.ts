/**
 * Magnet composable — 按钮磁吸
 * 鼠标靠近时按钮微移跟随，离开时弹簧回弹
 * 使用方式: <button ref="el" @mousemove="onMove" @mouseleave="onLeave">
 */
import { ref } from 'vue'
import { gsap } from 'gsap'

export function useMagnet(strength = 0.3) {
  const el = ref<HTMLElement | null>(null)

  function onMove(e: MouseEvent) {
    if (!el.value) return
    const rect = el.value.getBoundingClientRect()
    const x = e.clientX - rect.left - rect.width / 2
    const y = e.clientY - rect.top - rect.height / 2
    gsap.to(el.value, {
      x: x * strength,
      y: y * strength,
      duration: 0.3,
      ease: 'power2.out',
      overwrite: 'auto',
    })
  }

  function onLeave() {
    if (!el.value) return
    gsap.to(el.value, {
      x: 0, y: 0,
      duration: 0.5,
      ease: 'elastic.out(1, 0.4)',
      overwrite: 'auto',
    })
  }

  return { el, onMove, onLeave }
}

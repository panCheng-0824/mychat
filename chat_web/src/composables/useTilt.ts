/**
 * TiltedCard composable — 3D 倾斜卡片
 * 鼠标移动时卡片跟随旋转，离开时弹簧回正
 * 使用方式: <div ref="el" @mousemove="onMove" @mouseleave="onLeave">
 */
import { ref } from 'vue'
import { gsap } from 'gsap'

export function useTilt() {
  const el = ref<HTMLElement | null>(null)
  let raf = 0

  function onMove(e: MouseEvent) {
    if (!el.value) return
    cancelAnimationFrame(raf)
    raf = requestAnimationFrame(() => {
      if (!el.value) return
      const rect = el.value.getBoundingClientRect()
      const x = (e.clientX - rect.left) / rect.width - 0.5
      const y = (e.clientY - rect.top) / rect.height - 0.5
      gsap.to(el.value, {
        rotateY: x * 15,
        rotateX: -y * 15,
        duration: 0.3,
        ease: 'power2.out',
        overwrite: 'auto',
      })
    })
  }

  function onLeave() {
    if (!el.value) return
    cancelAnimationFrame(raf)
    gsap.to(el.value, {
      rotateY: 0,
      rotateX: 0,
      duration: 0.6,
      ease: 'elastic.out(1, 0.5)',
      overwrite: 'auto',
    })
  }

  return { el, onMove, onLeave }
}

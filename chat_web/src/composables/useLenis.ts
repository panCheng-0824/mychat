/**
 * Lenis 平滑滚动 composable
 * 初始化/销毁，支持移动端自动降级
 */
import { onMounted, onUnmounted } from 'vue'
import Lenis from 'lenis'

let lenis: Lenis | null = null
let rafId = 0

export function useLenis() {
  onMounted(() => {
    if (window.innerWidth < 768) return // 移动端降级

    lenis = new Lenis({
      duration: 1.2,
      easing: (t: number) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
      smoothWheel: true,
    })

    function raf(time: number) {
      lenis?.raf(time)
      rafId = requestAnimationFrame(raf)
    }
    rafId = requestAnimationFrame(raf)
  })

  onUnmounted(() => {
    cancelAnimationFrame(rafId)
    lenis?.destroy()
    lenis = null
  })
}

export function getLenis() { return lenis }

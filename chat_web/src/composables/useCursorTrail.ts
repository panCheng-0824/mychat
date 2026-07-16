/**
 * useCursorTrail — 鼠标流星拖尾 composable
 *
 * 光标在页面移动时，沿轨迹不断撒出柔和光点；光点随即缩小、淡出、
 * 带轻微惯性漂移，整体形成"流星划过后渐渐隐去的尾迹"效果。
 *
 * 实现要点：
 * - 单个全屏 <canvas> 覆盖层渲染，pointer-events:none，不阻挡任何交互
 * - requestAnimationFrame 驱动粒子生命周期，性能优于大量 DOM 节点
 * - 颜色取自当前主题的 --accent-rgb，主题切换时通过 MutationObserver 实时更新
 * - prefers-reduced-motion / 触摸设备 / 窄屏 自动降级（不启用）
 *
 * 使用方式：在根组件 App.vue 的 setup 中调用一次即可全站生效。
 */
import { onMounted, onUnmounted } from 'vue'

interface TrailParticle {
  x: number
  y: number
  vx: number
  vy: number
  /** 生命值 1 → 0，驱动透明度与缩放 */
  life: number
  /** 基础半径(px) */
  size: number
}

// ============ 手感配置（中等拖尾）============
/** 光标每移动多少像素生成一个粒子，越小尾巴越密 */
const SPAWN_DISTANCE = 6
/** 每帧生命衰减量，约 0.6s 散尽（60fps 下 1/0.028 ≈ 36 帧） */
const LIFE_DECAY = 0.028
/** 粒子数量安全上限，防止极端情况内存膨胀 */
const MAX_PARTICLES = 240
/** 头部光点基础半径 */
const BASE_SIZE = 7
/** 快速移动时单次 move 最多插值的粒子数，保证尾巴连续又不过量 */
const MAX_STEPS_PER_MOVE = 8

export function useCursorTrail() {
  let canvas: HTMLCanvasElement | null = null
  let ctx: CanvasRenderingContext2D | null = null
  let rafId = 0
  let particles: TrailParticle[] = []
  let lastX = 0
  let lastY = 0
  let hasLast = false
  let dpr = 1
  /** 缓存的主题强调色 RGB，默认暗夜紫，避免每帧读取 getComputedStyle */
  let accent = '124, 92, 252'
  let themeObserver: MutationObserver | null = null
  let enabled = false

  /** 从 <html> 读取当前主题强调色并缓存 */
  function readAccent() {
    const v = getComputedStyle(document.documentElement)
      .getPropertyValue('--accent-rgb')
      .trim()
    if (v) accent = v
  }

  /** 适配高清屏与窗口尺寸；用 setTransform 避免 scale 累积 */
  function resize() {
    if (!canvas || !ctx) return
    dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.floor(window.innerWidth * dpr)
    canvas.height = Math.floor(window.innerHeight * dpr)
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  }

  /** 在指定位置生成一个粒子，继承部分光标速度形成拖尾方向 */
  function spawn(x: number, y: number, vx: number, vy: number) {
    particles.push({
      x,
      y,
      vx: vx * 0.12 + (Math.random() - 0.5) * 0.5,
      vy: vy * 0.12 + (Math.random() - 0.5) * 0.5,
      life: 1,
      size: BASE_SIZE * (0.6 + Math.random() * 0.7),
    })
    // 超过上限时丢弃最旧的粒子
    if (particles.length > MAX_PARTICLES) {
      particles.splice(0, particles.length - MAX_PARTICLES)
    }
  }

  /** 光标移动：按距离插值生成粒子，保证快速移动时尾巴依然连续 */
  function onMove(e: MouseEvent) {
    const x = e.clientX
    const y = e.clientY
    if (!hasLast) {
      lastX = x
      lastY = y
      hasLast = true
      return
    }
    const dx = x - lastX
    const dy = y - lastY
    const dist = Math.hypot(dx, dy)
    if (dist < SPAWN_DISTANCE) return
    const steps = Math.min(Math.floor(dist / SPAWN_DISTANCE), MAX_STEPS_PER_MOVE)
    for (let i = 1; i <= steps; i++) {
      const t = i / steps
      spawn(lastX + dx * t, lastY + dy * t, dx, dy)
    }
    lastX = x
    lastY = y
  }

  /** 主渲染循环：更新并绘制所有粒子 */
  function render() {
    rafId = requestAnimationFrame(render)
    if (!ctx) return
    ctx.clearRect(0, 0, window.innerWidth, window.innerHeight)
    // 叠加混合让重叠处更亮，强化"光"的质感
    ctx.globalCompositeOperation = 'lighter'
    for (let i = particles.length - 1; i >= 0; i--) {
      const p = particles[i]
      p.life -= LIFE_DECAY
      if (p.life <= 0) {
        particles.splice(i, 1)
        continue
      }
      // 位移 + 阻尼 + 极轻微下坠，模拟流星余尾的惯性
      p.x += p.vx
      p.y += p.vy
      p.vx *= 0.92
      p.vy *= 0.92
      p.vy += 0.05
      const r = p.size * p.life
      if (r <= 0.2) continue
      const a = p.life
      const grad = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, r)
      grad.addColorStop(0, `rgba(${accent}, ${0.55 * a})`)
      grad.addColorStop(0.4, `rgba(${accent}, ${0.25 * a})`)
      grad.addColorStop(1, `rgba(${accent}, 0)`)
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.globalCompositeOperation = 'source-over'
  }

  /** 启动：满足条件才创建 canvas 并挂监听 */
  function start() {
    // 降级判断：尊重减弱动效偏好，且仅在带精确指针(鼠标)的设备启用
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const fineHover = window.matchMedia('(hover: hover) and (pointer: fine)').matches
    if (reduceMotion || !fineHover || window.innerWidth < 768) return

    canvas = document.createElement('canvas')
    canvas.setAttribute('aria-hidden', 'true')
    canvas.style.cssText = [
      'position:fixed',
      'top:0',
      'left:0',
      'width:100vw',
      'height:100vh',
      'pointer-events:none',
      'z-index:9998',
    ].join(';')
    document.body.appendChild(canvas)
    ctx = canvas.getContext('2d')
    if (!ctx) {
      canvas.remove()
      canvas = null
      return
    }

    enabled = true
    resize()
    readAccent()

    // 监听 <html data-theme> 变化，主题切换后新粒子立即用新强调色
    themeObserver = new MutationObserver(readAccent)
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme'],
    })

    window.addEventListener('mousemove', onMove, { passive: true })
    window.addEventListener('resize', resize)
    rafId = requestAnimationFrame(render)
  }

  /** 停止并彻底清理，避免内存泄漏 */
  function stop() {
    if (!enabled) return
    cancelAnimationFrame(rafId)
    window.removeEventListener('mousemove', onMove)
    window.removeEventListener('resize', resize)
    themeObserver?.disconnect()
    themeObserver = null
    canvas?.remove()
    canvas = null
    ctx = null
    particles = []
    hasLast = false
    enabled = false
  }

  onMounted(start)
  onUnmounted(stop)
}

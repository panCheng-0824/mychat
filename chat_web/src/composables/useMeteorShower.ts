/**
 * useMeteorShower — 登录页背景流星雨
 *
 * 雨势按鼠标移动速度分为 8 档；流星飞行方向跟随鼠标划动方向，
 * 从运动反方向的屏幕边缘生成，形成「跟着鼠标走」的流星雨。
 */
import { type Ref, onMounted, onUnmounted, watch } from 'vue'

interface Meteor {
  x: number
  y: number
  vx: number
  vy: number
  tail: number
  head: number
  alpha: number
}

interface ShowerTier {
  label: string
  spawnChance: number
  burstMax: number
  burstChance: number
  maxMeteors: number
  head: number
  tail: number
  alpha: number
  fallSpeed: number
}

const TIERS: ShowerTier[] = [
  { label: '静息', spawnChance: 0.003, burstMax: 0, burstChance: 0,    maxMeteors: 4,  head: 0.6, tail: 40,  alpha: 0.18, fallSpeed: 4.5 },
  { label: '微雨', spawnChance: 0.008, burstMax: 0, burstChance: 0,    maxMeteors: 8,  head: 0.9, tail: 55,  alpha: 0.28, fallSpeed: 5.5 },
  { label: '细雨', spawnChance: 0.018, burstMax: 1, burstChance: 0.12, maxMeteors: 12, head: 1.2, tail: 70,  alpha: 0.38, fallSpeed: 6.5 },
  { label: '小雨', spawnChance: 0.035, burstMax: 1, burstChance: 0.22, maxMeteors: 18, head: 1.6, tail: 90,  alpha: 0.48, fallSpeed: 7.5 },
  { label: '中雨', spawnChance: 0.06,  burstMax: 2, burstChance: 0.28, maxMeteors: 26, head: 2.1, tail: 110, alpha: 0.58, fallSpeed: 9 },
  { label: '大雨', spawnChance: 0.10,  burstMax: 2, burstChance: 0.35, maxMeteors: 34, head: 2.6, tail: 130, alpha: 0.68, fallSpeed: 10.5 },
  { label: '暴雨', spawnChance: 0.16,  burstMax: 3, burstChance: 0.42, maxMeteors: 44, head: 3.2, tail: 155, alpha: 0.78, fallSpeed: 12 },
  { label: '倾盆', spawnChance: 0.26,  burstMax: 5, burstChance: 0.50, maxMeteors: 58, head: 3.8, tail: 180, alpha: 0.88, fallSpeed: 14 },
]

const SPEED_THRESHOLDS = [0, 0.06, 0.16, 0.32, 0.55, 0.85, 1.25, 1.9]
const SPEED_DECAY = 0.93
/** 静止时默认方向：右下 */
const DEFAULT_DIR_X = Math.cos(Math.PI / 4)
const DEFAULT_DIR_Y = Math.sin(Math.PI / 4)

export function useMeteorShower(containerRef: Ref<HTMLElement | null>) {
  let canvas: HTMLCanvasElement | null = null
  let ctx: CanvasRenderingContext2D | null = null
  let rafId = 0
  let meteors: Meteor[] = []
  let width = 0
  let height = 0
  let dpr = 1
  let accent = '124, 92, 252'
  let secondary = '167, 139, 250'
  let themeObserver: MutationObserver | null = null
  let resizeObserver: ResizeObserver | null = null
  let enabled = false

  let smoothedSpeed = 0
  let currentTier = 1
  /** 平滑后的飞行方向（单位向量） */
  let dirX = DEFAULT_DIR_X
  let dirY = DEFAULT_DIR_Y
  let lastMouseX = 0
  let lastMouseY = 0
  let lastMouseTime = 0
  let hasMouseSample = false

  function readThemeColors() {
    const style = getComputedStyle(document.documentElement)
    const a = style.getPropertyValue('--accent-rgb').trim()
    const s = style.getPropertyValue('--accent-hover-rgb').trim()
    if (a) accent = a
    if (s) secondary = s
  }

  function resize() {
    const el = containerRef.value
    if (!canvas || !ctx || !el) return
    const rect = el.getBoundingClientRect()
    width = rect.width
    height = rect.height
    dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = Math.floor(width * dpr)
    canvas.height = Math.floor(height * dpr)
    canvas.style.width = `${width}px`
    canvas.style.height = `${height}px`
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  }

  function speedToTier(speed: number): number {
    let tier = 1
    for (let i = SPEED_THRESHOLDS.length - 1; i >= 0; i--) {
      if (speed >= SPEED_THRESHOLDS[i]) {
        tier = i + 1
        break
      }
    }
    return tier
  }

  /** 更新平滑飞行方向 */
  function updateDirection(dx: number, dy: number) {
    const dist = Math.hypot(dx, dy)
    if (dist < 1.2) return
    const nx = dx / dist
    const ny = dy / dist
    dirX = dirX * 0.38 + nx * 0.62
    dirY = dirY * 0.38 + ny * 0.62
    const len = Math.hypot(dirX, dirY) || 1
    dirX /= len
    dirY /= len
  }

  /**
   * 从运动反方向边缘生成流星，沿垂直于飞行方向随机散布
   */
  function pickSpawnPoint(level: number): { x: number; y: number } {
    const span = Math.max(width, height)
    const margin = 40 + Math.random() * 50
    const spread = span * (0.75 + level * 0.15)
    const perpX = -dirY
    const perpY = dirX
    const t = (Math.random() - 0.5) * spread

    return {
      x: width / 2 - dirX * (span * 0.55 + margin) + perpX * t,
      y: height / 2 - dirY * (span * 0.55 + margin) + perpY * t,
    }
  }

  function onMouseMove(e: MouseEvent) {
    const el = containerRef.value
    if (!el) return
    const rect = el.getBoundingClientRect()
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    const now = performance.now()

    if (hasMouseSample) {
      const dt = now - lastMouseTime
      if (dt > 0 && dt < 160) {
        const dx = x - lastMouseX
        const dy = y - lastMouseY
        const speed = Math.hypot(dx, dy) / dt
        smoothedSpeed = smoothedSpeed * 0.35 + speed * 0.65
        updateDirection(dx, dy)
        const targetTier = speedToTier(smoothedSpeed)
        if (targetTier > currentTier) currentTier = targetTier
      }
    }

    lastMouseX = x
    lastMouseY = y
    lastMouseTime = now
    hasMouseSample = true
  }

  function spawnMeteor(tier: number) {
    const cfg = TIERS[tier - 1]
    if (meteors.length >= cfg.maxMeteors || width <= 0 || height <= 0) return

    const level = tier / TIERS.length
    const fallSpeed = cfg.fallSpeed + Math.random() * 2.5
    const spread = 0.06 + level * 0.14
    const angle = Math.atan2(dirY, dirX) + (Math.random() - 0.5) * spread
    const vx = Math.cos(angle) * fallSpeed
    const vy = Math.sin(angle) * fallSpeed
    const pos = pickSpawnPoint(level)

    meteors.push({
      x: pos.x,
      y: pos.y,
      vx,
      vy,
      tail: cfg.tail + Math.random() * 35,
      head: cfg.head + Math.random() * 0.7,
      alpha: cfg.alpha + Math.random() * 0.1,
    })
  }

  function spawnByTier(tier: number) {
    const cfg = TIERS[tier - 1]
    if (Math.random() < cfg.spawnChance) spawnMeteor(tier)
    for (let i = 0; i < cfg.burstMax; i++) {
      if (Math.random() < cfg.burstChance) spawnMeteor(tier)
    }
  }

  function drawMeteor(m: Meteor) {
    if (!ctx) return

    const speed = Math.hypot(m.vx, m.vy) || 1
    const tailX = m.x - (m.vx / speed) * m.tail
    const tailY = m.y - (m.vy / speed) * m.tail

    const grad = ctx.createLinearGradient(tailX, tailY, m.x, m.y)
    grad.addColorStop(0, `rgba(${accent}, 0)`)
    grad.addColorStop(0.55, `rgba(${accent}, ${0.35 * m.alpha})`)
    grad.addColorStop(0.85, `rgba(${secondary}, ${0.7 * m.alpha})`)
    grad.addColorStop(1, `rgba(255, 255, 255, ${0.85 * m.alpha})`)

    ctx.strokeStyle = grad
    ctx.lineWidth = m.head
    ctx.lineCap = 'round'
    ctx.beginPath()
    ctx.moveTo(tailX, tailY)
    ctx.lineTo(m.x, m.y)
    ctx.stroke()

    const glow = ctx.createRadialGradient(m.x, m.y, 0, m.x, m.y, m.head * 4)
    glow.addColorStop(0, `rgba(255, 255, 255, ${0.9 * m.alpha})`)
    glow.addColorStop(0.35, `rgba(${secondary}, ${0.5 * m.alpha})`)
    glow.addColorStop(1, `rgba(${accent}, 0)`)
    ctx.fillStyle = glow
    ctx.beginPath()
    ctx.arc(m.x, m.y, m.head * 4, 0, Math.PI * 2)
    ctx.fill()
  }

  function isOffScreen(m: Meteor): boolean {
    const pad = 100
    return m.x < -pad || m.x > width + pad || m.y < -pad || m.y > height + pad
  }

  function render() {
    rafId = requestAnimationFrame(render)
    if (!ctx || width <= 0 || height <= 0) return

    smoothedSpeed *= SPEED_DECAY
    const speedTier = speedToTier(smoothedSpeed)
    if (speedTier < currentTier) {
      currentTier = Math.max(speedTier, currentTier - 1)
    }

    // 静止时方向缓慢回到默认右下
    if (smoothedSpeed < 0.04) {
      dirX = dirX * 0.97 + DEFAULT_DIR_X * 0.03
      dirY = dirY * 0.97 + DEFAULT_DIR_Y * 0.03
      const len = Math.hypot(dirX, dirY) || 1
      dirX /= len
      dirY /= len
    }

    ctx.clearRect(0, 0, width, height)
    spawnByTier(currentTier)

    ctx.globalCompositeOperation = 'lighter'
    for (let i = meteors.length - 1; i >= 0; i--) {
      const m = meteors[i]
      m.x += m.vx
      m.y += m.vy

      if (isOffScreen(m)) {
        meteors.splice(i, 1)
        continue
      }

      drawMeteor(m)
    }
    ctx.globalCompositeOperation = 'source-over'
  }

  function start() {
    const el = containerRef.value
    if (!el) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return

    canvas = document.createElement('canvas')
    canvas.setAttribute('aria-hidden', 'true')
    canvas.className = 'meteor-shower-canvas'
    canvas.style.cssText = [
      'position:absolute',
      'inset:0',
      'pointer-events:none',
      'z-index:0',
    ].join(';')
    el.appendChild(canvas)

    ctx = canvas.getContext('2d')
    if (!ctx) {
      canvas.remove()
      canvas = null
      return
    }

    enabled = true
    readThemeColors()
    resize()

    themeObserver = new MutationObserver(readThemeColors)
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme'],
    })

    resizeObserver = new ResizeObserver(resize)
    resizeObserver.observe(el)

    el.addEventListener('mousemove', onMouseMove, { passive: true })

    rafId = requestAnimationFrame(render)
  }

  function stop() {
    if (!enabled) return
    cancelAnimationFrame(rafId)
    containerRef.value?.removeEventListener('mousemove', onMouseMove)
    themeObserver?.disconnect()
    resizeObserver?.disconnect()
    themeObserver = null
    resizeObserver = null
    canvas?.remove()
    canvas = null
    ctx = null
    meteors = []
    hasMouseSample = false
    smoothedSpeed = 0
    currentTier = 1
    dirX = DEFAULT_DIR_X
    dirY = DEFAULT_DIR_Y
    enabled = false
  }

  onMounted(() => {
    if (containerRef.value) start()
    else watch(containerRef, (el) => { if (el) start() }, { once: true })
  })
  onUnmounted(stop)
}

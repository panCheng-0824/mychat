/**
 * ClickSpark composable — 点击溅射粒子
 * 在点击位置产生粒子爆散效果
 * 使用方式: @click="spark($event)"
 */
import { ref } from 'vue'

interface Particle {
  el: HTMLDivElement
  x: number
  y: number
  vx: number
  vy: number
  life: number
}

export function useClickSpark() {
  const container = ref<HTMLElement | null>(null)
  const particles: Particle[] = []

  function spark(e: MouseEvent) {
    const count = 8
    for (let i = 0; i < count; i++) {
      const div = document.createElement('div')
      div.className = 'click-spark-particle'
      const angle = (Math.PI * 2 * i) / count + Math.random() * 0.5
      const velocity = 30 + Math.random() * 40
      div.style.cssText = `
        position: fixed; pointer-events: none; z-index: 9999;
        width: 4px; height: 4px; border-radius: 50%;
        background: var(--accent);
        left: ${e.clientX}px; top: ${e.clientY}px;
        transform: translate(-50%, -50%);
        opacity: 1;
      `
      document.body.appendChild(div)
      const p: Particle = {
        el: div,
        x: e.clientX, y: e.clientY,
        vx: Math.cos(angle) * velocity,
        vy: Math.sin(angle) * velocity,
        life: 1,
      }
      particles.push(p)
      animateParticle(p)
    }
  }

  function animateParticle(p: Particle) {
    const step = () => {
      p.life -= 0.03
      if (p.life <= 0) {
        p.el.remove()
        const idx = particles.indexOf(p)
        if (idx > -1) particles.splice(idx, 1)
        return
      }
      p.x += p.vx * 0.016
      p.y += p.vy * 0.016
      p.vy += 40 * 0.016 // gravity
      p.el.style.left = `${p.x}px`
      p.el.style.top = `${p.y}px`
      p.el.style.opacity = `${p.life}`
      p.el.style.transform = `translate(-50%, -50%) scale(${p.life})`
      requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  }

  return { spark, container }
}

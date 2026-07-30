# DESIGN.md — 潼潼的工作室 L3 沉浸体验

> 光谱 Spectrum v2 · 色彩即语言，模式即氛围，动效即叙事。
> 版本: L3 沉浸体验 | 更新时间: 2026-06-20

---

## 1. Visual Theme & Atmosphere

**Style**: Dark Tech × Clean Modern（四模式统一骨架，色彩气质各自独立）
**Keywords**: 深邃、通透、流动、沉浸、弹簧、光斑、3D 纵深、玻璃材质、精准留白
**Tone**: 科技但不冰冷，温暖但不嘈杂，每一次交互都有反馈，每一次转场都有叙事
**Feel**: 像一间有生命的数字工作室——光随鼠标流动，卡片随呼吸起伏，模式切换如昼夜交替

**Interaction Tier**: **L3 沉浸体验**
**Dependencies**: GSAP + ScrollTrigger + Lenis（平滑滚动 + pin-scrub 叙事）。CSS transition 作为辅助。
**Mode System**: 保留原有 4 套完整色彩方案（Nocturne/Daylight/Ember/Verdant），CSS 变量驱动零 JS 开销即时切换。

---

## 2. Color Palette & Roles

保留原有四模式色彩系统（见原 DESIGN.md 2.1 节），L3 新增动效专用变量：

```css
/* L3 动效色彩 */
--glow-accent: radial-gradient(circle at var(--mx, 50%) var(--my, 50%), 
  rgba(var(--accent-rgb), 0.15) 0%, transparent 50%);
--glass-strong: rgba(255, 255, 255, 0.12);
--overlay-deep: rgba(0, 0, 0, 0.65);
--particle-color: rgba(var(--accent-rgb), 0.6);
```

**色彩规则**: 所有颜色通过 CSS 变量引用，零硬编码。主题切换 0.4s ease 平滑过渡。

---

## 3. Typography Rules

保留原有字号层级（见原 DESIGN.md 第 3 节）。L3 新增：

- **Hero 标题动效**：SplitText stagger 逐字入场（首屏加载 1.2s 内完成）
- **数字/数据**：CountUp 滚动数字（KPI 展示）
- **流式消息**：TextType 打字机 + 光标闪烁
- **动效字体堆栈**: `'Inter', 'Noto Sans SC', -apple-system, sans-serif`

---

## 4. Component Stylings

保留原有组件样式（Button/Card/Nav/Link/Tag/Input/Modal），L3 新增以下组件：

### 4.10 L3 按钮增强

```css
/* 磁吸按钮 Magnet CTA */
.btn-magnet {
  transition: transform 0.15s cubic-bezier(0.16, 1, 0.3, 1);
}
/* JS: mousemove 时 transform: translate(dx*0.3, dy*0.3) */
/* JS: mouseleave 时 spring back */

/* 点击粒子 ClickSpark */
.click-spark {
  position: fixed; pointer-events: none; z-index: 9999;
}
```

### 4.11 SpotlightCard

```css
.spotlight-card {
  position: relative; overflow: hidden;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 14px;
}
.spotlight-card::before {
  content: '';
  position: absolute; inset: 0;
  background: var(--glow-accent);
  opacity: 0; transition: opacity 0.3s ease;
  pointer-events: none; z-index: 1;
}
.spotlight-card:hover::before { opacity: 1; }
```

### 4.12 TiltedCard

```css
.tilted-card {
  transform-style: preserve-3d;
  perspective: 1000px;
  transition: transform 0.1s ease-out;
}
.tilted-card:hover {
  /* JS 驱动: rotateX(ry*15) rotateY(rx*15) */
}
```

### 4.13 弹窗 Modal L3 增强

```css
.modal-overlay {
  animation: overlay-in 0.3s ease;
  backdrop-filter: blur(12px);
}
.modal {
  animation: modal-spring 0.5s cubic-bezier(0.34, 1.56, 0.64, 1);
  /* 内容子元素 stagger 入场: opacity 0→1, translateY 8px→0, delay 0.05s/stagger */
}
@keyframes modal-spring {
  from { opacity: 0; transform: scale(0.9) translateY(20px); }
  60% { transform: scale(1.02) translateY(-2px); }
  to { opacity: 1; transform: scale(1) translateY(0); }
}
.modal > *:nth-child(1) { animation: modal-item-in 0.4s 0.05s both; }
.modal > *:nth-child(2) { animation: modal-item-in 0.4s 0.1s both; }
.modal > *:nth-child(3) { animation: modal-item-in 0.4s 0.15s both; }
@keyframes modal-item-in {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: translateY(0); }
}
```

### 4.14 消息气泡 L3 增强

```css
/* 消息入场弹簧 */
.msg-bubble {
  animation: msg-spring 0.4s cubic-bezier(0.34, 1.56, 0.64, 1) both;
}
@keyframes msg-spring {
  from { opacity: 0; transform: translateY(12px) scale(0.95); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}

/* AI 流式打字光标 */
.streaming-cursor::after {
  content: '▍';
  animation: blink 0.8s step-end infinite;
  color: var(--accent);
}
@keyframes blink { 50% { opacity: 0; } }

/* 沉默消息淡入 */
.silence-msg {
  animation: silence-in 0.5s ease both;
  opacity: 0.5; font-size: 12px; color: var(--text-muted);
}
@keyframes silence-in {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 0.5; transform: translateY(0); }
}
```

### 4.15 验证抖动

```css
@keyframes shake {
  0%, 100% { transform: translateX(0); }
  20% { transform: translateX(-4px); }
  40% { transform: translateX(4px); }
  60% { transform: translateX(-3px); }
  80% { transform: translateX(3px); }
}
.shake { animation: shake 0.4s ease; }
```

---

## 5. Layout Principles

保留原有布局。L3 新增 Lenis 平滑滚动：

```js
// main.js 初始化
import Lenis from 'lenis'
const lenis = new Lenis({ duration: 1.2, easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)) })
function raf(time) { lenis.raf(time); requestAnimationFrame(raf); }
requestAnimationFrame(raf)
```

---

## 6. Depth & Elevation

保留原有层级（Flat/Surface/Elevated/Modal/Glow）。L3 新增：

| Level | Treatment | Motion |
|-------|-----------|--------|
| Glow | shadow-glow | 鼠标跟随动态偏移 |
| 3D Card | transform-style: preserve-3d | Tilt 随鼠标旋转 |
| Pin Layer | z-index: 10 | ScrollTrigger pin 固定 |

---

## 7. Animation & Interaction — L3 沉浸体验

**Motion Philosophy**: 每 1-2 屏必有一个 signature moment。交互反馈即叙事。弹簧优先于线性，stagger 优先于整体，光学优先于机械。

**Tier**: L3 沉浸体验
**Dependencies**: 
- GSAP 3.12 + ScrollTrigger（pin-scrub + 时间线）
- Lenis 1.x（平滑滚动）
- CSS transition/animation（辅助）
- rAF 节流（pointermove 事件）
- IntersectionObserver（可见性管理）

### 7.1 L3 性能红线

| 规则 | 约束 |
|------|------|
| WebGL 场景 | 全页 ≤ 1 个，IntersectionObserver 不可见时暂停 |
| ScrollTrigger pin | 单页 ≤ 2 处 |
| pointermove 监听 | 必须 rAF 节流 |
| filter: blur() on moving | 禁止。用 opacity+scale 代替 |
| backdrop-filter blur | ≤ 12px，不覆盖大面积滚动区 |
| Custom cursor | 禁用（聊天工具类产品） |
| 移动端降级 | 重背景 → 静态渐变；3D → 2D；cursor 效果仅 `hover: hover` |

### 7.2 6 类签名动效（L3 硬性要求）

| # | 类别 | 落点 | 动效 | 来源 |
|---|------|------|------|------|
| 1 | **Text — Hero H1** | 登录页「潼潼的工作室」| SplitText stagger 逐字入场 (GSAP) | vue-bits SplitText |
| 2 | **Text — Section H2** | 角色管理页 / 模型配置页标题 | ScrollFloat 上浮入场 | vue-bits ScrollFloat |
| 3 | **Text — Body/Label** | AI 流式消息 | TextType 打字机 + 光标闪烁 | vue-bits TextType |
| 4 | **Animation — 元素级** | 发送按钮 / 主按钮 | Magnet 磁吸 + ClickSpark 点击粒子 | vue-bits Magnet + ClickSpark |
| 5 | **Component — 交互构件** | 角色卡片网格 / 模型配置卡片 | SpotlightCard 鼠标聚光灯 + TiltedCard 3D 倾斜 | vue-bits SpotlightCard + TiltedCard |
| 6 | **Background — 氛围层** | 登录/注册页 + 聊天区全局 | Silk 丝绸流动（暗色）+ Aurora 极光（Hero）| vue-bits Silk + Aurora |

**累计 signature moments: 8 个**（6 基础 + 2 scroll-story）

### 7.3 Scroll-Story 模式（L3 硬性要求 ≥ 3/4）

| # | 模式 | 落点 | 实现 |
|---|------|------|------|
| 1 | **Pin-Scrub 场景** | 群聊创建向导 Step 切换 | section pin + 滚动驱动步骤卡片放大/缩小 |
| 2 | **左 Pin / 右 Swap 容器替换** | 角色管理页：左侧「角色列表」固定，右侧切换展示选中角色详情 | ScrollTrigger pin + 右侧容器内容替换 |
| 3 | **汇聚/散开转场** | 首页卡片从散落飞向聚合形成聊天界面 | GSAP stagger + transform 动画 |
| — | **WebGL 签名时刻** | 免（无 WebGL 需求，用 CSS 3D 替代已达到 L3 底线） | — |

### 7.4 入场动画体系

```css
/* 页面淡入 */
@keyframes page-enter {
  from { opacity: 0; transform: translateY(12px); }
  to { opacity: 1; transform: translateY(0); }
}
.page-enter { animation: page-enter 0.4s cubic-bezier(0.16, 1, 0.3, 1) both; }

/* 卡片 stagger */
.card-stagger { opacity: 0; transform: translateY(20px); }
.card-stagger.visible { 
  animation: card-up 0.5s cubic-bezier(0.16, 1, 0.3, 1) forwards;
}
.card-stagger:nth-child(1) { animation-delay: 0s; }
.card-stagger:nth-child(2) { animation-delay: 0.06s; }
.card-stagger:nth-child(3) { animation-delay: 0.12s; }
/* ... */

/* 群列表项 */
.group-item {
  transition: background 0.15s ease, transform 0.15s ease;
}
.group-item:hover { transform: translateX(4px); }
.group-item--active {
  transform: translateX(0);
  transition: background 0.15s ease;
}
```

### 7.5 弹窗动画体系

```css
/* 弹窗内容子元素 stagger */
.modal__header { opacity: 0; animation: modal-item-in 0.4s 0.05s both; }
.modal form > *:nth-child(1) { opacity: 0; animation: modal-item-in 0.4s 0.1s both; }
.modal form > *:nth-child(2) { opacity: 0; animation: modal-item-in 0.4s 0.15s both; }
.modal form > *:nth-child(3) { opacity: 0; animation: modal-item-in 0.4s 0.2s both; }
.modal .modal-actions { opacity: 0; animation: modal-item-in 0.4s 0.3s both; }
```

### 7.6 消息气泡入场

```css
/* Vue Transition 用 */
.msg-enter-active { animation: msg-spring 0.4s cubic-bezier(0.34, 1.56, 0.64, 1); }
.msg-leave-active { animation: msg-out 0.2s ease; }

@keyframes msg-out {
  to { opacity: 0; transform: translateY(-4px) scale(0.97); }
}
```

### 7.7 流式打字光标

```css
/* StreamMessage 组件 */
.streaming-text::after {
  content: '▍';
  display: inline-block;
  animation: cursor-blink 0.7s step-end infinite;
  color: var(--accent);
  font-weight: 400;
  margin-left: 1px;
}
@keyframes cursor-blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

/* AI 头像呼吸 */
.streaming-avatar {
  animation: avatar-pulse 1.5s ease-in-out infinite;
}
@keyframes avatar-pulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(var(--accent-rgb), 0.4); }
  50% { box-shadow: 0 0 0 6px rgba(var(--accent-rgb), 0); }
}
```

### 7.8 骨架屏加载

```css
.skeleton {
  background: linear-gradient(
    90deg,
    var(--bg-elevated) 25%,
    var(--bg-surface) 50%,
    var(--bg-elevated) 75%
  );
  background-size: 200% 100%;
  animation: shimmer 1.5s ease-in-out infinite;
  border-radius: var(--radius-sm);
}
@keyframes shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
```

### 7.9 Reduced Motion

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
  .reveal, .card-stagger, .msg-enter-active { 
    opacity: 1 !important; transform: none !important; 
  }
  /* 关闭 Lenis */
  html { scroll-behavior: auto !important; }
}
```

### 7.10 L3 全局 JS 框架

```js
// main.js — L3 动效初始化
import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import Lenis from 'lenis'

gsap.registerPlugin(ScrollTrigger)

// Lenis 平滑滚动
const lenis = new Lenis({
  duration: 1.2,
  easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
  smoothWheel: true,
})

// rAF 循环
function raf(time) {
  lenis.raf(time)
  requestAnimationFrame(raf)
}
requestAnimationFrame(raf)

// 移动端自动降级
if (window.innerWidth < 768) {
  lenis.destroy()
}
```

---

## 8. Do's and Don'ts

### Do
- ✅ 所有颜色用 CSS 变量引用，零硬编码
- ✅ 每个可交互元素必须有 hover + focus-visible + active 三态
- ✅ 弹窗打开/关闭有弹性动画（spring easing）
- ✅ 消息气泡有入场弹簧动效
- ✅ AI 流式输出有打字光标 + 头像呼吸
- ✅ 沉默消息有淡入动效
- ✅ 按钮 hover 有磁吸 + 点击有粒子反馈
- ✅ 卡片 hover 有 SpotlightCard 光效 + 3D tilt
- ✅ 模式切换 0.4s ease 过渡
- ✅ 加载状态用骨架屏 shimmer，不用纯 spinner
- ✅ 表单验证失败有 shake 抖动
- ✅ 群列表项 hover 有微平移
- ✅ 使用语义化变量名
- ✅ 中文正文 14.5px + 行高 1.7 + 字距 0.02em
- ✅ 每 1-2 屏至少一个 signature moment
- ✅ `prefers-reduced-motion` 完整降级
- ✅ 移动端自动降级 Lenis + 重效果

### Don't
- ❌ 禁止硬编码 hex/rgb 颜色
- ❌ 禁止单调滑动超过三屏
- ❌ 禁止 backdrop-filter blur > 12px（L3 更严格）
- ❌ 禁止 filter: blur() 用于动效元素
- ❌ 禁止自定义全局光标（聊天工具类禁用）
- ❌ 禁止 WebGL 场景（性能考量，用 CSS 3D 替代）
- ❌ 禁止 pointermove 不加 rAF 节流
- ❌ 禁止单页超过 10 个 signature moment（会躁）
- ❌ 禁止忽视 focus-visible
- ❌ 禁止字体大小 < 12px
- ❌ 禁止在正文使用 text-shadow
- ❌ 禁止 emoji 作为 UI 图标
- ❌ 禁止 Lenis 在移动端启用
- ❌ 禁止 ScrollTrigger pin > 2 处
- ❌ 禁止不提供 reduced-motion 降级

---

## 9. Responsive Behavior

保留原有三断点（Desktop >1024 / Tablet 768-1024 / Mobile <768）。

L3 新增移动端降级规则：

| 桌面端效果 | 移动端降级 |
|-----------|-----------|
| Lenis 平滑滚动 | 原生滚动 |
| SpotlightCard 光斑 | 静态卡片 + border hover |
| TiltedCard 3D 倾斜 | 静态卡片 + scale hover |
| ClickSpark 粒子 | 无点击特效 |
| Silk 背景 | 静态渐变 |
| Magnet 磁吸 | 标准 hover scale |
| 弹窗 spring 入场 | 简化 fade + scale(0.97→1) |
| cursor 效果 | 仅 `@media (hover: hover)` 启用 |

---

> 光谱 Spectrum v2 · L3 沉浸体验。每次交互都有回应，每次转场都有叙事。
> Motion effects derived from vue-bits by DavidHDev (MIT).

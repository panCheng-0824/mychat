import { nextTick } from 'vue';

/**
 * 为 `.card-stagger` 元素补加 `.visible`，触发入场动画。
 *
 * 背景：`.card-stagger` 默认 `opacity: 0`，只有加上 `.visible` 才会淡入。
 * 若仅在 onMounted 应用一次，则列表数据更新（新增/重新加载）后渲染出的新卡片
 * 不会获得 `.visible`，会一直保持透明，直到刷新页面 —— 表现为"保存后需刷新才可见"。
 *
 * 因此每次数据加载后都应调用本函数。使用 `:not(.visible)` 仅处理新卡片，
 * 已可见的卡片不会重复播放动画。
 *
 * @param selector 目标选择器，默认 `.card-stagger`
 * @param step     相邻卡片入场间隔（毫秒）
 */
export function applyStagger(selector = '.card-stagger', step = 50): void {
  nextTick(() => {
    requestAnimationFrame(() => {
      const els = document.querySelectorAll(`${selector}:not(.visible)`);
      els.forEach((el, i) => setTimeout(() => el.classList.add('visible'), i * step));
    });
  });
}

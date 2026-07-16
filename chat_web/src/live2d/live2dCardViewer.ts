/**
 * 单张角色卡片内的 Live2D 数字人渲染器
 */
import { LAppPal } from './sdk/lapppal';
import { LAppSubdelegate } from './sdk/lappsubdelegate';
import { acquireCubismFramework, releaseCubismFramework, isCubismCoreReady } from './live2dRuntime';

export class Live2DCardViewer {
  private subdelegate: LAppSubdelegate | null = null;
  private rafId = 0;
  private running = false;
  private canvas: HTMLCanvasElement | null = null;
  private immersive = false;

  private onPointerDown = (e: PointerEvent) => {
    this.subdelegate?.onPointBegan(e.clientX, e.clientY);
  };

  private onPointerMove = (e: PointerEvent) => {
    this.subdelegate?.onPointMoved(e.clientX, e.clientY);
  };

  private onPointerUp = (e: PointerEvent) => {
    this.subdelegate?.onPointEnded(e.clientX, e.clientY);
  };

  /** 初始化并加载模型；Core 未加载时返回 false */
  mount(canvas: HTMLCanvasElement, modelName: string, options?: { immersive?: boolean }): boolean {
    if (!isCubismCoreReady()) {
      console.warn('[Live2D] live2dcubismcore.js 未加载');
      return false;
    }

    this.immersive = options?.immersive ?? false;
    acquireCubismFramework();
    this.canvas = canvas;
    this.subdelegate = new LAppSubdelegate();

    if (!this.subdelegate.initialize(canvas, this.immersive)) {
      this.destroy();
      return false;
    }

    this.subdelegate.getLive2DManager().loadModelByName(modelName);
    canvas.addEventListener('pointerdown', this.onPointerDown, { passive: true });
    canvas.addEventListener('pointermove', this.onPointerMove, { passive: true });
    canvas.addEventListener('pointerup', this.onPointerUp, { passive: true });
    canvas.addEventListener('pointercancel', this.onPointerUp, { passive: true });
    return true;
  }

  start(): void {
    if (this.running || !this.subdelegate) return;
    this.running = true;
    const loop = () => {
      if (!this.running || !this.subdelegate) return;
      LAppPal.updateTime();
      this.subdelegate.update();
      this.rafId = requestAnimationFrame(loop);
    };
    this.rafId = requestAnimationFrame(loop);
  }

  stop(): void {
    this.running = false;
    cancelAnimationFrame(this.rafId);
  }

  destroy(): void {
    this.stop();
    if (this.canvas) {
      this.canvas.removeEventListener('pointerdown', this.onPointerDown);
      this.canvas.removeEventListener('pointermove', this.onPointerMove);
      this.canvas.removeEventListener('pointerup', this.onPointerUp);
      this.canvas.removeEventListener('pointercancel', this.onPointerUp);
    }
    this.subdelegate?.release();
    this.subdelegate = null;
    this.canvas = null;
    releaseCubismFramework();
  }

  /** 切换 Cubism 模型（不重建 WebGL 上下文） */
  reloadModel(modelName: string): boolean {
    if (!this.subdelegate) return false;
    this.subdelegate.getLive2DManager().loadModelByName(modelName);
    return true;
  }

  /** 切换沉浸式布局（铺满舞台） */
  setImmersive(immersive: boolean): void {
    if (this.immersive === immersive) return;
    this.immersive = immersive;
    this.subdelegate?.setImmersive(immersive);
    requestAnimationFrame(() => this.subdelegate?.onResize());
  }
}

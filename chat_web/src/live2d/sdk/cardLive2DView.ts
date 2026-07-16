/**
 * 角色舞台卡片专用 Live2D 视图：仅渲染模型，无背景/齿轮 UI。
 */
import { CubismMatrix44 } from '@framework/math/cubismmatrix44';
import { CubismViewMatrix } from '@framework/math/cubismviewmatrix';
import * as LAppDefine from './lappdefine';
import { TouchManager } from './touchmanager';
import type { LAppSubdelegate } from './lappsubdelegate';

export class CardLive2DView {
  private _programId: WebGLProgram | null = null;
  private _touchManager = new TouchManager();
  private _deviceToScreen = new CubismMatrix44();
  private _viewMatrix = new CubismViewMatrix();
  private _subdelegate: LAppSubdelegate | null = null;
  private _immersive = false;

  initialize(subdelegate: LAppSubdelegate, immersive = false): void {
    this._subdelegate = subdelegate;
    this._immersive = immersive;
    const { width, height } = subdelegate.getCanvas();
    const ratio = width / height;
    const left = -ratio;
    const right = ratio;
    const bottom = LAppDefine.ViewLogicalLeft;
    const top = LAppDefine.ViewLogicalRight;

    this._viewMatrix = new CubismViewMatrix();
    this._viewMatrix.setScreenRect(left, right, bottom, top);
    const scale = immersive ? 1.0 : LAppDefine.ViewScale;
    this._viewMatrix.scale(scale, scale);

    this._deviceToScreen.loadIdentity();
    if (width > height) {
      const screenW = Math.abs(right - left);
      this._deviceToScreen.scaleRelative(screenW / width, -screenW / width);
    } else {
      const screenH = Math.abs(top - bottom);
      this._deviceToScreen.scaleRelative(screenH / height, -screenH / height);
    }
    this._deviceToScreen.translateRelative(-width * 0.5, -height * 0.5);

    this._viewMatrix.setMaxScale(LAppDefine.ViewMaxScale);
    this._viewMatrix.setMinScale(LAppDefine.ViewMinScale);
    this._viewMatrix.setMaxScreenRect(
      LAppDefine.ViewLogicalMaxLeft,
      LAppDefine.ViewLogicalMaxRight,
      LAppDefine.ViewLogicalMaxBottom,
      LAppDefine.ViewLogicalMaxTop,
    );
  }

  setImmersive(immersive: boolean): void {
    if (this._immersive === immersive || !this._subdelegate) return;
    this.initialize(this._subdelegate, immersive);
  }

  isImmersive(): boolean {
    return this._immersive;
  }

  initializeSprite(): void {
    if (!this._subdelegate) return;
    if (!this._programId) {
      this._programId = this._subdelegate.createShader();
    }
  }

  release(): void {
    if (this._subdelegate && this._programId) {
      this._subdelegate.getGlManager().getGl().deleteProgram(this._programId);
    }
    this._programId = null;
    this._subdelegate = null;
  }

  render(): void {
    if (!this._subdelegate || !this._programId) return;
    const gl = this._subdelegate.getGlManager().getGl();
    gl.useProgram(this._programId);
    gl.flush();

    const manager = this._subdelegate.getLive2DManager();
    manager.setViewMatrix(this._viewMatrix);
    manager.onUpdate();
  }

  onTouchesBegan(pointX: number, pointY: number): void {
    this._touchManager.touchesBegan(
      pointX * window.devicePixelRatio,
      pointY * window.devicePixelRatio,
    );
  }

  onTouchesMoved(pointX: number, pointY: number): void {
    if (!this._subdelegate) return;
    const posX = pointX * window.devicePixelRatio;
    const posY = pointY * window.devicePixelRatio;
    const manager = this._subdelegate.getLive2DManager();
    const viewX = this.transformViewX(this._touchManager.getX());
    const viewY = this.transformViewY(this._touchManager.getY());
    this._touchManager.touchesMoved(posX, posY);
    manager.onDrag(viewX, viewY);
  }

  onTouchesEnded(pointX: number, pointY: number): void {
    if (!this._subdelegate) return;
    const posX = pointX * window.devicePixelRatio;
    const posY = pointY * window.devicePixelRatio;
    const manager = this._subdelegate.getLive2DManager();
    manager.onDrag(0, 0);
    manager.onTap(this.transformViewX(posX), this.transformViewY(posY));
  }

  transformViewX(deviceX: number): number {
    return this._viewMatrix.invertTransformX(this._deviceToScreen.transformX(deviceX));
  }

  transformViewY(deviceY: number): number {
    return this._viewMatrix.invertTransformY(this._deviceToScreen.transformY(deviceY));
  }
}

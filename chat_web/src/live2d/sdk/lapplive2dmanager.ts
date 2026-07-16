/**
 * Cubism 模型管理（角色舞台卡片专用）
 */
import { CubismMatrix44 } from '@framework/math/cubismmatrix44';
import type { ACubismMotion } from '@framework/motion/acubismmotion';
import { CubismWebGLOffscreenManager } from '@framework/rendering/cubismoffscreenmanager';
import * as LAppDefine from './lappdefine';
import { LAppModel } from './lappmodel';
import { LAppPal } from './lapppal';
import type { LAppSubdelegate } from './lappsubdelegate';

export class LAppLive2DManager {
  private _subdelegate: LAppSubdelegate | null = null;
  private _viewMatrix = new CubismMatrix44();
  private _models: LAppModel[] = [];
  private _immersive = false;
  private _fitKey = '';

  private releaseAllModel(): void {
    this._models.length = 0;
  }

  setOffscreenSize(width: number, height: number): void {
    for (const model of this._models) {
      model?.setRenderTargetSize(width, height);
    }
  }

  onDrag(x: number, y: number): void {
    this._models[0]?.setDragging(x, y);
  }

  onTap(x: number, y: number): void {
    const model = this._models[0];
    if (!model) return;

    if (model.hitTest(LAppDefine.HitAreaNameHead, x, y)) {
      model.setRandomExpression();
    } else if (model.hitTest(LAppDefine.HitAreaNameBody, x, y)) {
      model.startRandomMotion(
        LAppDefine.MotionGroupTapBody,
        LAppDefine.PriorityNormal,
        this.finishedMotion,
        this.beganMotion,
      );
    }
  }

  onUpdate(): void {
    const sub = this._subdelegate;
    const model = this._models[0];
    if (!sub || !model) return;

    const gl = sub.getGl();
    CubismWebGLOffscreenManager.getInstance().beginFrameProcess(gl);

    const { width, height } = sub.getCanvas();
    const projection = new CubismMatrix44();

    if (model.getModel()) {
      const fitKey = `${width}x${height}_${this._immersive}`;
      if (fitKey !== this._fitKey) {
        const modelWidth = LAppDefine.computeFitModelWidth(width, height, this._immersive);
        if (model.applyDisplayWidth(modelWidth)) {
          this._fitKey = fitKey;
        }
      }
      if (model.getModel()!.getCanvasWidth() > 1.0 && width < height) {
        projection.scale(1.0, width / height);
      } else {
        projection.scale(height / width, 1.0);
      }
      projection.multiplyByMatrix(this._viewMatrix);
    }

    model.update();
    model.draw(projection);

    CubismWebGLOffscreenManager.getInstance().endFrameProcess(gl);
    CubismWebGLOffscreenManager.getInstance().releaseStaleRenderTextures(gl);
  }

  /** 按模型目录名加载 Live2D 数字人 */
  loadModelByName(modelDir: string): void {
    if (!this._subdelegate) return;
    const modelPath = `${LAppDefine.ResourcesPath}${modelDir}/`;
    const modelJsonName = `${modelDir}.model3.json`;
    this.releaseAllModel();
    this._fitKey = '';
    const instance = new LAppModel();
    instance.setSubdelegate(this._subdelegate);
    instance.loadAssets(modelPath, modelJsonName);
    this._models.push(instance);
  }

  setViewMatrix(m: CubismMatrix44): void {
    for (let i = 0; i < 16; i++) {
      this._viewMatrix.getArray()[i] = m.getArray()[i];
    }
  }

  setImmersive(immersive: boolean): void {
    this._immersive = immersive;
    this._fitKey = '';
  }

  initialize(subdelegate: LAppSubdelegate): void {
    this._subdelegate = subdelegate;
  }

  release(): void {
    this.releaseAllModel();
    this._subdelegate = null;
  }

  beganMotion = (_self: ACubismMotion): void => {};
  finishedMotion = (_self: ACubismMotion): void => {};
}

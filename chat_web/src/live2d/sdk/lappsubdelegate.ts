/**
 * 单卡片 Canvas 的 Live2D 子代理
 */
import * as LAppDefine from './lappdefine';
import { CardLive2DView } from './cardLive2DView';
import { LAppGlManager } from './lappglmanager';
import { LAppLive2DManager } from './lapplive2dmanager';
import { LAppPal } from './lapppal';
import { LAppTextureManager } from './lapptexturemanager';

export class LAppSubdelegate {
  private _canvas: HTMLCanvasElement | null = null;
  private _glManager = new LAppGlManager();
  private _textureManager = new LAppTextureManager();
  private _live2dManager = new LAppLive2DManager();
  private _view = new CardLive2DView();
  private _frameBuffer: WebGLFramebuffer | null = null;
  private _captured = false;
  private _resizeObserver: ResizeObserver | null = null;
  private _needResize = false;
  private _immersive = false;

  release(): void {
    this._resizeObserver?.disconnect();
    this._resizeObserver = null;
    this._live2dManager.release();
    this._view.release();
    this._textureManager.release();
    this._glManager.release();
    this._canvas = null;
  }

  initialize(canvas: HTMLCanvasElement, immersive = false): boolean {
    if (!this._glManager.initialize(canvas)) return false;

    this._canvas = canvas;
    this._immersive = immersive;

    if (LAppDefine.CanvasSize === 'auto') {
      this.resizeCanvas();
    } else {
      canvas.width = LAppDefine.CanvasSize.width;
      canvas.height = LAppDefine.CanvasSize.height;
    }

    this._textureManager.setGlManager(this._glManager);
    const gl = this._glManager.getGl();
    this._frameBuffer = gl.getParameter(gl.FRAMEBUFFER_BINDING);

    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    this._view.initialize(this, this._immersive);
    this._live2dManager.setImmersive(this._immersive);
    this._live2dManager.setOffscreenSize(canvas.width, canvas.height);
    this._view.initializeSprite();
    this._live2dManager.initialize(this);

    this._resizeObserver = new ResizeObserver(() => {
      if (LAppDefine.CanvasSize === 'auto') this._needResize = true;
    });
    this._resizeObserver.observe(canvas);
    return true;
  }

  onResize(): void {
    this.resizeCanvas();
    this._view.initialize(this, this._immersive);
    this._view.initializeSprite();
    this._live2dManager.setOffscreenSize(this._canvas!.width, this._canvas!.height);
  }

  setImmersive(immersive: boolean): void {
    if (this._immersive === immersive) return;
    this._immersive = immersive;
    this._live2dManager.setImmersive(immersive);
    this._view.setImmersive(immersive);
    if (this._canvas) {
      this.onResize();
    }
  }

  update(): void {
    const gl = this._glManager.getGl();
    if (gl.isContextLost()) return;

    if (this._needResize) {
      this.onResize();
      this._needResize = false;
    }

    gl.clearColor(0, 0, 0, 0);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.clearDepth(1.0);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

    this._view.render();
  }

  createShader(): WebGLProgram | null {
    const gl = this._glManager.getGl();
    const vertexShaderId = gl.createShader(gl.VERTEX_SHADER);
    if (!vertexShaderId) return null;

    const vertexShader =
      'precision mediump float;attribute vec3 position;attribute vec2 uv;varying vec2 vuv;void main(void){gl_Position=vec4(position,1.0);vuv=uv;}';
    gl.shaderSource(vertexShaderId, vertexShader);
    gl.compileShader(vertexShaderId);

    const fragmentShaderId = gl.createShader(gl.FRAGMENT_SHADER);
    if (!fragmentShaderId) return null;

    const fragmentShader =
      'precision mediump float;varying vec2 vuv;uniform sampler2D texture;void main(void){gl_FragColor=texture2D(texture,vuv);}';
    gl.shaderSource(fragmentShaderId, fragmentShader);
    gl.compileShader(fragmentShaderId);

    const programId = gl.createProgram()!;
    gl.attachShader(programId, vertexShaderId);
    gl.attachShader(programId, fragmentShaderId);
    gl.deleteShader(vertexShaderId);
    gl.deleteShader(fragmentShaderId);
    gl.linkProgram(programId);
    gl.useProgram(programId);
    return programId;
  }

  getTextureManager() { return this._textureManager; }
  getFrameBuffer() { return this._frameBuffer!; }
  getCanvas() { return this._canvas!; }
  getGlManager() { return this._glManager; }
  getGl() { return this._glManager.getGl(); }
  getLive2DManager() { return this._live2dManager; }

  private resizeCanvas(): void {
    if (!this._canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this._canvas.width = Math.floor(this._canvas.clientWidth * dpr);
    this._canvas.height = Math.floor(this._canvas.clientHeight * dpr);
    const gl = this._glManager.getGl();
    gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);
  }

  onPointBegan(pageX: number, pageY: number): void {
    if (!this._canvas) return;
    this._captured = true;
    const rect = this._canvas.getBoundingClientRect();
    this._view.onTouchesBegan(pageX - rect.left, pageY - rect.top);
  }

  onPointMoved(pageX: number, pageY: number): void {
    if (!this._captured || !this._canvas) return;
    const rect = this._canvas.getBoundingClientRect();
    this._view.onTouchesMoved(pageX - rect.left, pageY - rect.top);
  }

  onPointEnded(pageX: number, pageY: number): void {
    this._captured = false;
    if (!this._canvas) return;
    const rect = this._canvas.getBoundingClientRect();
    this._view.onTouchesEnded(pageX - rect.left, pageY - rect.top);
  }

  onTouchCancel(pageX: number, pageY: number): void {
    this.onPointEnded(pageX, pageY);
  }

  isContextLost(): boolean {
    return this._glManager.getGl().isContextLost();
  }
}

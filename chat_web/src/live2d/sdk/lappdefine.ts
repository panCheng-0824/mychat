/**
 * Live2D 舞台卡片配置（资源路径指向 public/live2d）
 */
import { LogLevel } from '@framework/live2dcubismframework';

export const CanvasSize: { width: number; height: number } | 'auto' = 'auto';

export const ViewScale = 1.35;
export const ViewMaxScale = 2.4;
export const ViewMinScale = 0.9;
export const ViewCardModelWidth = 2.0;
/** 沉浸式模式左右留白比例（相对可视宽度） */
export const ViewImmersiveHorizontalPadding = 0.86;
export const ViewCardHorizontalPadding = 0.92;

export const ViewLogicalLeft = -1.0;
export const ViewLogicalRight = 1.0;
export const ViewLogicalBottom = -1.0;
export const ViewLogicalTop = 1.0;

export const ViewLogicalMaxLeft = -2.0;
export const ViewLogicalMaxRight = 2.0;
export const ViewLogicalMaxBottom = -2.0;
export const ViewLogicalMaxTop = 2.0;

/** Vite 静态资源根路径 */
export const ResourcesPath = '/live2d/Resources/';
export const ShaderPath = '/live2d/Framework/Shaders/WebGL/';

export const ModelDir: string[] = [
  'Haru', 'Hiyori', 'Mark', 'Natori', 'Rice', 'Mao', 'Wanko', 'Ren',
];
export const ModelDirSize = ModelDir.length;

export const MotionGroupIdle = 'Idle';
export const MotionGroupTapBody = 'TapBody';
export const HitAreaNameHead = 'Head';
export const HitAreaNameBody = 'Body';

export const PriorityNone = 0;
export const PriorityIdle = 1;
export const PriorityNormal = 2;
export const PriorityForce = 3;

export const MOCConsistencyValidationEnable = true;
export const MotionConsistencyValidationEnable = true;

export const DebugLogEnable = false;
export const DebugTouchLogEnable = false;
export const CubismLoggingLevel: LogLevel = LogLevel.LogLevel_Warning;

export const RenderTargetWidth = 512;
export const RenderTargetHeight = 512;

/**
 * 按画布宽高计算模型逻辑宽度，保证不超出可视区域。
 * 竖屏时可视 X 范围为 [-ratio, ratio]，宽度上限约为 2 * ratio。
 */
export function computeFitModelWidth(
  canvasW: number,
  canvasH: number,
  immersive: boolean,
): number {
  const ratio = canvasW / canvasH;
  const padding = immersive
    ? ViewImmersiveHorizontalPadding
    : ViewCardHorizontalPadding;
  const maxByViewport = 2.0 * ratio * padding;
  if (!immersive) {
    return Math.min(ViewCardModelWidth, maxByViewport);
  }
  return maxByViewport;
}

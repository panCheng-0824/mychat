/**
 * Cubism Framework 全局生命周期（多卡片共享）
 */
import { CubismFramework, Option, LogLevel } from '@framework/live2dcubismframework';
import { LAppPal } from './sdk/lapppal';

let refCount = 0;
let started = false;

export function acquireCubismFramework(): void {
  if (!started) {
    LAppPal.updateTime();
    const option = new Option();
    option.logFunction = LAppPal.printMessage;
    option.loggingLevel = LogLevel.LogLevel_Warning;
    CubismFramework.startUp(option);
    CubismFramework.initialize();
    started = true;
  }
  refCount += 1;
}

export function releaseCubismFramework(): void {
  refCount -= 1;
  if (refCount <= 0 && started) {
    CubismFramework.dispose();
    started = false;
    refCount = 0;
  }
}

export function isCubismCoreReady(): boolean {
  return typeof Live2DCubismCore !== 'undefined';
}

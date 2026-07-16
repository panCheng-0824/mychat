/**
 * Live2D 数字人配置 — CubismSdkForWeb 示例模型目录
 * 模型资源位于 public/live2d/Resources/{id}/
 */
import { ModelDir } from './sdk/lappdefine';

export interface Live2dModelOption {
  id: string;
  label: string;
  /** 推荐性别，用于未绑定时自动选择 */
  genderHint?: '男' | '女';
}

/** 可选模型列表（与 SDK Samples/Resources 一致） */
export const LIVE2D_MODEL_OPTIONS: Live2dModelOption[] = [
  { id: 'Haru', label: 'Haru', genderHint: '女' },
  { id: 'Hiyori', label: 'Hiyori', genderHint: '女' },
  { id: 'Mark', label: 'Mark', genderHint: '男' },
  { id: 'Natori', label: 'Natori', genderHint: '男' },
  { id: 'Rice', label: 'Rice', genderHint: '女' },
  { id: 'Mao', label: 'Mao', genderHint: '男' },
  { id: 'Wanko', label: 'Wanko' },
  { id: 'Ren', label: 'Ren', genderHint: '男' },
];

/** 未指定模型时，按性别推荐的默认形象 */
export const LIVE2D_GENDER_DEFAULT: Record<string, string> = {
  女: 'Haru',
  男: 'Ren',
  其他: 'Mao',
};

export const LIVE2D_DEFAULT_MODEL = 'Haru';

export function isValidLive2dModel(name: string | null | undefined): name is string {
  if (!name) return false;
  return ModelDir.includes(name);
}

export function live2dModelLabel(id: string): string {
  return LIVE2D_MODEL_OPTIONS.find(m => m.id === id)?.label ?? id;
}

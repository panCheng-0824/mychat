/** 解析角色对应的 Cubism 模型名 */
import type { Agent } from '../types';
import {
  LIVE2D_DEFAULT_MODEL,
  LIVE2D_GENDER_DEFAULT,
  isValidLive2dModel,
} from './live2d.config';
import { ModelDir } from './sdk/lappdefine';

export function modelNameForAgent(agent: Pick<Agent, 'id' | 'live2dModel' | 'gender'>): string {
  if (isValidLive2dModel(agent.live2dModel)) {
    return agent.live2dModel;
  }

  const byGender = agent.gender ? LIVE2D_GENDER_DEFAULT[agent.gender] : undefined;
  if (isValidLive2dModel(byGender)) {
    return byGender;
  }

  const idx = Math.abs(agent.id) % ModelDir.length;
  return ModelDir[idx] ?? LIVE2D_DEFAULT_MODEL;
}

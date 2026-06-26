/**
 * TypeScript 类型定义（角色系统增强版）
 */
export interface Agent {
  id: number;
  name: string;
  systemPrompt: string;
  tags: string[];
  avatar: string;
  nickname: string;
  gender: string;
  birthDate: string;
  hobbies: string[];
  personality: string;
  charType: 'AI' | 'USER';
  modelConfigId?: number | null;
  isDefault?: number;
}

/** LLM 模型配置 */
export interface ModelConfig {
  id: number;
  sessionId?: string;
  name: string;
  provider: 'anthropic' | 'openai';
  model: string;
  baseUrl: string;
  apiKeyMasked?: string;
  hasApiKey?: boolean;
  isDefault?: number;       // FP17: 是否为默认全局模型
  modelType?: string;       // 模型类型：text / embedding / asr / tts
  createdAt?: string;
}

/** 模型连通性测试结果 */
export interface ModelTestResult {
  success: boolean;
  latencyMs: number;
  message: string;
  httpStatus?: number | null;
}

export interface Group {
  groupId: string;
  name: string;
  topic: string;
  scenario: string;
  max_parallel_responders?: number;
  history_message_limit?: number;
}

export interface Message {
  id: number;
  senderType: 'USER' | 'AGENT';
  senderName: string;
  content: string;
  mentionTarget?: string;
  round: number;
  chatMessageId?: string;
  createdAt: string;
}

/** 群内人设面具 */
export interface GroupPersona {
  id: number;
  groupId: string;
  sessionId: string;
  agentId?: number;
  avatar: string;
  nickname: string;
  personality: string;
  isActive: number;
  createdAt: string;
}

export interface SseChunk {
  agent_name: string;
  content: string;
  type: 'chunk' | 'tool_call' | 'tool_result' | 'done' | 'round_end' | 'summary' | 'system_reminder' | 'error' | 'recovered' | 'silence';
  round: number;
  chunk_seq?: number;
  message_id?: string;
  from_seq?: number;
  total_chunks?: number;
  status?: string;
  message?: string;
}

export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}

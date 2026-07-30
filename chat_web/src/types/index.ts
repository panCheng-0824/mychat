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
  asrModelConfigId?: number | null;
  ttsModelConfigId?: number | null;
  /** 角色绑定的 TTS Speaker */
  ttsSpeaker?: string;
  /** Cubism 模型目录名，如 Haru / Mao */
  live2dModel?: string;
  /** 自由对话数字人引擎：live2d / liteavatar */
  avatarEngine?: string;
  /** 绑定的数字人角色卡 ID（liteavatar 时使用） */
  digitalHumanId?: string;
  /** 绑定数字人的 LiteAvatar 资源路径 */
  liteavatarName?: string;
  isDefault?: number;
}

/** 数字人角色卡 */
export interface DigitalHuman {
  id: string;
  code: string;
  name: string;
  description?: string;
  previewUrl?: string;
  preview_url?: string;
  tags?: string;
  engine?: string;
  avatarName?: string;
  avatar_name?: string;
  fps?: number;
  useGpu?: number;
  use_gpu?: number;
  enableFastMode?: number;
  enable_fast_mode?: number;
  liveactPlayThreshold?: number;
  liveact_play_threshold?: number;
  autoDownload?: number;
  auto_download?: number;
  cacheInMemory?: number;
  cache_in_memory?: number;
  online?: number;
  enabled?: number;
  agentId?: number | null;
  agent_id?: number | null;
  resourceStatus?: string;
  resource_status?: string;
  cacheStatus?: string;
  cache_status?: string;
  memoryStatus?: string;
  memory_status?: 'loaded' | 'loading' | 'unloaded' | string;
  memoryLabel?: string;
  memory_label?: string;
  loadedInMemory?: boolean;
  loaded_in_memory?: boolean;
  lastError?: string;
  last_error?: string;
  isOnline?: boolean;
  is_online?: boolean;
  oac_up?: boolean;
  instance_online?: boolean;
  resource_exists?: boolean;
  status_label?: string;
  verified_at?: string;
  createdAt?: string;
  updated_at?: string;
}

/** LLM 模型配置 */
export interface ModelConfig {
  id: number;
  name: string;
  provider: 'anthropic' | 'openai';
  model: string;
  baseUrl: string;
  apiKeyMasked?: string;
  hasApiKey?: boolean;
  isDefault?: number;       // FP17: 是否为默认全局模型
  modelType?: string;       // 模型类型：text / embedding / asr / tts
  /** TTS Speaker 选项（| 或 ｜ 分隔） */
  ttsSpeakerOptions?: string;
  /** TTS 默认 Speaker */
  ttsSpeaker?: string;
  /** TTS 工作模式：clone / preset */
  ttsMode?: string;
  /** TTS 风格指令（preset 模式） */
  ttsInstruct?: string;
  /** TTS 语言（preset 模式） */
  ttsLanguage?: string;
  createdAt?: string;
}

/** TTS 克隆音色（绑定到 TTS 模型配置） */
export interface TtsVoice {
  id: number;
  modelConfigId: number;
  name: string;
  refAudioUrl: string;
  refText: string;
  createdAt?: string;
}

/** 模型连通性测试结果 */
export interface ModelTestResult {
  success: boolean;
  latencyMs: number;
  message: string;
  httpStatus?: number | null;
  outputText?: string | null;
  outputContentType?: string | null;
  outputBase64?: string | null;
}

export interface Group {
  groupId: string;
  name: string;
  topic: string;
  scenario: string;
  /** group | private；优先用本字段判断私聊，不再仅靠 topic */
  chat_type?: string;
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
  /** 本轮联网来源（增强：web_search） */
  sources?: { title: string; url: string }[];
  /** 本轮引用的记忆 ID */
  memoryIds?: string[];
}

/** 群内人设面具 */
export interface GroupPersona {
  id: number;
  groupId: string;
  agentId?: number;
  avatar: string;
  nickname: string;
  personality: string;
  isActive: number;
  createdAt: string;
}

export interface ProcessTraceEvent {
  id: string;
  agent_name: string;
  phase: string;
  level: 'info' | 'warn' | 'error';
  content: string;
  round: number;
  ts: number;
}

export interface SseChunk {
  agent_name: string;
  content: string;
  type: 'chunk' | 'tool_call' | 'tool_result' | 'done' | 'round_end' | 'summary' | 'system_reminder' | 'error' | 'recovered' | 'silence' | 'web_sources' | 'memory_refs' | 'scrape_job' | 'process';
  round: number;
  chunk_seq?: number;
  message_id?: string;
  from_seq?: number;
  total_chunks?: number;
  status?: string;
  message?: string;
  sources?: { title: string; url: string }[];
  memory_ids?: string[];
  accepted?: boolean;
  keyword?: string;
  tool?: string;
  audio_base64?: string;
  sample_rate?: number;
  oac_injected?: boolean;
  playback_fallback?: boolean;
  avatar_drive?: boolean;
  phase?: string;
  level?: 'info' | 'warn' | 'error';
}

export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}

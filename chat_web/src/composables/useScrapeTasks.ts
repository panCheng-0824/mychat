/**
 * 抓取任务 API（持久化在 chat_server 数据库，按登录用户隔离）
 */

import client from '../api/client';
import type { ApiResponse } from '../types';

export type ScrapeTaskTab = 'fetch' | 'select' | 'api';
export type ScrapeTaskMode = 'http' | 'dynamic' | 'stealthy';
export type ScrapeTaskOutput = 'text' | 'markdown' | 'html';
export type ScrapeApiMethod = 'GET' | 'POST';
export type ScrapeApiBodyType = 'none' | 'json' | 'form' | 'raw';

export interface ScrapeTaskAdvanced {
  timeout: number | null;
  max_length: number | null;
  cookies_json: string;
  storage_state_json: string;
  /** AI 格式化使用的 text 模型配置 id，空则使用全局默认 */
  ai_format_model_config_id?: number | null;
  /** AI 格式化额外指令 */
  ai_format_instruction?: string;
}

export interface ScrapeTask {
  id: string;
  name: string;
  tab: ScrapeTaskTab;
  url: string;
  mode: ScrapeTaskMode;
  headless: boolean;
  solve_cloudflare: boolean;
  real_chrome: boolean;
  network_idle: boolean;
  advanced: ScrapeTaskAdvanced;
  output?: ScrapeTaskOutput;
  css_selector?: string;
  multiple?: boolean;
  selectors?: Record<string, string>;
  /** 接口请求：HTTP 方法 */
  api_method?: ScrapeApiMethod;
  /** 接口请求：请求头 JSON 文本 */
  api_headers_json?: string;
  /** 接口请求：query 参数 JSON 文本 */
  api_params_json?: string;
  /** 接口请求：请求体文本 */
  api_body?: string;
  /** 接口请求：请求体类型 */
  api_body_type?: ScrapeApiBodyType;
  login_url?: string;
  source_demo_id?: string;
  /** 是否需要登录 */
  requires_login?: boolean;
  /** 引用的站点登录配置 id */
  login_profile_id?: string | null;
  /** @deprecated 旧版任务内嵌登录态，新任务请用 login_profile_id */
  auth_updated_at?: number | null;
  created_at: number;
  updated_at: number;
}

const LEGACY_STORAGE_KEY = 'scrapling_tasks_v1';

function unwrap<T>(data: ApiResponse<T>): T {
  if (data.code !== 200 || data.data == null) {
    throw new Error(data.message || `请求失败 (${data.code})`);
  }
  return data.data;
}

export function emptyAdvanced(): ScrapeTaskAdvanced {
  return {
    timeout: null,
    max_length: null,
    cookies_json: '',
    storage_state_json: '',
    ai_format_model_config_id: null,
    ai_format_instruction: '',
  };
}

/** API 超时单位为秒；兼容误存毫秒（如 30000 → 30） */
export function normalizeTimeoutSec(value: number | null | undefined): number | null {
  if (value == null || Number.isNaN(value)) return null;
  let sec = Math.round(value);
  if (sec > 120) sec = Math.round(sec / 1000);
  if (sec < 5) return null;
  return Math.min(120, sec);
}

/** max_length：空=服务端默认；≤0=不限制；500~100000=限制字符数 */
export function normalizeMaxLength(value: number | null | undefined): number | null {
  if (value == null || Number.isNaN(value)) return null;
  const len = Math.round(value);
  if (len <= 0) return len;
  return Math.min(100_000, Math.max(500, len));
}

export function isMaxLengthUnlimited(value: number | null | undefined): boolean {
  return value != null && !Number.isNaN(value) && Math.round(value) <= 0;
}

export function normalizeAdvanced(advanced: ScrapeTaskAdvanced): ScrapeTaskAdvanced {
  const modelId = advanced.ai_format_model_config_id;
  return {
    ...advanced,
    timeout: normalizeTimeoutSec(advanced.timeout),
    max_length: normalizeMaxLength(advanced.max_length),
    ai_format_model_config_id:
      modelId == null || Number.isNaN(Number(modelId)) ? null : Number(modelId),
    ai_format_instruction: (advanced.ai_format_instruction || '').trim(),
  };
}

export function createScrapeTaskId() {
  return `task_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

export function formatTaskTime(ts: number) {
  return new Date(ts).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatAuthUpdatedTime(ts: number | null | undefined) {
  if (!ts) return '—';
  return new Date(ts).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function taskHasAuth(task: ScrapeTask) {
  if (task.requires_login && task.login_profile_id) return true;
  return !!task.advanced?.storage_state_json?.trim();
}

export function taskNeedsLoginProfile(task: ScrapeTask) {
  return !!task.requires_login;
}

/** 兼容旧任务：有登录态但未记录 auth_updated_at 时回退到任务更新时间 */
export function resolveAuthUpdatedAt(task: ScrapeTask): number | null {
  if (!taskHasAuth(task)) return null;
  return task.auth_updated_at || task.updated_at || null;
}

function loadLegacyLocalTasks(): ScrapeTask[] {
  try {
    const raw = localStorage.getItem(LEGACY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as ScrapeTask[];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function clearLegacyLocalTasks() {
  localStorage.removeItem(LEGACY_STORAGE_KEY);
  localStorage.removeItem('scrapling_qcc_auth');
  localStorage.removeItem('scrapling_qcc_cookies');
}

export async function fetchScrapeTasks(): Promise<ScrapeTask[]> {
  const { data } = await client.get<ApiResponse<{ tasks: ScrapeTask[] }>>('/scrapling/tasks');
  const payload = unwrap(data);
  let tasks = payload.tasks || [];

  if (!tasks.length) {
    const legacy = loadLegacyLocalTasks();
    for (const task of legacy) {
      const saved = await upsertScrapeTask(task);
      tasks.push(saved);
    }
    if (legacy.length) clearLegacyLocalTasks();
  }

  return tasks.sort((a, b) => (b.updated_at || 0) - (a.updated_at || 0));
}

export async function upsertScrapeTask(task: ScrapeTask): Promise<ScrapeTask> {
  const { data } = await client.post<ApiResponse<{ task: ScrapeTask }>>('/scrapling/tasks/upsert', task);
  return unwrap(data).task;
}

export async function deleteScrapeTaskRemote(taskId: string): Promise<void> {
  const { data } = await client.delete<ApiResponse<{ task_id: string }>>(`/scrapling/tasks/${taskId}`);
  unwrap(data);
}

export async function importScrapeTask(payload: Record<string, unknown>): Promise<ScrapeTask> {
  const { data } = await client.post<ApiResponse<{ task: ScrapeTask }>>('/scrapling/tasks/import', payload);
  return unwrap(data).task;
}

export async function exportScrapeTask(taskId: string): Promise<Record<string, unknown>> {
  const { data } = await client.get<ApiResponse<{ export: Record<string, unknown> }>>(
    `/scrapling/tasks/${taskId}/export`,
  );
  return unwrap(data).export;
}

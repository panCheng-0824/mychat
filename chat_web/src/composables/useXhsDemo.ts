/**
 * 小红书 API 示例（Playwright 登录态 + xhshow 签名 + 官方 Web API）
 */

import client from '../api/client';
import type { ApiResponse } from '../types';
import type { ScrapeLoginProfile } from './useScrapeLoginProfiles';

export interface XhsStatus {
  available?: boolean;
  xhshow_version?: string | null;
  api_host?: string;
  login_url?: string;
}

export interface XhsNote {
  note_id: string;
  type?: string;
  title?: string;
  desc?: string;
  time?: number;
  liked_count?: string;
  collected_count?: string;
  comment_count?: string;
  share_count?: string;
  ip_location?: string;
  user_id?: string;
  nickname?: string;
  avatar?: string;
  image_list?: string[];
  tag_list?: string[];
  note_url?: string;
  xsec_token?: string;
  xsec_source?: string;
  source_keyword?: string;
}

export interface XhsComment {
  comment_id?: string;
  note_id?: string;
  content?: string;
  create_time?: number;
  like_count?: string | number;
  sub_comment_count?: number;
  ip_location?: string;
  user_id?: string;
  nickname?: string;
  avatar?: string;
  parent_comment_id?: string;
  pictures?: string[];
}

function unwrap<T>(data: ApiResponse<T>): T {
  if (data.code !== 200 || data.data == null) {
    throw new Error(data.message || `请求失败 (${data.code})`);
  }
  return data.data;
}

export function parseStorageState(profile: ScrapeLoginProfile): Record<string, unknown> {
  const raw = profile.storage_state_json?.trim();
  if (!raw) {
    throw new Error('所选登录配置没有 storage_state，请先在「登录配置」完成小红书登录');
  }
  try {
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    throw new Error('登录配置 storage_state_json 不是合法 JSON');
  }
}

export function isXhsLoginProfile(profile: ScrapeLoginProfile) {
  const url = (profile.login_url || '').toLowerCase();
  const name = (profile.site_name || '').toLowerCase();
  return url.includes('xiaohongshu') || url.includes('xhs') || name.includes('小红书');
}

export const XHS_LOGIN_URL = 'https://www.xiaohongshu.com/';

export async function fetchXhsStatus(): Promise<XhsStatus> {
  const { data } = await client.get<ApiResponse<XhsStatus>>('/scrapling/xhs/status');
  return unwrap(data);
}

export async function xhsSearchNotes(payload: {
  storage_state: Record<string, unknown>;
  keyword: string;
  page?: number;
  page_size?: number;
  sort?: 'general' | 'popularity_descending' | 'time_descending';
}) {
  const { data } = await client.post<ApiResponse<{
    keyword: string;
    page: number;
    page_size: number;
    has_more: boolean;
    raw_item_count?: number;
    notes: XhsNote[];
    elapsed_ms: number;
  }>>('/scrapling/xhs/search', payload);
  return unwrap(data);
}

export async function xhsFetchNote(payload: {
  storage_state: Record<string, unknown>;
  note_id: string;
  xsec_token: string;
  xsec_source?: string;
}) {
  const { data } = await client.post<ApiResponse<{ note: XhsNote; elapsed_ms: number }>>(
    '/scrapling/xhs/note',
    payload,
  );
  return unwrap(data);
}

export async function xhsFetchComments(payload: {
  storage_state: Record<string, unknown>;
  note_id: string;
  xsec_token: string;
  max_count?: number;
}) {
  const { data } = await client.post<ApiResponse<{
    note_id: string;
    comments: XhsComment[];
    count: number;
    elapsed_ms: number;
  }>>('/scrapling/xhs/comments', payload);
  return unwrap(data);
}

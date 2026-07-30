/**
 * 站点登录配置 API（chat_server 数据库，按用户隔离）
 */

import client from '../api/client';
import type { ApiResponse } from '../types';
import { formatAuthUpdatedTime } from './useScrapeTasks';

export interface ScrapeLoginProfile {
  id: string;
  site_name: string;
  login_url: string;
  storage_state_json: string;
  cookies_json: string;
  auth_updated_at?: number | null;
  refresh_interval_hours: number;
  keep_alive_enabled?: boolean;
  keep_alive_interval_hours?: number;
  probe_url?: string;
  last_probe_at?: number | null;
  last_probe_status?: 'valid' | 'expired' | 'error' | 'stale' | 'unknown' | 'missing' | string | null;
  last_probe_message?: string | null;
  last_probe_url?: string | null;
  auth_status?: 'valid' | 'expired' | 'error' | 'stale' | 'unknown' | 'missing' | string | null;
  created_at: number;
  updated_at: number;
  has_auth?: boolean;
  auth_stale?: boolean;
}

function unwrap<T>(data: ApiResponse<T>): T {
  if (data.code !== 200 || data.data == null) {
    throw new Error(data.message || `请求失败 (${data.code})`);
  }
  return data.data;
}

export function createLoginProfileId() {
  return `login_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}

export function profileHasAuth(profile: ScrapeLoginProfile) {
  return !!profile.storage_state_json?.trim() || profile.has_auth === true;
}

export function isProfileAuthStale(profile: ScrapeLoginProfile) {
  if (profile.auth_status === 'expired') return true;
  if (profile.auth_stale != null) return profile.auth_stale;
  if (!profileHasAuth(profile)) return true;
  const updated = profile.auth_updated_at || 0;
  if (!updated) return true;
  const hours = profile.refresh_interval_hours || 168;
  return Date.now() - updated > hours * 3600 * 1000;
}

export { formatAuthUpdatedTime };

export async function fetchLoginProfiles(): Promise<ScrapeLoginProfile[]> {
  const { data } = await client.get<ApiResponse<{ profiles: ScrapeLoginProfile[] }>>('/scrapling/login-profiles');
  const profiles = unwrap(data).profiles || [];
  return profiles.sort((a, b) => (b.updated_at || 0) - (a.updated_at || 0));
}

export async function upsertLoginProfile(profile: ScrapeLoginProfile): Promise<ScrapeLoginProfile> {
  const { data } = await client.post<ApiResponse<{ profile: ScrapeLoginProfile }>>(
    '/scrapling/login-profiles/upsert',
    profile,
  );
  return unwrap(data).profile;
}

export async function deleteLoginProfileRemote(profileId: string): Promise<void> {
  const { data } = await client.delete<ApiResponse<{ profile_id: string }>>(
    `/scrapling/login-profiles/${profileId}`,
  );
  unwrap(data);
}

export async function importLoginProfile(payload: Record<string, unknown>): Promise<ScrapeLoginProfile> {
  const { data } = await client.post<ApiResponse<{ profile: ScrapeLoginProfile }>>(
    '/scrapling/login-profiles/import',
    payload,
  );
  return unwrap(data).profile;
}

export async function exportLoginProfile(profileId: string): Promise<Record<string, unknown>> {
  const { data } = await client.get<ApiResponse<{ export: Record<string, unknown> }>>(
    `/scrapling/login-profiles/${profileId}/export`,
  );
  return unwrap(data).export;
}

export async function probeLoginProfile(profileId: string): Promise<ScrapeLoginProfile> {
  const { data } = await client.post<ApiResponse<{ profile: ScrapeLoginProfile }>>(
    `/scrapling/login-profiles/${profileId}/probe`,
  );
  return unwrap(data).profile;
}

export function emptyLoginProfileFields(): Omit<ScrapeLoginProfile, 'id' | 'created_at' | 'updated_at'> {
  return {
    site_name: '',
    login_url: '',
    storage_state_json: '',
    cookies_json: '',
    auth_updated_at: null,
    refresh_interval_hours: 168,
    keep_alive_enabled: true,
    keep_alive_interval_hours: 24,
    probe_url: '',
    last_probe_at: null,
    last_probe_status: null,
    last_probe_message: '',
    last_probe_url: '',
    auth_status: 'missing',
  };
}

export function downloadJson(filename: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

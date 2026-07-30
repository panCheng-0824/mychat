/**
 * 用户音乐 API
 */
import client from './client';

export interface UserMusicItem {
  id: number;
  username: string;
  musicName: string;
  artist: string;
  musicUrl: string;
  lyrics: string;
  coverUrl: string;
  sourceUid: string;
  sortOrder: number;
  playMode: string;
  background: boolean;
  createdAt: string;
  updatedAt: string;
}

/** 列出当前用户所有音乐 */
export async function listUserMusic(): Promise<UserMusicItem[]> {
  const { data } = await client.get<{ code: number; data: UserMusicItem[] }>('/user-musics');
  if (data.code !== 200) throw new Error(data.message || '获取音乐列表失败');
  return data.data || [];
}

/** 获取单首音乐 */
export async function getUserMusic(id: number): Promise<UserMusicItem> {
  const { data } = await client.get<{ code: number; data: UserMusicItem }>(`/user-musics/${id}`);
  if (data.code !== 200) throw new Error(data.message || '获取音乐失败');
  return data.data;
}

/** 新增音乐 */
export async function createUserMusic(params: {
  musicName: string;
  artist: string;
  musicUrl: string;
  lyrics: string;
  coverUrl?: string;
  isBackground?: boolean;
  sourceUid?: string;
}): Promise<UserMusicItem> {
  const { data } = await client.post<{ code: number; data: UserMusicItem }>('/user-musics', params);
  if (data.code !== 200) throw new Error(data.message || '添加音乐失败');
  return data.data;
}

/** 更新音乐信息 */
export async function updateUserMusic(id: number, params: {
  musicName?: string;
  artist?: string;
  musicUrl?: string;
  lyrics?: string;
  coverUrl?: string;
  isBackground?: boolean;
}): Promise<UserMusicItem> {
  const { data } = await client.put<{ code: number; data: UserMusicItem }>(`/user-musics/${id}`, params);
  if (data.code !== 200) throw new Error(data.message || '更新音乐失败');
  return data.data;
}

/** 删除音乐 */
export async function deleteUserMusic(id: number): Promise<void> {
  const { data } = await client.delete<{ code: number }>(`/user-musics/${id}`);
  if (data.code !== 200) throw new Error(data.message || '删除音乐失败');
}

/** 拖拽排序 */
export async function reorderMusic(ids: number[]): Promise<void> {
  const { data } = await client.put<{ code: number }>('/user-musics/reorder', { ids });
  if (data.code !== 200) throw new Error(data.message || '排序失败');
}

/** 设置播放模式 */
export async function setPlayMode(playMode: 'list' | 'single' | 'random'): Promise<void> {
  const { data } = await client.put<{ code: number }>('/user-musics/play-mode', { playMode });
  if (data.code !== 200) throw new Error(data.message || '设置播放模式失败');
}

/** 获取播放模式 */
export async function getPlayMode(): Promise<'list' | 'single' | 'random'> {
  const { data } = await client.get<{ code: number; data: { playMode: string } }>('/user-musics/play-mode');
  if (data.code !== 200) throw new Error(data.message || '获取播放模式失败');
  return (data.data?.playMode || 'list') as 'list' | 'single' | 'random';
}

/** 上传音乐文件 */
export async function uploadUserMusic(file: File): Promise<string> {
  const form = new FormData();
  form.append('file', file);
  const { data } = await client.post<{ code: number; message: string; data: { url: string } }>(
    '/upload/user-music',
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  );
  if (data.code !== 200 || !data.data?.url) {
    throw new Error(data.message || '上传失败');
  }
  return data.data.url;
}

/** 上传音乐封面图片 */
export async function uploadMusicCover(file: File): Promise<string> {
  const form = new FormData();
  form.append('file', file);
  const { data } = await client.post<{ code: number; message: string; data: { url: string } }>(
    '/upload/music-cover',
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  );
  if (data.code !== 200 || !data.data?.url) {
    throw new Error(data.message || '上传失败');
  }
  return data.data.url;
}

/** 切换背景音乐标记 */
export async function setBackground(id: number, isBackground: boolean): Promise<void> {
  const { data } = await client.put<{ code: number }>(`/user-musics/${id}/background`, { isBackground });
  if (data.code !== 200) throw new Error(data.message || '设置背景音乐失败');
}

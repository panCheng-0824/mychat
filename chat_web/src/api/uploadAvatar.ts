/**
 * 上传角色/人设头像到 MinIO
 */
import client from './client';

export async function uploadAvatar(file: File): Promise<string> {
  const form = new FormData();
  form.append('file', file);
  const { data } = await client.post<{ code: number; message: string; data: { url: string } }>(
    '/upload/avatar',
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  );
  if (data.code !== 200 || !data.data?.url) {
    throw new Error(data.message || '上传失败');
  }
  return data.data.url;
}

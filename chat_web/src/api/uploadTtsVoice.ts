/**
 * 上传 TTS 克隆参考音频到 MinIO
 */
import client from './client';

export async function uploadTtsVoice(file: File): Promise<string> {
  const form = new FormData();
  form.append('file', file);
  const { data } = await client.post<{ code: number; message: string; data: { url: string } }>(
    '/upload/tts-voice',
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  );
  if (data.code !== 200 || !data.data?.url) {
    throw new Error(data.message || '上传失败');
  }
  return data.data.url;
}

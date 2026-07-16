/** 解析 Speaker 选项字符串，支持半角 | 与全角 ｜ 分隔 */
export function parseSpeakerOptions(raw?: string | null): string[] {
  if (!raw) return [];
  return raw
    .split(/[|｜]/)
    .map(s => s.trim())
    .filter(Boolean);
}

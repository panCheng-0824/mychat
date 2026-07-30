export interface SpeakerOption {
  /** 下拉框显示名（别名），如"甜美女声" */
  label: string;
  /** 实际 Speaker 名，如"Vivian" */
  value: string;
}

/**
 * 解析 Speaker 选项字符串。
 * 
 * 格式：竖线分隔，支持别名=原名 与 纯原名 混用。
 *
 * 示例：
 *   "Vivian|甜美女声=Serena|阳光男声=Ryan"
 *   → [{label:'Vivian',value:'Vivian'}, {label:'甜美女声',value:'Serena'}, ...]
 */
export function parseSpeakerOptions(raw?: string | null): SpeakerOption[] {
  if (!raw) return [];
  return raw
    .split(/[|｜]/)
    .map(s => s.trim())
    .filter(Boolean)
    .map(s => {
      const eq = s.indexOf('=');
      if (eq > 0) {
        return { label: s.substring(0, eq).trim(), value: s.substring(eq + 1).trim() };
      }
      return { label: s, value: s };
    });
}

/** 仅提取实际 Speaker 名（去掉别名前缀），用于后端校验 */
export function parseSpeakerValues(raw?: string | null): string[] {
  return parseSpeakerOptions(raw).map(o => o.value);
}

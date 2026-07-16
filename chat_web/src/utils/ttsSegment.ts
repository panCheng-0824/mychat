/**
 * 前端 TTS 文本分段（与后端 TtsTextSegmenter 规则对齐）
 */
const DEFAULT_MAX_CHARS = 80;
const MIN_CHARS = 8;

export function splitTtsSegments(text: string, maxChars = DEFAULT_MAX_CHARS): string[] {
  const raw = (text || '').trim();
  if (!raw) return [];
  const limit = Math.max(20, maxChars || DEFAULT_MAX_CHARS);

  const pieces = raw
    .split(/(?<=[。！？；!?;\n…])/)
    .map(s => s.trim())
    .filter(Boolean);
  const source = pieces.length ? pieces : [raw];

  const chunks: string[] = [];
  for (const piece of source) {
    if (piece.length <= limit) {
      chunks.push(piece);
      continue;
    }
    const soft = piece
      .split(/(?<=[，、,：:])/)
      .map(s => s.trim())
      .filter(Boolean);
    let buf = '';
    for (const part of soft.length ? soft : [piece]) {
      if (!buf) buf = part;
      else if (buf.length + part.length <= limit) buf += part;
      else {
        chunks.push(...hardCut(buf, limit));
        buf = part;
      }
    }
    if (buf) chunks.push(...hardCut(buf, limit));
  }
  return mergeShort(chunks, limit);
}

function hardCut(text: string, limit: number): string[] {
  if (text.length <= limit) return [text];
  const out: string[] = [];
  for (let i = 0; i < text.length; i += limit) {
    out.push(text.slice(i, i + limit));
  }
  return out;
}

function mergeShort(chunks: string[], limit: number): string[] {
  if (!chunks.length) return [];
  const merged: string[] = [];
  let buf = chunks[0];
  for (let i = 1; i < chunks.length; i++) {
    const nxt = chunks[i];
    if (buf.length < MIN_CHARS && buf.length + nxt.length <= limit) buf += nxt;
    else {
      merged.push(buf);
      buf = nxt;
    }
  }
  merged.push(buf);
  return merged;
}

/** 无需标签闭合的 HTML 元素 */
const VOID_ELEMENTS = new Set([
  'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
  'meta', 'param', 'source', 'track', 'wbr',
]);

/** 将压缩/混乱的 HTML 按标签缩进排版，便于阅读 */
export function prettyPrintHtml(raw: string): string {
  const input = raw.trim();
  if (!input) return '';

  const normalized = input.replace(/>\s+</g, '><');
  const tokens = normalized.split(/(<[^>]+>)/g).filter((t) => t.length > 0);

  const lines: string[] = [];
  let indent = 0;

  for (const token of tokens) {
    if (token.startsWith('<!--')) {
      lines.push(`${'  '.repeat(indent)}${token}`);
      continue;
    }
    if (token.startsWith('</')) {
      indent = Math.max(0, indent - 1);
      lines.push(`${'  '.repeat(indent)}${token}`);
      continue;
    }
    if (token.startsWith('<')) {
      lines.push(`${'  '.repeat(indent)}${token}`);
      const selfClosing = token.endsWith('/>') || /^<![^>]+>$/.test(token);
      if (selfClosing) continue;
      const tagMatch = token.match(/^<([a-zA-Z0-9-]+)/);
      if (!tagMatch) continue;
      const tag = tagMatch[1].toLowerCase();
      if (!VOID_ELEMENTS.has(tag)) indent++;
      continue;
    }
    const text = token.replace(/\s+/g, ' ').trim();
    if (text) lines.push(`${'  '.repeat(indent)}${text}`);
  }

  return lines.join('\n');
}

/** 为 iframe 预览注入基础排版样式 */
export function buildHtmlPreviewSrcdoc(html: string): string {
  const baseStyles = `<style>
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0; padding: 16px 20px;
      font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
      font-size: 14px; line-height: 1.65; color: #1f2937;
      word-break: break-word;
    }
    h1, h2, h3, h4, h5, h6 { margin: 1em 0 0.5em; line-height: 1.3; }
    p { margin: 0.6em 0; }
    ul, ol { margin: 0.6em 0; padding-left: 1.5em; }
    table { border-collapse: collapse; width: 100%; margin: 0.8em 0; font-size: 13px; }
    th, td { border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; vertical-align: top; }
    th { background: #f9fafb; font-weight: 600; }
    img { max-width: 100%; height: auto; }
    a { color: #2563eb; }
    pre, code { font-family: ui-monospace, monospace; font-size: 12px; }
    blockquote { margin: 0.8em 0; padding-left: 12px; border-left: 3px solid #e5e7eb; color: #4b5563; }
  </style>`;

  const trimmed = html.trim();
  if (!trimmed) return baseStyles;

  if (/<head[\s>]/i.test(trimmed)) {
    return trimmed.replace(/<\/head>/i, `${baseStyles}</head>`);
  }
  if (/<html[\s>]/i.test(trimmed)) {
    return trimmed.replace(/<html([^>]*)>/i, `<html$1><head>${baseStyles}</head>`);
  }
  return `<!DOCTYPE html><html><head>${baseStyles}</head><body>${trimmed}</body></html>`;
}

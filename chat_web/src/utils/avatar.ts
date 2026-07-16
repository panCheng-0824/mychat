const GRADIENT_PAIRS: [string, string][] = [
  ['#7c5cfc', '#a78bfa'], ['#ff6b9d', '#f97316'], ['#00d4aa', '#22d3ee'],
  ['#6366f1', '#818cf8'], ['#f472b6', '#fb7185'], ['#10b981', '#34d399'],
  ['#f59e0b', '#fbbf24'], ['#8b5cf6', '#c084fc'],
];

export function avatarGradient(name: string): string {
  const safe = name || '?';
  let hash = 0;
  for (let i = 0; i < safe.length; i++) {
    hash = safe.charCodeAt(i) + ((hash << 5) - hash);
  }
  const [a, b] = GRADIENT_PAIRS[Math.abs(hash) % GRADIENT_PAIRS.length];
  return `linear-gradient(135deg, ${a}, ${b})`;
}

/**
 * 由名字稳定生成「角色专属色相」(0–359)。
 * 用于群聊中区分不同 AI 角色：头像光环、名字、气泡微染都基于此色相，
 * 同一角色任意时刻颜色一致。配合固定的饱和度/亮度，保证四套主题下均可读。
 */
export function roleHue(name: string): number {
  let hash = 0;
  for (let i = 0; i < (name?.length || 0); i++) {
    hash = name.charCodeAt(i) + ((hash << 5) - hash);
  }
  return Math.abs(hash) % 360;
}

export function getAvatarStyle(agent: { avatar?: string } | null | undefined, name?: string): Record<string, string> {
  if (agent?.avatar) {
    return { backgroundImage: `url(${agent.avatar})`, backgroundSize: 'cover' };
  }
  const displayName = name || '?';
  return { background: avatarGradient(displayName) };
}

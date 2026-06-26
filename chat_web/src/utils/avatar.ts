const GRADIENT_PAIRS: [string, string][] = [
  ['#7c5cfc', '#a78bfa'], ['#ff6b9d', '#f97316'], ['#00d4aa', '#22d3ee'],
  ['#6366f1', '#818cf8'], ['#f472b6', '#fb7185'], ['#10b981', '#34d399'],
  ['#f59e0b', '#fbbf24'], ['#8b5cf6', '#c084fc'],
];

export function avatarGradient(name: string): string {
  let hash = 0;
  for (let i = 0; i < name.length; i++) {
    hash = name.charCodeAt(i) + ((hash << 5) - hash);
  }
  const [a, b] = GRADIENT_PAIRS[Math.abs(hash) % GRADIENT_PAIRS.length];
  return `linear-gradient(135deg, ${a}, ${b})`;
}

export function getAvatarStyle(agent: { avatar?: string } | null | undefined, name?: string): Record<string, string> {
  if (agent?.avatar) {
    return { backgroundImage: `url(${agent.avatar})`, backgroundSize: 'cover' };
  }
  const displayName = name || '?';
  return { background: avatarGradient(displayName) };
}

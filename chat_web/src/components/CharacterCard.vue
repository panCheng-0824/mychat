<template>
  <div
    class="char-card"
    :class="{ 'char-card--compact': compact, 'char-card--selected': selected, 'char-card--grid': grid }"
    @click="$emit('click')"
  >
    <div class="char-card__accent" aria-hidden="true" />
    <div class="char-card__avatar">
      <img v-if="avatar" :src="avatar" class="char-card__avatar-img" :alt="displayName" />
      <div v-else class="char-card__avatar-fallback" :style="{ background: avatarGradient(name) }">
        {{ initial }}
      </div>
    </div>
    <div class="char-card__body">
      <div class="char-card__header">
        <span class="char-card__name">{{ displayName }}</span>
        <span v-if="gender" class="char-card__gender">{{ genderLabel }}</span>
        <span v-if="age != null" class="char-card__age">{{ age }}岁</span>
        <slot name="badge" />
      </div>
      <p v-if="subtitle && subtitle !== displayName" class="char-card__subtitle">{{ subtitle }}</p>
      <p v-if="meta" class="char-card__meta">{{ meta }}</p>
      <p v-if="personality && !compact" class="char-card__personality">{{ personality }}</p>
      <div v-if="hasTags" class="char-card__tags">
        <span v-for="t in tags" :key="'t-' + t" class="char-card__tag">{{ t }}</span>
        <span v-for="h in hobbies" :key="'h-' + h" class="char-card__tag char-card__tag--hobby">{{ h }}</span>
      </div>
    </div>
    <div v-if="$slots.actions" class="char-card__actions" @click.stop>
      <slot name="actions" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { avatarGradient } from '../utils/avatar';

const props = defineProps<{
  avatar?: string;
  name: string;
  nickname?: string;
  gender?: string;
  birthDate?: string;
  tags?: string[];
  hobbies?: string[];
  personality?: string;
  compact?: boolean;
  selected?: boolean;
  grid?: boolean;
  subtitle?: string;
  meta?: string;
}>();

defineEmits(['click']);

const displayName = computed(() => props.nickname || props.name);
const initial = computed(() => props.name?.charAt(0) || '?');

const genderLabel = computed(() => {
  const m: Record<string, string> = { '男': '♂', '女': '♀', '其他': '⚧' };
  return m[props.gender || ''] || props.gender || '';
});

const age = computed(() => {
  if (!props.birthDate) return null;
  try {
    const b = new Date(props.birthDate);
    const now = new Date();
    let a = now.getFullYear() - b.getFullYear();
    if (now.getMonth() < b.getMonth() || (now.getMonth() === b.getMonth() && now.getDate() < b.getDate())) a--;
    return a;
  } catch { return null; }
});

const hasTags = computed(() => {
  const t = props.tags?.length || 0;
  const h = !props.compact ? (props.hobbies?.length || 0) : 0;
  return t + h > 0;
});
</script>

<style scoped>
.char-card {
  position: relative;
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 16px 16px 16px 18px;
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  cursor: pointer;
  transition: border-color 0.2s, box-shadow 0.2s, transform 0.2s var(--ease-out);
  overflow: hidden;
}
.char-card:hover {
  border-color: var(--border);
  transform: translateY(-2px);
  box-shadow: var(--shadow-sm);
}
.char-card--selected {
  border-color: rgba(var(--accent-rgb), 0.45);
  background: linear-gradient(135deg, rgba(var(--accent-rgb), 0.08), var(--bg-surface));
  box-shadow: var(--shadow-md), 0 0 0 1px rgba(var(--accent-rgb), 0.12);
}
.char-card--compact {
  padding: 12px 14px 12px 16px;
  gap: 12px;
  min-width: 0;
}
.char-card--compact .char-card__body {
  min-width: 0;
  flex: 1;
}
.char-card--compact .char-card__actions {
  max-width: none;
  flex-shrink: 0;
  flex-wrap: wrap;
  gap: 4px;
}
.char-card--compact .char-card__name,
.char-card--compact .char-card__subtitle,
.char-card--compact .char-card__meta {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.char-card--grid {
  flex-direction: column;
  align-items: stretch;
  height: 100%;
  min-width: 0;
  padding: 16px 14px;
}
.char-card--grid .char-card__accent {
  top: 0;
  bottom: 0;
  width: 3px;
}
.char-card--grid .char-card__avatar {
  width: 64px;
  height: 64px;
  margin: 4px auto 10px;
}
.char-card--grid .char-card__body {
  text-align: center;
  flex: 1;
}
.char-card--grid .char-card__header {
  justify-content: center;
}
.char-card--grid .char-card__tags {
  justify-content: center;
}
.char-card--grid .char-card__actions {
  max-width: none;
  width: 100%;
  justify-content: center;
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--border-light);
}
.char-card__accent {
  position: absolute;
  left: 0;
  top: 12px;
  bottom: 12px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: transparent;
  transition: background 0.2s;
}
.char-card--selected .char-card__accent {
  background: linear-gradient(180deg, var(--accent), var(--accent-secondary));
}
.char-card__avatar {
  flex-shrink: 0;
  width: 56px;
  height: 56px;
  border-radius: var(--radius-full);
  overflow: hidden;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.18);
  border: 2px solid rgba(255, 255, 255, 0.06);
}
.char-card--compact .char-card__avatar {
  width: 44px;
  height: 44px;
}
.char-card__avatar-img { width: 100%; height: 100%; object-fit: cover; }
.char-card__avatar-fallback {
  width: 100%; height: 100%;
  display: flex; align-items: center; justify-content: center;
  color: #fff; font-weight: 700; font-size: 22px;
}
.char-card--compact .char-card__avatar-fallback { font-size: 17px; }
.char-card__body { flex: 1; min-width: 0; padding-top: 2px; }
.char-card__header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 2px;
}
.char-card__name {
  font-weight: 600;
  font-size: 15px;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}
.char-card__gender { font-size: 12px; color: var(--accent); }
.char-card__age { font-size: 11px; color: var(--text-muted); }
.char-card__subtitle {
  margin: 0 0 4px;
  font-size: 12px;
  color: var(--text-muted);
}
.char-card__meta {
  margin: 0 0 6px;
  font-size: 12px;
  color: var(--text-secondary);
  font-family: var(--font-mono);
}
.char-card__personality {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.55;
  margin: 0 0 8px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.char-card__tags { display: flex; flex-wrap: wrap; gap: 5px; }
.char-card__tag {
  font-size: 11px;
  padding: 3px 9px;
  border-radius: var(--radius-full);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 500;
}
.char-card__tag--hobby { background: var(--pink-soft); color: var(--pink); }
.char-card__actions {
  flex-shrink: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  justify-content: flex-end;
  max-width: 200px;
}
@media (max-width: 900px) {
  .char-card { flex-wrap: wrap; }
  .char-card__actions { max-width: none; width: 100%; justify-content: flex-start; padding-left: 70px; }
}
</style>

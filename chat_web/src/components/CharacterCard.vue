<template>
  <!-- 可复用的角色名片组件 -->
  <div class="char-card" :class="{ 'char-card--compact': compact }" @click="$emit('click')">
    <!-- 头像区域 -->
    <div class="char-card__avatar">
      <img v-if="avatar" :src="avatar" class="char-card__avatar-img" />
      <div v-else class="char-card__avatar-fallback" :style="{ background: avatarGradient(name) }">
        {{ initial }}
      </div>
    </div>
    <!-- 信息区域 -->
    <div class="char-card__body">
      <div class="char-card__header">
        <span class="char-card__name">{{ displayName }}</span>
        <span v-if="gender" class="char-card__gender">{{ genderLabel }}</span>
        <span v-if="age" class="char-card__age">{{ age }}岁</span>
      </div>
      <div v-if="tags && tags.length" class="char-card__tags">
        <span v-for="t in tags" :key="t" class="char-card__tag">{{ t }}</span>
      </div>
      <div v-if="personality && !compact" class="char-card__personality">{{ personality }}</div>
      <div v-if="hobbies && hobbies.length && !compact" class="char-card__tags">
        <span v-for="h in hobbies" :key="h" class="char-card__tag char-card__tag--hobby">{{ h }}</span>
      </div>
    </div>
    <!-- 操作插槽 -->
    <div v-if="$slots.actions" class="char-card__actions">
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

// avatarGradient 已从 @/utils/avatar 导入
</script>

<style scoped>
.char-card {
  display: flex; gap: 14px; align-items: center;
  padding: 16px; border-radius: var(--radius-lg);
  background: var(--bg-surface); border: 1px solid var(--border-light);
  cursor: pointer; transition: all 0.2s var(--ease-out);
}
.char-card:hover { border-color: var(--accent); transform: translateY(-2px); box-shadow: var(--shadow-md); }
.char-card--compact { padding: 10px 14px; gap: 10px; border-radius: var(--radius-md); }
.char-card__avatar { flex-shrink: 0; width: 48px; height: 48px; border-radius: var(--radius-full); overflow: hidden; }
.char-card--compact .char-card__avatar { width: 36px; height: 36px; }
.char-card__avatar-img { width: 100%; height: 100%; object-fit: cover; }
.char-card__avatar-fallback {
  width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;
  color: #fff; font-weight: 700; font-size: 18px;
}
.char-card--compact .char-card__avatar-fallback { font-size: 14px; }
.char-card__body { flex: 1; min-width: 0; }
.char-card__header { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
.char-card__name { font-weight: 600; font-size: 15px; color: var(--text-primary); }
.char-card__gender { font-size: 12px; color: var(--accent); }
.char-card__age { font-size: 11px; color: var(--text-muted); }
.char-card__personality { font-size: 13px; color: var(--text-secondary); line-height: 1.5; margin-bottom: 6px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.char-card__tags { display: flex; flex-wrap: wrap; gap: 4px; }
.char-card__tag { font-size: 11px; padding: 2px 8px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); font-weight: 500; }
.char-card__tag--hobby { background: var(--pink-soft); color: var(--pink); }
.char-card__actions { flex-shrink: 0; display: flex; gap: 6px; }
</style>

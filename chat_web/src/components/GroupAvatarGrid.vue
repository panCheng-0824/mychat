<!--
  群聊列表复合头像：1~9 个成员按微信式九宫格排布
-->
<template>
  <div
    class="group-avatar"
    :class="layoutClass"
    :style="{ width: `${size}px`, height: `${size}px` }"
  >
    <template v-if="cells.length">
      <div
        v-for="(member, index) in cells"
        :key="`${member.id}-${index}`"
        class="group-avatar__cell"
      >
        <img v-if="member.avatar" :src="member.avatar" :alt="label(member)" />
        <span
          v-else
          class="group-avatar__letter"
          :style="{ background: avatarGradient(label(member)) }"
        >{{ label(member).charAt(0) }}</span>
      </div>
    </template>
    <span
      v-else
      class="group-avatar__fallback"
      :style="{ background: avatarGradient(fallbackName) }"
    >{{ fallbackName.charAt(0) }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import type { Agent } from '../types';
import { avatarGradient } from '../utils/avatar';

const props = withDefaults(
  defineProps<{
    members: Agent[];
    fallbackName: string;
    size?: number;
    maxCount?: number;
  }>(),
  {
    size: 44,
    maxCount: 9,
  }
);

const cells = computed(() => props.members.slice(0, props.maxCount));

const layoutClass = computed(() => {
  const n = cells.value.length;
  if (n <= 1) return 'group-avatar--n1';
  if (n === 2) return 'group-avatar--n2';
  if (n === 3) return 'group-avatar--n3';
  if (n === 4) return 'group-avatar--n4';
  return 'group-avatar--grid';
});

function label(member: Agent) {
  return member.nickname || member.name || '?';
}
</script>

<style scoped>
.group-avatar {
  flex-shrink: 0;
  border-radius: var(--radius-md);
  overflow: hidden;
  background: var(--bg-elevated);
  box-shadow: var(--shadow-sm);
  box-sizing: border-box;
}

.group-avatar__cell {
  overflow: hidden;
  min-width: 0;
  min-height: 0;
}

.group-avatar__cell img,
.group-avatar__letter,
.group-avatar__fallback {
  width: 100%;
  height: 100%;
  display: block;
  object-fit: cover;
}

.group-avatar__letter,
.group-avatar__fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-weight: 700;
  font-size: 14px;
}

.group-avatar__fallback {
  width: 100%;
  height: 100%;
  font-size: 17px;
}

/* 1 人：铺满 */
.group-avatar--n1 {
  display: block;
}

/* 2 人：左右各半 */
.group-avatar--n2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1px;
}

/* 3 人：上二下一 */
.group-avatar--n3 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 1px;
}

.group-avatar--n3 .group-avatar__cell:nth-child(3) {
  grid-column: 1 / -1;
  width: 50%;
  justify-self: center;
}

/* 4 人：四宫格 */
.group-avatar--n4 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  grid-template-rows: 1fr 1fr;
  gap: 1px;
}

/* 5~9 人：九宫格 */
.group-avatar--grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  grid-template-rows: repeat(3, 1fr);
  gap: 1px;
  padding: 1px;
  box-sizing: border-box;
}

.group-avatar--n2 .group-avatar__letter,
.group-avatar--grid .group-avatar__letter {
  font-size: 10px;
}
</style>

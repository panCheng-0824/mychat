<!--
  @角色选择面板 — 光谱设计系统
  玻璃弹出面板，键盘导航高亮；支持 @all 提及所有人
-->
<template>
  <div v-if="visible" class="mention-panel" @click.stop>
    <div v-if="mentionItems.length > 0" class="mention-panel__list">
      <div
        v-for="(item, index) in mentionItems"
        :key="item.type === 'all' ? 'all' : item.agent.id"
        class="mention-panel__item"
        :class="{ 'mention-panel__item--active': index === selectedIndex, 'mention-panel__item--all': item.type === 'all' }"
        @click="selectItem(item)"
        @mouseenter="selectedIndex = index"
      >
        <span
          class="mention-panel__avatar"
          :class="{ 'mention-panel__avatar--all': item.type === 'all' }"
          :style="item.type === 'all' ? { background: 'linear-gradient(135deg, #6366f1, #8b5cf6)' } : item.agent.avatar ? { backgroundImage: `url(${item.agent.avatar})`, backgroundSize: 'cover' } : { background: avatarGradient(item.agent.name) }"
        >
          <img v-if="item.type !== 'all' && item.agent.avatar" :src="item.agent.avatar" class="mention-panel__avatar-img" />
          <span v-else>{{ item.type === 'all' ? '全' : item.agent.name.charAt(0) }}</span>
        </span>
        <div class="mention-panel__info">
          <span class="mention-panel__name">{{ item.type === 'all' ? '所有人' : item.agent.name }}</span>
          <span class="mention-panel__tags" v-if="item.type === 'all'">
            @all · 群内全部 {{ store.agents.filter(a => a.charType !== 'USER').length }} 个 AI 角色
          </span>
          <span class="mention-panel__tags" v-else-if="agentTags(item.agent).length">
            {{ agentTags(item.agent).slice(0, 3).join(' / ') }}
          </span>
        </div>
        <span class="mention-panel__hint">{{ item.type === 'all' ? '@all' : '@' }}</span>
      </div>
    </div>
    <div v-else-if="loading" class="mention-panel__empty">加载角色中...</div>
    <div v-else class="mention-panel__empty">暂无可用角色（请确认已选中群聊且群内有 AI 角色）</div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import { useChatStore } from '../stores/chatStore';
import type { Agent } from '../types';
import { avatarGradient } from '../utils/avatar';

/** 与 chat_agent router 节点约定：@all / @所有人 触发全员发言 */
const MENTION_ALL = 'all';

type MentionItem =
  | { type: 'all' }
  | { type: 'agent'; agent: Agent };

const props = defineProps<{
  visible: boolean;
  filterText?: string;
  loading?: boolean;
}>();
const emit = defineEmits<{
  (e: 'select', agentName: string): void;
  (e: 'close'): void;
}>();

const store = useChatStore();
const selectedIndex = ref(0);

function agentTags(agent: Agent): string[] {
  if (Array.isArray(agent.tags)) return agent.tags;
  if (typeof agent.tags === 'string' && agent.tags) {
    return (agent.tags as unknown as string).split(/[,，]/).map((t: string) => t.trim()).filter(Boolean);
  }
  return [];
}

const filteredAgents = computed(() => {
  const allAgents = store.agents.filter(a => a.charType !== 'USER');
  const filter = (props.filterText || '').toLowerCase().trim();
  if (!filter) return allAgents;
  return allAgents.filter(
    (agent) =>
      (agent.name || '').toLowerCase().includes(filter) ||
      (agent.nickname || '').toLowerCase().includes(filter) ||
      agentTags(agent).some((tag) => tag.toLowerCase().includes(filter))
  );
});

function matchesAllOption(filter: string): boolean {
  if (!filter) return true;
  const f = filter.toLowerCase();
  return 'all'.startsWith(f) || '所有人'.startsWith(filter);
}

const mentionItems = computed((): MentionItem[] => {
  const filter = (props.filterText || '').trim();
  const items: MentionItem[] = [];
  if (store.agents.filter(a => a.charType !== 'USER').length > 0 && matchesAllOption(filter)) {
    items.push({ type: 'all' });
  }
  for (const agent of filteredAgents.value) {
    items.push({ type: 'agent', agent });
  }
  return items;
});

watch(() => props.visible, (v) => { if (v) selectedIndex.value = 0; });

// avatarGradient 已从 @/utils/avatar 导入

function selectItem(item: MentionItem) {
  emit('select', item.type === 'all' ? MENTION_ALL : item.agent.name);
}

function onKeydown(e: KeyboardEvent) {
  if (!props.visible) return;
  switch (e.key) {
    case 'ArrowDown': e.preventDefault(); selectedIndex.value = Math.min(selectedIndex.value + 1, mentionItems.value.length - 1); break;
    case 'ArrowUp': e.preventDefault(); selectedIndex.value = Math.max(selectedIndex.value - 1, 0); break;
    case 'Enter': e.preventDefault(); if (mentionItems.value[selectedIndex.value]) selectItem(mentionItems.value[selectedIndex.value]); break;
    case 'Escape': e.preventDefault(); emit('close'); break;
  }
}

function handleClickOutside(e: MouseEvent) {
  if (!props.visible) return;
  const el = e.target as HTMLElement;
  if (el.closest('.mention-panel') || el.closest('.chat-input')) return;
  emit('close');
}

onMounted(() => document.addEventListener('click', handleClickOutside, true));
onUnmounted(() => document.removeEventListener('click', handleClickOutside, true));
defineExpose({ onKeydown });
</script>

<style scoped>
.mention-panel {
  position: absolute; bottom: calc(100% + 8px);
  left: 16px; right: 16px; max-height: 240px; overflow-y: auto;
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-lg), 0 0 30px rgba(var(--accent-rgb), 0.06);
  z-index: 100;
  animation: panelUp 0.18s var(--ease-spring);
}
@keyframes panelUp { from { opacity: 0; transform: translateY(6px); } }

.mention-panel__item {
  display: flex; align-items: center; gap: 10px;
  padding: 10px 14px; cursor: pointer;
  transition: background 0.12s ease;
}
.mention-panel__item:hover,
.mention-panel__item--active { background: var(--glass-hover); }
.mention-panel__item--all { border-bottom: 1px solid var(--border-light); }
.mention-panel__avatar--all { font-size: 13px; }

.mention-panel__avatar {
  flex-shrink: 0; width: 32px; height: 32px;
  border-radius: var(--radius-full); overflow: hidden;
  display: flex; align-items: center; justify-content: center;
  font-size: 14px; font-weight: 700; color: #fff;
  box-shadow: 0 2px 6px rgba(0,0,0,0.2);
}
.mention-panel__avatar-img { width: 100%; height: 100%; object-fit: cover; }
.mention-panel__info { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.mention-panel__name { font-size: 14px; font-weight: 600; color: var(--text-primary); }
.mention-panel__tags { font-size: 11px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mention-panel__hint { font-size: 12px; color: var(--text-muted); flex-shrink: 0; }
.mention-panel__empty { padding: 20px; text-align: center; color: var(--text-muted); font-size: 13px; }
</style>

<!--
  消息气泡组件 — MessageBubble.vue
  暗色主题：
  - USER：渐变色气泡右对齐，发光阴影
  - AGENT：深色气泡左对齐，左侧彩色装饰条 + 渐变头像
-->
<template>
  <div
    class="message-bubble"
    :class="{
      'message-bubble--user': msg.senderType === 'USER',
      'message-bubble--agent': msg.senderType === 'AGENT',
    }"
  >
    <!-- Agent 头像：渐变背景 -->
    <div
      v-if="msg.senderType === 'AGENT'"
      class="message-bubble__avatar"
      :style="{ background: avatarGradient(msg.senderName) }"
    >
      {{ msg.senderName.charAt(0) }}
    </div>

    <div class="message-bubble__body">
      <!-- 角色名 -->
      <span v-if="msg.senderType === 'AGENT'" class="message-bubble__name">
        {{ msg.senderName }}
      </span>

      <!-- 消息内容 -->
      <div class="message-bubble__content">
        {{ msg.content }}
      </div>

      <!-- 时间戳 -->
      <div class="message-bubble__time">
        {{ formatTime(msg.createdAt) }}
      </div>

      <!-- FP11：思索按钮 — 查看该轮讨论的 L1 总结 -->
      <div
        v-if="msg.senderType === 'AGENT' && hasSummary"
        class="message-bubble__reflect"
      >
        <button
          class="reflect-btn"
          @click="showSummary = !showSummary"
        >
          💡 思索
        </button>
        <div v-if="showSummary && summary" class="reflect-content">
          <p class="reflect-summary">{{ summary.summary }}</p>
          <ul v-if="summary.key_points.length" class="reflect-points">
            <li v-for="(pt, i) in summary.key_points" :key="i">{{ pt }}</li>
          </ul>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import type { Message } from '../types';
import { useChatStore } from '../stores/chatStore';
import { avatarGradient } from '../utils/avatar';

const props = defineProps<{
  msg: Message;
}>();

const store = useChatStore();
const showSummary = ref(false);

const summary = computed(() => {
  const cid = props.msg.chatMessageId;
  return cid ? store.getSummaryForMessage(cid) : undefined;
});
const hasSummary = computed(() => !!summary.value);

// avatarGradient 已从 @/utils/avatar 导入

/** 格式化时间戳 */
function formatTime(isoStr: string): string {
  try {
    const date = new Date(isoStr);
    if (isNaN(date.getTime())) return '';
    const now = new Date();
    const isToday =
      date.getFullYear() === now.getFullYear() &&
      date.getMonth() === now.getMonth() &&
      date.getDate() === now.getDate();
    const hh = date.getHours().toString().padStart(2, '0');
    const mm = date.getMinutes().toString().padStart(2, '0');
    if (isToday) return `${hh}:${mm}`;
    const month = (date.getMonth() + 1).toString().padStart(2, '0');
    const day = date.getDate().toString().padStart(2, '0');
    return `${month}-${day} ${hh}:${mm}`;
  } catch {
    return '';
  }
}
</script>

<style scoped>
.message-bubble {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 18px;
  max-width: 82%;
  animation: msg-enter 0.3s var(--ease-spring);
}

@keyframes msg-enter {
  from {
    opacity: 0;
    transform: translateY(10px) scale(0.97);
  }
}

/* ---- 对齐 ---- */
.message-bubble--user {
  margin-left: auto;
  flex-direction: row-reverse;
}
.message-bubble--agent {
  margin-right: auto;
}

/* ---- 头像 ---- */
.message-bubble__avatar {
  flex-shrink: 0;
  width: 38px;
  height: 38px;
  border-radius: var(--radius-full);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 700;
  color: #fff;
  user-select: none;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
}

/* ---- 消息主体 ---- */
.message-bubble__body {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.message-bubble--user .message-bubble__body {
  align-items: flex-end;
}
.message-bubble--agent .message-bubble__body {
  align-items: flex-start;
}

/* ---- 角色名 ---- */
.message-bubble__name {
  font-size: 12px;
  color: var(--text-secondary);
  margin-bottom: 3px;
  padding-left: 4px;
  font-weight: 500;
}

/* ---- 消息气泡 ---- */
.message-bubble__content {
  padding: 10px 16px;
  border-radius: var(--radius-md);
  font-size: 14.5px;
  line-height: 1.55;
  word-break: break-word;
  white-space: pre-wrap;
}

/* 用户气泡：渐变 */
.message-bubble--user .message-bubble__content {
  background: var(--bubble-user);
  color: var(--bubble-user-text);
  border-bottom-right-radius: 4px;
  box-shadow: 0 2px 12px rgba(124, 92, 252, 0.3);
}

/* Agent 气泡：深色底 + 左侧色条 */
.message-bubble--agent .message-bubble__content {
  background: var(--bubble-agent);
  color: var(--text-primary);
  border: 1px solid var(--bubble-agent-border);
  border-left: 3px solid var(--accent);
  border-bottom-left-radius: 4px;
}

/* ---- 时间戳 ---- */
.message-bubble__time {
  font-size: 10.5px;
  color: var(--text-muted);
  margin-top: 4px;
  padding: 0 4px;
}

/* ---- 思索按钮（FP11） ---- */
.message-bubble__reflect {
  margin-top: 6px;
}

.reflect-btn {
  background: transparent;
  border: 1px solid var(--border-color, #333);
  color: var(--text-muted);
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 10px;
  cursor: pointer;
  transition: all 0.2s;
}
.reflect-btn:hover {
  color: var(--accent);
  border-color: var(--accent);
}

.reflect-content {
  margin-top: 6px;
  padding: 10px 12px;
  background: rgba(124, 92, 252, 0.08);
  border: 1px solid rgba(124, 92, 252, 0.2);
  border-radius: var(--radius-sm);
  font-size: 12.5px;
  color: var(--text-secondary);
  line-height: 1.5;
}

.reflect-summary {
  margin: 0 0 6px 0;
}

.reflect-points {
  margin: 0;
  padding-left: 16px;
}
.reflect-points li {
  margin-bottom: 2px;
}
</style>

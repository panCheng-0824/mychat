<!--
  输入框组件 — 光谱设计系统
  玻璃效果容器，聚焦发光边框，磁吸发送按钮
-->
<template>
  <div class="chat-input" :class="{ 'chat-input--focused': isFocused }">
    <textarea
      ref="textareaRef"
      v-model="inputText"
      class="chat-input__textarea"
      :placeholder="placeholder"
      rows="1"
      @focus="isFocused = true"
      @blur="isFocused = false"
      @keydown="handleKeydown"
      @input="handleInput"
    ></textarea>
    <button
      class="chat-input__send-btn"
      :class="{ 'chat-input__send-btn--active': !!inputText.trim() }"
      :disabled="!inputText.trim()"
      @click="handleSend"
      @mousemove="handleMagnetMove"
      @mouseleave="handleMagnetLeave"
    >
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
        <line x1="22" y1="2" x2="11" y2="13"/>
        <polygon points="22 2 15 22 11 13 2 9 22 2"/>
      </svg>
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick } from 'vue';

const props = withDefaults(
  defineProps<{
    placeholder?: string;
    mentionActive?: boolean;
    mentionEnabled?: boolean;
  }>(),
  {
    placeholder: '输入消息，用 @ 指定角色...',
    mentionActive: false,
    mentionEnabled: true,
  }
);

const emit = defineEmits<{
  (e: 'send', text: string): void;
  (e: 'mention', text: string, cursorPos: number): void;
  (e: 'mention-keydown', event: KeyboardEvent): void;
}>();

const inputText = ref('');
const isFocused = ref(false);
const textareaRef = ref<HTMLTextAreaElement | null>(null);

function handleKeydown(e: KeyboardEvent) {
  if (props.mentionActive) {
    if (['ArrowUp', 'ArrowDown', 'Enter', 'Escape'].includes(e.key)) {
      e.preventDefault();
      emit('mention-keydown', e);
      return;
    }
  }
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    handleSend();
  }
}

function tryEmitMention() {
  if (!props.mentionEnabled) return;
  const text = inputText.value;
  const textarea = textareaRef.value;
  if (!textarea) return;
  const cursorPos = textarea.selectionStart;
  const before = text.substring(0, cursorPos);
  const idx = Math.max(before.lastIndexOf('@'), before.lastIndexOf('＠'));
  if (idx === -1) return;
  if (idx > 0 && before.charAt(idx - 1) !== ' ' && before.charAt(idx - 1) !== '\n') return;
  const afterAt = before.substring(idx + 1);
  if (/\s/.test(afterAt)) return;
  emit('mention', text, cursorPos);
}

function handleInput() {
  const textarea = textareaRef.value;
  if (!textarea) return;
  tryEmitMention();
}

/* 磁吸按钮效果 */
function handleMagnetMove(e: MouseEvent) {
  const btn = e.currentTarget as HTMLElement;
  const rect = btn.getBoundingClientRect();
  const x = e.clientX - rect.left - rect.width / 2;
  const y = e.clientY - rect.top - rect.height / 2;
  btn.style.transform = `translate(${x * 0.25}px, ${y * 0.25}px)`;
}
function handleMagnetLeave(e: MouseEvent) {
  (e.currentTarget as HTMLElement).style.transform = '';
}

function handleSend() {
  const text = inputText.value.trim();
  if (!text) return;
  emit('send', text);
  inputText.value = '';
  nextTick(() => textareaRef.value?.focus());
}

function insertMention(agentName: string) {
  const textarea = textareaRef.value;
  if (!textarea) return;
  const cursorPos = textarea.selectionStart;
  const text = inputText.value;
  const beforeCursor = text.substring(0, cursorPos);
  const atIndex = Math.max(beforeCursor.lastIndexOf('@'), beforeCursor.lastIndexOf('＠'));
  if (atIndex !== -1) {
    inputText.value = text.substring(0, atIndex) + `@${agentName} ` + text.substring(cursorPos);
  } else {
    inputText.value = text.substring(0, cursorPos) + `@${agentName} ` + text.substring(cursorPos);
  }
  nextTick(() => {
    if (!textarea) return;
    const newPos = atIndex !== -1 ? atIndex + agentName.length + 2 : cursorPos + agentName.length + 2;
    textarea.selectionStart = newPos;
    textarea.selectionEnd = newPos;
    textarea.focus();
  });
}

function focus() { nextTick(() => textareaRef.value?.focus()); }

function setText(text: string) {
  inputText.value = text;
  nextTick(() => textareaRef.value?.focus());
}

defineExpose({ insertMention, focus, setText });
</script>

<style scoped>
.chat-input {
  display: flex; align-items: flex-end; gap: 10px;
  padding: 12px 18px;
  background: var(--bg-secondary);
  border-top: 1px solid var(--border);
  transition: border-color 0.3s var(--ease-out);
}
.chat-input--focused { border-top-color: var(--accent); }

.chat-input__textarea {
  flex: 1; padding: 10px 16px;
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  font-family: var(--font-sans); font-size: 14px; line-height: 1.55;
  color: var(--text-primary); resize: none; outline: none;
  transition: all 0.2s ease;
  max-height: 140px;
  letter-spacing: 0.01em;
}
.chat-input__textarea:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.chat-input__textarea::placeholder { color: var(--text-muted); }

.chat-input__send-btn {
  flex-shrink: 0; width: 40px; height: 40px;
  display: flex; align-items: center; justify-content: center;
  background: var(--bg-elevated); color: var(--text-muted);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-full);
  cursor: pointer; transition: all 0.2s var(--ease-out);
}
.chat-input__send-btn--active {
  background: var(--accent); color: #fff;
  border-color: var(--accent);
  box-shadow: 0 0 16px var(--accent-glow);
}
.chat-input__send-btn:disabled { cursor: not-allowed; }
</style>

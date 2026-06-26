<!--
  流式消息组件 — 光谱设计系统
  打字机效果 + 脉冲光标 + 思考中动画
-->
<template>
  <div class="stream-message">
    <div class="stream-message__avatar" :class="{ 'avatar-streaming': isActive }" :style="agentAvatar ? { backgroundImage: `url(${agentAvatar})`, backgroundSize: 'cover' } : { background: avatarGradient(agentName) }">
      <img v-if="agentAvatar" :src="agentAvatar" :alt="agentName" class="stream-message__avatar-img" />
      <span v-else>{{ agentName.charAt(0) }}</span>
    </div>
    <div class="stream-message__body">
      <span class="stream-message__name">{{ agentName }}</span>
      <div class="stream-message__content">
        <span class="stream-message__text">{{ displayedText }}</span>
        <span v-if="isActive" class="stream-message__cursor">|</span>
      </div>
      <div v-if="isActive && !displayedText" class="stream-message__thinking">
        <span class="thinking-dot"></span>
        <span class="thinking-dot"></span>
        <span class="thinking-dot"></span>
        <span class="stream-message__thinking-text">思考中...</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch, onUnmounted } from 'vue';
import { useChatStore } from '../stores/chatStore';
import { avatarGradient } from '../utils/avatar';

const props = defineProps<{ agentName: string; agentAvatar?: string }>();
const store = useChatStore();
const displayedText = ref('');
const isActive = ref(true);
let animationFrameId: number | null = null;

// avatarGradient 已从 @/utils/avatar 导入

watch(
  () => store.streamBuffers.get(props.agentName) || '',
  (newFullText) => {
    if (!newFullText) { isActive.value = false; return; }
    isActive.value = true;
    if (newFullText.length < displayedText.value.length) { displayedText.value = newFullText; return; }
    const targetLen = newFullText.length;
    let i = displayedText.value.length;
    if (i >= targetLen) return;
    function typeNext() {
      if (i >= targetLen) { animationFrameId = null; return; }
      // 每次推进 1-2 个字符，模拟自然打字
      const step = targetLen - i > 10 ? 2 : 1;
      displayedText.value = newFullText.substring(0, i + step);
      i += step;
      animationFrameId = requestAnimationFrame(typeNext);
    }
    if (animationFrameId) cancelAnimationFrame(animationFrameId);
    animationFrameId = requestAnimationFrame(typeNext);
  },
  { immediate: true }
);

onUnmounted(() => { if (animationFrameId) cancelAnimationFrame(animationFrameId); });
</script>

<style scoped>
.stream-message {
  display: flex; align-items: flex-start; gap: 10px;
  margin-bottom: 18px; max-width: 82%;
  animation: msgIn 0.3s var(--ease-spring) both;
}
@keyframes msgIn { from { opacity: 0; transform: translateY(8px) scale(0.97); } }

.stream-message__avatar {
  flex-shrink: 0; width: 32px; height: 32px;
  border-radius: var(--radius-full); overflow: hidden;
  display: flex; align-items: center; justify-content: center;
  font-size: 14px; font-weight: 700; color: #fff;
  box-shadow: 0 2px 8px rgba(0,0,0,0.25);
}
.stream-message__avatar-img { width: 100%; height: 100%; object-fit: cover; }
.stream-message__body { display: flex; flex-direction: column; min-width: 0; }
.stream-message__name { font-size: 12px; color: var(--text-secondary); margin-bottom: 4px; padding-left: 4px; font-weight: 600; }

.stream-message__content {
  display: flex; padding: 10px 16px;
  border-radius: 16px 16px 16px 4px;
  font-size: 14px; line-height: 1.6; word-break: break-word; white-space: pre-wrap;
  background: var(--bg-elevated); color: var(--text-primary);
  border: 1px solid var(--border-light);
  border-left: 3px solid var(--accent);
  letter-spacing: 0.01em;
}
.stream-message__text { flex: 1; }

.stream-message__cursor {
  display: inline-block; color: var(--accent);
  font-weight: 300; margin-left: 2px; user-select: none;
  animation: cursorPulse 0.8s ease-in-out infinite;
}
@keyframes cursorPulse {
  0%, 100% { opacity: 1; transform: scaleY(1); }
  50% { opacity: 0.3; transform: scaleY(0.8); }
}

.stream-message__thinking {
  display: flex; gap: 4px; align-items: center;
  padding: 8px 16px;
}
.stream-message__thinking-text { font-size: 12px; color: var(--text-muted); margin-left: 6px; }
.thinking-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent); animation: dotBounce 1.2s ease-in-out infinite; }
.thinking-dot:nth-child(2) { animation-delay: 0.2s; }
.thinking-dot:nth-child(3) { animation-delay: 0.4s; }
@keyframes dotBounce {
  0%, 60%, 100% { opacity: 0.2; transform: translateY(0); }
  30% { opacity: 1; transform: translateY(-4px); }
}
</style>

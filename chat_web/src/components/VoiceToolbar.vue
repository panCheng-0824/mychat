<template>
  <div v-if="visible" class="voice-toolbar">
    <div class="voice-toolbar__toggles">
      <label class="voice-toggle" :class="{ 'voice-toggle--disabled': !asrAvailable }" :title="asrHint">
        <input type="checkbox" v-model="asrEnabled" :disabled="!asrAvailable" />
        <span>语音识别</span>
      </label>
      <label class="voice-toggle" :class="{ 'voice-toggle--disabled': !ttsAvailable }" :title="ttsHint">
        <input type="checkbox" v-model="ttsEnabled" :disabled="!ttsAvailable" />
        <span>语音合成</span>
      </label>
      <label
        v-if="asrEnabled && asrAvailable"
        class="voice-toggle voice-toggle--sub"
        title="开启后转写完成将直接发送；关闭则填入输入框"
      >
        <input type="checkbox" v-model="asrAutoSend" />
        <span>转写后自动发送</span>
      </label>
    </div>
    <div class="voice-toolbar__actions">
      <button
        v-if="asrEnabled && asrAvailable"
        type="button"
        class="voice-mic"
        :class="{
          'voice-mic--active': isRecording,
          'voice-mic--busy': isTranscribing,
        }"
        :disabled="isTranscribing"
        @click="onMicClick"
        :title="isRecording ? '点击结束录音并识别' : '点击开启麦克风'"
      >
        <span v-if="isTranscribing" class="voice-mic__spinner" />
        <span v-else-if="isRecording" class="voice-mic__pulse" />
        <svg v-else width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
          <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
          <line x1="12" y1="19" x2="12" y2="23"/>
          <line x1="8" y1="23" x2="16" y2="23"/>
        </svg>
        <span class="voice-mic__label">{{ micLabel }}</span>
      </button>
      <span v-if="isRecording" class="voice-hint">正在听你说话，再点一次结束并识别</span>
      <span v-else-if="isSynthesizing || isPlaying" class="voice-status">
        {{ isSynthesizing ? '合成中…' : '播放中…' }}
      </span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';

const props = defineProps<{
  visible: boolean;
  asrEnabled: boolean;
  ttsEnabled: boolean;
  asrAutoSend: boolean;
  asrAvailable: boolean;
  ttsAvailable: boolean;
  isRecording: boolean;
  isTranscribing: boolean;
  isSynthesizing: boolean;
  isPlaying: boolean;
}>();

const emit = defineEmits<{
  (e: 'update:asrEnabled', v: boolean): void;
  (e: 'update:ttsEnabled', v: boolean): void;
  (e: 'update:asrAutoSend', v: boolean): void;
  (e: 'mic-toggle'): void;
}>();

const asrEnabled = computed({
  get: () => props.asrEnabled,
  set: v => emit('update:asrEnabled', v),
});
const ttsEnabled = computed({
  get: () => props.ttsEnabled,
  set: v => emit('update:ttsEnabled', v),
});
const asrAutoSend = computed({
  get: () => props.asrAutoSend,
  set: v => emit('update:asrAutoSend', v),
});

const asrHint = computed(() =>
  props.asrAvailable ? '点击麦克风开麦，再点一次关麦并识别' : '请先在角色设置中绑定 ASR 模型',
);
const ttsHint = computed(() =>
  props.ttsAvailable ? 'AI 中文回复完成后自动朗读' : '请先在角色设置中绑定 TTS 模型',
);

const micLabel = computed(() => {
  if (props.isTranscribing) return '识别中…';
  if (props.isRecording) return props.asrAutoSend ? '点击结束并发送' : '点击结束并识别';
  return '点击说话';
});

function onMicClick() {
  if (props.isTranscribing) return;
  emit('mic-toggle');
}
</script>

<style scoped>
.voice-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  padding: 8px 18px 0;
  border-top: 1px solid var(--border-light);
  background: var(--bg-secondary);
}
.voice-toolbar__toggles { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; }
.voice-toolbar__actions { display: flex; align-items: center; gap: 10px; }
.voice-toggle {
  display: inline-flex; align-items: center; gap: 6px;
  font-size: 12px; color: var(--text-secondary); cursor: pointer; user-select: none;
}
.voice-toggle--sub { color: var(--text-muted); font-size: 11px; }
.voice-toggle--disabled { opacity: 0.45; cursor: not-allowed; }
.voice-toggle input { accent-color: var(--accent); }
.voice-mic {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 8px 14px; border-radius: var(--radius-full);
  border: 1px solid var(--border-light); background: var(--bg-surface);
  color: var(--text-secondary); font-size: 12px; cursor: pointer;
  transition: all 0.15s ease;
  user-select: none;
}
.voice-mic:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.voice-mic--active {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
  box-shadow: 0 0 0 4px var(--accent-soft);
}
.voice-mic--busy { opacity: 0.7; cursor: wait; }
.voice-mic:disabled { cursor: not-allowed; }
.voice-mic__label { white-space: nowrap; font-weight: 600; }
.voice-mic__spinner {
  width: 14px; height: 14px; border: 2px solid rgba(255,255,255,0.35);
  border-top-color: currentColor; border-radius: 50%;
  animation: spin 0.6s linear infinite;
}
.voice-mic__pulse {
  width: 10px; height: 10px; border-radius: 50%;
  background: #fff;
  box-shadow: 0 0 0 0 rgba(255,255,255,0.6);
  animation: pulse 1.2s ease-out infinite;
}
.voice-hint { font-size: 12px; color: var(--accent); }
.voice-status { font-size: 12px; color: var(--text-muted); }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes pulse {
  0% { box-shadow: 0 0 0 0 rgba(255,255,255,0.55); }
  70% { box-shadow: 0 0 0 8px rgba(255,255,255,0); }
  100% { box-shadow: 0 0 0 0 rgba(255,255,255,0); }
}
</style>

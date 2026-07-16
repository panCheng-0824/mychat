<script setup lang="ts">
/**
 * 角色卡片背面 — Cubism Live2D 数字人（可切换模型）
 */
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue';
import type { Agent } from '../types';
import client from '../api/client';
import { Live2DCardViewer } from '../live2d/live2dCardViewer';
import { modelNameForAgent } from '../live2d/modelMap';
import { isCubismCoreReady } from '../live2d/live2dRuntime';
import { LIVE2D_MODEL_OPTIONS, isValidLive2dModel } from '../live2d/live2d.config';

const props = defineProps<{
  agent: Agent;
  speaking?: boolean;
  /** 铺满右侧舞台、无边框沉浸式 */
  immersive?: boolean;
}>();

const emit = defineEmits<{
  live2dModelChange: [model: string];
}>();

const canvasRef = ref<HTMLCanvasElement | null>(null);
const loadError = ref('');
const savingModel = ref(false);
const selectedModel = ref('');
let viewer: Live2DCardViewer | null = null;
let canvasResizeObs: ResizeObserver | null = null;

const activeModel = computed(() => {
  if (isValidLive2dModel(selectedModel.value)) return selectedModel.value;
  return modelNameForAgent(props.agent);
});

function displayName() {
  return props.agent.nickname || props.agent.name;
}

function syncSelectedFromAgent() {
  selectedModel.value = isValidLive2dModel(props.agent.live2dModel)
    ? props.agent.live2dModel
    : '';
}

function mountViewer() {
  const canvas = canvasRef.value;
  if (!canvas || canvas.clientWidth < 2 || canvas.clientHeight < 2) return;

  viewer?.destroy();
  viewer = new Live2DCardViewer();

  if (!isCubismCoreReady()) {
    loadError.value = 'Live2D Core 未加载';
    return;
  }

  const ok = viewer.mount(canvas, activeModel.value, { immersive: props.immersive });
  if (!ok) {
    loadError.value = '数字人初始化失败';
    viewer.destroy();
    viewer = null;
    return;
  }

  loadError.value = '';
  viewer.start();
}

function reloadViewerModel() {
  if (!viewer) {
    mountViewer();
    return;
  }
  if (!viewer.reloadModel(activeModel.value)) {
    mountViewer();
  }
}

async function applyImmersiveLayout() {
  await nextTick();
  if (viewer) {
    viewer.setImmersive(!!props.immersive);
  } else {
    mountViewer();
  }
}

async function onModelSelect(e: Event) {
  const model = (e.target as HTMLSelectElement).value;
  selectedModel.value = model;
  reloadViewerModel();

  savingModel.value = true;
  try {
    const a = props.agent;
    const tags = Array.isArray(a.tags) ? a.tags.join(',') : (a.tags || '');
    const hobbies = Array.isArray(a.hobbies) ? a.hobbies.join(',') : (a.hobbies || '');
    await client.put(`/agents/${a.id}`, {
      char_type: 'AI',
      name: a.name,
      system_prompt: a.systemPrompt,
      tags,
      nickname: a.nickname,
      gender: a.gender,
      birth_date: a.birthDate,
      hobbies,
      personality: a.personality,
      avatar: a.avatar,
      model_config_id: a.modelConfigId ?? null,
      live2d_model: model,
    });
    emit('live2dModelChange', model);
  } catch (err) {
    console.error('保存数字人模型失败', err);
  } finally {
    savingModel.value = false;
  }
}

function stopBubble(e: Event) {
  e.stopPropagation();
}

function setupCanvasObserver() {
  canvasResizeObs?.disconnect();
  const canvas = canvasRef.value;
  if (!canvas) return;
  const tryMount = () => {
    if (canvas.clientWidth >= 2 && canvas.clientHeight >= 2) {
      if (!viewer) mountViewer();
    }
  };
  canvasResizeObs = new ResizeObserver(tryMount);
  canvasResizeObs.observe(canvas);
  tryMount();
}

onMounted(() => {
  syncSelectedFromAgent();
  nextTick(() => setupCanvasObserver());
});

onUnmounted(() => {
  canvasResizeObs?.disconnect();
  canvasResizeObs = null;
  viewer?.destroy();
  viewer = null;
});

watch(() => props.agent.id, () => {
  syncSelectedFromAgent();
  mountViewer();
});

watch(() => props.agent.live2dModel, () => {
  syncSelectedFromAgent();
  reloadViewerModel();
});

watch(() => props.immersive, () => {
  applyImmersiveLayout();
});
</script>

<template>
  <div
    class="digital-human"
    :class="{
      'digital-human--speaking': speaking,
      'digital-human--immersive': immersive,
    }"
  >
    <div class="digital-human__toolbar" @pointerdown.stop="stopBubble" @click.stop="stopBubble">
      <label class="digital-human__picker">
        <span v-if="!immersive" class="digital-human__picker-label">形象</span>
        <select
          class="digital-human__select"
          :value="selectedModel"
          :disabled="savingModel"
          @change="onModelSelect"
        >
          <option value="">自动（按性别）</option>
          <option v-for="m in LIVE2D_MODEL_OPTIONS" :key="m.id" :value="m.id">
            {{ m.label }}
          </option>
        </select>
      </label>
    </div>

    <canvas ref="canvasRef" class="digital-human__canvas" />

    <div v-if="loadError" class="digital-human__fallback">
      <p>{{ loadError }}</p>
      <span class="digital-human__fallback-hint">请确认已部署 /live2d/Core</span>
    </div>

    <div class="digital-human__footer">
      <p class="digital-human__name">{{ displayName() }}</p>
      <p v-if="speaking" class="digital-human__status">回复中</p>
    </div>
  </div>
</template>

<style scoped>
.digital-human {
  position: relative;
  width: 100%;
  height: 100%;
  border-radius: var(--radius-lg);
  overflow: hidden;
  background: linear-gradient(165deg, #0d1118 0%, #151c2e 50%, #0a0e16 100%);
  border: 1px solid rgba(var(--accent-rgb), 0.35);
}

.digital-human--immersive {
  border: none;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  overflow: hidden;
}

.digital-human--speaking:not(.digital-human--immersive) {
  border-color: rgba(var(--accent-rgb), 0.65);
  box-shadow: 0 0 20px rgba(var(--accent-rgb), 0.25);
}

.digital-human--speaking.digital-human--immersive {
  box-shadow: inset 0 0 40px rgba(var(--accent-rgb), 0.12);
}

.digital-human__toolbar {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  z-index: 5;
  padding: 6px 8px;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.72), transparent);
  pointer-events: auto;
}

.digital-human--immersive .digital-human__toolbar {
  left: auto;
  right: 8px;
  top: 8px;
  width: auto;
  max-width: calc(100% - 16px);
  padding: 0;
  background: none;
}

.digital-human__picker {
  display: flex;
  align-items: center;
  gap: 6px;
}

.digital-human--immersive .digital-human__picker {
  padding: 4px 8px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.35);
  backdrop-filter: blur(8px);
}

.digital-human__picker-label {
  font-size: 10px;
  color: rgba(255, 255, 255, 0.55);
  flex-shrink: 0;
}

.digital-human__select {
  flex: 1;
  min-width: 0;
  font-size: 11px;
  padding: 3px 6px;
  border-radius: 6px;
  border: 1px solid rgba(255, 255, 255, 0.15);
  background: rgba(0, 0, 0, 0.45);
  color: #fff;
  cursor: pointer;
}

.digital-human--immersive .digital-human__select {
  border: none;
  background: transparent;
  padding: 2px 4px;
  min-width: 72px;
}

.digital-human__select:focus {
  outline: none;
  border-color: rgba(var(--accent-rgb), 0.6);
}

.digital-human__canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
  touch-action: none;
}

.digital-human__fallback {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 12px;
  text-align: center;
  color: var(--text-muted);
  font-size: 11px;
  background: rgba(0, 0, 0, 0.55);
  z-index: 2;
}

.digital-human__fallback-hint {
  font-size: 10px;
  opacity: 0.7;
}

.digital-human__footer {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  padding: 10px 8px;
  text-align: center;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.85));
  z-index: 3;
  pointer-events: none;
}

.digital-human--immersive .digital-human__footer {
  padding: 16px 12px 12px;
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.45) 40%, rgba(0, 0, 0, 0.65));
}

.digital-human__name {
  margin: 0;
  font-size: 13px;
  font-weight: 700;
  color: #fff;
  text-shadow: 0 1px 8px rgba(0, 0, 0, 0.6);
}

.digital-human--immersive .digital-human__name {
  font-size: 14px;
}

.digital-human__status {
  margin: 4px 0 0;
  font-size: 10px;
  color: rgba(255, 255, 255, 0.65);
}
</style>

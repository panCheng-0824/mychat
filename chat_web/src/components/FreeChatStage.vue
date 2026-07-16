<script setup lang="ts">
/**
 * 自由对话右侧会话舞台：角色卡片可翻转，背面展示 AI 数字人。
 */
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue';
import type { Agent } from '../types';
import { avatarGradient } from '../utils/avatar';
import { useStagePositions, defaultStageLayout } from '../composables/useStagePositions';
import { useChatStore } from '../stores/chatStore';
import DigitalHumanView from './DigitalHumanView.vue';
import LiteAvatarPlayer from './LiteAvatarPlayer.vue';

const CARD_W = 192;
const CARD_H = 300;
const DRAG_THRESHOLD = 6;

const props = defineProps<{
  agents: Agent[];
  groupId: string;
  streamingNames?: string[];
  /** 浏览器侧正在合成/播放语音（私聊卡片模式反馈） */
  voiceActive?: boolean;
}>();

const emit = defineEmits<{
  hide: [];
  live2dModelChange: [agentId: number, model: string];
}>();

const store = useChatStore();
const processFeedRef = ref<HTMLElement | null>(null);
const processLog = computed(() => store.processLog);
const processLive = computed(
  () => store.runStatus === 'pending' || store.runStatus === 'generating',
);

const PHASE_LABEL: Record<string, string> = {
  entry: '入口',
  memory: '记忆',
  scrape: '采集',
  decision: '决策',
  search: '联网',
  llm: '思考',
  tts: '语音',
  oac: '数字人',
  error: '错误',
  done: '完成',
  misc: '过程',
};

function phaseLabel(phase: string) {
  return PHASE_LABEL[phase] || phase || '过程';
}

function formatProcessTime(ts: number) {
  const d = new Date(ts);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`;
}

watch(
  () => processLog.value.length,
  async () => {
    await nextTick();
    const el = processFeedRef.value;
    if (el) el.scrollTop = el.scrollHeight;
  },
);

const stageRef = ref<HTMLElement | null>(null);
const stageSize = ref({ w: 380, h: 480 });
const { positions, setPosition } = useStagePositions(computed(() => props.groupId));

const zOrder = ref<Record<number, number>>({});
const flippedIds = ref<Set<number>>(new Set());
let zTop = 10;

/** 关灯：空底只留数字人（LiteAvatar 抠绿幕） */
const lightsOff = ref(true);

const draggingId = ref<number | null>(null);
const pendingDragId = ref<number | null>(null);
let dragStart = { px: 0, py: 0, ox: 0, oy: 0 };
let pointerStart = { px: 0, py: 0 };

const aiAgents = computed(() => props.agents.filter(a => a.charType !== 'USER'));

function displayName(a: Agent) {
  return a.nickname || a.name;
}

function splitList(raw: string | string[] | undefined): string[] {
  if (!raw) return [];
  if (Array.isArray(raw)) return raw.filter(Boolean);
  return raw.split(/[,，]/).map(s => s.trim()).filter(Boolean);
}

function agentTags(a: Agent) {
  return splitList(a.tags).slice(0, 3);
}

function agentHobbies(a: Agent) {
  return splitList(a.hobbies).slice(0, 2);
}

function genderLabel(gender?: string) {
  const m: Record<string, string> = { '男': '♂ 男', '女': '♀ 女', '其他': '⚧ 其他' };
  return gender ? (m[gender] || gender) : '';
}

function nameMatches(a: Agent, names: Iterable<string> | undefined | null) {
  if (!names) return false;
  const set = names instanceof Set ? names : new Set(names);
  return set.has(a.name) || (!!a.nickname && set.has(a.nickname));
}

/** LLM 流式 / 同步 TTS 等待中 */
function isStreaming(a: Agent) {
  return (
    nameMatches(a, props.streamingNames) ||
    nameMatches(a, store.ttsPendingAgents)
  );
}

/** 正在语音回复：流式/TTS 等待、估算播报窗口，或浏览器正在播报 */
function isVoicing(a: Agent) {
  if (isStreaming(a)) return true;
  if (nameMatches(a, store.stageVoicingAgents)) return true;
  if (!props.voiceActive) return false;
  // 私聊舞台通常只有一个 AI；语音激活时驱动该卡片
  return aiAgents.value.length <= 1 || aiAgents.value[0]?.id === a.id;
}

function isLiteAvatar(a: Agent) {
  return (a.avatarEngine || 'live2d').toLowerCase() === 'liteavatar';
}

function isFlipped(agentId: number) {
  return flippedIds.value.has(agentId);
}

function toggleFlip(agentId: number) {
  if (flippedIds.value.has(agentId)) {
    flippedIds.value = new Set();
    lightsOff.value = true;
  } else {
    flippedIds.value = new Set([agentId]);
    // 进入沉浸：默认关灯，只留数字人本体
    lightsOff.value = true;
  }
  bringToFront(agentId);
}

const immersiveAgentId = computed(() => {
  const ids = [...flippedIds.value];
  return ids.length ? ids[0] : null;
});

const isImmersive = computed(() => immersiveAgentId.value != null);

const immersiveAgent = computed(() => {
  const id = immersiveAgentId.value;
  if (id == null) return null;
  return aiAgents.value.find(a => a.id === id) ?? null;
});

/**
 * LiteAvatar 只在用户翻到数字人时挂载，且全程复用同一实例。
 * 不再因「发言中」另起全屏播放器——否则 LLM 回复时会销毁 WebRTC，表现为黑屏。
 */
const displayLiteAvatarAgent = computed(() => {
  if (immersiveAgent.value && isLiteAvatar(immersiveAgent.value)) {
    return immersiveAgent.value;
  }
  return null;
});

const showLiteAvatarStage = computed(() => displayLiteAvatarAgent.value != null);

function onLive2dLayerPointerDown(e: PointerEvent) {
  if (e.button !== 0) return;
  pendingDragId.value = -1; // marker for live2d layer
  pointerStart = { px: e.clientX, py: e.clientY };
}

function onLive2dLayerPointerUp(e: PointerEvent) {
  if (pendingDragId.value !== -1) return;
  const dist = Math.hypot(e.clientX - pointerStart.px, e.clientY - pointerStart.py);
  if (dist < DRAG_THRESHOLD && immersiveAgentId.value != null) {
    toggleFlip(immersiveAgentId.value);
  }
  pendingDragId.value = null;
}

function ensurePositions() {
  const { w, h } = stageSize.value;
  const list = aiAgents.value;
  list.forEach((a, i) => {
    if (!positions[a.id]) {
      setPosition(a.id, defaultStageLayout(list.length, i, w, h, CARD_W, CARD_H));
    }
  });
}

function measureStage() {
  const el = stageRef.value;
  if (!el) return;
  stageSize.value = { w: el.clientWidth, h: el.clientHeight };
  ensurePositions();
}

function bringToFront(agentId: number) {
  zTop += 1;
  zOrder.value = { ...zOrder.value, [agentId]: zTop };
}

function onPointerDown(agentId: number, e: PointerEvent) {
  if (e.button !== 0) return;
  if (isImmersive.value) return;
  const target = e.currentTarget as HTMLElement;
  target.setPointerCapture(e.pointerId);
  pendingDragId.value = agentId;
  pointerStart = { px: e.clientX, py: e.clientY };
  const pos = positions[agentId] || { x: 0, y: 0 };
  dragStart = { px: e.clientX, py: e.clientY, ox: pos.x, oy: pos.y };
  bringToFront(agentId);
}

function onPointerMove(e: PointerEvent) {
  if (isImmersive.value) return;
  const id = pendingDragId.value ?? draggingId.value;
  if (id == null) return;

  const dist = Math.hypot(e.clientX - pointerStart.px, e.clientY - pointerStart.py);
  if (draggingId.value == null && dist >= DRAG_THRESHOLD) {
    draggingId.value = id;
  }

  if (draggingId.value == null) return;

  const { w, h } = stageSize.value;
  const nx = dragStart.ox + (e.clientX - dragStart.px);
  const ny = dragStart.oy + (e.clientY - dragStart.py);
  setPosition(id, {
    x: Math.min(w - CARD_W - 8, Math.max(8, nx)),
    y: Math.min(h - CARD_H - 8, Math.max(8, ny)),
  });
}

function onPointerUp(e: PointerEvent) {
  const id = pendingDragId.value;
  if (id != null && draggingId.value == null) {
    const dist = Math.hypot(e.clientX - pointerStart.px, e.clientY - pointerStart.py);
    if (dist < DRAG_THRESHOLD) toggleFlip(id);
  }
  draggingId.value = null;
  pendingDragId.value = null;
}

function charStyle(agentId: number) {
  const pos = positions[agentId];
  return {
    left: `${pos?.x ?? 24}px`,
    top: `${pos?.y ?? 24}px`,
    zIndex: zOrder.value[agentId] ?? 1,
  };
}

let resizeObserver: ResizeObserver | null = null;

onMounted(() => {
  measureStage();
  if (stageRef.value) {
    resizeObserver = new ResizeObserver(measureStage);
    resizeObserver.observe(stageRef.value);
  }
  window.addEventListener('pointermove', onPointerMove);
  window.addEventListener('pointerup', onPointerUp);
  window.addEventListener('pointercancel', onPointerUp);
});

onUnmounted(() => {
  resizeObserver?.disconnect();
  window.removeEventListener('pointermove', onPointerMove);
  window.removeEventListener('pointerup', onPointerUp);
  window.removeEventListener('pointercancel', onPointerUp);
});

watch(() => props.groupId, () => {
  flippedIds.value = new Set();
  lightsOff.value = true;
});

watch(() => [props.groupId, aiAgents.value.length], () => {
  measureStage();
}, { flush: 'post' });
</script>

<template>
  <aside
    class="free-chat-stage"
    :class="{ 'free-chat-stage--lights-off': lightsOff && isImmersive }"
    aria-label="角色舞台"
  >
    <div v-show="!(lightsOff && isImmersive)" class="free-chat-stage__header">
      <span class="free-chat-stage__title">角色舞台</span>
      <div class="free-chat-stage__header-actions">
        <span class="free-chat-stage__hint">点击翻转 · 拖拽摆放</span>
        <button
          type="button"
          class="free-chat-stage__hide"
          title="隐藏角色舞台"
          @click="emit('hide')"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
          </svg>
        </button>
      </div>
    </div>
    <div
      ref="stageRef"
      class="free-chat-stage__canvas"
      :class="{
        'free-chat-stage__canvas--immersive': isImmersive,
        'free-chat-stage__canvas--lights-off': lightsOff && isImmersive,
      }"
    >
      <div v-show="!(lightsOff && isImmersive)" class="free-chat-stage__ambient" aria-hidden="true" />
      <div v-show="!(lightsOff && isImmersive)" class="free-chat-stage__grid" aria-hidden="true" />

      <div v-if="!aiAgents.length" class="free-chat-stage__empty">
        <p>暂无 AI 角色</p>
      </div>

      <div
        v-for="a in aiAgents"
        v-show="!isFlipped(a.id)"
        :key="a.id"
        class="stage-char"
        :class="{
          'stage-char--dragging': draggingId === a.id,
          'stage-char--speaking': isStreaming(a) || isVoicing(a),
          'stage-char--voicing': isVoicing(a),
        }"
        :style="charStyle(a.id)"
        @pointerdown="onPointerDown(a.id, $event)"
      >
        <div
          class="stage-char__float"
          :class="{ 'stage-char__float--paused': draggingId === a.id }"
        >
          <article class="stage-char__card">
            <div class="stage-char__glow" aria-hidden="true" />
            <div class="stage-char__avatar">
              <img v-if="a.avatar" :src="a.avatar" :alt="displayName(a)" />
              <span v-else :style="{ background: avatarGradient(a.name) }">{{ a.name.charAt(0) }}</span>
            </div>
            <div class="stage-char__body">
              <h3 class="stage-char__name">{{ displayName(a) }}</h3>
              <p v-if="a.nickname && a.nickname !== a.name" class="stage-char__realname">{{ a.name }}</p>
              <p v-if="a.gender" class="stage-char__meta">{{ genderLabel(a.gender) }}</p>
              <p class="stage-char__personality">{{ a.personality || '暂无性格描述' }}</p>
              <div v-if="agentTags(a).length || agentHobbies(a).length" class="stage-char__tags">
                <span v-for="t in agentTags(a)" :key="'t-' + t" class="stage-char__tag">{{ t }}</span>
                <span v-for="h in agentHobbies(a)" :key="'h-' + h" class="stage-char__tag stage-char__tag--hobby">{{ h }}</span>
              </div>
              <span v-if="isVoicing(a)" class="stage-char__badge stage-char__badge--voice">语音中</span>
              <span v-else-if="isStreaming(a)" class="stage-char__badge">回复中</span>
              <span v-else class="stage-char__tap-hint">点击查看数字人</span>
            </div>
          </article>
        </div>
      </div>

      <!-- LiteAvatar：发言/沉浸共用同一播放器，避免回复时重建 WebRTC 黑屏 -->
      <Transition name="live2d-fade">
        <div
          v-if="showLiteAvatarStage && displayLiteAvatarAgent"
          class="stage-live2d stage-live2d--liteavatar"
          :class="{ 'stage-live2d--lights-off': lightsOff }"
        >
          <LiteAvatarPlayer
            :key="displayLiteAvatarAgent.id"
            :agent="displayLiteAvatarAgent"
            :speaking="isStreaming(displayLiteAvatarAgent)"
            :lights-off="lightsOff"
            immersive
          />
          <div class="stage-live2d__controls">
            <button
              type="button"
              class="stage-live2d__lights"
              :title="lightsOff ? '开灯：显示舞台与可配背景' : '关灯：空底只留数字人'"
              @click.stop="lightsOff = !lightsOff"
            >
              {{ lightsOff ? '开灯' : '关灯' }}
            </button>
            <button
              v-if="immersiveAgent && isLiteAvatar(immersiveAgent)"
              type="button"
              class="stage-live2d__back"
              title="返回角色卡片"
              @click.stop="toggleFlip(immersiveAgent.id)"
            >
              ← 角色卡片
            </button>
          </div>
        </div>
      </Transition>

      <!-- Live2D 沉浸层（LiteAvatar 由上方统一承载） -->
      <Transition name="live2d-fade">
        <div
          v-if="immersiveAgent && !isLiteAvatar(immersiveAgent)"
          class="stage-live2d"
          :class="{ 'stage-live2d--lights-off': lightsOff }"
          @pointerdown="onLive2dLayerPointerDown"
          @pointerup="onLive2dLayerPointerUp"
          @pointercancel="onLive2dLayerPointerUp"
        >
          <DigitalHumanView
            :key="immersiveAgent.id"
            :agent="immersiveAgent"
            :speaking="isStreaming(immersiveAgent)"
            immersive
            @live2d-model-change="(model) => emit('live2dModelChange', immersiveAgent!.id, model)"
          />
          <div class="stage-live2d__controls">
            <button
              type="button"
              class="stage-live2d__lights"
              :title="lightsOff ? '开灯' : '关灯'"
              @click.stop="lightsOff = !lightsOff"
            >
              {{ lightsOff ? '开灯' : '关灯' }}
            </button>
            <button
              type="button"
              class="stage-live2d__back"
              title="返回角色卡片"
              @click.stop="toggleFlip(immersiveAgent.id)"
            >
              ← 角色卡片
            </button>
          </div>
        </div>
      </Transition>
    </div>

    <!-- 内部动态滚屏：卡片 / 数字人模式均可见 -->
    <section
      class="stage-process"
      :class="{ 'stage-process--immersive': isImmersive, 'stage-process--lights-off': lightsOff && isImmersive }"
      aria-label="内部动态"
    >
      <header class="stage-process__head">
        <span class="stage-process__title">内部动态</span>
        <span
          class="stage-process__live"
          :class="{ 'stage-process__live--on': processLive }"
        >
          {{ processLive ? '实时' : '待命' }}
        </span>
        <button
          v-if="processLog.length"
          type="button"
          class="stage-process__clear"
          title="清空"
          @click="store.clearProcessLog()"
        >
          清空
        </button>
      </header>
      <div ref="processFeedRef" class="stage-process__feed">
        <p v-if="!processLog.length" class="stage-process__empty">
          聊天开始后，这里会滚动展示思考、联网、语音等内部步骤
        </p>
        <div
          v-for="ev in processLog"
          :key="ev.id"
          class="stage-process__row"
          :class="`stage-process__row--${ev.level}`"
        >
          <span class="stage-process__time">{{ formatProcessTime(ev.ts) }}</span>
          <span class="stage-process__phase">{{ phaseLabel(ev.phase) }}</span>
          <span v-if="ev.agent_name && ev.agent_name !== 'system'" class="stage-process__agent">
            {{ ev.agent_name }}
          </span>
          <span class="stage-process__text">{{ ev.content }}</span>
        </div>
      </div>
    </section>
  </aside>
</template>

<style scoped>
.free-chat-stage {
  flex: 0 0 380px;
  width: 380px;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-left: 1px solid var(--border);
  background: var(--bg-primary);
  overflow: hidden;
}

.stage-process {
  flex: 0 0 168px;
  display: flex;
  flex-direction: column;
  border-top: 1px solid var(--border-light);
  background: var(--bg-secondary);
  min-height: 0;
  z-index: 5;
}

.stage-process--immersive {
  flex-basis: 140px;
  background: rgba(10, 12, 16, 0.92);
  border-top-color: rgba(255, 255, 255, 0.08);
}

.stage-process--lights-off {
  background: rgba(0, 0, 0, 0.88);
  border-top-color: rgba(255, 255, 255, 0.06);
}

.stage-process--immersive .stage-process__title,
.stage-process--immersive .stage-process__text,
.stage-process--immersive .stage-process__agent {
  color: rgba(255, 255, 255, 0.88);
}

.stage-process--immersive .stage-process__time,
.stage-process--immersive .stage-process__live,
.stage-process--immersive .stage-process__empty,
.stage-process--immersive .stage-process__clear {
  color: rgba(255, 255, 255, 0.5);
}

.stage-process__head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  border-bottom: 1px solid var(--border-light);
}

.stage-process__title {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text-secondary);
}

.stage-process__live {
  font-size: 10px;
  color: var(--text-muted);
}

.stage-process__live--on {
  color: var(--accent, #3d8bfd);
}

.stage-process__clear {
  margin-left: auto;
  padding: 0 6px;
  border: none;
  background: transparent;
  font-size: 10px;
  color: var(--text-muted);
  cursor: pointer;
}

.stage-process__clear:hover {
  color: var(--text-primary);
}

.stage-process__feed {
  flex: 1;
  overflow-y: auto;
  padding: 6px 10px 10px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 10.5px;
  line-height: 1.45;
}

.stage-process__empty {
  margin: 8px 2px;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 11px;
  line-height: 1.5;
}

.stage-process__row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 6px;
  padding: 2px 0;
  color: var(--text-secondary);
  border-bottom: 1px solid transparent;
}

.stage-process__row--warn {
  color: #c48a2a;
}

.stage-process__row--error {
  color: #d64545;
}

.stage-process__time {
  flex-shrink: 0;
  color: var(--text-muted);
  opacity: 0.85;
}

.stage-process__phase {
  flex-shrink: 0;
  padding: 0 4px;
  border-radius: 3px;
  background: rgba(var(--accent-rgb), 0.12);
  color: var(--accent, #3d8bfd);
  font-size: 10px;
}

.stage-process__row--warn .stage-process__phase {
  background: rgba(196, 138, 42, 0.15);
  color: #c48a2a;
}

.stage-process__row--error .stage-process__phase {
  background: rgba(214, 69, 69, 0.15);
  color: #d64545;
}

.stage-process__agent {
  flex-shrink: 0;
  color: var(--text-primary);
  font-weight: 600;
}

.stage-process__text {
  flex: 1 1 120px;
  min-width: 0;
  word-break: break-word;
}

.free-chat-stage--lights-off {
  border-left-color: #000;
  background: #000;
}

.free-chat-stage__header {
  flex-shrink: 0;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border-light);
  background: var(--bg-secondary);
}

.free-chat-stage__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.free-chat-stage__header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.free-chat-stage__hide {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  padding: 0;
  border: 1px solid var(--border-light);
  border-radius: 6px;
  background: var(--bg-elevated);
  color: var(--text-muted);
  cursor: pointer;
  transition: color 0.2s, border-color 0.2s, background 0.2s;
}

.free-chat-stage__hide:hover {
  color: var(--text-primary);
  border-color: var(--border);
  background: var(--bg-surface);
}

.free-chat-stage__hint {
  font-size: 11px;
  color: var(--text-muted);
}

.free-chat-stage__canvas {
  position: relative;
  flex: 1 1 0;
  min-height: 0;
  overflow: hidden;
  touch-action: none;
  user-select: none;
  isolation: isolate;
}

.free-chat-stage__canvas--lights-off {
  background: #000;
}

.free-chat-stage__ambient {
  position: absolute;
  inset: 0;
  background:
    radial-gradient(ellipse 80% 50% at 50% 0%, rgba(var(--accent-rgb), 0.12), transparent 70%),
    radial-gradient(ellipse 60% 40% at 80% 100%, rgba(var(--accent-rgb), 0.08), transparent 60%),
    var(--bg-deep);
  pointer-events: none;
}

.free-chat-stage__grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(var(--accent-rgb), 0.04) 1px, transparent 1px),
    linear-gradient(90deg, rgba(var(--accent-rgb), 0.04) 1px, transparent 1px);
  background-size: 24px 24px;
  mask-image: linear-gradient(180deg, #000 0%, transparent 95%);
  pointer-events: none;
}

.free-chat-stage__canvas--immersive .free-chat-stage__grid,
.free-chat-stage__canvas--immersive .free-chat-stage__ambient {
  opacity: 0.35;
}

.free-chat-stage__canvas--immersive .free-chat-stage__ambient {
  background:
    radial-gradient(ellipse 90% 60% at 50% 100%, rgba(var(--accent-rgb), 0.14), transparent 70%),
    var(--bg-deep);
}

.free-chat-stage__empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-muted);
  font-size: 13px;
}

.stage-char {
  position: absolute;
  width: 192px;
  height: 300px;
  cursor: grab;
  touch-action: none;
}

.stage-char--dragging {
  cursor: grabbing;
}

.stage-live2d {
  position: absolute;
  inset: 0;
  z-index: 200;
  overflow: hidden;
  background: var(--bg-deep);
}

.stage-live2d--liteavatar {
  background: #000;
}

.stage-live2d--liteavatar .stage-live2d__controls {
  opacity: 0.4;
}

.stage-live2d--liteavatar:hover .stage-live2d__controls,
.stage-live2d--liteavatar:focus-within .stage-live2d__controls {
  opacity: 1;
}

.stage-live2d--lights-off {
  background: #000;
}

.stage-live2d__controls {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 6;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  transition: opacity 0.25s ease;
}

.stage-live2d--lights-off .stage-live2d__controls {
  opacity: 0;
}

.stage-live2d--lights-off:hover .stage-live2d__controls,
.stage-live2d--lights-off:focus-within .stage-live2d__controls {
  opacity: 1;
}

.stage-live2d__lights,
.stage-live2d__back {
  padding: 4px 10px;
  border: 1px solid rgba(255, 255, 255, 0.15);
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.45);
  color: rgba(255, 255, 255, 0.85);
  font-size: 11px;
  cursor: pointer;
  backdrop-filter: blur(8px);
  transition: background 0.2s, border-color 0.2s, opacity 0.2s;
}

.stage-live2d--liteavatar > .stage-live2d__back {
  position: absolute;
  top: auto;
  left: auto;
  right: 10px;
  bottom: 10px;
  z-index: 6;
  opacity: 0.35;
}

.stage-live2d--liteavatar:hover > .stage-live2d__back {
  opacity: 1;
}

.stage-live2d__lights:hover,
.stage-live2d__back:hover {
  background: rgba(0, 0, 0, 0.6);
  border-color: rgba(var(--accent-rgb), 0.45);
}

.live2d-fade-enter-active,
.live2d-fade-leave-active {
  transition: opacity 0.28s ease;
}

.live2d-fade-enter-from,
.live2d-fade-leave-to {
  opacity: 0;
}

.stage-char__float {
  width: 100%;
  height: 100%;
  animation: stageFloat 4.5s ease-in-out infinite;
  will-change: transform;
}

.stage-char__float--paused {
  animation: none;
}

.stage-char:nth-child(3n) .stage-char__float { animation-delay: -1.2s; }
.stage-char:nth-child(3n+1) .stage-char__float { animation-delay: -2.4s; }
.stage-char:nth-child(3n+2) .stage-char__float { animation-delay: -0.6s; }

@keyframes stageFloat {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-6px); }
}

/* 语音/回复中：微摇动 */
.stage-char--speaking:not(.stage-char--dragging) .stage-char__float,
.stage-char--voicing:not(.stage-char--dragging) .stage-char__float {
  animation: stageSpeakSway 2.4s ease-in-out infinite;
}

@keyframes stageSpeakSway {
  0%, 100% { transform: translateY(0) rotate(0deg); }
  25% { transform: translateY(-4px) rotate(-1.2deg); }
  50% { transform: translateY(-7px) rotate(0.6deg); }
  75% { transform: translateY(-3px) rotate(1.1deg); }
}

.stage-char__card {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  height: 100%;
  padding: 14px 12px 12px;
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  box-shadow: var(--shadow-md), var(--highlight-top);
  overflow: hidden;
  transition: border-color 0.25s ease, box-shadow 0.25s ease;
}

.stage-char__glow {
  pointer-events: none;
  position: absolute;
  inset: -30%;
  opacity: 0;
  background: radial-gradient(
    circle at 50% 35%,
    rgba(var(--accent-rgb), 0.38),
    rgba(var(--accent-rgb), 0.08) 42%,
    transparent 68%
  );
  transition: opacity 0.3s ease;
}

.stage-char--speaking .stage-char__card {
  border-color: rgba(var(--accent-rgb), 0.55);
  box-shadow:
    0 0 0 1px rgba(var(--accent-rgb), 0.22),
    0 10px 32px rgba(var(--accent-rgb), 0.28);
}

.stage-char--speaking .stage-char__glow {
  opacity: 1;
  animation: stageSpeakBreath 2s ease-in-out infinite;
}

.stage-char--voicing .stage-char__card {
  border-color: rgba(var(--accent-rgb), 0.75);
  box-shadow:
    0 0 0 1px rgba(var(--accent-rgb), 0.35),
    0 0 28px rgba(var(--accent-rgb), 0.42),
    0 12px 36px rgba(var(--accent-rgb), 0.3);
  animation: stageCardPulse 1.8s ease-in-out infinite;
}

.stage-char--voicing .stage-char__glow {
  animation: stageSpeakBreath 1.4s ease-in-out infinite;
}

.stage-char--voicing .stage-char__avatar {
  box-shadow: 0 0 0 2px rgba(var(--accent-rgb), 0.45), 0 0 18px rgba(var(--accent-rgb), 0.35);
}

@keyframes stageSpeakBreath {
  0%, 100% { opacity: 0.35; transform: scale(0.92); }
  50% { opacity: 0.95; transform: scale(1.05); }
}

@keyframes stageCardPulse {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.015); }
}

@media (prefers-reduced-motion: reduce) {
  .stage-char__float,
  .stage-char--speaking .stage-char__float,
  .stage-char--voicing .stage-char__float,
  .stage-char--speaking .stage-char__glow,
  .stage-char--voicing .stage-char__glow,
  .stage-char--voicing .stage-char__card {
    animation: none !important;
  }
}

.stage-char__avatar {
  width: 72px;
  height: 72px;
  border-radius: var(--radius-md);
  overflow: hidden;
  flex-shrink: 0;
  margin-bottom: 10px;
  box-shadow: var(--shadow-sm);
  border: 2px solid rgba(255, 255, 255, 0.06);
}

.stage-char__avatar img,
.stage-char__avatar span {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  object-fit: cover;
  font-size: 28px;
  font-weight: 700;
  color: #fff;
}

.stage-char__body {
  width: 100%;
  text-align: center;
  flex: 1;
  display: flex;
  flex-direction: column;
}

.stage-char__name {
  margin: 0 0 2px;
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.3;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-char__realname {
  margin: 0 0 4px;
  font-size: 11px;
  color: var(--text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-char__meta {
  margin: 0 0 6px;
  font-size: 11px;
  color: var(--accent);
}

.stage-char__personality {
  margin: 0 0 8px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
  min-height: 66px;
  text-align: left;
}

.stage-char__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  justify-content: center;
  margin-bottom: 6px;
}

.stage-char__tag {
  font-size: 10px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 500;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-char__tag--hobby {
  background: var(--pink-soft, rgba(236, 72, 153, 0.12));
  color: var(--pink, #ec4899);
}

.stage-char__badge {
  display: inline-block;
  margin-top: auto;
  font-size: 10px;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: rgba(var(--accent-rgb), 0.2);
  color: var(--accent);
  border: 1px solid rgba(var(--accent-rgb), 0.35);
  animation: pulse 1.5s ease-in-out infinite;
}

.stage-char__badge--voice {
  background: rgba(var(--accent-rgb), 0.32);
  border-color: rgba(var(--accent-rgb), 0.55);
  box-shadow: 0 0 12px rgba(var(--accent-rgb), 0.35);
}

.stage-char__tap-hint {
  display: block;
  margin-top: auto;
  font-size: 9px;
  color: var(--text-muted);
  opacity: 0.75;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.55; }
}

@media (max-width: 1100px) {
  .free-chat-stage {
    flex: 0 0 340px;
    width: 340px;
  }
}

@media (max-width: 900px) {
  .free-chat-stage {
    display: none;
  }
}
</style>

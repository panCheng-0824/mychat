<!--
  群聊创建页 — 三步向导 + 实时预览
-->
<template>
  <div class="group-create">
    <!-- 页头 -->
    <header class="page-header">
      <div class="page-header__text">
        <h1>创建群聊</h1>
        <p>设定讨论主题，邀请 AI 角色加入多角色对话</p>
      </div>
      <router-link to="/chat" class="btn-ghost btn-sm page-header__back">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/></svg>
        返回
      </router-link>
    </header>

    <!-- 步骤指示器 -->
    <nav class="stepper" aria-label="创建步骤">
      <button
        v-for="(s, i) in steps"
        :key="s.key"
        type="button"
        class="stepper__item"
        :class="{
          'stepper__item--active': step === i + 1,
          'stepper__item--done': step > i + 1,
        }"
        :disabled="i + 1 > maxReachableStep"
        @click="goToStep(i + 1)"
      >
        <span class="stepper__dot">
          <svg v-if="step > i + 1" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="M20 6L9 17l-5-5"/></svg>
          <span v-else>{{ i + 1 }}</span>
        </span>
        <span class="stepper__label">{{ s.label }}</span>
      </button>
    </nav>

    <div class="group-create__layout">
      <!-- 主表单区 -->
      <main class="group-create__main">
        <Transition name="step-fade" mode="out-in">
          <!-- Step 1: 基本信息 -->
          <section v-if="step === 1" key="step1" class="step-panel">
            <h2 class="step-panel__title">基本信息</h2>
            <p class="step-panel__desc">为你的学习小组取个名字，并描述讨论主题</p>

            <div class="form-field">
              <div class="form-field__head">
                <label for="group-name">群聊名称 <span class="required">*</span></label>
                <span class="char-count" :class="{ 'char-count--warn': form.name.length >= 28 }">{{ form.name.length }}/30</span>
              </div>
              <input
                id="group-name"
                v-model="form.name"
                placeholder="例如：量子物理学习小组"
                maxlength="30"
                class="form-input"
                :class="{ 'form-input--error': touched.name && !form.name.trim() }"
                @blur="touched.name = true"
              />
              <p v-if="touched.name && !form.name.trim()" class="field-error">请输入群聊名称</p>
            </div>

            <div class="form-field">
              <div class="form-field__head">
                <label for="group-topic">学习主题 <span class="required">*</span></label>
                <span class="char-count" :class="{ 'char-count--warn': form.topic.length >= 90 }">{{ form.topic.length }}/100</span>
              </div>
              <input
                id="group-topic"
                v-model="form.topic"
                placeholder="例如：深入理解量子纠缠与贝尔不等式"
                maxlength="100"
                class="form-input"
                :class="{ 'form-input--error': touched.topic && !form.topic.trim() }"
                @blur="touched.topic = true"
              />
              <p v-if="touched.topic && !form.topic.trim()" class="field-error">请输入学习主题</p>
            </div>

            <div class="form-field">
              <div class="form-field__head">
                <label for="group-scenario">场景描述</label>
                <span class="char-count optional">可选</span>
              </div>
              <textarea
                id="group-scenario"
                v-model="form.scenario"
                placeholder="描述讨论场景与氛围，帮助 AI 角色更好地融入对话…"
                rows="4"
                maxlength="300"
                class="form-input"
              />
              <p class="field-hint">场景描述会注入角色提示词，让讨论更沉浸</p>
            </div>

            <!-- FP17：群聊配置参数 -->
            <div class="form-field">
              <div class="form-field__head">
                <label for="group-max-parallel">最大并行回复数</label>
              </div>
              <input
                id="group-max-parallel"
                v-model.number="form.max_parallel_responders"
                type="number"
                min="1"
                max="10"
                class="form-input"
                style="width: 120px;"
              />
              <p class="field-hint">同一轮次最多允许多少个 AI 同时回复（1-10，默认 3）</p>
            </div>

            <div class="form-field">
              <div class="form-field__head">
                <label for="group-history-limit">历史消息上限</label>
              </div>
              <input
                id="group-history-limit"
                v-model.number="form.history_message_limit"
                type="number"
                min="1"
                max="50"
                class="form-input"
                style="width: 120px;"
              />
              <p class="field-hint">群聊上下文中保留的最大历史消息数（1-50，默认 10）</p>
            </div>
          </section>

          <!-- Step 2: 选择角色 -->
          <section v-else-if="step === 2" key="step2" class="step-panel">
            <div class="step-panel__head-row">
              <div>
                <h2 class="step-panel__title">选择角色</h2>
                <p class="step-panel__desc">至少选择 2 个 AI 角色参与讨论，可指定一位主持人</p>
              </div>
              <div v-if="agents.length > 0" class="selection-actions">
                <button type="button" class="btn-text" @click="selectAll" :disabled="selected.size === filteredAgents.length">全选</button>
                <span class="selection-actions__sep">·</span>
                <button type="button" class="btn-text" @click="clearSelection" :disabled="selected.size === 0">清空</button>
              </div>
            </div>

            <!-- 搜索 -->
            <div v-if="agents.length > 3" class="search-bar">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="M21 21l-4.35-4.35"/></svg>
              <input v-model="searchQuery" placeholder="搜索角色名称或标签…" class="search-bar__input" />
              <button v-if="searchQuery" type="button" class="search-bar__clear" @click="searchQuery = ''">×</button>
            </div>

            <!-- 加载 / 空态 -->
            <div v-if="loading" class="state-box">
              <span class="spinner spinner--accent" />
              <span>加载角色列表…</span>
            </div>
            <div v-else-if="agents.length === 0" class="state-box state-box--empty">
              <span class="state-box__icon">
                <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
              </span>
              <p class="state-box__title">还没有 AI 角色</p>
              <p class="state-box__desc">创建至少 2 个角色后才能组建群聊</p>
              <router-link to="/agents" class="btn-primary btn-sm">去创建角色</router-link>
            </div>
            <div v-else-if="filteredAgents.length === 0" class="state-box">
              <p>没有匹配「{{ searchQuery }}」的角色</p>
              <button type="button" class="btn-text" @click="searchQuery = ''">清除搜索</button>
            </div>

            <!-- 角色卡片网格 -->
            <div v-else class="agent-grid">
              <div
                v-for="(a, i) in filteredAgents"
                :key="a.id"
                class="agent-card"
                :class="{
                  'agent-card--selected': selected.has(a.id),
                  'agent-card--host': hostId === a.id,
                }"
                :style="{ animationDelay: i * 0.04 + 's' }"
                role="checkbox"
                :aria-checked="selected.has(a.id)"
                tabindex="0"
                @click="toggle(a.id)"
                @keydown.enter.space.prevent="toggle(a.id)"
              >
                <div class="agent-card__check">
                  <svg v-if="selected.has(a.id)" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="M20 6L9 17l-5-5"/></svg>
                </div>

                <div class="agent-card__avatar">
                  <img v-if="a.avatar" :src="a.avatar" alt="" />
                  <span v-else :style="{ background: avatarGradient(a.name) }">{{ a.name.charAt(0) }}</span>
                </div>

                <div class="agent-card__body">
                  <div class="agent-card__name-row">
                    <span class="agent-card__name">{{ a.nickname || a.name }}</span>
                    <span v-if="a.gender" class="agent-card__gender">{{ genderIcon(a.gender) }}</span>
                  </div>
                  <p v-if="a.personality" class="agent-card__personality">{{ a.personality }}</p>
                  <div v-if="agentTags(a).length" class="agent-card__tags">
                    <span v-for="t in agentTags(a).slice(0, 3)" :key="t" class="agent-card__tag">{{ t }}</span>
                  </div>
                </div>

                <button
                  v-if="selected.has(a.id)"
                  type="button"
                  class="agent-card__host-btn"
                  :class="{ 'agent-card__host-btn--active': hostId === a.id }"
                  :title="hostId === a.id ? '当前主持人' : '设为主持人'"
                  @click.stop="setHost(a.id)"
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l2.4 7.4H22l-6.2 4.5 2.4 7.4L12 17l-6.2 4.3 2.4-7.4L2 9.4h7.6z"/></svg>
                  <span>{{ hostId === a.id ? '主持人' : '设为主持' }}</span>
                </button>
              </div>
            </div>

            <!-- 选择进度 -->
            <div class="selection-progress" :class="{ 'selection-progress--ok': selected.size >= 2 }">
              <div class="selection-progress__bar">
                <div class="selection-progress__fill" :style="{ width: Math.min(selected.size / 2 * 100, 100) + '%' }" />
              </div>
              <span class="selection-progress__text">
                已选 <strong>{{ selected.size }}</strong> 个角色
                <template v-if="selected.size < 2">，还需 {{ 2 - selected.size }} 个</template>
                <template v-else>，可以进入下一步</template>
              </span>
            </div>
          </section>

          <!-- Step 3: 确认 -->
          <section v-else key="step3" class="step-panel">
            <h2 class="step-panel__title">确认创建</h2>
            <p class="step-panel__desc">检查以下信息，确认无误后创建群聊</p>

            <div class="confirm-card">
              <div class="confirm-card__header">
                <div class="confirm-card__icon">
                  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
                </div>
                <div>
                  <h3 class="confirm-card__name">{{ form.name }}</h3>
                  <p class="confirm-card__topic">{{ form.topic }}</p>
                </div>
              </div>

              <div v-if="form.scenario" class="confirm-card__scenario">
                <span class="confirm-card__label">场景</span>
                <p>{{ form.scenario }}</p>
              </div>

              <div class="confirm-card__members">
                <span class="confirm-card__label">成员 ({{ selectedAgents.length }})</span>
                <div class="confirm-card__avatars">
                  <div
                    v-for="a in selectedAgents"
                    :key="a.id"
                    class="confirm-card__member"
                    :class="{ 'confirm-card__member--host': hostId === a.id }"
                  >
                    <div class="confirm-card__member-avatar" :style="a.avatar ? {} : { background: avatarGradient(a.name) }">
                      <img v-if="a.avatar" :src="a.avatar" alt="" />
                      <span v-else>{{ a.name.charAt(0) }}</span>
                    </div>
                    <span class="confirm-card__member-name">{{ a.nickname || a.name }}</span>
                    <span v-if="hostId === a.id" class="confirm-card__host-badge">主持</span>
                  </div>
                </div>
              </div>
            </div>

            <p v-if="errorMsg" class="submit-error">{{ errorMsg }}</p>
          </section>
        </Transition>
      </main>

      <!-- 右侧实时预览（桌面端） -->
      <aside v-if="step < 3" class="preview-panel">
        <div class="preview-panel__inner">
          <span class="preview-panel__eyebrow">实时预览</span>
          <div class="preview-card">
            <div class="preview-card__header">
              <div class="preview-card__icon">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
              </div>
              <div class="preview-card__titles">
                <h3>{{ form.name || '群聊名称' }}</h3>
                <p>{{ form.topic || '学习主题将显示在这里' }}</p>
              </div>
            </div>
            <div v-if="form.scenario" class="preview-card__scenario">{{ form.scenario }}</div>
            <div class="preview-card__members">
              <template v-if="selectedAgents.length">
                <div
                  v-for="a in selectedAgents"
                  :key="a.id"
                  class="preview-card__member-dot"
                  :title="a.nickname || a.name"
                  :style="a.avatar ? { backgroundImage: `url(${a.avatar})` } : { background: avatarGradient(a.name) }"
                />
              </template>
              <span v-else class="preview-card__placeholder">选择角色后将在此显示</span>
            </div>
          </div>
          <ul class="preview-panel__tips">
            <li>群聊至少需要 2 个 AI 角色</li>
            <li>主持人负责引导讨论节奏</li>
            <li>场景描述可增强角色沉浸感</li>
          </ul>
        </div>
      </aside>
    </div>

    <!-- 底部操作栏 -->
    <footer class="action-bar">
      <button v-if="step > 1" type="button" class="btn-ghost" @click="prevStep">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/></svg>
        上一步
      </button>
      <div v-else class="action-bar__spacer" />

      <button
        v-if="step < 3"
        type="button"
        class="btn-primary"
        :disabled="!canProceed"
        @click="nextStep"
      >
        下一步
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14"/><path d="M12 5l7 7-7 7"/></svg>
      </button>
      <button
        v-else
        type="button"
        class="btn-primary btn-primary--glow"
        :disabled="submitting || selected.size < 2"
        @click="handleCreate"
      >
        <span v-if="!submitting">创建群聊</span>
        <span v-else class="btn-loading"><span class="spinner" />创建中…</span>
      </button>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import client from '../api/client';
import { useChatStore } from '../stores/chatStore';
import type { Agent, Group, ApiResponse } from '../types';
import { avatarGradient } from '../utils/avatar';

const router = useRouter();
const store = useChatStore();

const steps = [
  { key: 'info', label: '基本信息' },
  { key: 'agents', label: '选择角色' },
  { key: 'confirm', label: '确认创建' },
];

const step = ref(1);
const agents = ref<Agent[]>([]);
const loading = ref(false);
const submitting = ref(false);
const selected = ref<Set<number>>(new Set());
const hostId = ref<number | null>(null);
const searchQuery = ref('');
const errorMsg = ref('');
const touched = reactive({ name: false, topic: false });
const form = reactive({ name: '', topic: '', scenario: '', max_parallel_responders: 3, history_message_limit: 10 });

const filteredAgents = computed(() => {
  const base = agents.value.filter(a => a.charType !== 'USER');
  const q = searchQuery.value.trim().toLowerCase();
  if (!q) return base;
  return base.filter(a => {
    const name = (a.nickname || a.name).toLowerCase();
    const tags = agentTags(a).join(' ').toLowerCase();
    return name.includes(q) || tags.includes(q) || (a.personality || '').toLowerCase().includes(q);
  });
});

const selectedAgents = computed(() =>
  agents.value.filter(a => selected.value.has(a.id))
);

const maxReachableStep = computed(() => {
  if (!form.name.trim() || !form.topic.trim()) return 1;
  if (selected.value.size < 2) return 2;
  return 3;
});

const canProceed = computed(() => {
  if (step.value === 1) return form.name.trim().length > 0 && form.topic.trim().length > 0;
  if (step.value === 2) return selected.value.size >= 2;
  return true;
});

function parseTags(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw as string[];
  if (typeof raw === 'string' && raw) return raw.split(/[,，]/).map(s => s.trim()).filter(Boolean);
  return [];
}

function normalizeAgent(a: Record<string, unknown>): Agent {
  return {
    id: a.id as number,
    name: (a.name as string) || '',
    systemPrompt: (a.systemPrompt as string) || (a.system_prompt as string) || '',
    tags: parseTags(a.tags),
    avatar: (a.avatar as string) || '',
    nickname: (a.nickname as string) || '',
    gender: (a.gender as string) || '',
    birthDate: (a.birthDate as string) || (a.birth_date as string) || '',
    hobbies: parseTags(a.hobbies),
    personality: (a.personality as string) || '',
    charType: ((a.charType as string) || (a.char_type as string) || 'AI') as 'AI' | 'USER',
  };
}

function agentTags(a: Agent): string[] {
  return parseTags(a.tags);
}

function genderIcon(g: string): string {
  return ({ '男': '♂', '女': '♀', '其他': '⚧' })[g] || g;
}

onMounted(async () => {
  loading.value = true;
  try {
    const res = await client.get<ApiResponse<Agent[]>>('/agents', { params: { session_id: sessionId(), char_type: 'AI' } });
    if (res.data.code === 200 && Array.isArray(res.data.data)) {
      agents.value = res.data.data.map(a => normalizeAgent(a as unknown as Record<string, unknown>));
    }
  } catch (e) {
    console.error('[GroupCreate] 加载角色失败', e);
  } finally {
    loading.value = false;
  }
});

function toggle(id: number) {
  const s = new Set(selected.value);
  if (s.has(id)) {
    s.delete(id);
    if (hostId.value === id) {
      hostId.value = s.size > 0 ? [...s][0] : null;
    }
  } else {
    s.add(id);
    if (s.size === 1) hostId.value = id;
  }
  selected.value = s;
}

function setHost(id: number) {
  if (selected.value.has(id)) hostId.value = id;
}

function selectAll() {
  selected.value = new Set(filteredAgents.value.map(a => a.id));
  if (!hostId.value || !selected.value.has(hostId.value)) {
    hostId.value = filteredAgents.value[0]?.id ?? null;
  }
}

function clearSelection() {
  selected.value = new Set();
  hostId.value = null;
}

function goToStep(n: number) {
  if (n <= maxReachableStep.value) step.value = n;
}

function nextStep() {
  if (step.value === 1) {
    touched.name = true;
    touched.topic = true;
    if (!canProceed.value) return;
  }
  if (step.value < 3 && canProceed.value) step.value++;
}

function prevStep() {
  if (step.value > 1) step.value--;
}

function sessionId(): string {
  let id = localStorage.getItem('chat_session_id');
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem('chat_session_id', id);
  }
  return id;
}

async function handleCreate() {
  if (selected.value.size < 2) return;
  submitting.value = true;
  errorMsg.value = '';
  try {
    const res = await client.post<ApiResponse<Group>>('/groups', {
      name: form.name.trim(),
      topic: form.topic.trim(),
      scenario: form.scenario.trim(),
      max_parallel_responders: form.max_parallel_responders,
      history_message_limit: form.history_message_limit,
      member_ids: [...selected.value],
      host_agent_id: hostId.value,
      session_id: sessionId(),
    });
    if (res.data.code === 200 && res.data.data) {
      store.setCurrentGroup(res.data.data.groupId);
      router.push('/chat');
    } else {
      errorMsg.value = res.data.message || '创建失败，请重试';
    }
  } catch (e) {
    console.error('[GroupCreate] 创建失败', e);
    errorMsg.value = '网络异常，创建失败';
  } finally {
    submitting.value = false;
  }
}
</script>

<style scoped>
.group-create {
  display: flex;
  flex-direction: column;
  height: 100%;
  max-width: 960px;
  margin: 0 auto;
  padding: 28px 32px 0;
  overflow: hidden;
  animation: fadeInUp 0.4s var(--ease-out) both;
}

/* ---- 页头 ---- */
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 24px;
  flex-shrink: 0;
}
.page-header h1 {
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--text-primary);
}
.page-header p {
  color: var(--text-secondary);
  font-size: 14px;
  margin-top: 4px;
  line-height: 1.6;
}
.page-header__back {
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

/* ---- 步骤指示器 ---- */
.stepper {
  display: flex;
  gap: 0;
  margin-bottom: 28px;
  flex-shrink: 0;
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  padding: 6px;
}
.stepper__item {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 10px 12px;
  border: none;
  background: transparent;
  border-radius: var(--radius-md);
  cursor: pointer;
  font-family: var(--font-sans);
  font-size: 13px;
  font-weight: 500;
  color: var(--text-muted);
  transition: all 0.2s var(--ease-out);
}
.stepper__item:disabled {
  cursor: default;
  opacity: 0.5;
}
.stepper__item:not(:disabled):hover {
  color: var(--text-secondary);
  background: var(--bg-hover);
}
.stepper__item--active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}
.stepper__item--done {
  color: var(--success);
}
.stepper__dot {
  width: 24px;
  height: 24px;
  border-radius: var(--radius-full);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  background: var(--bg-elevated);
  border: 1.5px solid var(--border);
  flex-shrink: 0;
  transition: all 0.2s var(--ease-out);
}
.stepper__item--active .stepper__dot {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}
.stepper__item--done .stepper__dot {
  background: rgba(var(--success-rgb), 0.15);
  border-color: var(--success);
  color: var(--success);
}
.stepper__label {
  white-space: nowrap;
}

/* ---- 布局 ---- */
.group-create__layout {
  flex: 1;
  display: flex;
  gap: 28px;
  min-height: 0;
  overflow: hidden;
}
.group-create__main {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding-bottom: 16px;
  padding-right: 4px;
}

/* ---- 步骤面板 ---- */
.step-panel {
  animation: fadeInUp 0.35s var(--ease-out) both;
}
.step-panel__head-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}
.step-panel__title {
  font-size: 17px;
  font-weight: 700;
  color: var(--text-primary);
  margin-bottom: 4px;
}
.step-panel__desc {
  font-size: 13.5px;
  color: var(--text-secondary);
  line-height: 1.6;
}

/* ---- 表单 ---- */
.form-field { margin-bottom: 20px; }
.form-field__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}
.form-field label {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}
.required { color: var(--error); }
.char-count {
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.char-count--warn { color: var(--warning); }
.char-count.optional { font-style: italic; }
.form-input {
  width: 100%;
  padding: 11px 14px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 14px;
  outline: none;
  resize: vertical;
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.form-input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.form-input--error {
  border-color: var(--error);
  box-shadow: 0 0 0 3px rgba(var(--error-rgb), 0.12);
}
.field-error {
  font-size: 12px;
  color: var(--error);
  margin-top: 5px;
}
.field-hint {
  font-size: 12px;
  color: var(--text-muted);
  margin-top: 5px;
}

/* ---- 搜索 ---- */
.search-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 14px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  margin-bottom: 16px;
  color: var(--text-muted);
}
.search-bar__input {
  flex: 1;
  border: none;
  background: transparent;
  padding: 10px 0;
  font-family: var(--font-sans);
  font-size: 14px;
  color: var(--text-primary);
  outline: none;
}
.search-bar__clear {
  background: none;
  border: none;
  color: var(--text-muted);
  font-size: 18px;
  cursor: pointer;
  padding: 0 4px;
  line-height: 1;
}
.search-bar__clear:hover { color: var(--text-primary); }

/* ---- 选择操作 ---- */
.selection-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.selection-actions__sep { color: var(--text-muted); font-size: 12px; }
.btn-text {
  background: none;
  border: none;
  color: var(--accent);
  font-family: var(--font-sans);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  padding: 4px 0;
  transition: opacity 0.15s;
}
.btn-text:disabled { opacity: 0.35; cursor: not-allowed; }
.btn-text:not(:disabled):hover { text-decoration: underline; }

/* ---- 状态框 ---- */
.state-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 48px 24px;
  text-align: center;
  color: var(--text-secondary);
  font-size: 14px;
}
.state-box--empty { padding: 56px 24px; }
.state-box__icon {
  color: var(--text-muted);
  opacity: 0.6;
  margin-bottom: 4px;
}
.state-box__title {
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
}
.state-box__desc {
  font-size: 13px;
  color: var(--text-muted);
  margin-bottom: 8px;
}

/* ---- 角色卡片网格 ---- */
.agent-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 10px;
}
.agent-card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 14px;
  background: var(--bg-surface);
  border: 1.5px solid var(--border-light);
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: all 0.2s var(--ease-out);
  animation: fadeInUp 0.35s var(--ease-out) both;
  outline: none;
}
.agent-card:hover {
  border-color: var(--text-muted);
  transform: translateY(-1px);
  box-shadow: var(--shadow-sm);
}
.agent-card:focus-visible {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.agent-card--selected {
  border-color: var(--accent);
  background: var(--accent-soft);
  box-shadow: 0 0 0 1px rgba(var(--accent-rgb), 0.2);
}
.agent-card--host {
  box-shadow: 0 0 0 1px rgba(var(--accent-rgb), 0.3), var(--shadow-glow);
}
.agent-card__check {
  position: absolute;
  top: 10px;
  right: 10px;
  width: 20px;
  height: 20px;
  border-radius: var(--radius-full);
  border: 1.5px solid var(--border);
  background: var(--bg-elevated);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  transition: all 0.15s ease;
}
.agent-card--selected .agent-card__check {
  background: var(--accent);
  border-color: var(--accent);
}
.agent-card__avatar {
  width: 44px;
  height: 44px;
  border-radius: var(--radius-full);
  overflow: hidden;
  flex-shrink: 0;
}
.agent-card__avatar img,
.agent-card__avatar span {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  object-fit: cover;
  font-size: 17px;
  font-weight: 700;
  color: #fff;
}
.agent-card__body { flex: 1; min-width: 0; padding-right: 20px; }
.agent-card__name-row {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-bottom: 3px;
}
.agent-card__name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.agent-card__gender { font-size: 12px; color: var(--accent); }
.agent-card__personality {
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin-bottom: 6px;
}
.agent-card__tags { display: flex; flex-wrap: wrap; gap: 4px; }
.agent-card__tag {
  font-size: 10px;
  padding: 2px 7px;
  border-radius: var(--radius-full);
  background: rgba(var(--accent-rgb), 0.12);
  color: var(--accent);
  font-weight: 500;
}
.agent-card__host-btn {
  position: absolute;
  bottom: 10px;
  right: 10px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text-muted);
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}
.agent-card__host-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
}
.agent-card__host-btn--active {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}

/* ---- 选择进度 ---- */
.selection-progress {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 20px;
  padding: 12px 16px;
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
}
.selection-progress__bar {
  width: 48px;
  height: 4px;
  background: var(--border);
  border-radius: var(--radius-full);
  overflow: hidden;
  flex-shrink: 0;
}
.selection-progress__fill {
  height: 100%;
  background: var(--text-muted);
  border-radius: var(--radius-full);
  transition: width 0.3s var(--ease-out), background 0.3s;
}
.selection-progress--ok .selection-progress__fill { background: var(--success); }
.selection-progress__text {
  font-size: 13px;
  color: var(--text-secondary);
}
.selection-progress__text strong { color: var(--text-primary); }

/* ---- 确认卡片 ---- */
.confirm-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  padding: 20px;
  animation: scaleIn 0.35s var(--ease-out) both;
}
.confirm-card__header {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  margin-bottom: 16px;
}
.confirm-card__icon {
  width: 44px;
  height: 44px;
  border-radius: var(--radius-md);
  background: var(--accent-soft);
  color: var(--accent);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.confirm-card__name {
  font-size: 18px;
  font-weight: 700;
  color: var(--text-primary);
  margin-bottom: 4px;
}
.confirm-card__topic {
  font-size: 14px;
  color: var(--text-secondary);
  line-height: 1.5;
}
.confirm-card__label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 8px;
}
.confirm-card__scenario {
  padding: 12px 14px;
  background: var(--bg-elevated);
  border-radius: var(--radius-sm);
  margin-bottom: 16px;
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.6;
}
.confirm-card__avatars {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.confirm-card__member {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px 6px 6px;
  background: var(--bg-elevated);
  border-radius: var(--radius-full);
  border: 1px solid var(--border-light);
}
.confirm-card__member--host {
  border-color: rgba(var(--accent-rgb), 0.4);
  background: var(--accent-soft);
}
.confirm-card__member-avatar {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-full);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  color: #fff;
}
.confirm-card__member-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.confirm-card__member-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}
.confirm-card__host-badge {
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: var(--radius-full);
  background: var(--accent);
  color: #fff;
}
.submit-error {
  margin-top: 16px;
  padding: 10px 14px;
  background: rgba(var(--error-rgb), 0.1);
  border: 1px solid rgba(var(--error-rgb), 0.25);
  border-radius: var(--radius-sm);
  color: var(--error);
  font-size: 13px;
}

/* ---- 预览面板 ---- */
.preview-panel {
  width: 260px;
  flex-shrink: 0;
  overflow-y: auto;
  padding-bottom: 16px;
}
.preview-panel__inner {
  position: sticky;
  top: 0;
}
.preview-panel__eyebrow {
  display: block;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  margin-bottom: 10px;
}
.preview-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  padding: 16px;
  transition: all 0.3s var(--ease-out);
}
.preview-card__header {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 12px;
}
.preview-card__icon {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.preview-card__titles h3 {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 170px;
}
.preview-card__titles p {
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.preview-card__scenario {
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.5;
  padding: 8px 10px;
  background: var(--bg-elevated);
  border-radius: var(--radius-sm);
  margin-bottom: 12px;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.preview-card__members {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-height: 32px;
}
.preview-card__member-dot {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-full);
  background-size: cover;
  background-position: center;
  border: 2px solid var(--bg-surface);
  box-shadow: 0 0 0 1px var(--border);
  transition: transform 0.2s var(--ease-spring);
}
.preview-card__member-dot:hover { transform: scale(1.15); }
.preview-card__placeholder {
  font-size: 12px;
  color: var(--text-muted);
  font-style: italic;
}
.preview-panel__tips {
  margin-top: 16px;
  padding-left: 16px;
  list-style: disc;
}
.preview-panel__tips li {
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.8;
}

/* ---- 底部操作栏 ---- */
.action-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 0 24px;
  border-top: 1px solid var(--border);
  flex-shrink: 0;
  background: var(--bg-deep);
}
.action-bar__spacer { flex: 1; }

/* ---- 按钮 ---- */
.btn-ghost {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  background: transparent;
  border: 1px solid var(--border);
  color: var(--text-secondary);
  font-family: var(--font-sans);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  text-decoration: none;
  transition: all 0.15s ease;
}
.btn-ghost:hover {
  border-color: var(--text-muted);
  color: var(--text-primary);
  background: var(--bg-hover);
}
.btn-sm { padding: 7px 14px; font-size: 13px; }
.btn-primary {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 11px 22px;
  border-radius: var(--radius-md);
  background: var(--accent);
  color: #fff;
  border: none;
  font-family: var(--font-sans);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s var(--ease-out);
  box-shadow: 0 0 16px var(--accent-glow);
  text-decoration: none;
}
.btn-primary:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 0 24px var(--accent-glow), 0 4px 14px rgba(var(--accent-rgb), 0.25);
}
.btn-primary:active:not(:disabled) { transform: translateY(0) scale(0.98); }
.btn-primary:disabled { opacity: 0.4; cursor: not-allowed; transform: none; box-shadow: none; }
.btn-primary--glow { padding: 12px 28px; font-size: 15px; }
.btn-loading { display: flex; align-items: center; gap: 8px; }

.spinner {
  width: 16px;
  height: 16px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
  flex-shrink: 0;
}
.spinner--accent {
  border-color: var(--border);
  border-top-color: var(--accent);
}

/* ---- 过渡 ---- */
.step-fade-enter-active,
.step-fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}
.step-fade-enter-from {
  opacity: 0;
  transform: translateX(12px);
}
.step-fade-leave-to {
  opacity: 0;
  transform: translateX(-12px);
}

/* ---- 响应式 ---- */
@media (max-width: 768px) {
  .group-create { padding: 20px 16px 0; }
  .page-header h1 { font-size: 19px; }
  .stepper__label { display: none; }
  .stepper__item { padding: 8px; }
  .preview-panel { display: none; }
  .agent-grid { grid-template-columns: 1fr; }
  .step-panel__head-row { flex-direction: column; }
  .action-bar { padding-bottom: 16px; }
}

@media (max-width: 1024px) {
  .preview-panel { width: 220px; }
}
</style>

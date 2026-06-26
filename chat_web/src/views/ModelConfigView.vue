<!--
  模型配置页 — CRUD + 连通性测试
-->
<template>
  <div class="model-config">
    <header class="page-header">
      <div>
        <h1>模型配置</h1>
        <p>管理 Anthropic / OpenAI 兼容接口，并为角色绑定不同模型</p>
      </div>
      <button class="btn-primary" @click="openCreateForm">+ 新建配置</button>
    </header>

    <div v-if="loading" class="state-box"><span class="spinner" /> 加载中…</div>
    <div v-else-if="!configs.length" class="state-box state-box--empty">
      <span class="state-box__icon">
        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M12 2a4 4 0 0 1 4 4c0 1.95-1.4 3.58-3.25 3.93L12 22l-.75-12.07A4.001 4.001 0 0 1 12 2z"/><path d="M9 6.5h6"/><path d="M10 9.5h4"/></svg>
      </span>
      <p class="state-box__title">暂无模型配置</p>
      <p class="state-box__desc">添加 API 配置后，可在角色管理中为每个 AI 角色绑定模型</p>
      <button class="btn-primary btn-sm" @click="openCreateForm">添加第一个配置</button>
    </div>

    <div v-else class="config-list">
      <div v-for="(c, i) in configs" :key="c.id" class="config-card spotlight-card card-stagger" :style="{ animationDelay: i * 0.04 + 's' }">
        <div class="config-card__main">
          <div class="config-card__icon" :class="'config-card__icon--' + c.provider">
            {{ c.provider === 'anthropic' ? 'A' : 'O' }}
          </div>
          <div class="config-card__body">
            <div class="config-card__head">
              <span class="config-card__name">{{ c.name }}</span>
              <span v-if="c.isDefault" class="config-card__badge config-card__badge--default">默认</span>
              <span class="config-card__badge" :class="'config-card__badge--' + (c.modelType || 'text')">{{ typeLabel(c.modelType) }}</span>
              <span class="config-card__badge">{{ providerLabel(c.provider) }}</span>
            </div>
            <p class="config-card__model">{{ c.model }}</p>
            <p class="config-card__url">{{ c.baseUrl }}</p>
            <p v-if="c.apiKeyMasked" class="config-card__key">Key: {{ c.apiKeyMasked }}</p>
          </div>
        </div>
        <div class="config-card__actions">
          <button class="btn-ghost btn-sm btn-test" :disabled="testingId === c.id" @click="testSaved(c)">
            <span v-if="testingId === c.id" class="spinner spinner--sm" />
            <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
            测试
          </button>
          <button class="btn-ghost btn-sm" @click="openEditForm(c)">编辑</button>
          <button class="btn-ghost btn-sm" :class="{ 'btn-ghost--active': c.isDefault }" :disabled="settingDefaultId === c.id || !!c.isDefault" @click="setDefault(c)">
            <span v-if="settingDefaultId === c.id" class="spinner spinner--sm" />
            {{ c.isDefault ? '已是默认' : '设为默认' }}
          </button>
          <button class="btn-ghost btn-sm btn-ghost--danger" @click="confirmDelete(c)">删除</button>
        </div>
        <div v-if="testResults[c.id]" class="config-card__test-result" :class="testResults[c.id]!.success ? 'test-ok' : 'test-fail'">
          {{ testResults[c.id]!.message }}
          <span v-if="testResults[c.id]!.latencyMs"> · {{ testResults[c.id]!.latencyMs }}ms</span>
        </div>
      </div>
    </div>

    <!-- 新建/编辑弹窗 -->
    <Teleport to="body">
      <div v-if="showForm" class="modal-overlay" data-lenis-prevent @click.self="closeForm">
        <div class="modal form-modal">
          <h2>{{ isEditing ? '编辑模型配置' : '新建模型配置' }}</h2>

          <div class="form-group">
            <label>配置名称 <span class="req">*</span></label>
            <input v-model="form.name" maxlength="40" placeholder="如：DeepSeek 主力 / Claude Sonnet" />
          </div>

          <div class="form-group">
            <label>提供商 <span class="req">*</span></label>
            <select v-model="form.provider">
              <option value="openai">OpenAI 兼容</option>
              <option value="anthropic">Anthropic</option>
            </select>
          </div>

          <div class="form-group">
            <label>模型类型 <span class="req">*</span></label>
            <select v-model="form.model_type">
              <option value="text">Text（文本生成）</option>
              <option value="embedding">Embedding（向量嵌入）</option>
              <option value="asr">ASR（语音识别）</option>
              <option value="tts">TTS（语音合成）</option>
            </select>
          </div>

          <div class="form-group">
            <label>模型名称 <span class="req">*</span></label>
            <input v-model="form.model" placeholder="如 gpt-4o / claude-sonnet-4-20250514" />
          </div>

          <div class="form-group">
            <label>API URL <span class="req">*</span></label>
            <input v-model="form.base_url" placeholder="如 https://api.openai.com/v1" />
            <p class="field-hint">OpenAI 兼容填 /v1 结尾；Anthropic 填 https://api.anthropic.com/v1</p>
          </div>

          <div class="form-group">
            <label>API Key <span class="req">*</span></label>
            <input v-model="form.api_key" type="password" :placeholder="isEditing ? '留空则保留原 Key' : 'sk-...'" autocomplete="off" />
          </div>

          <!-- 表单内测试结果 -->
          <div v-if="formTestResult" class="test-banner" :class="formTestResult.success ? 'test-ok' : 'test-fail'">
            <svg v-if="formTestResult.success" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
            <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
            <span>{{ formTestResult.message }}<template v-if="formTestResult.latencyMs"> ({{ formTestResult.latencyMs }}ms)</template></span>
          </div>

          <div class="form-actions form-actions--split">
            <button type="button" class="btn-ghost btn-test-form" :disabled="testingForm" @click="testForm">
              <span v-if="testingForm" class="spinner spinner--sm" />
              <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
              测试连通性
            </button>
            <div class="form-actions__right">
              <button class="btn-ghost" @click="closeForm">取消</button>
              <button class="btn-primary" :disabled="submitting" @click="handleSubmit">{{ submitting ? '保存中…' : '保存' }}</button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 删除确认 -->
    <Teleport to="body">
      <div v-if="showDeleteConfirm" class="modal-overlay" data-lenis-prevent @click.self="showDeleteConfirm = false">
        <div class="modal" style="max-width:360px">
          <h3>确认删除</h3>
          <p style="color:var(--text-secondary);margin-bottom:16px">确定删除「{{ deletingConfig?.name }}」？已绑定此配置的角色将回退为默认模型。</p>
          <div class="form-actions">
            <button class="btn-ghost" @click="showDeleteConfirm = false">取消</button>
            <button class="btn-danger" @click="handleDelete">删除</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue';
import axios from 'axios';
import client from '../api/client';
import type { ModelConfig, ModelTestResult, ApiResponse } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';

const configs = ref<ModelConfig[]>([]);
const loading = ref(true);
const submitting = ref(false);
const testingForm = ref(false);
const testingId = ref<number | null>(null);
const showForm = ref(false);
const isEditing = ref(false);
const editingId = ref<number | null>(null);
const showDeleteConfirm = ref(false);
const deletingConfig = ref<ModelConfig | null>(null);
const settingDefaultId = ref<number | null>(null);
const formTestResult = ref<ModelTestResult | null>(null);
const testResults = ref<Record<number, ModelTestResult>>({});

const form = reactive({
  name: '',
  provider: 'openai' as 'openai' | 'anthropic',
  model_type: 'text' as string,
  model: '',
  base_url: '',
  api_key: '',
});

function sid() {
  let s = localStorage.getItem('chat_session_id');
  if (!s) { s = 'sid_' + Math.random().toString(36).substring(2, 10); localStorage.setItem('chat_session_id', s); }
  return s;
}

function providerLabel(p: string) {
  return p === 'anthropic' ? 'Anthropic' : 'OpenAI';
}

function typeLabel(t: string | undefined) {
  const map: Record<string, string> = { text: '文本', embedding: '嵌入', asr: '语音识别', tts: '语音合成' };
  return map[t || 'text'] || '文本';
}

function normalizeConfig(c: Record<string, unknown>): ModelConfig {
  return {
    id: c.id as number,
    sessionId: c.sessionId as string | undefined,
    name: (c.name as string) || '',
    provider: ((c.provider as string) || 'openai') as 'openai' | 'anthropic',
    model: (c.model as string) || '',
    baseUrl: (c.baseUrl as string) || (c.base_url as string) || '',
    apiKeyMasked: (c.apiKeyMasked as string) || (c.api_key_masked as string) || '',
    hasApiKey: !!(c.hasApiKey ?? c.has_api_key),
    isDefault: (c.isDefault as number) ?? (c.is_default as number) ?? 0,
    modelType: (c.modelType as string) || (c.model_type as string) || 'text',
    createdAt: (c.createdAt as string) || (c.created_at as string),
  };
}

async function loadConfigs() {
  loading.value = true;
  try {
    const { data } = await client.get<ApiResponse<ModelConfig[]>>('/model-configs', { params: { session_id: sid() } });
    configs.value = (data.data || []).map(c => normalizeConfig(c as unknown as Record<string, unknown>));
  } catch (e) {
    console.error('[ModelConfig] 加载失败', e);
  } finally {
    loading.value = false;
  }
}

function openCreateForm() {
  isEditing.value = false;
  editingId.value = null;
  formTestResult.value = null;
  Object.assign(form, { name: '', provider: 'openai', model_type: 'text', model: '', base_url: '', api_key: '' });
  showForm.value = true;
}

function openEditForm(c: ModelConfig) {
  isEditing.value = true;
  editingId.value = c.id;
  formTestResult.value = null;
  Object.assign(form, { name: c.name, provider: c.provider, model_type: c.modelType || 'text', model: c.model, base_url: c.baseUrl, api_key: '' });
  showForm.value = true;
}

function closeForm() { showForm.value = false; formTestResult.value = null; }

function buildTestPayload(extra?: { id?: number }) {
  const payload: Record<string, unknown> = { ...extra };
  if (!extra?.id) {
    payload.provider = form.provider;
    payload.model = form.model.trim();
    payload.base_url = form.base_url.trim();
    payload.api_key = form.api_key.trim();
  }
  return payload;
}

async function runTest(payload: Record<string, unknown>): Promise<ModelTestResult> {
  const { data } = await axios.post<ApiResponse<ModelTestResult>>('/api/model-configs/test', payload, { timeout: 60000 });
  const result = data.data;
  return {
    success: result.success,
    latencyMs: result.latencyMs ?? (result as unknown as { latency_ms: number }).latency_ms ?? 0,
    message: result.message,
    httpStatus: result.httpStatus ?? (result as unknown as { http_status: number }).http_status,
  };
}

async function testForm() {
  if (!form.model.trim() || !form.base_url.trim()) {
    formTestResult.value = { success: false, latencyMs: 0, message: '请先填写模型名称和 API URL' };
    return;
  }
  if (!isEditing.value && !form.api_key.trim()) {
    formTestResult.value = { success: false, latencyMs: 0, message: '请先填写 API Key' };
    return;
  }
  testingForm.value = true;
  formTestResult.value = null;
  try {
    const payload = isEditing.value && editingId.value
      ? buildTestPayload({ id: editingId.value, ...(form.api_key.trim() ? { api_key: form.api_key.trim() } : {}) })
      : buildTestPayload();
    formTestResult.value = await runTest(payload);
  } catch (e) {
    console.error('[ModelConfig] 测试失败', e);
    formTestResult.value = { success: false, latencyMs: 0, message: '测试请求失败，请检查网络' };
  } finally {
    testingForm.value = false;
  }
}

async function testSaved(c: ModelConfig) {
  testingId.value = c.id;
  try {
    const result = await runTest({ id: c.id });
    testResults.value = { ...testResults.value, [c.id]: result };
  } catch (e) {
    console.error('[ModelConfig] 测试失败', e);
    testResults.value = { ...testResults.value, [c.id]: { success: false, latencyMs: 0, message: '测试请求失败' } };
  } finally {
    testingId.value = null;
  }
}

async function handleSubmit() {
  if (!form.name.trim() || !form.model.trim() || !form.base_url.trim()) {
    toast.error('请填写完整配置信息');
    return;
  }
  if (!isEditing.value && !form.api_key.trim()) {
    toast.error('请填写 API Key');
    return;
  }
  submitting.value = true;
  const payload: Record<string, unknown> = {
    session_id: sid(),
    name: form.name.trim(),
    provider: form.provider,
    model: form.model.trim(),
    base_url: form.base_url.trim(),
    model_type: form.model_type,
  };
  if (form.api_key.trim()) payload.api_key = form.api_key.trim();
  try {
    if (isEditing.value && editingId.value) {
      await client.put(`/model-configs/${editingId.value}`, payload);
    } else {
      await client.post('/model-configs', payload);
    }
    closeForm();
    await loadConfigs();
    toast.success('配置已保存');
  } catch (e) {
    console.error('[ModelConfig] 保存失败', e);
    toast.error('保存失败');
  } finally {
    submitting.value = false;
  }
}

function confirmDelete(c: ModelConfig) { deletingConfig.value = c; showDeleteConfirm.value = true; }

async function handleDelete() {
  if (!deletingConfig.value) return;
  try {
    await client.delete(`/model-configs/${deletingConfig.value.id}`);
    showDeleteConfirm.value = false;
    await loadConfigs();
    toast.success('配置已删除');
  } catch (e) {
    console.error('[ModelConfig] 删除失败', e);
    toast.error('删除失败');
  }
}

async function setDefault(c: ModelConfig) {
  if (c.isDefault) return;
  settingDefaultId.value = c.id;
  try {
    await client.put(`/model-configs/${c.id}/default`);
    await loadConfigs();
  } catch (e) {
    console.error('[ModelConfig] 设置默认失败', e);
    toast.error('设置默认失败');
  } finally {
    settingDefaultId.value = null;
  }
}

useModal(showForm, closeForm);
useModal(showDeleteConfirm, () => { showDeleteConfirm.value = false; });

onMounted(() => {
  loadConfigs();
  // L3: 卡片 stagger 入场
  requestAnimationFrame(() => {
    document.querySelectorAll('.card-stagger').forEach((el, i) => {
      setTimeout(() => el.classList.add('visible'), i * 60);
    });
  });
});
</script>

<style scoped>
.model-config { padding: 24px 28px; max-width: 900px; margin: 0 auto; height: 100%; overflow-y: auto; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; }
.page-header h1 { font-size: 22px; font-weight: 700; color: var(--text-primary); margin: 0 0 4px; }
.page-header p { font-size: 13px; color: var(--text-muted); margin: 0; }

.state-box { text-align: center; padding: 60px 20px; color: var(--text-muted); display: flex; flex-direction: column; align-items: center; gap: 8px; }
.state-box--empty { padding: 72px 20px; }
.state-box__icon { color: var(--text-muted); opacity: 0.5; margin-bottom: 8px; }
.state-box__title { font-size: 16px; font-weight: 600; color: var(--text-primary); }
.state-box__desc { font-size: 13px; margin-bottom: 8px; }

.config-list { display: flex; flex-direction: column; gap: 12px; }
.config-card {
  background: var(--bg-surface); border: 1px solid var(--border-light);
  border-radius: var(--radius-lg); padding: 16px 18px;
  animation: fadeInUp 0.35s var(--ease-out) both;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.config-card:hover { border-color: var(--border); box-shadow: var(--shadow-sm); }
.config-card__main { display: flex; gap: 14px; align-items: flex-start; }
.config-card__icon {
  width: 40px; height: 40px; border-radius: var(--radius-md);
  display: flex; align-items: center; justify-content: center;
  font-weight: 800; font-size: 16px; color: #fff; flex-shrink: 0;
}
.config-card__icon--openai { background: linear-gradient(135deg, #10a37f, #1a7f64); }
.config-card__icon--anthropic { background: linear-gradient(135deg, #d97706, #ea580c); }
.config-card__body { flex: 1; min-width: 0; }
.config-card__head { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.config-card__name { font-size: 15px; font-weight: 600; color: var(--text-primary); }
.config-card__badge {
  font-size: 10px; font-weight: 600; padding: 2px 8px;
  border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent);
}
.config-card__badge--default {
  background: rgba(var(--success-rgb), 0.18); color: var(--success);
}
.config-card__model { font-size: 13px; color: var(--text-secondary); font-family: var(--font-mono); margin-bottom: 2px; }
.config-card__url { font-size: 12px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.config-card__key { font-size: 11px; color: var(--text-muted); margin-top: 4px; font-family: var(--font-mono); }
.config-card__actions { display: flex; gap: 6px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border-light); }
.config-card__test-result { margin-top: 10px; font-size: 12px; padding: 8px 12px; border-radius: var(--radius-sm); }

.test-ok { background: rgba(var(--success-rgb), 0.12); color: var(--success); border: 1px solid rgba(var(--success-rgb), 0.25); }
.test-fail { background: rgba(var(--error-rgb), 0.1); color: var(--error); border: 1px solid rgba(var(--error-rgb), 0.25); }

.test-banner {
  display: flex; align-items: center; gap: 8px;
  padding: 10px 14px; border-radius: var(--radius-sm);
  font-size: 13px; margin-bottom: 4px;
}

.btn-test { display: inline-flex; align-items: center; gap: 5px; }
.btn-test-form { display: inline-flex; align-items: center; gap: 6px; }

.spinner { display: inline-block; width: 16px; height: 16px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; vertical-align: middle; }
.spinner--sm { width: 14px; height: 14px; }
@keyframes spin { to { transform: rotate(360deg); } }

.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: var(--bg-surface); border: 1px solid var(--border-light); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-lg); animation: modalIn 0.25s var(--ease-spring); }
@keyframes modalIn { from { opacity: 0; transform: scale(0.95) translateY(10px); } to { opacity: 1; transform: scale(1) translateY(0); } }
.form-modal { width: 480px; max-width: 92vw; max-height: 88vh; overflow-y: auto; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 500; }
.req { color: var(--error); }
.form-group input, .form-group select { width: 100%; padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); background: var(--bg-elevated); color: var(--text-primary); font-size: 14px; outline: none; box-sizing: border-box; }
.form-group input:focus, .form-group select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.field-hint { font-size: 11px; color: var(--text-muted); margin-top: 4px; line-height: 1.5; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }
.form-actions--split { justify-content: space-between; align-items: center; }
.form-actions__right { display: flex; gap: 8px; }
.btn-primary { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--accent); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; transition: all 0.2s; }
.btn-primary:hover:not(:disabled) { background: var(--accent-hover); box-shadow: var(--shadow-glow); }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-sm { padding: 4px 10px; font-size: 12px; }
.btn-ghost { padding: 6px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; color: var(--text-primary); font-size: 13px; cursor: pointer; transition: all 0.2s; }
.btn-ghost:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.btn-ghost:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); }
.btn-ghost--active, .btn-ghost--active:hover { border-color: var(--success); color: var(--success); cursor: default; }
.btn-danger { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--error); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
</style>

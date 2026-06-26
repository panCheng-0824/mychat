<template>
  <div class="agent-manager">
    <header class="page-header">
      <div>
        <h1>角色管理</h1>
        <p>管理 AI 角色：定义人设、知识范围与模型绑定（用户身份请在「我的」页面管理）</p>
      </div>
      <button class="btn-primary" @click="openCreateForm">+ 新建角色</button>
    </header>
    <div v-if="loading" class="loading"><span class="spinner" /> 加载中...</div>
    <div v-else-if="!agents.length" class="empty">
      <span class="empty-icon">🎭</span><p>暂无角色</p>
      <span>点击「新建角色」创建你的第一个 AI 角色</span>
    </div>
    <div v-else class="agent-layout">
      <div class="agent-list" :class="{ 'agent-list--shrunk': selectedAgent }">
        <CharacterCard
          v-for="(a, i) in agents" :key="a.id"
          :name="a.name" :nickname="a.nickname" :avatar="a.avatar"
          :gender="a.gender" :birthDate="a.birthDate"
          :tags="a.tags" :hobbies="a.hobbies" :personality="a.personality"
          class="card-stagger"
          :style="{ animationDelay: i * 0.05 + 's' }" @click="selectAgent(a)"
        >
          <template #actions>
            <button class="btn-ghost btn-ghost--primary btn-sm" @click.stop="startChat(a)">对话</button>
            <button class="btn-ghost btn-sm" @click.stop="openEditForm(a)">编辑</button>
            <button class="btn-ghost btn-ghost--danger btn-sm" @click.stop="confirmDelete(a)">删除</button>
          </template>
        </CharacterCard>
      </div>

      <!-- L3 详情面板：弹簧滑入 -->
      <Transition name="detail">
        <aside v-if="selectedAgent" class="agent-detail">
          <button class="agent-detail__close" @click="selectedAgent = null">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
          <div class="agent-detail__card">
            <div class="agent-detail__avatar">
              <img v-if="selectedAgent.avatar" :src="selectedAgent.avatar" :alt="selectedAgent.name" />
              <span v-else>{{ selectedAgent.name.charAt(0) }}</span>
            </div>
            <h2 class="agent-detail__name">{{ selectedAgent.nickname || selectedAgent.name }}</h2>
            <p class="agent-detail__role">{{ selectedAgent.name }}</p>
            <div class="agent-detail__meta" v-if="selectedAgent.gender || selectedAgent.birthDate">
              <span v-if="selectedAgent.gender">{{ selectedAgent.gender }}</span>
              <span v-if="selectedAgent.birthDate">{{ selectedAgent.birthDate }}</span>
            </div>
            <div class="agent-detail__section" v-if="selectedAgent.personality">
              <h4>性格</h4><p>{{ selectedAgent.personality }}</p>
            </div>
            <div class="agent-detail__section" v-if="selectedAgent.systemPrompt">
              <h4>系统提示词</h4><p>{{ selectedAgent.systemPrompt }}</p>
            </div>
            <div class="agent-detail__tags" v-if="selectedAgent.tags?.length">
              <span v-for="t in (typeof selectedAgent.tags === 'string' ? (selectedAgent.tags as string).split(',').filter(Boolean) : selectedAgent.tags)" :key="t" class="tag">{{ t }}</span>
            </div>
          </div>
        </aside>
      </Transition>
    </div>

    <!-- 新建/编辑弹窗 -->
    <Teleport to="body">
      <div v-if="showForm" class="modal-overlay" data-lenis-prevent @click.self="closeForm">
        <div class="modal form-modal">
          <h2>{{ isEditing ? '编辑 AI 角色' : '新建 AI 角色' }}</h2>
          <div class="form-row">
            <div class="form-group flex-1"><label>角色名称 <span class="req">*</span></label><input v-model="form.name" maxlength="30" placeholder="如：物理学教授" /></div>
            <div class="form-group flex-1"><label>昵称</label><input v-model="form.nickname" maxlength="20" placeholder="显示用别称" /></div>
          </div>
          <div class="form-row">
            <div class="form-group flex-1"><label>性别</label>
              <select v-model="form.gender"><option value="">未设置</option><option value="男">男</option><option value="女">女</option><option value="其他">其他</option></select>
            </div>
            <div class="form-group flex-1"><label>出生日期</label><input type="date" v-model="form.birth_date" /></div>
          </div>
          <div class="form-group">
            <label>绑定模型</label>
            <select v-model="form.model_config_id">
              <option :value="null">使用系统默认</option>
              <option v-for="m in modelConfigs" :key="m.id" :value="m.id">{{ m.name }} ({{ m.model }})</option>
            </select>
            <p v-if="!modelConfigs.length" class="field-hint">暂无模型配置，请先在「模型」页面添加</p>
          </div>
          <div class="form-group">
            <label>系统提示词 <span class="req">*</span></label>
            <textarea v-model="form.system_prompt" rows="4" placeholder="定义角色的知识范围、回答风格和行为准则..." />
          </div>
          <div class="form-group"><label>性格描述</label><textarea v-model="form.personality" rows="2" placeholder="如：开朗外向，喜欢深入思考..." /></div>
          <div class="form-row">
            <div class="form-group flex-1"><label>能力标签（逗号分隔）</label><input v-model="form.tags" placeholder="物理,量子力学" /></div>
            <div class="form-group flex-1"><label>爱好（逗号分隔）</label><input v-model="form.hobbies" placeholder="阅读,钢琴" /></div>
          </div>
          <div class="form-group">
            <label>头像</label>
            <div class="avatar-upload">
              <div class="avatar-preview" :style="avatarPreviewStyle"><img v-if="form.avatar" :src="form.avatar" class="avatar-preview-img" /><span v-else class="avatar-preview-text">{{ form.name?.charAt(0) || '?' }}</span></div>
              <input type="file" accept="image/*" @change="handleAvatarUpload" ref="fileInput" style="display:none" />
              <button type="button" class="btn-ghost btn-sm" @click="($refs.fileInput as HTMLInputElement)?.click()">上传图片</button>
              <span class="avatar-hint" v-if="form.avatar">已设置</span>
            </div>
            <input v-model="form.avatar" placeholder="或粘贴头像URL" style="margin-top:6px" />
          </div>
          <div class="form-actions">
            <button class="btn-ghost" @click="closeForm">取消</button>
            <button class="btn-primary" @click="handleSubmit" :disabled="submitting">{{ submitting ? '保存中...' : '保存' }}</button>
          </div>
        </div>
      </div>
    </Teleport>

    <!-- 删除确认 -->
    <Teleport to="body">
      <div v-if="showDeleteConfirm" class="modal-overlay" data-lenis-prevent @click.self="showDeleteConfirm=false">
        <div class="modal" style="max-width:360px">
          <h3>确认删除</h3><p style="color:var(--text-secondary);margin-bottom:16px">确定要删除「{{ deletingAgent?.name }}」吗？</p>
          <div class="form-actions"><button class="btn-ghost" @click="showDeleteConfirm=false">取消</button><button class="btn-danger" @click="handleDelete">删除</button></div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import client from '../api/client';
import { useChatStore } from '../stores/chatStore';
import CharacterCard from '../components/CharacterCard.vue';
import type { Agent, ModelConfig } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';

const router = useRouter();
const chatStore = useChatStore();
const agents = ref<Agent[]>([]);
const modelConfigs = ref<ModelConfig[]>([]);
const loading = ref(true);
const submitting = ref(false);
const showForm = ref(false);
const isEditing = ref(false);
const editingAgentId = ref<number | null>(null);
const showDeleteConfirm = ref(false);
const deletingAgent = ref<Agent | null>(null);
const selectedAgent = ref<Agent | null>(null);  // L3 详情面板

const form = reactive({ name:'', nickname:'', gender:'', birth_date:'', system_prompt:'', personality:'', tags:'', hobbies:'', avatar:'', model_config_id: null as number | null });

const avatarPreviewStyle = computed(() => {
  if (form.avatar) return { backgroundImage: `url(${form.avatar})`, backgroundSize: 'cover' };
  const g = [['#a78bfa','#7c3aed'],['#f472b6','#db2777'],['#38bdf8','#0284c7'],['#34d399','#059669'],['#fb923c','#ea580c'],['#f87171','#dc2626']];
  const h = (form.name || '?').charCodeAt(0) % 6;
  return { background: `linear-gradient(135deg, ${g[h][0]}, ${g[h][1]})` };
});

function sid() { let s = localStorage.getItem('chat_session_id'); if (!s) { s = 'sid_' + Math.random().toString(36).substring(2, 10); localStorage.setItem('chat_session_id', s); } return s; }

async function loadModelConfigs() {
  try {
    const { data } = await client.get('/model-configs', { params: { session_id: sid() } });
    modelConfigs.value = (data.data || []).map((c: Record<string, unknown>) => ({
      id: c.id as number,
      name: (c.name as string) || '',
      provider: ((c.provider as string) || 'openai') as 'openai' | 'anthropic',
      model: (c.model as string) || '',
      baseUrl: (c.baseUrl as string) || (c.base_url as string) || '',
    }));
  } catch (e) { console.error('加载模型配置失败', e); }
}

async function loadAgents() {
  loading.value = true;
  try { const { data } = await client.get('/agents', { params: { session_id: sid(), char_type: 'AI' } }); agents.value = (data.data || []).map(normalizeAgent); }
  catch (e) { console.error('加载角色失败', e); } finally { loading.value = false; }
}

function normalizeAgent(a: any): Agent {
  return {
    ...a,
    modelConfigId: a.modelConfigId ?? a.model_config_id ?? null,
    tags: typeof a.tags==='string' ? a.tags.split(',').filter(Boolean) : (a.tags||[]),
    hobbies: typeof a.hobbies==='string' ? a.hobbies.split(',').filter(Boolean) : (a.hobbies||[]),
  };
}

function openCreateForm() { isEditing.value = false; editingAgentId.value = null; Object.assign(form, { name:'', nickname:'', gender:'', birth_date:'', system_prompt:'', personality:'', tags:'', hobbies:'', avatar:'', model_config_id: null }); showForm.value = true; }

function openEditForm(a: Agent) { isEditing.value = true; editingAgentId.value = a.id; Object.assign(form, { name: a.name||'', nickname: a.nickname||'', gender: a.gender||'', birth_date: a.birthDate||'', system_prompt: a.systemPrompt||'', personality: a.personality||'', tags: Array.isArray(a.tags) ? a.tags.join(',') : (a.tags||''), hobbies: Array.isArray(a.hobbies) ? a.hobbies.join(',') : (a.hobbies||''), avatar: a.avatar||'', model_config_id: a.modelConfigId ?? null }); showForm.value = true; }

function closeForm() { showForm.value = false; }

async function handleAvatarUpload(e: Event) { const f = (e.target as HTMLInputElement).files?.[0]; if (!f) return; const r = new FileReader(); r.onload = () => { form.avatar = r.result as string; }; r.readAsDataURL(f); }

async function handleSubmit() {
  if (!form.name.trim()) return toast.error('角色名称不能为空');
  if (!form.system_prompt.trim()) return toast.error('AI 角色需要填写系统提示词');
  submitting.value = true;
  const p: Record<string, unknown> = { session_id: sid(), char_type: 'AI', name: form.name.trim(), system_prompt: form.system_prompt.trim(), tags: form.tags.trim(), nickname: form.nickname.trim(), gender: form.gender, birth_date: form.birth_date, hobbies: form.hobbies.trim(), personality: form.personality.trim(), avatar: form.avatar, model_config_id: form.model_config_id };
  try { if (isEditing.value && editingAgentId.value) await client.put(`/agents/${editingAgentId.value}`, p); else await client.post('/agents', p); closeForm(); await loadAgents(); }
  catch (e) { console.error('保存失败', e); toast.error('保存失败'); } finally { submitting.value = false; }
}

function confirmDelete(a: Agent) { deletingAgent.value = a; showDeleteConfirm.value = true; }

async function handleDelete() { if (!deletingAgent.value) return; try { await client.delete(`/agents/${deletingAgent.value.id}`); showDeleteConfirm.value = false; await loadAgents(); toast.success('角色已删除'); } catch (e) { console.error('删除失败', e); toast.error('删除失败'); } }

async function startChat(a: Agent) {
  try {
    const r = await client.post('/groups', { session_id: sid(), name: `与${a.nickname||a.name}的对话`, topic: '自由对话', scenario: '', member_ids: [a.id] });
    const gid = r.data.data?.groupId;
    if (gid) {
      chatStore.setCurrentGroup(gid);
      router.push('/chat');
    }
  } catch (e) { console.error('创建对话失败', e); }
}

function selectAgent(a: Agent) { selectedAgent.value = a; }

useModal(showForm, closeForm);
useModal(showDeleteConfirm, () => { showDeleteConfirm.value = false; });

onMounted(async () => {
  await Promise.all([loadAgents(), loadModelConfigs()]);
  // L3: 卡片 stagger 入场
  requestAnimationFrame(() => {
    document.querySelectorAll('.card-stagger').forEach((el, i) => {
      setTimeout(() => el.classList.add('visible'), i * 50);
    });
  });
});
</script>

<style scoped>
.agent-manager { padding: 24px 28px; max-width: 1100px; margin: 0 auto; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; }
.page-header h1 { font-size: 22px; font-weight: 700; color: var(--text-primary); margin: 0 0 4px 0; }
.page-header p { font-size: 13px; color: var(--text-muted); margin: 0; }
.agent-list { display: flex; flex-direction: column; gap: 10px; transition: width 0.35s cubic-bezier(0.16, 1, 0.3, 1); }
.agent-list--shrunk { width: 60%; }

/* L3 详情面板 */
.agent-layout { display: flex; gap: 24px; align-items: flex-start; }
.agent-detail {
  flex: 1; position: sticky; top: 24px;
  background: var(--bg-surface); border: 1px solid var(--border);
  border-radius: 16px; padding: 28px;
  box-shadow: var(--shadow-lg);
  max-height: calc(100vh - 80px); overflow-y: auto;
}
.agent-detail__close {
  position: absolute; top: 16px; right: 16px;
  background: var(--glass); border: none; border-radius: 8px;
  width: 32px; height: 32px; display: flex; align-items: center; justify-content: center;
  cursor: pointer; color: var(--text-muted);
  transition: all 0.2s ease;
}
.agent-detail__close:hover { background: var(--glass-hover); color: var(--text-primary); }

/* 详情面板弹簧动画 */
.detail-enter-active { animation: detail-in 0.45s cubic-bezier(0.34, 1.56, 0.64, 1); }
.detail-leave-active { animation: detail-out 0.25s ease; }
@keyframes detail-in {
  from { opacity: 0; transform: translateX(40px) scale(0.95); }
  to { opacity: 1; transform: translateX(0) scale(1); }
}
@keyframes detail-out {
  to { opacity: 0; transform: translateX(20px) scale(0.97); }
}

.agent-detail__avatar {
  width: 72px; height: 72px; border-radius: 50%; overflow: hidden;
  margin-bottom: 16px; box-shadow: 0 4px 16px rgba(var(--accent-rgb), 0.2);
}
.agent-detail__avatar img { width: 100%; height: 100%; object-fit: cover; }
.agent-detail__avatar span {
  width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;
  font-size: 28px; font-weight: 700; color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
}
.agent-detail__name { font-size: 20px; font-weight: 700; color: var(--text-primary); margin: 0 0 4px; }
.agent-detail__role { font-size: 13px; color: var(--text-muted); margin: 0 0 16px; }
.agent-detail__meta { display: flex; gap: 12px; font-size: 12px; color: var(--text-secondary); margin-bottom: 20px; }
.agent-detail__section { margin-bottom: 16px; }
.agent-detail__section h4 { font-size: 12px; font-weight: 600; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; margin: 0 0 6px; }
.agent-detail__section p { font-size: 14px; color: var(--text-secondary); line-height: 1.6; margin: 0; }
.agent-detail__tags { display: flex; flex-wrap: wrap; gap: 6px; }
.loading, .empty { text-align: center; padding: 60px 20px; color: var(--text-muted); }
.empty-icon { font-size: 40px; display: block; margin-bottom: 12px; }
.spinner { display: inline-block; width: 20px; height: 20px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; margin-right: 8px; vertical-align: middle; }
@keyframes spin { to { transform: rotate(360deg); } }
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: var(--bg-surface); border: 1px solid var(--border-light); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-lg); animation: modalIn 0.25s var(--ease-spring); }
@keyframes modalIn { from { opacity: 0; transform: scale(0.95) translateY(10px); } to { opacity: 1; transform: scale(1) translateY(0); } }
.form-modal { width: 540px; max-width: 90vw; max-height: 85vh; overflow-y: auto; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 500; }
.req { color: var(--error); }
.form-group input, .form-group textarea, .form-group select { width: 100%; padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); background: var(--bg-elevated); color: var(--text-primary); font-size: 14px; outline: none; box-sizing: border-box; }
.form-group input:focus, .form-group textarea:focus, .form-group select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.form-group textarea { resize: vertical; min-height: 60px; font-family: inherit; }
.form-group select { appearance: none; cursor: pointer; }
.field-hint { font-size: 11px; color: var(--text-muted); margin-top: 4px; }
.form-row { display: flex; gap: 12px; }
.flex-1 { flex: 1; min-width: 0; }
.radio-group { display: flex; gap: 16px; }
.radio-item { display: flex; align-items: center; gap: 4px; font-size: 14px; color: var(--text-primary); cursor: pointer; }
.avatar-upload { display: flex; align-items: center; gap: 12px; }
.avatar-preview { width: 56px; height: 56px; border-radius: var(--radius-full); display: flex; align-items: center; justify-content: center; overflow: hidden; }
.avatar-preview-img { width: 100%; height: 100%; object-fit: cover; }
.avatar-preview-text { color: #fff; font-weight: 700; font-size: 22px; }
.avatar-hint { font-size: 12px; color: var(--text-muted); margin-left: 6px; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }
.btn-primary { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--accent); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; transition: all 0.2s var(--ease-out); }
.btn-primary:hover { background: var(--accent-hover); box-shadow: var(--shadow-glow); transform: translateY(-1px); }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; transform: none; }
.btn-ghost { padding: 6px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; color: var(--text-primary); font-size: 13px; cursor: pointer; transition: all 0.2s var(--ease-out); }
.btn-ghost:hover { border-color: var(--accent); color: var(--accent); }
.btn-ghost--primary { border-color: var(--accent); color: var(--accent); }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); }
.btn-sm { padding: 4px 10px; font-size: 12px; }
.btn-danger { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--error); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
</style>

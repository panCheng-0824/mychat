<template>
  <div class="my-persona">
    <header class="page-header">
      <div>
        <h1>我的角色</h1>
        <p>管理代表你的身份名片，可创建多个并设置默认；群聊和私聊均以此身份发言</p>
      </div>
      <button class="btn-primary" @click="openCreate">+ 新建身份</button>
    </header>

    <div v-if="loading" class="loading"><span class="spinner" /> 加载中...</div>
    <div v-else-if="!personas.length" class="empty">
      <span class="empty-icon">👤</span>
      <p>还没有创建身份名片</p>
      <span>创建后可在群聊中以该身份发言，无需 @ 自己</span>
      <button class="btn-primary btn-sm" style="margin-top:12px" @click="loadDemo">加载示例数据</button>
    </div>

    <div v-else class="persona-list">
      <CharacterCard
        v-for="p in personas" :key="p.id"
        :name="p.name" :nickname="p.nickname" :avatar="p.avatar"
        :gender="p.gender" :birthDate="p.birthDate"
        :hobbies="p.hobbies" :personality="p.personality"
        @click="openEdit(p)"
      >
        <template #actions>
          <span v-if="p.isDefault" class="default-badge">默认</span>
          <button v-if="!p.isDefault" class="btn-ghost btn-sm" @click.stop="setDefault(p)">设为默认</button>
          <button class="btn-ghost btn-sm" @click.stop="openEdit(p)">编辑</button>
          <button class="btn-ghost btn-sm btn-ghost--danger" @click.stop="confirmDelete(p)">删除</button>
        </template>
      </CharacterCard>
    </div>

    <Teleport to="body">
      <div v-if="showForm" class="modal-overlay" data-lenis-prevent @click.self="closeForm">
        <div class="modal form-modal">
          <h2>{{ editing ? '编辑我的角色' : '创建我的角色' }}</h2>
          <div class="form-row">
            <div class="form-group flex-1"><label>姓名 <span class="req">*</span></label><input v-model="form.name" maxlength="20" placeholder="你的名字" /></div>
            <div class="form-group flex-1"><label>昵称</label><input v-model="form.nickname" maxlength="20" placeholder="大家怎么叫你" /></div>
          </div>
          <div class="form-row">
            <div class="form-group flex-1"><label>性别</label>
              <select v-model="form.gender"><option value="">未设置</option><option value="男">男</option><option value="女">女</option><option value="其他">其他</option></select>
            </div>
            <div class="form-group flex-1"><label>出生日期</label><input type="date" v-model="form.birth_date" /></div>
          </div>
          <div class="form-group"><label>性格描述</label><textarea v-model="form.personality" rows="3" placeholder="描述一下你的性格..." /></div>
          <div class="form-group"><label>爱好（逗号分隔）</label><input v-model="form.hobbies" placeholder="阅读,编程,钢琴" /></div>
          <div class="form-group">
            <label>头像</label>
            <div class="avatar-upload">
              <div class="avatar-preview" :style="avatarStyle">
                <img v-if="form.avatar" :src="form.avatar" class="avatar-preview-img" />
                <span v-else class="avatar-preview-text">{{ form.name?.charAt(0) || '?' }}</span>
              </div>
              <input type="file" accept="image/*" @change="handleUpload" style="display:none" ref="fileInputRef" />
              <button type="button" class="btn-ghost btn-sm" @click="fileInputRef?.click()">上传图片</button>
            </div>
          </div>
          <div class="form-actions">
            <button class="btn-ghost" @click="closeForm">取消</button>
            <button class="btn-primary" @click="handleSubmit" :disabled="saving">{{ saving ? '保存中...' : '保存' }}</button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="showDeleteConfirm" class="modal-overlay" data-lenis-prevent @click.self="showDeleteConfirm=false">
        <div class="modal" style="max-width:360px">
          <h3>确认删除</h3>
          <p style="color:var(--text-secondary);margin-bottom:16px">确定删除「{{ deletingPersona?.name }}」？</p>
          <div class="form-actions"><button class="btn-ghost" @click="showDeleteConfirm=false">取消</button><button class="btn-danger" @click="handleDelete">删除</button></div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue';
import client from '../api/client';
import CharacterCard from '../components/CharacterCard.vue';
import type { Agent } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';

const personas = ref<Agent[]>([]);
const loading = ref(true);
const saving = ref(false);
const editing = ref(false);
const editingId = ref<number | null>(null);
const showForm = ref(false);
const showDeleteConfirm = ref(false);
const deletingPersona = ref<Agent | null>(null);
const fileInputRef = ref<HTMLInputElement | null>(null);

const form = reactive({ name: '', nickname: '', gender: '', birth_date: '', personality: '', hobbies: '', avatar: '' });

const avatarStyle = computed(() => {
  if (form.avatar) return { backgroundImage: `url(${form.avatar})`, backgroundSize: 'cover' };
  return { background: 'linear-gradient(135deg, #6366f1, #8b5cf6)' };
});

function sid() {
  let s = localStorage.getItem('chat_session_id');
  if (!s) { s = 'sid_' + Math.random().toString(36).substring(2, 10); localStorage.setItem('chat_session_id', s); }
  return s;
}

function normalize(a: Record<string, unknown>): Agent {
  return {
    ...(a as unknown as Agent),
    isDefault: (a.isDefault as number) ?? (a.is_default as number) ?? 0,
    hobbies: typeof a.hobbies === 'string' ? (a.hobbies as string).split(',').filter(Boolean) : (a.hobbies as string[]) || [],
    tags: [],
    charType: 'USER',
    systemPrompt: '',
  };
}

async function loadPersonas() {
  loading.value = true;
  try {
    const { data } = await client.get('/agents', { params: { session_id: sid(), char_type: 'USER' } });
    personas.value = (data.data || []).map((a: Record<string, unknown>) => normalize(a));
  } catch (e) { console.error('加载失败', e); }
  finally { loading.value = false; }
}

async function loadDemo() {
  try {
    await client.post('/bootstrap', { session_id: sid() });
    await loadPersonas();
  } catch (e) { console.error(e); toast.error('加载示例数据失败'); }
}

function openCreate() { editing.value = false; editingId.value = null; Object.assign(form, { name:'', nickname:'', gender:'', birth_date:'', personality:'', hobbies:'', avatar:'' }); showForm.value = true; }
function openEdit(p: Agent) {
  editing.value = true; editingId.value = p.id;
  Object.assign(form, { name: p.name||'', nickname: p.nickname||'', gender: p.gender||'', birth_date: p.birthDate||'', personality: p.personality||'', hobbies: (p.hobbies||[]).join(','), avatar: p.avatar||'' });
  showForm.value = true;
}
function closeForm() { showForm.value = false; }

async function handleUpload(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => { form.avatar = reader.result as string; };
  reader.readAsDataURL(file);
}

async function handleSubmit() {
  if (!form.name.trim()) return toast.error('姓名不能为空');
  saving.value = true;
  const payload = {
    session_id: sid(), char_type: 'USER', name: form.name.trim(), system_prompt: '',
    nickname: form.nickname.trim(), gender: form.gender, birth_date: form.birth_date,
    personality: form.personality.trim(), hobbies: form.hobbies.trim(), avatar: form.avatar, tags: '',
  };
  try {
    if (editing.value && editingId.value) await client.put(`/agents/${editingId.value}`, payload);
    else await client.post('/agents', payload);
    closeForm(); await loadPersonas();
    toast.success('保存成功');
  } catch (e) { console.error(e); toast.error('保存失败'); }
  finally { saving.value = false; }
}

async function setDefault(p: Agent) {
  try {
    await client.put(`/agents/${p.id}/default`, null, { params: { session_id: sid() } });
    await loadPersonas();
  } catch (e) { console.error(e); }
}

function confirmDelete(p: Agent) { deletingPersona.value = p; showDeleteConfirm.value = true; }
async function handleDelete() {
  if (!deletingPersona.value) return;
  try {
    await client.delete(`/agents/${deletingPersona.value.id}`);
    showDeleteConfirm.value = false;
    await loadPersonas();
  } catch (e) { console.error(e); }
}

useModal(showForm, closeForm);
useModal(showDeleteConfirm, () => { showDeleteConfirm.value = false; });

onMounted(async () => {
  await loadPersonas();
  if (!personas.value.length) await loadDemo();
});
</script>

<style scoped>
.my-persona { padding: 24px 28px; max-width: 800px; margin: 0 auto; height: 100%; overflow-y: auto; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; }
.page-header h1 { font-size: 22px; font-weight: 700; margin: 0 0 4px; }
.page-header p { font-size: 13px; color: var(--text-muted); margin: 0; }
.loading, .empty { text-align: center; padding: 60px 20px; color: var(--text-muted); }
.empty-icon { font-size: 40px; display: block; margin-bottom: 12px; }
.spinner { display: inline-block; width: 20px; height: 20px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; margin-right: 8px; vertical-align: middle; }
@keyframes spin { to { transform: rotate(360deg); } }
.persona-list { display: flex; flex-direction: column; gap: 10px; }
.default-badge { font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); }
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: var(--bg-surface); border: 1px solid var(--border-light); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-lg); }
.form-modal { width: 500px; max-width: 90vw; max-height: 85vh; overflow-y: auto; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 500; }
.req { color: var(--error); }
.form-group input, .form-group textarea, .form-group select { width: 100%; padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); background: var(--bg-elevated); color: var(--text-primary); font-size: 14px; outline: none; box-sizing: border-box; }
.form-row { display: flex; gap: 12px; }
.flex-1 { flex: 1; min-width: 0; }
.avatar-upload { display: flex; align-items: center; gap: 12px; }
.avatar-preview { width: 56px; height: 56px; border-radius: var(--radius-full); display: flex; align-items: center; justify-content: center; overflow: hidden; }
.avatar-preview-img { width: 100%; height: 100%; object-fit: cover; }
.avatar-preview-text { color: #fff; font-weight: 700; font-size: 22px; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }
.btn-primary { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--accent); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
.btn-primary:disabled { opacity: 0.6; }
.btn-sm { padding: 4px 10px; font-size: 12px; }
.btn-ghost { padding: 6px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; color: var(--text-primary); font-size: 13px; cursor: pointer; }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); }
.btn-danger { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--error); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
</style>

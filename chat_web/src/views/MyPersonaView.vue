<template>
  <div class="my-persona page-shell">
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

    <div v-else>
      <FilterTabs v-model="genderTab" :tabs="genderTabs" />
      <div v-if="!filteredPersonas.length" class="filter-empty">该分类下暂无身份</div>
      <div v-else class="split-layout" :class="{ 'split-layout--detail-open': selectedPersona }">
        <div
          class="split-layout__list card-area"
          :class="{ 'card-area--narrow': !!selectedPersona }"
        >
          <div class="card-grid">
            <CharacterCard
              v-for="(p, i) in filteredPersonas" :key="p.id"
              :name="p.name" :nickname="p.nickname" :avatar="p.avatar"
              :gender="p.gender" :birthDate="p.birthDate"
              :hobbies="p.hobbies" :personality="p.personality"
              :selected="selectedPersona?.id === p.id"
              :subtitle="p.nickname ? p.name : undefined"
              :meta="p.isDefault ? '默认身份' : undefined"
              :compact="!!selectedPersona"
              :grid="!selectedPersona"
              :class="['card-stagger', { visible: cardsVisible }]"
              :style="{ animationDelay: cardsVisible ? i * 0.05 + 's' : '0s' }"
              @click="selectPersona(p)"
            >
              <template #badge>
                <span v-if="p.isDefault" class="default-badge">默认</span>
              </template>
              <template #actions>
                <button v-if="!p.isDefault" class="btn-ghost btn-sm" @click.stop="setDefault(p)">设为默认</button>
                <button class="btn-ghost btn-sm" @click.stop="openEdit(p)">编辑</button>
                <button class="btn-ghost btn-ghost--danger btn-sm" @click.stop="confirmDelete(p)">删除</button>
              </template>
            </CharacterCard>
          </div>
        </div>

        <Transition name="detail">
          <aside v-if="selectedPersona" class="detail-panel split-layout__detail">
            <button class="detail-panel__close" @click="selectedPersona = null" aria-label="关闭">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
            </button>
            <div class="detail-panel__hero" :style="{ background: avatarGradient(selectedPersona.name || '?') }">
              <div class="detail-panel__avatar">
                <img v-if="selectedPersona.avatar" :src="selectedPersona.avatar" :alt="selectedPersona.name" />
                <span v-else>{{ (selectedPersona.name || '?').charAt(0) }}</span>
              </div>
            </div>
            <div class="detail-panel__body">
              <h2 class="detail-panel__title">{{ selectedPersona.nickname || selectedPersona.name }}</h2>
              <p v-if="selectedPersona.nickname" class="detail-panel__subtitle">姓名：{{ selectedPersona.name }}</p>
              <div class="detail-panel__chips">
                <span v-if="selectedPersona.isDefault" class="chip chip--accent">默认身份</span>
                <span v-if="selectedPersona.gender" class="chip">{{ selectedPersona.gender }}</span>
                <span v-if="selectedPersona.birthDate" class="chip">{{ selectedPersona.birthDate }}</span>
              </div>
              <div v-if="selectedPersona.personality" class="detail-block">
                <h4>性格</h4>
                <p>{{ selectedPersona.personality }}</p>
              </div>
              <div v-if="selectedPersona.hobbies?.length" class="detail-block">
                <h4>爱好</h4>
                <div class="detail-tags">
                  <span v-for="h in selectedPersona.hobbies" :key="h" class="chip chip--hobby">{{ h }}</span>
                </div>
              </div>
            </div>
            <div class="detail-panel__footer">
              <button v-if="!selectedPersona.isDefault" class="btn-ghost btn-sm" @click="setDefault(selectedPersona)">设为默认</button>
              <button class="btn-primary btn-sm" @click="openEdit(selectedPersona)">编辑身份</button>
              <button class="btn-ghost btn-ghost--danger btn-sm" @click="confirmDelete(selectedPersona)">删除</button>
            </div>
          </aside>
        </Transition>
      </div>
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
              <button type="button" class="btn-ghost btn-sm" :disabled="avatarUploading" @click="fileInputRef?.click()">
                {{ avatarUploading ? '上传中...' : '上传图片' }}
              </button>
              <span v-if="form.avatar" class="avatar-hint">已设置</span>
            </div>
            <input v-model="form.avatar" class="avatar-url-input" placeholder="或粘贴头像 URL" />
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
import { ref, reactive, computed, onMounted, nextTick, watch } from 'vue';
import client from '../api/client';
import CharacterCard from '../components/CharacterCard.vue';
import FilterTabs from '../components/FilterTabs.vue';
import type { FilterTab } from '../components/FilterTabs.vue';
import type { Agent } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';
import { avatarGradient } from '../utils/avatar';
import { uploadAvatar } from '../api/uploadAvatar';

const personas = ref<Agent[]>([]);
const selectedPersona = ref<Agent | null>(null);
const cardsVisible = ref(false);
const genderTab = ref('all');
const loading = ref(true);
const saving = ref(false);
const avatarUploading = ref(false);
const editing = ref(false);
const editingId = ref<number | null>(null);
const showForm = ref(false);
const showDeleteConfirm = ref(false);
const deletingPersona = ref<Agent | null>(null);
const fileInputRef = ref<HTMLInputElement | null>(null);

const form = reactive({ name: '', nickname: '', gender: '', birth_date: '', personality: '', hobbies: '', avatar: '' });

const genderTabs = computed<FilterTab[]>(() => {
  const list = personas.value;
  const count = (g: string) => list.filter(p => p.gender === g).length;
  return [
    { value: 'all', label: '全部', count: list.length },
    { value: '男', label: '男', count: count('男') },
    { value: '女', label: '女', count: count('女') },
    { value: '其他', label: '其他', count: count('其他') },
    { value: 'unset', label: '未设置', count: list.filter(p => !p.gender).length },
  ];
});

const filteredPersonas = computed(() => {
  if (genderTab.value === 'all') return personas.value;
  if (genderTab.value === 'unset') return personas.value.filter(p => !p.gender);
  return personas.value.filter(p => p.gender === genderTab.value);
});

watch(genderTab, () => {
  if (selectedPersona.value && !filteredPersonas.value.some(p => p.id === selectedPersona.value!.id)) {
    selectedPersona.value = null;
  }
});

const avatarStyle = computed(() => {
  if (form.avatar) return { backgroundImage: `url(${form.avatar})`, backgroundSize: 'cover' };
  return { background: 'linear-gradient(135deg, #6366f1, #8b5cf6)' };
});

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
  cardsVisible.value = false;
  try {
    const { data } = await client.get('/agents', { params: { char_type: 'USER' } });
    personas.value = (data.data || []).map((a: Record<string, unknown>) => normalize(a));
    if (selectedPersona.value) {
      const next = personas.value.find(p => p.id === selectedPersona.value!.id);
      selectedPersona.value = next ?? null;
    }
    await nextTick();
    cardsVisible.value = true;
  } catch (e) { console.error('加载失败', e); }
  finally { loading.value = false; }
}

async function loadDemo() {
  try {
    await client.post('/bootstrap');
    await loadPersonas();
  } catch (e) { console.error(e); toast.error('加载示例数据失败'); }
}

function selectPersona(p: Agent) { selectedPersona.value = p; }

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
  if (!file.type.startsWith('image/')) return toast.error('请选择图片文件');
  if (file.size > 10 * 1024 * 1024) return toast.error('图片不能超过 10MB');
  avatarUploading.value = true;
  try {
    form.avatar = await uploadAvatar(file);
    toast.success('头像已上传');
  } catch (err) {
    console.error(err);
    toast.error(err instanceof Error ? err.message : '头像上传失败');
  } finally {
    avatarUploading.value = false;
    (e.target as HTMLInputElement).value = '';
  }
}

async function handleSubmit() {
  if (!form.name.trim()) return toast.error('姓名不能为空');
  saving.value = true;
  const payload = {
    char_type: 'USER', name: form.name.trim(), system_prompt: '',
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
    await client.put(`/agents/${p.id}/default`);
    await loadPersonas();
  } catch (e) { console.error(e); }
}

function confirmDelete(p: Agent) { deletingPersona.value = p; showDeleteConfirm.value = true; }
async function handleDelete() {
  if (!deletingPersona.value) return;
  const deletedId = deletingPersona.value.id;
  try {
    await client.delete(`/agents/${deletedId}`);
    showDeleteConfirm.value = false;
    if (selectedPersona.value?.id === deletedId) selectedPersona.value = null;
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
.my-persona { width: 100%; box-sizing: border-box; }

.loading, .empty { text-align: center; padding: 60px 20px; color: var(--text-muted); }
.empty-icon { font-size: 40px; display: block; margin-bottom: 12px; }
.spinner { display: inline-block; width: 20px; height: 20px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; margin-right: 8px; vertical-align: middle; }
@keyframes spin { to { transform: rotate(360deg); } }
.default-badge { font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); }

.detail-panel {
  position: sticky; top: 0;
  background: var(--bg-surface); border: 1px solid var(--border-light);
  border-radius: var(--radius-lg); box-shadow: var(--shadow-lg);
  max-height: calc(100vh - 48px); overflow: hidden;
  display: flex; flex-direction: column;
}
.detail-panel__close {
  position: absolute; top: 12px; right: 12px; z-index: 2;
  background: rgba(0,0,0,0.35); border: none; border-radius: 8px;
  width: 32px; height: 32px; display: flex; align-items: center; justify-content: center;
  cursor: pointer; color: #fff; backdrop-filter: blur(4px);
  transition: background 0.2s;
}
.detail-panel__close:hover { background: rgba(0,0,0,0.5); }
.detail-panel__hero { height: 88px; position: relative; flex-shrink: 0; }
.detail-panel__avatar {
  position: absolute; left: 24px; bottom: -28px;
  width: 72px; height: 72px; border-radius: 50%; overflow: hidden;
  border: 3px solid var(--bg-surface); box-shadow: var(--shadow-md);
}
.detail-panel__avatar img { width: 100%; height: 100%; object-fit: cover; }
.detail-panel__avatar span {
  width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;
  font-size: 28px; font-weight: 700; color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
}
.detail-panel__body { flex: 1; min-height: 0; overflow-y: auto; padding: 40px 24px 16px; }
.detail-panel__title { margin: 0 0 4px; font-size: 20px; font-weight: 700; color: var(--text-primary); }
.detail-panel__subtitle { margin: 0 0 12px; font-size: 13px; color: var(--text-muted); }
.detail-panel__chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 20px; }
.detail-block { margin-bottom: 18px; }
.detail-block h4 { margin: 0 0 8px; font-size: 11px; font-weight: 600; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.06em; }
.detail-block p { margin: 0; font-size: 14px; color: var(--text-secondary); line-height: 1.65; }
.detail-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { font-size: 12px; padding: 4px 10px; border-radius: var(--radius-full); background: var(--glass); color: var(--text-secondary); border: 1px solid var(--border-light); }
.chip--accent { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.chip--hobby { background: var(--pink-soft); color: var(--pink); border-color: transparent; }
.detail-panel__footer {
  flex-shrink: 0; display: flex; flex-wrap: wrap; gap: 8px;
  padding: 14px 20px; border-top: 1px solid var(--border-light); background: var(--bg-primary);
}
.detail-enter-active { animation: detail-in 0.4s cubic-bezier(0.34, 1.56, 0.64, 1); }
.detail-leave-active { animation: detail-out 0.22s ease; }
@keyframes detail-in { from { opacity: 0; transform: translateX(24px); } to { opacity: 1; transform: translateX(0); } }
@keyframes detail-out { to { opacity: 0; transform: translateX(12px); } }
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: var(--bg-surface); border: 1px solid var(--border-light); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-float), var(--highlight-top); }
.form-modal { width: 500px; max-width: 90vw; max-height: 85vh; overflow-y: auto; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 500; }
.req { color: var(--error); }
.form-group input, .form-group textarea, .form-group select { width: 100%; padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); background: var(--bg-elevated); color: var(--text-primary); font-size: 14px; outline: none; box-sizing: border-box; }
.form-row { display: flex; gap: 12px; }
.flex-1 { flex: 1; min-width: 0; }
.avatar-upload { display: flex; align-items: center; gap: 12px; }
.avatar-hint { font-size: 12px; color: var(--text-muted); }
.avatar-url-input {
  width: 100%; margin-top: 6px; padding: 8px 12px;
  border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 14px;
  outline: none; box-sizing: border-box;
}
.avatar-preview { width: 56px; height: 56px; border-radius: var(--radius-full); display: flex; align-items: center; justify-content: center; overflow: hidden; }
.avatar-preview-img { width: 100%; height: 100%; object-fit: cover; }
.avatar-preview-text { color: #fff; font-weight: 700; font-size: 22px; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }
.btn-primary { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--accent); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; transition: all 0.2s var(--ease-out); }
.btn-primary:hover:not(:disabled) { background: var(--accent-hover); box-shadow: var(--shadow-glow); }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-sm { padding: 4px 10px; font-size: 12px; }
.btn-ghost { padding: 6px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; color: var(--text-primary); font-size: 13px; cursor: pointer; transition: all 0.2s var(--ease-out); }
.btn-ghost:hover { border-color: var(--accent); color: var(--accent); }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); }
.btn-danger { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--error); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
</style>

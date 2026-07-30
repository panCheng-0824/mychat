<template>
  <div class="agent-manager page-shell">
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
    <div v-else>
      <FilterTabs v-model="genderTab" :tabs="genderTabs" />
      <div v-if="!filteredAgents.length" class="filter-empty">该分类下暂无角色</div>
      <div v-else class="split-layout" :class="{ 'split-layout--detail-open': selectedAgent }">
      <div
        class="split-layout__list card-area"
        :class="{ 'card-area--narrow': !!selectedAgent }"
      >
        <div class="card-grid">
        <CharacterCard
          v-for="(a, i) in filteredAgents" :key="a.id"
          :name="a.name" :nickname="a.nickname" :avatar="a.avatar"
          :gender="a.gender" :birthDate="a.birthDate"
          :tags="a.tags" :hobbies="a.hobbies" :personality="a.personality"
          :selected="selectedAgent?.id === a.id"
          :subtitle="a.nickname ? a.name : undefined"
          :meta="modelLabel(a.modelConfigId)"
          :compact="!!selectedAgent"
          :grid="!selectedAgent"
          :class="['card-stagger', { visible: cardsVisible }]"
          :style="{ animationDelay: cardsVisible ? i * 0.05 + 's' : '0s' }"
          @click="selectAgent(a)"
        >
          <template #actions>
            <button class="btn-ghost btn-ghost--primary btn-sm" @click.stop="startChat(a)">对话</button>
            <button class="btn-ghost btn-sm" @click.stop="openEditForm(a)">编辑</button>
            <button class="btn-ghost btn-ghost--danger btn-sm" @click.stop="confirmDelete(a)">删除</button>
          </template>
        </CharacterCard>
        </div>
      </div>

      <Transition name="detail">
        <aside v-if="selectedAgent" class="detail-panel split-layout__detail">
          <button class="detail-panel__close" @click="selectedAgent = null" aria-label="关闭">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>

          <div class="detail-panel__hero" :style="{ background: heroGradient(selectedAgent.name || '?') }">
            <div class="detail-panel__avatar">
              <img v-if="selectedAgent.avatar" :src="selectedAgent.avatar" :alt="selectedAgent.name" />
              <span v-else>{{ (selectedAgent.name || '?').charAt(0) }}</span>
            </div>
          </div>

          <div class="detail-panel__body">
            <h2 class="detail-panel__title">{{ selectedAgent.nickname || selectedAgent.name }}</h2>
            <p v-if="selectedAgent.nickname" class="detail-panel__subtitle">角色名：{{ selectedAgent.name }}</p>

            <div class="detail-panel__chips">
              <span v-if="selectedAgent.gender" class="chip">{{ selectedAgent.gender }}</span>
              <span v-if="selectedAgent.birthDate" class="chip">{{ selectedAgent.birthDate }}</span>
              <span v-if="avatarEngineLabel(selectedAgent)" class="chip chip--live2d">{{ avatarEngineLabel(selectedAgent) }}</span>
            </div>

            <div class="detail-block">
              <h4>模型绑定</h4>
              <p><strong>文本</strong>：{{ modelDetailText(selectedAgent.modelConfigId) }}</p>
              <p><strong>语音识别</strong>：{{ voiceModelDetailText(selectedAgent.asrModelConfigId, 'asr') }}</p>
              <p><strong>语音合成</strong>：{{ voiceModelDetailText(selectedAgent.ttsModelConfigId, 'tts') }}</p>
              <p v-if="selectedAgent.ttsModelConfigId">
                <strong>TTS Speaker</strong>：{{ selectedAgent.ttsSpeaker || '使用默认' }}
              </p>
            </div>

            <div class="detail-block">
              <h4>数字人</h4>
              <p>{{ avatarBindingLabel(selectedAgent) }}</p>
            </div>

            <div v-if="selectedAgent.personality" class="detail-block">
              <h4>性格</h4>
              <p>{{ selectedAgent.personality }}</p>
            </div>

            <div v-if="selectedAgent.systemPrompt" class="detail-block">
              <h4>系统提示词</h4>
              <p class="detail-block__mono">{{ selectedAgent.systemPrompt }}</p>
            </div>

            <div v-if="selectedAgent.tags?.length" class="detail-block">
              <h4>能力标签</h4>
              <div class="detail-tags">
                <span v-for="t in selectedAgent.tags" :key="t" class="chip chip--tag">{{ t }}</span>
              </div>
            </div>

            <div v-if="selectedAgent.hobbies?.length" class="detail-block">
              <h4>爱好</h4>
              <div class="detail-tags">
                <span v-for="h in selectedAgent.hobbies" :key="h" class="chip chip--hobby">{{ h }}</span>
              </div>
            </div>
          </div>

          <div class="detail-panel__footer">
            <button class="btn-primary btn-sm" @click="startChat(selectedAgent)">开始对话</button>
            <button class="btn-ghost btn-sm" @click="openEditForm(selectedAgent)">编辑</button>
            <button class="btn-ghost btn-ghost--danger btn-sm" @click="confirmDelete(selectedAgent)">删除</button>
          </div>
        </aside>
      </Transition>
      </div>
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
            <label>文本模型（LLM）</label>
            <select v-model="form.model_config_id">
              <option :value="null">使用系统默认</option>
              <option v-for="m in textModelConfigs" :key="m.id" :value="m.id">{{ m.name }} ({{ m.model }})</option>
            </select>
            <p v-if="!textModelConfigs.length" class="field-hint">暂无 text 类型模型，请先在「模型」页面添加</p>
            <p v-else class="field-hint">留空则使用全局默认 text 模型</p>
          </div>
          <div class="form-group">
            <label>语音识别模型（ASR）</label>
            <select v-model="form.asr_model_config_id">
              <option :value="null">不绑定</option>
              <option v-for="m in asrModelConfigs" :key="m.id" :value="m.id">{{ m.name }} ({{ m.model }})</option>
            </select>
            <p v-if="!asrModelConfigs.length" class="field-hint">暂无 asr 类型模型，请先在「模型」页面添加</p>
          </div>
          <div class="form-group">
            <label>语音合成模型（TTS）</label>
            <select v-model="form.tts_model_config_id">
              <option :value="null">不绑定</option>
              <option v-for="m in ttsModelConfigs" :key="m.id" :value="m.id">{{ m.name }} ({{ m.model }})</option>
            </select>
            <p v-if="!ttsModelConfigs.length" class="field-hint">暂无 tts 类型模型，请先在「模型」页面添加</p>
          </div>
          <div v-if="form.tts_model_config_id && formTtsSpeakerOptions.length" class="form-group">
            <label>TTS Speaker</label>
            <select v-model="form.tts_speaker">
              <option value="">使用默认</option>
              <option v-for="s in formTtsSpeakerOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
            </select>
            <p class="field-hint">留空继承模型默认；手动选择覆盖。选项来自所选 TTS 模型。</p>
          </div>
          <div class="form-group">
            <label>数字人引擎</label>
            <select v-model="form.avatar_engine">
              <option value="none">不使用数字人</option>
              <option value="live2d">Live2D（Cubism 内置）</option>
              <option value="liteavatar">LiteAvatar（已配置数字人）</option>
              <option value="liveact">LiveAct（已配置数字人）</option>
            </select>
          </div>
          <template v-if="form.avatar_engine !== 'none'">
            <div v-if="form.avatar_engine === 'live2d'" class="form-group">
              <label>绑定数字人 <span class="req">*</span></label>
              <DigitalHumanPicker
                v-model="form.digital_human_id"
                :items="live2dDigitalHumans"
              />
              <p v-if="!live2dDigitalHumans.length" class="field-hint">
                暂无 Live2D 数字人，请先在「数字人」页面创建并上线
              </p>
              <p v-else class="field-hint">选择已上线的 Live2D 数字人卡片</p>
            </div>
            <div v-else class="form-group">
              <label>绑定数字人 <span class="req">*</span></label>
              <DigitalHumanPicker
                v-model="form.digital_human_id"
                :items="form.avatar_engine === 'liveact' ? liveactDigitalHumans : liteavatarDigitalHumans"
              />
              <p v-if="form.avatar_engine === 'liveact' && !liveactDigitalHumans.length" class="field-hint">
                暂无 LiveAct 数字人，请先在「数字人」页面创建
              </p>
              <p v-else-if="!liteavatarDigitalHumans.length" class="field-hint">
                暂无 LiteAvatar 数字人，请先在「数字人」页面创建并下载资源
              </p>
              <p v-else class="field-hint">需同时绑定 TTS 模型，用于数字人口型同步语音</p>
            </div>
          </template>
          <div class="form-group">
            <label>系统提示词 <span class="req">*</span></label>
            <textarea v-model="form.system_prompt" rows="4" placeholder="定义角色的知识范围、回答风格和行为准则..." />
          </div>
          <div class="form-group"><label>性格描述</label><textarea v-model="form.personality" rows="2" placeholder="如：开朗外向，喜欢深入思考..." /></div>
          <div class="form-row">
            <div class="form-group flex-1">
              <label>能力标签（逗号分隔）</label>
              <input v-model="form.tags" placeholder="物理,量子力学,联网" />
              <p class="form-hint">含「联网 / search / web_search / 检索」时，用户说「查一下…」会触发联网搜索</p>
            </div>
            <div class="form-group flex-1"><label>爱好（逗号分隔）</label><input v-model="form.hobbies" placeholder="阅读,钢琴" /></div>
          </div>
          <div class="form-group">
            <label>头像</label>
            <div class="avatar-upload">
              <div class="avatar-preview" :style="avatarPreviewStyle"><img v-if="form.avatar" :src="form.avatar" class="avatar-preview-img" /><span v-else class="avatar-preview-text">{{ form.name?.charAt(0) || '?' }}</span></div>
              <input type="file" accept="image/*" @change="handleAvatarUpload" ref="fileInput" style="display:none" />
              <button type="button" class="btn-ghost btn-sm" :disabled="avatarUploading" @click="($refs.fileInput as HTMLInputElement)?.click()">
                {{ avatarUploading ? '上传中...' : '上传图片' }}
              </button>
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
import { ref, reactive, computed, onMounted, nextTick, watch } from 'vue';
import { useRouter } from 'vue-router';
import client from '../api/client';
import { useChatStore } from '../stores/chatStore';
import CharacterCard from '../components/CharacterCard.vue';
import FilterTabs from '../components/FilterTabs.vue';
import type { FilterTab } from '../components/FilterTabs.vue';
import type { Agent, ModelConfig, DigitalHuman } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';
import { avatarGradient } from '../utils/avatar';
import { uploadAvatar } from '../api/uploadAvatar';
import { LIVE2D_MODEL_OPTIONS, live2dModelLabel } from '../live2d/live2d.config';
import { modelNameForAgent } from '../live2d/modelMap';
import { parseSpeakerOptions } from '../utils/speakerOptions';
import DigitalHumanPicker from '../components/DigitalHumanPicker.vue';

const live2dModels = LIVE2D_MODEL_OPTIONS;

const router = useRouter();
const chatStore = useChatStore();
const agents = ref<Agent[]>([]);
const digitalHumans = ref<DigitalHuman[]>([]);
/** 按引擎过滤数字人 */
const live2dDigitalHumans = computed(() =>
  digitalHumans.value.filter(d => (d.engine || 'liteavatar') === 'live2d'),
);
const liteavatarDigitalHumans = computed(() =>
  digitalHumans.value.filter(d => (d.engine || 'liteavatar') === 'liteavatar'),
);
const liveactDigitalHumans = computed(() =>
  digitalHumans.value.filter(d => (d.engine || 'liteavatar') === 'liveact'),
);
const modelConfigs = ref<ModelConfig[]>([]);
const textModelConfigs = computed(() =>
  modelConfigs.value.filter(m => (m.modelType || 'text') === 'text'),
);
const asrModelConfigs = computed(() =>
  modelConfigs.value.filter(m => m.modelType === 'asr'),
);
const ttsModelConfigs = computed(() =>
  modelConfigs.value.filter(m => m.modelType === 'tts'),
);
const loading = ref(true);
const submitting = ref(false);
const avatarUploading = ref(false);
const showForm = ref(false);
const isEditing = ref(false);
const editingAgentId = ref<number | null>(null);
const showDeleteConfirm = ref(false);
const deletingAgent = ref<Agent | null>(null);
const selectedAgent = ref<Agent | null>(null);
const cardsVisible = ref(false);
const genderTab = ref('all');

const genderTabs = computed<FilterTab[]>(() => {
  const list = agents.value;
  const count = (g: string) => list.filter(a => a.gender === g).length;
  return [
    { value: 'all', label: '全部', count: list.length },
    { value: '男', label: '男', count: count('男') },
    { value: '女', label: '女', count: count('女') },
    { value: '其他', label: '其他', count: count('其他') },
    { value: 'unset', label: '未设置', count: list.filter(a => !a.gender).length },
  ];
});

const filteredAgents = computed(() => {
  if (genderTab.value === 'all') return agents.value;
  if (genderTab.value === 'unset') return agents.value.filter(a => !a.gender);
  return agents.value.filter(a => a.gender === genderTab.value);
});

watch(genderTab, () => {
  if (selectedAgent.value && !filteredAgents.value.some(a => a.id === selectedAgent.value!.id)) {
    selectedAgent.value = null;
  }
});

const form = reactive({
  name: '', nickname: '', gender: '', birth_date: '', system_prompt: '', personality: '', tags: '', hobbies: '', avatar: '',
  model_config_id: null as number | null,
  asr_model_config_id: null as number | null,
  tts_model_config_id: null as number | null,
  tts_speaker: '',
  live2d_model: '',
  avatar_engine: 'none' as 'none' | 'live2d' | 'liteavatar' | 'liveact',
  digital_human_id: '',
});

const formTtsModel = computed(() =>
  ttsModelConfigs.value.find(m => m.id === form.tts_model_config_id) ?? null,
);
const formTtsSpeakerOptions = computed(() =>
  parseSpeakerOptions(formTtsModel.value?.ttsSpeakerOptions),
);

function syncFormTtsSpeaker() {
  const options = formTtsSpeakerOptions.value;
  if (!form.tts_model_config_id || !options.length) {
    form.tts_speaker = '';
    return;
  }
  // 如果当前 speaker 仍有效（在选项值中）则保留，否则清空（使用默认）
  const values = options.map(o => o.value);
  if (form.tts_speaker && !values.includes(form.tts_speaker)) {
    form.tts_speaker = '';
  }
}

watch(() => form.tts_model_config_id, () => syncFormTtsSpeaker());

watch(() => form.avatar_engine, () => {
  form.digital_human_id = '';
}, { flush: 'sync' });

const avatarPreviewStyle = computed(() => {
  if (form.avatar) return { backgroundImage: `url(${form.avatar})`, backgroundSize: 'cover' };
  const g = [['#a78bfa','#7c3aed'],['#f472b6','#db2777'],['#38bdf8','#0284c7'],['#34d399','#059669'],['#fb923c','#ea580c'],['#f87171','#dc2626']];
  const h = (form.name || '?').charCodeAt(0) % 6;
  return { background: `linear-gradient(135deg, ${g[h][0]}, ${g[h][1]})` };
});

async function loadModelConfigs() {
  try {
    const { data } = await client.get('/model-configs');
    modelConfigs.value = (data.data || []).map((c: Record<string, unknown>) => ({
      id: c.id as number,
      name: (c.name as string) || '',
      provider: ((c.provider as string) || 'openai') as 'openai' | 'anthropic',
      model: (c.model as string) || '',
      baseUrl: (c.baseUrl as string) || (c.base_url as string) || '',
      modelType: (c.modelType as string) || (c.model_type as string) || 'text',
      ttsSpeakerOptions: (c.ttsSpeakerOptions as string) || (c.tts_speaker_options as string) || '',
      ttsSpeaker: (c.ttsSpeaker as string) || (c.tts_speaker as string) || '',
    }));
  } catch (e) { console.error('加载模型配置失败', e); }
}

async function loadDigitalHumans() {
  try {
    const { data } = await client.get('/digital-humans');
    digitalHumans.value = (data.data || []).map((d: Record<string, unknown>) => ({
      id: d.id as string,
      code: (d.code as string) || '',
      name: (d.name as string) || '',
      engine: (d.engine as string) || 'liteavatar',
      previewUrl: (d.previewUrl as string) || (d.preview_url as string) || '',
      preview_url: (d.previewUrl as string) || (d.preview_url as string) || '',
      avatarName: (d.avatarName as string) || (d.avatar_name as string) || '',
      avatar_name: (d.avatarName as string) || (d.avatar_name as string) || '',
      resourceStatus: (d.resourceStatus as string) || (d.resource_status as string) || '',
      resource_status: (d.resourceStatus as string) || (d.resource_status as string) || '',
      online: (d.online as number) ?? (d.is_online ? 1 : 0),
      isOnline: !!(d.isOnline ?? d.is_online ?? ((d.online as number) === 1)),
      is_online: !!(d.isOnline ?? d.is_online ?? ((d.online as number) === 1)),
    }));
  } catch (e) {
    console.error('加载数字人列表失败', e);
  }
}

async function loadAgents() {
  loading.value = true;
  try {
    const { data } = await client.get('/agents', { params: { char_type: 'AI' } });
    agents.value = (data.data || []).map(normalizeAgent);
    await nextTick();
    cardsVisible.value = true;
  } catch (e) { console.error('加载角色失败', e); }
  finally { loading.value = false; }
}

function normalizeAgent(a: any): Agent {
  return {
    ...a,
    modelConfigId: a.modelConfigId ?? a.model_config_id ?? null,
    asrModelConfigId: a.asrModelConfigId ?? a.asr_model_config_id ?? null,
    ttsModelConfigId: a.ttsModelConfigId ?? a.tts_model_config_id ?? null,
    ttsSpeaker: a.ttsSpeaker ?? a.tts_speaker ?? '',
    live2dModel: a.live2dModel ?? a.live2d_model ?? '',
    avatarEngine: a.avatarEngine ?? a.avatar_engine ?? 'live2d',
    digitalHumanId: a.digitalHumanId ?? a.digital_human_id ?? '',
    liteavatarName: a.liteavatarName ?? a.liteavatar_name ?? '',
    tags: typeof a.tags==='string' ? a.tags.split(',').filter(Boolean) : (a.tags||[]),
    hobbies: typeof a.hobbies==='string' ? a.hobbies.split(',').filter(Boolean) : (a.hobbies||[]),
  };
}

function avatarEngineLabel(a: Agent) {
  return live2dLabel(a);
}

function live2dLabel(a: Agent) {
  const engine = (a.avatarEngine || 'none').toLowerCase();
  if (engine === 'none') return '未启用';
  // 优先用数字人卡片名称
  const id = a.digitalHumanId?.trim();
  if (id) {
    const dh = digitalHumans.value.find(d => d.id === id);
    if (dh) {
      const prefix = engine === 'liveact' ? 'LiveAct' : engine === 'liteavatar' ? 'LiteAvatar' : 'Live2D';
      return `${prefix}：${dh.name}`;
    }
  }
  if (engine === 'liteavatar') return 'LiteAvatar：未绑定';
  if (engine === 'liveact') return 'LiveAct：未绑定';
  // Live2D 兜底：modelNameForAgent
  const name = modelNameForAgent(a);
  const bound = a.live2dModel?.trim();
  if (bound) return `Live2D：${live2dModelLabel(name)}`;
  return `Live2D：${live2dModelLabel(name)}（自动）`;
}

function openCreateForm() {
  isEditing.value = false;
  editingAgentId.value = null;
  Object.assign(form, {
    name: '', nickname: '', gender: '', birth_date: '', system_prompt: '', personality: '', tags: '', hobbies: '', avatar: '',
    model_config_id: null, asr_model_config_id: null, tts_model_config_id: null, tts_speaker: '',
    live2d_model: '', avatar_engine: 'none', digital_human_id: '',
  });
  showForm.value = true;
}

function openEditForm(a: Agent) {
  isEditing.value = true;
  editingAgentId.value = a.id;
  Object.assign(form, {
    name: a.name || '', nickname: a.nickname || '', gender: a.gender || '', birth_date: a.birthDate || '',
    system_prompt: a.systemPrompt || '', personality: a.personality || '',
    tags: Array.isArray(a.tags) ? a.tags.join(',') : (a.tags || ''),
    hobbies: Array.isArray(a.hobbies) ? a.hobbies.join(',') : (a.hobbies || ''),
    avatar: a.avatar || '',
    model_config_id: a.modelConfigId ?? null,
    asr_model_config_id: a.asrModelConfigId ?? null,
    tts_model_config_id: a.ttsModelConfigId ?? null,
    tts_speaker: a.ttsSpeaker || '',
    live2d_model: a.live2dModel || '',
    avatar_engine: (a.avatarEngine && a.avatarEngine !== 'none' ? a.avatarEngine : 'none') as 'none' | 'live2d' | 'liteavatar' | 'liveact',
    digital_human_id: a.digitalHumanId || '',
  });
  syncFormTtsSpeaker();
  showForm.value = true;
}

function closeForm() { showForm.value = false; }

async function handleAvatarUpload(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0];
  if (!f) return;
  if (!f.type.startsWith('image/')) return toast.error('请选择图片文件');
  if (f.size > 10 * 1024 * 1024) return toast.error('图片不能超过 10MB');
  avatarUploading.value = true;
  try {
    form.avatar = await uploadAvatar(f);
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
  if (!form.name.trim()) return toast.error('角色名称不能为空');
  if (!form.system_prompt.trim()) return toast.error('AI 角色需要填写系统提示词');
  if (form.avatar_engine !== 'none') {
    if (!form.digital_human_id.trim()) return toast.error('需选择数字人');
    if (form.avatar_engine === 'liteavatar' || form.avatar_engine === 'liveact') {
      if (!form.tts_model_config_id) return toast.error('需绑定 TTS 模型');
    }
  }
  submitting.value = true;
  // Live2D 从选中的数字人卡片读取模型名
  const live2dModel = form.avatar_engine === 'live2d'
    ? (digitalHumans.value.find(d => d.id === form.digital_human_id)?.avatar_name || form.live2d_model.trim())
    : '';
  const p: Record<string, unknown> = {
    char_type: 'AI', name: form.name.trim(), system_prompt: form.system_prompt.trim(), tags: form.tags.trim(),
    nickname: form.nickname.trim(), gender: form.gender, birth_date: form.birth_date,
    hobbies: form.hobbies.trim(), personality: form.personality.trim(), avatar: form.avatar,
    model_config_id: form.model_config_id,
    asr_model_config_id: form.asr_model_config_id,
    tts_model_config_id: form.tts_model_config_id,
    tts_speaker: form.tts_model_config_id ? form.tts_speaker.trim() : '',
    avatar_engine: form.avatar_engine,
    live2d_model: live2dModel,
    digital_human_id: form.avatar_engine !== 'none' ? form.digital_human_id.trim() : '',
  };
  try { if (isEditing.value && editingAgentId.value) await client.put(`/agents/${editingAgentId.value}`, p); else await client.post('/agents', p); closeForm(); await loadAgents(); }
  catch (e) { console.error('保存失败', e); toast.error('保存失败'); } finally { submitting.value = false; }
}

function confirmDelete(a: Agent) { deletingAgent.value = a; showDeleteConfirm.value = true; }

async function handleDelete() { if (!deletingAgent.value) return; try { await client.delete(`/agents/${deletingAgent.value.id}`); showDeleteConfirm.value = false; await loadAgents(); toast.success('角色已删除'); } catch (e) { console.error('删除失败', e); toast.error('删除失败'); } }

async function startChat(a: Agent) {
  try {
    const r = await client.post('/groups', {
      name: `与${a.nickname || a.name}的对话`,
      topic: '自由对话',
      chat_type: 'private',
      scenario: '',
      member_ids: [a.id],
    });
    const gid = r.data.data?.groupId || r.data.data?.group_id;
    if (!gid) {
      toast.error('无法进入对话');
      return;
    }
    chatStore.setCurrentGroup(gid);
    router.push({ path: '/chat', query: { group: gid } });
  } catch (e) {
    console.error('进入对话失败', e);
    toast.error('进入对话失败');
  }
}

function modelLabel(id?: number | null) {
  if (!id) return '模型：系统默认';
  const m = textModelConfigs.value.find(c => c.id === id) || modelConfigs.value.find(c => c.id === id);
  return m ? `模型：${m.name}` : '模型：已绑定';
}

function modelDetailText(id?: number | null) {
  if (!id) return '使用系统默认 text 模型';
  const m = textModelConfigs.value.find(c => c.id === id) || modelConfigs.value.find(c => c.id === id);
  if (!m) return `已绑定模型 #${id}（配置可能已删除或非 text 类型）`;
  return `${m.name} · ${m.model}（${m.provider === 'anthropic' ? 'Anthropic' : 'OpenAI 兼容'}）`;
}

function voiceModelDetailText(id: number | null | undefined, type: 'asr' | 'tts', speaker?: string) {
  if (!id) return '未绑定';
  const list = type === 'asr' ? asrModelConfigs.value : ttsModelConfigs.value;
  const m = list.find(c => c.id === id) || modelConfigs.value.find(c => c.id === id);
  if (!m) return `已绑定模型 #${id}（配置可能已删除或类型不匹配）`;
  const base = `${m.name} · ${m.model}`;
  if (type === 'tts' && speaker) return `${base} · Speaker: ${speaker}`;
  return base;
}

function heroGradient(name: string) {
  return avatarGradient(name);
}

function selectAgent(a: Agent) { selectedAgent.value = a; }

useModal(showForm, closeForm);
useModal(showDeleteConfirm, () => { showDeleteConfirm.value = false; });

onMounted(async () => {
  await Promise.all([loadAgents(), loadModelConfigs(), loadDigitalHumans()]);
});
</script>

<style scoped>
.agent-manager { width: 100%; box-sizing: border-box; }

/* 详情面板 */
.detail-panel {
  position: sticky; top: 0;
  background: var(--bg-surface);
  border: 1px solid rgba(var(--border-rgb), 0.38);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md), var(--highlight-top);
  max-height: calc(100dvh - 88px);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.detail-panel__close {
  position: absolute; top: 12px; right: 12px; z-index: 2;
  background: rgba(0, 0, 0, 0.35); border: none; border-radius: 8px;
  width: 32px; height: 32px; display: flex; align-items: center; justify-content: center;
  cursor: pointer; color: #fff; backdrop-filter: blur(4px);
  transition: background 0.2s;
}
.detail-panel__close:hover { background: rgba(0, 0, 0, 0.5); }
.detail-panel__hero {
  height: 88px; position: relative; flex-shrink: 0;
}
.detail-panel__avatar {
  position: absolute; left: 24px; bottom: -28px;
  width: 72px; height: 72px; border-radius: 50%; overflow: hidden;
  border: 3px solid var(--bg-surface);
  box-shadow: var(--shadow-md);
}
.detail-panel__avatar img { width: 100%; height: 100%; object-fit: cover; }
.detail-panel__avatar span {
  width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;
  font-size: 28px; font-weight: 700; color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
}
.detail-panel__body {
  flex: 1; min-height: 0; overflow-y: auto;
  padding: 40px 24px 16px;
}
.detail-panel__title {
  margin: 0 0 4px; font-size: 20px; font-weight: 700; color: var(--text-primary);
}
.detail-panel__subtitle {
  margin: 0 0 12px; font-size: 13px; color: var(--text-muted);
}
.detail-panel__chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 20px; }
.detail-block { margin-bottom: 18px; }
.detail-block h4 {
  margin: 0 0 8px; font-size: 11px; font-weight: 600;
  color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.06em;
}
.detail-block p {
  margin: 0; font-size: 14px; color: var(--text-secondary); line-height: 1.65;
}
.detail-block__mono {
  font-family: var(--font-mono); font-size: 12px;
  background: var(--bg-elevated); border-radius: var(--radius-sm);
  padding: 12px; white-space: pre-wrap; word-break: break-word;
  border: 1px solid var(--border-light);
}
.detail-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.chip {
  font-size: 12px; padding: 4px 10px; border-radius: var(--radius-full);
  background: var(--glass); color: var(--text-secondary);
  border: 1px solid var(--border-light);
}
.chip--accent { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.chip--tag { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.chip--hobby { background: var(--pink-soft); color: var(--pink); border-color: transparent; }
.chip--live2d { background: rgba(56, 189, 248, 0.12); color: #38bdf8; border-color: transparent; }
.detail-panel__footer {
  flex-shrink: 0; display: flex; flex-wrap: wrap; gap: 8px;
  padding: 14px 20px; border-top: 1px solid var(--border-light);
  background: var(--bg-primary);
}

.detail-enter-active { animation: detail-in 0.4s cubic-bezier(0.34, 1.56, 0.64, 1); }
.detail-leave-active { animation: detail-out 0.22s ease; }
@keyframes detail-in {
  from { opacity: 0; transform: translateX(24px); }
  to { opacity: 1; transform: translateX(0); }
}
@keyframes detail-out {
  to { opacity: 0; transform: translateX(12px); }
}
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
.form-hint { margin: 4px 0 0; font-size: 11px; color: var(--text-muted); line-height: 1.4; }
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

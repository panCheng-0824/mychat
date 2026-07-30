<!--
  模型配置页 — CRUD + 可用性测试
-->
<template>
  <div class="model-config page-shell">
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

    <div v-else>
      <FilterTabs v-model="typeTab" :tabs="typeTabs" />
      <div v-if="!filteredConfigs.length" class="filter-empty">该类型下暂无配置</div>
      <div v-else class="split-layout" :class="{ 'split-layout--detail-open': selectedConfig }">
      <div
        class="split-layout__list card-area"
        :class="{ 'card-area--narrow': !!selectedConfig }"
      >
        <div class="card-grid">
        <div
          v-for="(c, i) in filteredConfigs" :key="c.id"
          class="config-card spotlight-card card-stagger"
          :class="{ 'config-card--selected': selectedConfig?.id === c.id, 'config-card--compact': !!selectedConfig, visible: cardsVisible }"
          :style="{ animationDelay: cardsVisible ? i * 0.04 + 's' : '0s' }"
          @click="selectConfig(c)"
        >
          <div class="config-card__main">
            <div class="config-card__icon" :class="'config-card__icon--' + c.provider">
              {{ c.provider === 'anthropic' ? 'A' : 'O' }}
            </div>
            <div class="config-card__body">
              <div class="config-card__head">
                <span class="config-card__name">{{ c.name }}</span>
                <span v-if="c.isDefault" class="config-card__badge config-card__badge--default">默认</span>
              </div>
              <p class="config-card__model">{{ c.model }}</p>
              <div v-if="!selectedConfig" class="config-card__badges">
                <span class="config-card__badge" :class="'config-card__badge--' + (c.modelType || 'text')">{{ typeLabel(c.modelType) }}</span>
                <span class="config-card__badge">{{ providerLabel(c.provider) }}</span>
              </div>
            </div>
          </div>
          <div v-if="!selectedConfig" class="config-card__actions" @click.stop>
            <button class="btn-ghost btn-sm btn-test" :disabled="testingId === c.id || !supportsTest(c.provider, c.modelType || 'text')" @click="testSaved(c)">
              <span v-if="testingId === c.id" class="spinner spinner--sm" />
              <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
              测试
            </button>
            <button class="btn-ghost btn-sm" @click="openEditForm(c)">编辑</button>
          </div>
        </div>
        </div>
      </div>

      <Transition name="detail">
        <aside v-if="selectedConfig" class="detail-panel split-layout__detail">
          <button class="detail-panel__close" @click="selectedConfig = null" aria-label="关闭">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
          <div class="detail-panel__hero" :class="'detail-panel__hero--' + selectedConfig.provider">
            <div class="detail-panel__icon" :class="'detail-panel__icon--' + selectedConfig.provider">
              {{ selectedConfig.provider === 'anthropic' ? 'A' : 'O' }}
            </div>
          </div>
          <div class="detail-panel__body">
            <div class="detail-panel__head">
              <div class="detail-panel__head-main">
                <h2 class="detail-panel__title">{{ selectedConfig.name }}</h2>
                <p class="detail-panel__subtitle">{{ providerLabel(selectedConfig.provider) }} · {{ typeLabel(selectedConfig.modelType) }}</p>
              </div>
              <button class="btn-ghost btn-sm detail-panel__edit" @click="openEditForm(selectedConfig)">编辑</button>
            </div>
            <div class="detail-panel__chips">
              <span v-if="selectedConfig.isDefault" class="chip chip--accent">默认配置</span>
              <span class="chip">{{ providerLabel(selectedConfig.provider) }}</span>
              <span class="chip">{{ typeLabel(selectedConfig.modelType) }}</span>
            </div>
            <div class="detail-block">
              <h4>模型</h4>
              <p class="detail-block__mono">{{ selectedConfig.model }}</p>
            </div>
            <div class="detail-block">
              <h4>API 地址</h4>
              <p class="detail-block__mono detail-block__mono--break">{{ selectedConfig.baseUrl }}</p>
            </div>
            <div v-if="selectedConfig.apiKeyMasked" class="detail-block">
              <h4>API Key</h4>
              <p class="detail-block__mono">{{ selectedConfig.apiKeyMasked }}</p>
            </div>
            <div v-if="selectedConfig.modelType === 'tts'" class="detail-block">
              <h4>TTS 模式</h4>
              <div class="detail-panel__chips">
                <span class="chip" :class="selectedConfig.ttsMode === 'preset' ? 'chip--accent' : ''">
                  {{ selectedConfig.ttsMode === 'preset' ? 'Preset（预设音色）' : 'Clone（语音克隆）' }}
                </span>
              </div>
              <template v-if="selectedConfig.ttsMode === 'preset'">
                <p v-if="selectedConfig.ttsInstruct" class="field-hint" style="margin-top:8px"><strong>风格指令：</strong>{{ selectedConfig.ttsInstruct }}</p>
                <p v-if="selectedConfig.ttsLanguage" class="field-hint"><strong>语言：</strong>{{ selectedConfig.ttsLanguage }}</p>
              </template>
            </div>
            <div v-if="selectedConfig.modelType === 'tts' && selectedConfig.ttsMode !== 'preset'" class="detail-block">
              <h4>克隆音色</h4>
              <p class="field-hint">上传参考音频（建议 3~10 秒）并填写逐字稿；角色绑定 Speaker 时选择音色名称。</p>
              <div v-if="voicesLoading" class="field-hint">加载音色…</div>
              <ul v-else-if="ttsVoices.length" class="voice-list">
                <li v-for="v in ttsVoices" :key="v.id" class="voice-list__item">
                  <div class="voice-list__main">
                    <strong>{{ v.name }}</strong>
                    <span v-if="v.name === selectedConfig.ttsSpeaker" class="chip chip--accent">默认</span>
                    <p class="voice-list__text">{{ v.refText }}</p>
                    <audio v-if="v.refAudioUrl" class="test-audio" controls :src="v.refAudioUrl" preload="none" />
                  </div>
                  <div class="voice-list__actions">
                    <button
                      class="btn-ghost btn-sm"
                      :disabled="v.name === selectedConfig.ttsSpeaker || settingDefaultVoiceId === v.id"
                      @click="setDefaultVoice(v)"
                    >设默认</button>
                    <button class="btn-ghost btn-ghost--danger btn-sm" @click="deleteVoice(v)">删除</button>
                  </div>
                </li>
              </ul>
              <p v-else class="field-hint">暂无克隆音色，请在下方添加。</p>

              <div class="voice-form">
                <div class="form-group">
                  <label>音色名称 <span class="req">*</span></label>
                  <input v-model="voiceForm.name" maxlength="64" placeholder="如：我的声音" />
                </div>
                <div class="form-group">
                  <label>参考音频 <span class="req">*</span></label>
                  <input type="file" accept="audio/*" @change="handleVoiceFileChange" />
                  <p class="field-hint">{{ voiceForm.fileName || (voiceForm.ref_audio_url ? '已上传' : '支持 wav/mp3，≤10MB') }}</p>
                  <audio v-if="voiceForm.ref_audio_url" class="test-audio" controls :src="voiceForm.ref_audio_url" preload="none" />
                </div>
                <div class="form-group">
                  <label>参考音频文稿 <span class="req">*</span></label>
                  <textarea v-model="voiceForm.ref_text" rows="2" placeholder="必须与参考音频内容一致" />
                </div>
                <button class="btn-primary btn-sm" :disabled="voiceSubmitting || voiceUploading" @click="addVoice">
                  <span v-if="voiceSubmitting || voiceUploading" class="spinner spinner--sm" />
                  {{ voiceUploading ? '上传中…' : voiceSubmitting ? '保存中…' : '添加音色' }}
                </button>
              </div>

              <p v-if="selectedConfig.ttsSpeakerOptions" class="field-hint" style="margin-top:12px">
                当前可选 Speaker：{{ selectedConfig.ttsSpeakerOptions }}
                <template v-if="selectedConfig.ttsSpeaker"> · 默认 {{ selectedConfig.ttsSpeaker }}</template>
              </p>
            </div>
            <div v-if="isUsabilityType(selectedConfig.modelType || 'text')" class="detail-block">
              <h4>测试模板</h4>
              <div class="test-template test-template--inline">
                <p class="field-hint">{{ testTemplateHint(selectedConfig.modelType || 'text') }}</p>
                <div v-if="selectedConfig.modelType === 'text' || selectedConfig.modelType === 'tts'" class="form-group">
                  <label>{{ selectedConfig.modelType === 'text' ? '测试问题' : '待合成文本' }}</label>
                  <textarea v-model="savedTestTemplate.input" rows="3" :placeholder="defaultTestInput(selectedConfig.modelType || 'text')" />
                </div>
                <div v-if="selectedConfig.modelType === 'tts'" class="form-group">
                  <label>测试 Speaker <span class="req">*</span></label>
                  <select v-if="savedSpeakerOptions.length" v-model="savedTestTemplate.voice">
                    <option v-for="s in savedSpeakerOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
                  </select>
                  <input v-else v-model="savedTestTemplate.voice" placeholder="请先添加克隆音色或填写 Speaker 选项" />
                  <p v-if="!savedSpeakerOptions.length" class="field-hint">请在上方「克隆音色」添加音色，或编辑配置填写内置 Speaker。</p>
                </div>
                <div v-if="selectedConfig.modelType === 'asr'" class="form-group">
                  <label>测试音频</label>
                  <input type="file" accept="audio/*" @change="handleSavedAudioChange" />
                  <p class="field-hint">{{ savedTestTemplate.audioFileName || '请选择一段音频用于语音识别可用性测试。' }}</p>
                </div>
              </div>
            </div>
            <div v-if="testResults[selectedConfig.id]" class="detail-block">
              <h4>可用性测试</h4>
              <div class="test-banner" :class="testResults[selectedConfig.id]!.success ? 'test-ok' : 'test-fail'">
                <svg v-if="testResults[selectedConfig.id]!.success" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
                <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
                <span>
                  {{ testResults[selectedConfig.id]!.message }}
                  <template v-if="testResults[selectedConfig.id]!.latencyMs"> · {{ testResults[selectedConfig.id]!.latencyMs }}ms</template>
                </span>
              </div>
              <div v-if="testResults[selectedConfig.id]!.outputText" class="test-output">
                <label>模型输出</label>
                <p>{{ testResults[selectedConfig.id]!.outputText }}</p>
              </div>
              <audio v-if="resultAudioSrc(testResults[selectedConfig.id])" class="test-audio" controls :src="resultAudioSrc(testResults[selectedConfig.id])"></audio>
            </div>
          </div>
          <div class="detail-panel__footer">
            <button
              class="btn-ghost btn-sm btn-test"
              :disabled="testingId === selectedConfig.id || !supportsTest(selectedConfig.provider, selectedConfig.modelType || 'text')"
              @click="testSaved(selectedConfig)"
            >
              <span v-if="testingId === selectedConfig.id" class="spinner spinner--sm" />
              <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
              测试可用性
            </button>
            <button
              class="btn-ghost btn-sm"
              :class="{ 'btn-ghost--active': selectedConfig.isDefault }"
              :disabled="settingDefaultId === selectedConfig.id || !!selectedConfig.isDefault"
              @click="setDefault(selectedConfig)"
            >
              <span v-if="settingDefaultId === selectedConfig.id" class="spinner spinner--sm" />
              {{ selectedConfig.isDefault ? '已是默认' : '设为默认' }}
            </button>
            <button class="btn-ghost btn-ghost--danger btn-sm" @click="confirmDelete(selectedConfig)">删除</button>
          </div>
        </aside>
      </Transition>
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
              <option value="rerank">Reranker（重排序）</option>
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

          <template v-if="form.model_type === 'tts'">
            <div class="form-group">
              <label>TTS 模式 <span class="req">*</span></label>
              <select v-model="form.tts_mode">
                <option value="clone">Clone（语音克隆，Base 模型）</option>
                <option value="preset">Preset（预设音色，CustomVoice 模型）</option>
              </select>
              <p class="field-hint">Clone 需上传参考音频；Preset 使用内置 Speaker + 指令控制风格。</p>
            </div>
            <div class="form-group">
              <label>内置 Speaker 选项（可选）</label>
              <input v-model="form.tts_speaker_options" placeholder="如 甜美女声=Vivian|温柔女声=Serena|阳光男声=Ryan（支持别名=原名格式）" />
              <p class="field-hint">支持竖线分隔；格式：「别名=原名」或直接原名。Base 克隆模型可留空，保存后在详情面板上传参考音频。</p>
            </div>
            <div v-if="formSpeakerOptions.length" class="form-group">
              <label>默认 Speaker</label>
              <select v-model="form.tts_speaker">
                <option value="">请选择</option>
                <option v-for="s in formSpeakerOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
              </select>
            </div>
            <div v-if="form.tts_mode === 'preset'" class="form-group">
              <label>风格指令（可选）</label>
              <input v-model="form.tts_instruct" :placeholder="'如「用特别愤怒的语气说」「温柔一点」'" />
              <p class="field-hint">用自然语言描述期望的语调、情感、语速等。</p>
            </div>
            <div v-if="form.tts_mode === 'preset'" class="form-group">
              <label>语言（可选）</label>
              <select v-model="form.tts_language">
                <option value="Auto">Auto（自动检测）</option>
                <option value="Chinese">Chinese</option>
                <option value="English">English</option>
                <option value="Japanese">Japanese</option>
                <option value="Korean">Korean</option>
                <option value="German">German</option>
                <option value="French">French</option>
                <option value="Russian">Russian</option>
                <option value="Portuguese">Portuguese</option>
                <option value="Spanish">Spanish</option>
                <option value="Italian">Italian</option>
              </select>
            </div>
          </template>

          <div v-if="isUsabilityType(form.model_type)" class="test-template">
            <div class="test-template__head">
              <strong>测试模板</strong>
              <span>{{ testTemplateHint(form.model_type) }}</span>
            </div>
            <div v-if="form.model_type === 'text' || form.model_type === 'tts'" class="form-group">
              <label>{{ form.model_type === 'text' ? '测试问题' : '待合成文本' }}</label>
              <textarea v-model="formTestTemplate.input" rows="3" :placeholder="defaultTestInput(form.model_type)" />
            </div>
            <div v-if="form.model_type === 'tts'" class="form-group">
              <label>测试 Speaker <span class="req">*</span></label>
              <select v-if="formSpeakerOptions.length" v-model="formTestTemplate.voice">
                <option v-for="s in formSpeakerOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
              </select>
              <input v-else v-model="formTestTemplate.voice" placeholder="请先填写上方 Speaker 选项" />
            </div>
            <div v-if="form.model_type === 'asr'" class="form-group">
              <label>测试音频</label>
              <input type="file" accept="audio/*" @change="handleFormAudioChange" />
              <p class="field-hint">{{ formTestTemplate.audioFileName || '未上传时后端会使用内置静音 WAV，仅适合连通性兜底。' }}</p>
            </div>
          </div>

          <!-- 表单内测试结果 -->
          <div v-if="formTestResult" class="test-banner" :class="formTestResult.success ? 'test-ok' : 'test-fail'">
            <svg v-if="formTestResult.success" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
            <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
            <span>{{ formTestResult.message }}<template v-if="formTestResult.latencyMs"> ({{ formTestResult.latencyMs }}ms)</template></span>
          </div>
          <div v-if="formTestResult?.outputText" class="test-output">
            <label>模型输出</label>
            <p>{{ formTestResult.outputText }}</p>
          </div>
          <audio v-if="resultAudioSrc(formTestResult)" class="test-audio" controls :src="resultAudioSrc(formTestResult)"></audio>

          <div class="form-actions form-actions--split">
            <button type="button" class="btn-ghost btn-test-form" :disabled="testingForm || !canTestForm" :title="canTestForm ? '' : 'Anthropic 仅支持 text 类型测试'" @click="testForm">
              <span v-if="testingForm" class="spinner spinner--sm" />
              <svg v-else width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/></svg>
              测试可用性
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
import { ref, reactive, computed, onMounted, nextTick, watch } from 'vue';
import axios from 'axios';
import client from '../api/client';
import FilterTabs from '../components/FilterTabs.vue';
import type { FilterTab } from '../components/FilterTabs.vue';
import type { ModelConfig, ModelTestResult, ApiResponse, TtsVoice } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';
import { parseSpeakerOptions } from '../utils/speakerOptions';
import { uploadTtsVoice } from '../api/uploadTtsVoice';

const configs = ref<ModelConfig[]>([]);
const selectedConfig = ref<ModelConfig | null>(null);
const cardsVisible = ref(false);
const typeTab = ref('all');
const ttsVoices = ref<TtsVoice[]>([]);
const voicesLoading = ref(false);
const voiceSubmitting = ref(false);
const voiceUploading = ref(false);
const settingDefaultVoiceId = ref<number | null>(null);
const voiceForm = reactive({
  name: '',
  ref_audio_url: '',
  ref_text: '',
  fileName: '',
});

const MODEL_TYPES = ['text', 'embedding', 'rerank', 'asr', 'tts'] as const;
type UsabilityModelType = 'text' | 'asr' | 'tts';
interface TestTemplate {
  input: string;
  voice: string;
  audioBase64: string;
  audioFileName: string;
}

const typeTabs = computed<FilterTab[]>(() => {
  const list = configs.value;
  const countByType = (t: string) => list.filter(c => (c.modelType || 'text') === t).length;
  return [
    { value: 'all', label: '全部', count: list.length },
    ...MODEL_TYPES.map(t => ({ value: t, label: typeLabel(t), count: countByType(t) })),
  ];
});

const filteredConfigs = computed(() => {
  if (typeTab.value === 'all') return configs.value;
  return configs.value.filter(c => (c.modelType || 'text') === typeTab.value);
});

function createTestTemplate(modelType = 'text', voice = ''): TestTemplate {
  return {
    input: defaultTestInput(modelType),
    voice,
    audioBase64: '',
    audioFileName: '',
  };
}

const formTestTemplate = reactive<TestTemplate>(createTestTemplate('text'));
const savedTestTemplate = reactive<TestTemplate>(createTestTemplate('text'));

function resetTestTemplate(target: TestTemplate, modelType: string, voice = '') {
  Object.assign(target, createTestTemplate(modelType, voice));
}

watch(typeTab, () => {
  if (selectedConfig.value && !filteredConfigs.value.some(c => c.id === selectedConfig.value!.id)) {
    selectedConfig.value = null;
  }
});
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
  tts_speaker_options: '',
  tts_speaker: '',
  tts_mode: 'clone' as string,
  tts_instruct: '',
  tts_language: 'Auto' as string,
});

const formSpeakerOptions = computed(() => parseSpeakerOptions(form.tts_speaker_options));
const savedSpeakerOptions = computed(() =>
  parseSpeakerOptions(selectedConfig.value?.ttsSpeakerOptions),
);

function syncFormTtsSpeaker() {
  const options = formSpeakerOptions.value;
  if (!options.length) {
    form.tts_speaker = '';
    formTestTemplate.voice = '';
    return;
  }
  const values = options.map(o => o.value);
  if (!values.includes(form.tts_speaker)) {
    form.tts_speaker = values[0];
  }
  if (!values.includes(formTestTemplate.voice)) {
    formTestTemplate.voice = form.tts_speaker || values[0];
  }
}

function syncSavedTestVoice() {
  const options = savedSpeakerOptions.value;
  const defaultVoice = selectedConfig.value?.ttsSpeaker || options[0]?.value || '';
  resetTestTemplate(savedTestTemplate, selectedConfig.value?.modelType || 'text', defaultVoice);
}

watch(() => form.model_type, (type) => {
  if (type !== 'tts') {
    form.tts_speaker_options = '';
    form.tts_speaker = '';
  }
  resetTestTemplate(formTestTemplate, type);
  syncFormTtsSpeaker();
});
watch(() => form.tts_speaker_options, syncFormTtsSpeaker);
watch(() => form.tts_speaker, (speaker) => {
  if (speaker && form.model_type === 'tts') {
    formTestTemplate.voice = speaker;
  }
});
watch(() => selectedConfig.value?.id, syncSavedTestVoice);

function providerLabel(p: string) {
  return p === 'anthropic' ? 'Anthropic' : 'OpenAI';
}

function typeLabel(t: string | undefined) {
  const map: Record<string, string> = { text: '文本', embedding: '嵌入', rerank: '重排', asr: '语音识别', tts: '语音合成' };
  return map[t || 'text'] || '文本';
}

function isUsabilityType(type: string): type is UsabilityModelType {
  return type === 'text' || type === 'asr' || type === 'tts';
}

function defaultTestInput(type: string) {
  if (type === 'tts') return '你好！这是一次针对语音合成模型的系统性可用性测试。本次测试旨在全面评估该模型在自然度、流畅度、情感表达、多音字处理、停顿节奏以及长文本连贯性等方面的综合表现。';
  if (type === 'text') return '请用一句中文回答：你现在可以正常工作吗？';
  return '';
}

function testTemplateHint(type: string) {
  if (type === 'text') return '将用该问题进行一次真实问答。';
  if (type === 'tts') return '将用该文本和 Speaker 生成一段可播放音频。';
  return '将上传的音频发送给 ASR 模型并展示转写文本。';
}

function normalizeConfig(c: Record<string, unknown>): ModelConfig {
  return {
    id: c.id as number,
    name: (c.name as string) || '',
    provider: ((c.provider as string) || 'openai') as 'openai' | 'anthropic',
    model: (c.model as string) || '',
    baseUrl: (c.baseUrl as string) || (c.base_url as string) || '',
    apiKeyMasked: (c.apiKeyMasked as string) || (c.api_key_masked as string) || '',
    hasApiKey: !!(c.hasApiKey ?? c.has_api_key),
    isDefault: (c.isDefault as number) ?? (c.is_default as number) ?? 0,
    modelType: (c.modelType as string) || (c.model_type as string) || 'text',
    ttsSpeakerOptions: (c.ttsSpeakerOptions as string) || (c.tts_speaker_options as string) || '',
    ttsSpeaker: (c.ttsSpeaker as string) || (c.tts_speaker as string) || '',
    ttsMode: (c.ttsMode as string) || (c.tts_mode as string) || 'clone',
    ttsInstruct: (c.ttsInstruct as string) || (c.tts_instruct as string) || '',
    ttsLanguage: (c.ttsLanguage as string) || (c.tts_language as string) || 'Auto',
    createdAt: (c.createdAt as string) || (c.created_at as string),
  };
}



function selectConfig(c: ModelConfig) {
  selectedConfig.value = c;
  if (c.modelType === 'tts') {
    loadVoices(c.id);
  } else {
    ttsVoices.value = [];
  }
}

function syncSelectedConfig() {
  if (!selectedConfig.value) return;
  const next = configs.value.find(c => c.id === selectedConfig.value!.id);
  selectedConfig.value = next ?? null;
}

function normalizeVoice(v: Record<string, unknown>): TtsVoice {
  return {
    id: v.id as number,
    modelConfigId: (v.modelConfigId as number) ?? (v.model_config_id as number),
    name: (v.name as string) || '',
    refAudioUrl: (v.refAudioUrl as string) || (v.ref_audio_url as string) || '',
    refText: (v.refText as string) || (v.ref_text as string) || '',
    createdAt: (v.createdAt as string) || (v.created_at as string),
  };
}

function resetVoiceForm() {
  voiceForm.name = '';
  voiceForm.ref_audio_url = '';
  voiceForm.ref_text = '';
  voiceForm.fileName = '';
}

async function loadVoices(modelId: number) {
  voicesLoading.value = true;
  try {
    const { data } = await client.get<ApiResponse<Record<string, unknown>[]>>(`/model-configs/${modelId}/voices`);
    ttsVoices.value = (data.data || []).map(normalizeVoice);
  } catch (e) {
    console.error('[ModelConfig] 加载音色失败', e);
    ttsVoices.value = [];
  } finally {
    voicesLoading.value = false;
  }
}

async function handleVoiceFileChange(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  if (!file.type.startsWith('audio/')) {
    toast.error('请选择音频文件');
    return;
  }
  voiceUploading.value = true;
  try {
    voiceForm.ref_audio_url = await uploadTtsVoice(file);
    voiceForm.fileName = file.name;
    toast.success('参考音频已上传');
  } catch (e) {
    console.error('[ModelConfig] 上传参考音频失败', e);
    toast.error(e instanceof Error ? e.message : '上传失败');
  } finally {
    voiceUploading.value = false;
  }
}

async function addVoice() {
  if (!selectedConfig.value) return;
  if (!voiceForm.name.trim()) {
    toast.error('请填写音色名称');
    return;
  }
  if (!voiceForm.ref_audio_url.trim()) {
    toast.error('请先上传参考音频');
    return;
  }
  if (!voiceForm.ref_text.trim()) {
    toast.error('请填写参考音频文稿');
    return;
  }
  voiceSubmitting.value = true;
  try {
    await client.post(`/model-configs/${selectedConfig.value.id}/voices`, {
      name: voiceForm.name.trim(),
      ref_audio_url: voiceForm.ref_audio_url.trim(),
      ref_text: voiceForm.ref_text.trim(),
    });
    resetVoiceForm();
    await loadConfigs();
    await loadVoices(selectedConfig.value.id);
    toast.success('音色已添加');
  } catch (e) {
    console.error('[ModelConfig] 添加音色失败', e);
    toast.error('添加音色失败');
  } finally {
    voiceSubmitting.value = false;
  }
}

async function setDefaultVoice(v: TtsVoice) {
  if (!selectedConfig.value) return;
  settingDefaultVoiceId.value = v.id;
  try {
    await client.put(`/model-configs/${selectedConfig.value.id}/voices/${v.id}/default`);
    await loadConfigs();
    toast.success(`已设默认音色：${v.name}`);
  } catch (e) {
    console.error('[ModelConfig] 设默认音色失败', e);
    toast.error('设默认失败');
  } finally {
    settingDefaultVoiceId.value = null;
  }
}

async function deleteVoice(v: TtsVoice) {
  if (!selectedConfig.value) return;
  if (!window.confirm(`确定删除音色「${v.name}」？`)) return;
  try {
    await client.delete(`/model-configs/${selectedConfig.value.id}/voices/${v.id}`);
    await loadConfigs();
    await loadVoices(selectedConfig.value.id);
    toast.success('音色已删除');
  } catch (e) {
    console.error('[ModelConfig] 删除音色失败', e);
    toast.error('删除失败');
  }
}

watch(() => selectedConfig.value?.id, (id) => {
  if (id && selectedConfig.value?.modelType === 'tts') {
    loadVoices(id);
  }
});

async function loadConfigs() {
  loading.value = true;
  try {
    const { data } = await client.get<ApiResponse<ModelConfig[]>>('/model-configs');
    configs.value = (data.data || []).map(c => normalizeConfig(c as unknown as Record<string, unknown>));
    syncSelectedConfig();
    await nextTick();
    cardsVisible.value = true;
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
  Object.assign(form, {
    name: '', provider: 'openai', model_type: 'text', model: '', base_url: '', api_key: '',
    tts_speaker_options: '', tts_speaker: '', tts_mode: 'clone', tts_instruct: '', tts_language: 'Auto',
  });
  showForm.value = true;
}

function openEditForm(c: ModelConfig) {
  isEditing.value = true;
  editingId.value = c.id;
  formTestResult.value = null;
  Object.assign(form, {
    name: c.name, provider: c.provider, model_type: c.modelType || 'text', model: c.model,
    base_url: c.baseUrl, api_key: '', tts_speaker_options: c.ttsSpeakerOptions || '',
    tts_speaker: c.ttsSpeaker || '', tts_mode: c.ttsMode || 'clone',
    tts_instruct: c.ttsInstruct || '', tts_language: c.ttsLanguage || 'Auto',
  });
  syncFormTtsSpeaker();
  showForm.value = true;
}

function closeForm() { showForm.value = false; formTestResult.value = null; }

function applyTestTemplate(payload: Record<string, unknown>, modelType: string, template: TestTemplate) {
  if (modelType === 'text' || modelType === 'tts') {
    payload.test_input = template.input.trim() || defaultTestInput(modelType);
  }
  if (modelType === 'tts' && template.voice.trim()) {
    payload.voice = template.voice.trim();
  }
  if (modelType === 'asr' && template.audioBase64) {
    payload.audio_base64 = template.audioBase64;
  }
}

function buildTestPayload(extra?: Record<string, unknown> & { id?: number; modelType?: string }) {
  const payload: Record<string, unknown> = { ...extra };
  if (!extra?.id) {
    payload.provider = form.provider;
    payload.model = form.model.trim();
    payload.base_url = form.base_url.trim();
    payload.api_key = form.api_key.trim();
    payload.model_type = form.model_type;
  }
  const modelType = (extra?.id ? extra.modelType : form.model_type) || 'text';
  applyTestTemplate(payload, modelType, extra?.id ? savedTestTemplate : formTestTemplate);
  return payload;
}

function readAudioFile(file: File, target: TestTemplate) {
  if (!file.type.startsWith('audio/')) {
    toast.error('请选择音频文件');
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    target.audioBase64 = String(reader.result || '');
    target.audioFileName = file.name;
  };
  reader.onerror = () => toast.error('读取音频文件失败');
  reader.readAsDataURL(file);
}

function handleFormAudioChange(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (file) readAudioFile(file, formTestTemplate);
}

function handleSavedAudioChange(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (file) readAudioFile(file, savedTestTemplate);
}

function resultAudioSrc(result: ModelTestResult | null | undefined) {
  if (!result?.outputBase64) return '';
  return `data:${result.outputContentType || 'audio/mpeg'};base64,${result.outputBase64}`;
}

/** embedding/asr/tts/rerank 仅 OpenAI 兼容支持，Anthropic 仅支持 text */
function supportsTest(provider: string, modelType: string): boolean {
  return modelType === 'text' || provider === 'openai';
}
const canTestForm = computed(() => supportsTest(form.provider, form.model_type));

async function runTest(payload: Record<string, unknown>): Promise<ModelTestResult> {
  const { data } = await axios.post<ApiResponse<ModelTestResult>>('/api/model-configs/test', payload, { timeout: 60000 });
  const result = data.data;
  return {
    success: result.success,
    latencyMs: result.latencyMs ?? (result as unknown as { latency_ms: number }).latency_ms ?? 0,
    message: result.message,
    httpStatus: result.httpStatus ?? (result as unknown as { http_status: number }).http_status,
    outputText: result.outputText ?? (result as unknown as { output_text?: string }).output_text ?? '',
    outputContentType: result.outputContentType ?? (result as unknown as { output_content_type?: string }).output_content_type ?? '',
    outputBase64: result.outputBase64 ?? (result as unknown as { output_base64?: string }).output_base64 ?? '',
  };
}

async function testForm() {
  if (!canTestForm.value) {
    formTestResult.value = { success: false, latencyMs: 0, message: `Anthropic 暂不支持 ${typeLabel(form.model_type)} 类型的可用性测试` };
    return;
  }
  if (!form.model.trim() || !form.base_url.trim()) {
    formTestResult.value = { success: false, latencyMs: 0, message: '请先填写模型名称和 API URL' };
    return;
  }
  if (!isEditing.value && !form.api_key.trim()) {
    formTestResult.value = { success: false, latencyMs: 0, message: '请先填写 API Key' };
    return;
  }
  if (form.model_type === 'tts' && !formTestTemplate.voice.trim()) {
    formTestResult.value = { success: false, latencyMs: 0, message: 'TTS 测试需选择 Speaker' };
    return;
  }
  testingForm.value = true;
  formTestResult.value = null;
  try {
    const payload = isEditing.value && editingId.value
      ? buildTestPayload({ id: editingId.value, modelType: form.model_type, ...(form.api_key.trim() ? { api_key: form.api_key.trim() } : {}) })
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
  const type = c.modelType || 'text';
  if (!supportsTest(c.provider, type)) {
    testResults.value = { ...testResults.value, [c.id]: { success: false, latencyMs: 0, message: `Anthropic 暂不支持 ${typeLabel(type)} 类型的可用性测试` } };
    return;
  }
  if (type === 'tts' && !savedTestTemplate.voice.trim() && !ttsVoices.value.length) {
    testResults.value = { ...testResults.value, [c.id]: { success: false, latencyMs: 0, message: 'TTS 测试需选择 Speaker，或先添加克隆音色' } };
    return;
  }
  // 有克隆音色但未选手动 Speaker 时，用默认/首个音色
  if (type === 'tts' && !savedTestTemplate.voice.trim() && ttsVoices.value.length) {
    savedTestTemplate.voice = c.ttsSpeaker || ttsVoices.value[0].name;
  }
  testingId.value = c.id;
  try {
    const result = await runTest(buildTestPayload({ id: c.id, modelType: type }));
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
  if (form.model_type === 'tts') {
    const options = formSpeakerOptions.value.map(o => o.value);
    if (options.length && !form.tts_speaker.trim()) {
      toast.error('已填写 Speaker 选项时需选择默认 Speaker');
      return;
    }
  }
  submitting.value = true;
  const payload: Record<string, unknown> = {
    name: form.name.trim(),
    provider: form.provider,
    model: form.model.trim(),
    base_url: form.base_url.trim(),
    model_type: form.model_type,
  };
  if (form.model_type === 'tts') {
    payload.tts_speaker_options = form.tts_speaker_options.trim();
    payload.tts_speaker = form.tts_speaker.trim();
    payload.tts_mode = form.tts_mode;
    payload.tts_instruct = form.tts_instruct.trim();
    payload.tts_language = form.tts_language.trim() || 'Auto';
  }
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
  const deletedId = deletingConfig.value.id;
  try {
    await client.delete(`/model-configs/${deletedId}`);
    showDeleteConfirm.value = false;
    if (selectedConfig.value?.id === deletedId) selectedConfig.value = null;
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
});
</script>

<style scoped>
.model-config { width: 100%; box-sizing: border-box; }

.state-box { text-align: center; padding: 60px 20px; color: var(--text-muted); display: flex; flex-direction: column; align-items: center; gap: 8px; }
.state-box--empty { padding: 72px 20px; }
.state-box__icon { color: var(--text-muted); opacity: 0.5; margin-bottom: 8px; }
.state-box__title { font-size: 16px; font-weight: 600; color: var(--text-primary); }
.state-box__desc { font-size: 13px; margin-bottom: 8px; }

.config-card {
  background: var(--bg-surface); border: 1px solid var(--border-light);
  border-radius: var(--radius-lg); padding: 14px 16px;
  animation: fadeInUp 0.35s var(--ease-out) both;
  transition: border-color 0.2s, box-shadow 0.2s, transform 0.2s;
  cursor: pointer;
  height: 100%;
  min-width: 0;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
}
.config-card--compact {
  padding: 12px 14px;
}
.config-card--compact .config-card__actions {
  display: none;
}
.config-card:hover { border-color: var(--border); box-shadow: var(--shadow-sm); }
.config-card--selected {
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent-soft), var(--shadow-sm);
}
.config-card--compact { padding: 12px 14px; }
.config-card__main { display: flex; gap: 12px; align-items: flex-start; }
.config-card__icon {
  width: 40px; height: 40px; border-radius: var(--radius-md);
  display: flex; align-items: center; justify-content: center;
  font-weight: 800; font-size: 16px; color: #fff; flex-shrink: 0;
}
/* 卡片图标：跟随主题色系，不做品牌色硬编码 */
.config-card__icon--openai { background: linear-gradient(135deg, var(--pink), var(--accent)); }
.config-card__icon--anthropic { background: linear-gradient(135deg, var(--accent), var(--accent-secondary)); }
.config-card__body { flex: 1; min-width: 0; }
.config-card__head { display: flex; align-items: center; gap: 8px; margin-bottom: 2px; }
.config-card__name { font-size: 15px; font-weight: 600; color: var(--text-primary); }
.config-card__badges { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.config-card__badge {
  font-size: 10px; font-weight: 600; padding: 2px 8px;
  border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent);
}
.config-card__badge--default { background: rgba(var(--success-rgb), 0.18); color: var(--success); }
.config-card__model { font-size: 13px; color: var(--text-secondary); font-family: var(--font-mono); margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.config-card__actions { display: flex; gap: 6px; margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border-light); }

.detail-panel {
  position: sticky; top: 0;
  background: var(--bg-surface); border: 1px solid rgba(var(--border-rgb), 0.38);
  border-radius: var(--radius-lg); box-shadow: var(--shadow-md), var(--highlight-top);
  max-height: calc(100dvh - 88px); overflow: hidden;
  display: flex; flex-direction: column;
}
.detail-panel__close {
  position: absolute; top: 12px; right: 12px; z-index: 2;
  background: rgba(0,0,0,0.35); border: none; border-radius: 8px;
  width: 32px; height: 32px; display: flex; align-items: center; justify-content: center;
  cursor: pointer; color: #fff;
}
.detail-panel__hero { height: 88px; position: relative; flex-shrink: 0; }
/* hero 跟随主题色系渐变，而非硬编码品牌色 */
.detail-panel__hero--openai { background: linear-gradient(135deg, var(--bg-deep), rgba(var(--pink-rgb), 0.3), rgba(var(--accent-rgb), 0.15)); }
.detail-panel__hero--anthropic { background: linear-gradient(135deg, var(--bg-deep), rgba(var(--accent-rgb), 0.3), rgba(var(--accent-hover-rgb), 0.15)); }
.detail-panel__icon {
  position: absolute; left: 24px; bottom: -24px;
  width: 64px; height: 64px; border-radius: var(--radius-md);
  display: flex; align-items: center; justify-content: center;
  font-weight: 800; font-size: 24px; color: #fff;
  border: 3px solid var(--bg-surface); box-shadow: var(--shadow-md);
}
.detail-panel__icon--openai { background: linear-gradient(135deg, var(--pink), var(--accent)); }
.detail-panel__icon--anthropic { background: linear-gradient(135deg, var(--accent), var(--accent-secondary)); }
.detail-panel__body { flex: 1; min-height: 0; overflow-y: auto; padding: 36px 24px 16px; }
.detail-panel__head {
  display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
  margin-bottom: 12px;
}
.detail-panel__head-main { min-width: 0; flex: 1; }
.detail-panel__edit { flex-shrink: 0; margin-top: 2px; }
.detail-panel__title { margin: 0 0 4px; font-size: 20px; font-weight: 700; color: var(--text-primary); }
.detail-panel__subtitle { margin: 0; font-size: 13px; color: var(--text-muted); }
.detail-panel__chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 20px; }
.detail-block { margin-bottom: 18px; }
.detail-block h4 {
  margin: 0 0 8px; font-size: 11px; font-weight: 600;
  color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.06em;
}
.detail-block p { margin: 0; font-size: 14px; color: var(--text-secondary); line-height: 1.65; }
.detail-block__mono {
  font-family: var(--font-mono); font-size: 12px;
  background: var(--bg-elevated); border-radius: var(--radius-sm);
  padding: 10px 12px; word-break: break-all;
  border: 1px solid var(--border-light);
}
.detail-block__mono--break { white-space: pre-wrap; word-break: break-word; }
.chip {
  font-size: 12px; padding: 4px 10px; border-radius: var(--radius-full);
  background: var(--glass); color: var(--text-secondary); border: 1px solid var(--border-light);
}
.chip--accent { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.detail-panel__footer {
  flex-shrink: 0; display: flex; flex-wrap: wrap; gap: 8px;
  padding: 14px 20px; border-top: 1px solid var(--border-light); background: var(--bg-primary);
}
.detail-enter-active { animation: detail-in 0.4s cubic-bezier(0.34, 1.56, 0.64, 1); }
.detail-leave-active { animation: detail-out 0.22s ease; }
@keyframes detail-in { from { opacity: 0; transform: translateX(24px); } to { opacity: 1; transform: translateX(0); } }
@keyframes detail-out { to { opacity: 0; transform: translateX(12px); } }

.test-ok { background: rgba(var(--success-rgb), 0.12); color: var(--success); border: 1px solid rgba(var(--success-rgb), 0.25); }
.test-fail { background: rgba(var(--error-rgb), 0.1); color: var(--error); border: 1px solid rgba(var(--error-rgb), 0.25); }

.test-banner {
  display: flex; align-items: center; gap: 8px;
  padding: 10px 14px; border-radius: var(--radius-sm);
  font-size: 13px; margin-bottom: 4px;
}
.test-template {
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  padding: 12px;
  margin-bottom: 14px;
}
.test-template--inline { background: var(--bg-surface); margin-bottom: 0; }
.test-template__head { display: flex; flex-direction: column; gap: 3px; margin-bottom: 10px; }
.test-template__head strong { font-size: 13px; color: var(--text-primary); }
.test-template__head span { font-size: 12px; color: var(--text-muted); }
.test-output {
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  padding: 10px 12px;
  margin-top: 8px;
}
.test-output label { display: block; font-size: 11px; color: var(--text-muted); margin-bottom: 4px; }
.test-output p { margin: 0; white-space: pre-wrap; word-break: break-word; }
.test-audio { width: 100%; margin-top: 8px; }

.btn-test { display: inline-flex; align-items: center; gap: 5px; }
.btn-test-form { display: inline-flex; align-items: center; gap: 6px; }

.spinner { display: inline-block; width: 16px; height: 16px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; vertical-align: middle; }
.spinner--sm { width: 14px; height: 14px; }
@keyframes spin { to { transform: rotate(360deg); } }

.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: var(--bg-surface); border: 1px solid var(--border-light); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-float), var(--highlight-top); animation: modalIn 0.25s var(--ease-spring); }
@keyframes modalIn { from { opacity: 0; transform: scale(0.95) translateY(10px); } to { opacity: 1; transform: scale(1) translateY(0); } }
.form-modal { width: 480px; max-width: 92vw; max-height: 88vh; overflow-y: auto; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 500; }
.req { color: var(--error); }
.form-group input, .form-group select, .form-group textarea { width: 100%; padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); background: var(--bg-elevated); color: var(--text-primary); font-size: 14px; outline: none; box-sizing: border-box; }
.form-group textarea { resize: vertical; line-height: 1.5; font-family: inherit; }
.form-group input:focus, .form-group select:focus, .form-group textarea:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.combobox-input {
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%23888' stroke-width='2'%3E%3Cpath d='M6 9l6 6 6-6'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: right 10px center;
  padding-right: 30px;
}
.field-hint { font-size: 11px; color: var(--text-muted); margin-top: 4px; line-height: 1.5; }
.voice-list { list-style: none; padding: 0; margin: 8px 0 12px; display: flex; flex-direction: column; gap: 10px; }
.voice-list__item {
  display: flex; gap: 10px; justify-content: space-between; align-items: flex-start;
  padding: 10px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}
.voice-list__main { flex: 1; min-width: 0; }
.voice-list__main strong { margin-right: 8px; }
.voice-list__text { margin: 6px 0; font-size: 12px; color: var(--text-secondary); line-height: 1.4; word-break: break-word; }
.voice-list__actions { display: flex; flex-direction: column; gap: 4px; flex-shrink: 0; }
.voice-form {
  margin-top: 8px; padding: 12px; border: 1px dashed var(--border);
  border-radius: var(--radius-sm); background: var(--bg-surface);
}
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

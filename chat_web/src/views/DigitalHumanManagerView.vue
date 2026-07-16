<template>
  <div class="dh-manager page-shell">
    <header class="page-header">
      <div>
        <h1>数字人管理</h1>
        <p>管理 LiteAvatar 数字人角色卡：预览图、资源下载、上线/下线</p>
      </div>
      <button class="btn-primary" @click="openCreate">+ 新建数字人</button>
    </header>

    <div v-if="loading" class="loading"><span class="spinner" /> 加载中...</div>
    <div v-else-if="!items.length" class="empty">
      <span class="empty-icon">🧑‍💻</span>
      <p>暂无数字人</p>
      <span>点击「新建数字人」创建第一个角色卡</span>
    </div>
    <div v-else class="card-grid">
      <div
        v-for="item in items"
        :key="item.id"
        class="dh-card"
        :class="{ 'dh-card--online': isOnline(item) }"
      >
        <div
          class="dh-card__preview"
          :class="{ 'dh-card__preview--clickable': !!previewOf(item) }"
          @click="openPreview(item)"
        >
          <img v-if="previewOf(item)" :src="previewOf(item)" :alt="item.name" />
          <span v-else class="dh-card__placeholder">{{ item.name?.charAt(0) || '?' }}</span>
          <span class="dh-card__badge" :class="statusClass(item)">{{ statusLabel(item) }}</span>
        </div>
        <div class="dh-card__body">
          <h3>{{ item.name }}</h3>
          <p class="dh-card__code">{{ item.code }}</p>
          <p class="dh-card__avatar">{{ avatarNameOf(item) }}</p>
          <div class="dh-card__flags">
            <span v-if="flag(item, 'auto_download')" class="chip">自动下载</span>
            <span v-if="flag(item, 'cache_in_memory')" class="chip">内存缓存</span>
          </div>
        </div>
        <div class="dh-card__actions">
          <button class="btn-ghost btn-sm" @click="openEdit(item)">编辑</button>
          <button class="btn-ghost btn-sm" @click="runVerify(item)">验证</button>
          <button class="btn-ghost btn-sm" @click="runDownload(item)">下载</button>
          <button v-if="!isOnline(item)" class="btn-ghost btn-ghost--primary btn-sm" @click="runOnline(item)">上线</button>
          <button v-else class="btn-ghost btn-sm" @click="runOffline(item)">下线</button>
          <button class="btn-ghost btn-ghost--danger btn-sm" @click="confirmDelete(item)">删除</button>
        </div>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="showForm" class="modal-overlay" data-lenis-prevent @click.self="closeForm">
        <div class="modal form-modal">
          <h2>{{ editingId ? '编辑数字人' : '新建数字人' }}</h2>
          <div class="form-row">
            <div class="form-group flex-1">
              <label>名称 <span class="req">*</span></label>
              <input v-model="form.name" maxlength="40" placeholder="展示名" />
            </div>
            <div class="form-group flex-1">
              <label>编码 code <span class="req">*</span></label>
              <input v-model="form.code" maxlength="32" placeholder="如 haru_01" :disabled="!!editingId" />
            </div>
          </div>
          <div class="form-group">
            <label>LiteAvatar 资源路径 <span class="req">*</span></label>
            <input v-model="form.avatar_name" placeholder="20250408/P1Rr_dybRx_5f4FvVWsSG1hQ" />
            <p class="field-hint">ModelScope LiteAvatarGallery 中的 avatar_name</p>
          </div>
          <div class="form-group">
            <label>预览图（MinIO）</label>
            <div class="avatar-upload">
              <div class="avatar-preview">
                <img v-if="form.preview_url" :src="form.preview_url" class="avatar-preview-img" />
                <span v-else class="avatar-preview-text">{{ form.name?.charAt(0) || '?' }}</span>
              </div>
              <input ref="fileInput" type="file" accept="image/*" hidden @change="handlePreviewUpload" />
              <button type="button" class="btn-ghost btn-sm" :disabled="uploading" @click="fileInput?.click()">
                {{ uploading ? '上传中...' : '上传图片' }}
              </button>
            </div>
            <input v-model="form.preview_url" placeholder="或粘贴图片 URL" style="margin-top:6px" />
          </div>
          <div class="form-group">
            <label>简介</label>
            <textarea v-model="form.description" rows="2" placeholder="可选" />
          </div>
          <div class="form-row">
            <label class="checkbox-item"><input type="checkbox" v-model="form.auto_download" /> 资源缺失时自动下载</label>
            <label class="checkbox-item"><input type="checkbox" v-model="form.cache_in_memory" /> 上线后常驻内存</label>
            <label class="checkbox-item"><input type="checkbox" v-model="form.enabled" /> 启用</label>
          </div>
          <div class="form-actions">
            <button class="btn-ghost" @click="closeForm">取消</button>
            <button class="btn-primary" :disabled="submitting" @click="handleSubmit">{{ submitting ? '保存中...' : '保存' }}</button>
          </div>
        </div>
      </div>

      <div v-if="showDelete" class="modal-overlay" @click.self="showDelete = false">
        <div class="modal">
          <h2>确认删除</h2>
          <p>确定删除数字人「{{ deletingItem?.name }}」？请先确保已下线。</p>
          <div class="form-actions">
            <button class="btn-ghost" @click="showDelete = false">取消</button>
            <button class="btn-danger" @click="handleDelete">删除</button>
          </div>
        </div>
      </div>

      <div v-if="showPreview" class="preview-lightbox" data-lenis-prevent @click.self="closePreview">
        <button class="preview-lightbox__close" type="button" aria-label="关闭" @click="closePreview">×</button>
        <figure class="preview-lightbox__figure" @click.stop>
          <img :src="previewImageUrl" :alt="previewImageTitle" />
          <figcaption>{{ previewImageTitle }}</figcaption>
        </figure>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted, watch } from 'vue';
import client from '../api/client';
import { uploadAvatar } from '../api/uploadAvatar';
import type { DigitalHuman } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';

const items = ref<DigitalHuman[]>([]);
const loading = ref(true);
const submitting = ref(false);
const uploading = ref(false);
const showForm = ref(false);
const showDelete = ref(false);
const showPreview = ref(false);
const editingId = ref<string | null>(null);
const deletingItem = ref<DigitalHuman | null>(null);
const previewItem = ref<DigitalHuman | null>(null);
const fileInput = ref<HTMLInputElement | null>(null);
let downloadPollTimer: ReturnType<typeof setInterval> | null = null;

const previewImageUrl = computed(() =>
  previewItem.value ? previewOf(previewItem.value) : '',
);
const previewImageTitle = computed(() => previewItem.value?.name || '');

const form = reactive({
  name: '',
  code: '',
  avatar_name: '',
  preview_url: '',
  description: '',
  auto_download: true,
  cache_in_memory: false,
  enabled: true,
});

function normalize(raw: Record<string, unknown>): DigitalHuman {
  return raw as DigitalHuman;
}

function previewOf(item: DigitalHuman) {
  return item.previewUrl || item.preview_url || '';
}

function avatarNameOf(item: DigitalHuman) {
  return item.avatarName || item.avatar_name || '';
}

function resourceStatusOf(item: DigitalHuman) {
  return item.resourceStatus || item.resource_status || 'missing';
}

function isOnline(item: DigitalHuman) {
  if (item.isOnline ?? item.is_online) return true;
  return item.online === 1;
}

function flag(item: DigitalHuman, key: 'auto_download' | 'cache_in_memory') {
  const camel = key === 'auto_download' ? 'autoDownload' : 'cacheInMemory';
  const v = (item as Record<string, unknown>)[camel] ?? (item as Record<string, unknown>)[key];
  return v === 1 || v === true;
}

function statusLabel(item: DigitalHuman) {
  if (isOnline(item)) return '在线';
  const rs = resourceStatusOf(item);
  if (rs === 'ready') return '资源就绪';
  if (rs === 'downloading' || rs === 'pending') return '下载中';
  if (rs === 'error') return '异常';
  return '未下载';
}

function statusClass(item: DigitalHuman) {
  if (isOnline(item)) return 'dh-card__badge--online';
  const rs = resourceStatusOf(item);
  if (rs === 'ready') return 'dh-card__badge--ready';
  if (rs === 'downloading' || rs === 'pending') return 'dh-card__badge--pending';
  return 'dh-card__badge--offline';
}

async function loadList(silent = false) {
  if (!silent) loading.value = true;
  try {
    const { data } = await client.get('/digital-humans');
    items.value = (data.data || []).map((x: Record<string, unknown>) => normalize(x));
  } catch (e) {
    console.error(e);
    if (!silent) toast.error('加载数字人列表失败');
  } finally {
    if (!silent) loading.value = false;
  }
}

function hasDownloading() {
  return items.value.some(item => {
    const rs = resourceStatusOf(item);
    return rs === 'downloading' || rs === 'pending';
  });
}

function startDownloadPoll() {
  if (downloadPollTimer) return;
  downloadPollTimer = setInterval(async () => {
    if (!hasDownloading()) {
      stopDownloadPoll();
      return;
    }
    await loadList(true);
  }, 3000);
}

function stopDownloadPoll() {
  if (downloadPollTimer) {
    clearInterval(downloadPollTimer);
    downloadPollTimer = null;
  }
}

watch(items, () => {
  if (hasDownloading()) startDownloadPoll();
  else stopDownloadPoll();
}, { deep: true });

function openCreate() {
  editingId.value = null;
  Object.assign(form, {
    name: '', code: '', avatar_name: '', preview_url: '', description: '',
    auto_download: true, cache_in_memory: false, enabled: true,
  });
  showForm.value = true;
}

function openEdit(item: DigitalHuman) {
  editingId.value = item.id;
  Object.assign(form, {
    name: item.name || '',
    code: item.code || '',
    avatar_name: avatarNameOf(item),
    preview_url: previewOf(item),
    description: item.description || '',
    auto_download: flag(item, 'auto_download'),
    cache_in_memory: flag(item, 'cache_in_memory'),
    enabled: (item.enabled ?? 1) === 1,
  });
  showForm.value = true;
}

function closeForm() { showForm.value = false; }

function openPreview(item: DigitalHuman) {
  const url = previewOf(item);
  if (!url) return;
  previewItem.value = item;
  showPreview.value = true;
}

function closePreview() {
  showPreview.value = false;
  previewItem.value = null;
}

function baseNameFromFile(file: File): string {
  return file.name.replace(/\.[^.]+$/, '').trim();
}

function codeFromFileName(baseName: string): string {
  const slug = baseName.replace(/[^a-zA-Z0-9_-]/g, '_').replace(/_+/g, '_').replace(/^_|_$/g, '');
  return slug.slice(0, 32) || 'avatar';
}

async function handlePreviewUpload(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0];
  if (!f) return;
  if (!f.type.startsWith('image/')) return toast.error('请选择图片');
  if (f.size > 2 * 1024 * 1024) return toast.error('图片不能超过 2MB');

  const fileBaseName = baseNameFromFile(f);
  if (!editingId.value) {
    form.name = fileBaseName;
    if (!form.code.trim()) form.code = codeFromFileName(fileBaseName);
  }

  uploading.value = true;
  try {
    form.preview_url = await uploadAvatar(f);
    toast.success('预览图已上传');
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '上传失败');
  } finally {
    uploading.value = false;
    (e.target as HTMLInputElement).value = '';
  }
}

async function handleSubmit() {
  if (!form.name.trim()) return toast.error('名称不能为空');
  if (!form.code.trim()) return toast.error('code 不能为空');
  if (!form.avatar_name.trim()) return toast.error('avatar_name 不能为空');
  submitting.value = true;
  const payload = {
    name: form.name.trim(),
    code: form.code.trim(),
    avatar_name: form.avatar_name.trim(),
    preview_url: form.preview_url.trim(),
    description: form.description.trim(),
    auto_download: form.auto_download,
    cache_in_memory: form.cache_in_memory,
    enabled: form.enabled,
  };
  try {
    if (editingId.value) {
      await client.put(`/digital-humans/${editingId.value}`, payload);
      toast.success('已更新');
    } else {
      await client.post('/digital-humans', payload);
      toast.success('已创建');
    }
    closeForm();
    await loadList();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '保存失败');
  } finally {
    submitting.value = false;
  }
}

function confirmDelete(item: DigitalHuman) {
  deletingItem.value = item;
  showDelete.value = true;
}

async function handleDelete() {
  if (!deletingItem.value) return;
  try {
    await client.delete(`/digital-humans/${deletingItem.value.id}`);
    toast.success('已删除');
    showDelete.value = false;
    await loadList();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '删除失败');
  }
}

async function runVerify(item: DigitalHuman) {
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/verify-download`);
    const v = data.data;
    const checks = (v?.checks as string[])?.join('；') || '验证通过';
    toast.success(`可下载: ${v?.can_download ? '是' : '否'} — ${checks}`);
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '验证失败');
  }
}

async function runDownload(item: DigitalHuman) {
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/download`);
    toast.success(data.message || '下载已提交，请等待资源就绪');
    await loadList(true);
    startDownloadPoll();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '下载失败');
  }
}

async function runOnline(item: DigitalHuman) {
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/online`);
    toast.success(data.message || '已上线');
    await loadList();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '上线失败');
  }
}

async function runOffline(item: DigitalHuman) {
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/offline`);
    toast.success(data.message || '已下线');
    await loadList();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '下线失败');
  }
}

useModal(showForm, closeForm);
useModal(showDelete, () => { showDelete.value = false; });
useModal(showPreview, closePreview);

onMounted(loadList);
onUnmounted(stopDownloadPoll);
</script>

<style scoped>
.dh-manager { width: 100%; box-sizing: border-box; }
.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 16px;
}
.dh-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.dh-card--online { border-color: rgba(var(--accent-rgb), 0.5); }
.dh-card__preview {
  position: relative;
  height: 160px;
  background: var(--bg-elevated);
  display: flex;
  align-items: center;
  justify-content: center;
}
.dh-card__preview img { width: 100%; height: 100%; object-fit: cover; }
.dh-card__preview--clickable { cursor: zoom-in; }
.dh-card__preview--clickable:hover img { opacity: 0.92; }
.dh-card__placeholder {
  font-size: 48px;
  font-weight: 700;
  color: var(--text-muted);
}
.dh-card__badge {
  position: absolute;
  top: 8px;
  right: 8px;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(0,0,0,0.55);
  color: #fff;
}
.dh-card__badge--online { background: #059669; }
.dh-card__badge--ready { background: #0284c7; }
.dh-card__badge--pending { background: #d97706; }
.dh-card__badge--offline { background: #6b7280; }
.dh-card__body { padding: 12px 14px; flex: 1; }
.dh-card__body h3 { margin: 0 0 4px; font-size: 16px; }
.dh-card__code { margin: 0; font-size: 12px; color: var(--accent); font-family: var(--font-mono); }
.dh-card__avatar { margin: 4px 0 8px; font-size: 11px; color: var(--text-muted); word-break: break-all; }
.dh-card__flags { display: flex; gap: 6px; flex-wrap: wrap; }
.chip { font-size: 10px; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); }
.dh-card__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 10px 12px;
  border-top: 1px solid var(--border-light);
}
.loading, .empty { text-align: center; padding: 60px 20px; color: var(--text-muted); }
.empty-icon { font-size: 40px; display: block; margin-bottom: 12px; }
.spinner { display: inline-block; width: 20px; height: 20px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; margin-right: 8px; vertical-align: middle; }
@keyframes spin { to { transform: rotate(360deg); } }
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: var(--bg-surface); border: 1px solid var(--border-light); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-lg); }
.form-modal { width: 520px; max-width: 90vw; max-height: 85vh; overflow-y: auto; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 500; }
.req { color: var(--error); }
.form-group input, .form-group textarea { width: 100%; padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); background: var(--bg-elevated); color: var(--text-primary); font-size: 14px; box-sizing: border-box; }
.field-hint { font-size: 11px; color: var(--text-muted); margin-top: 4px; }
.form-row { display: flex; gap: 12px; flex-wrap: wrap; }
.flex-1 { flex: 1; min-width: 140px; }
.checkbox-item { display: flex; align-items: center; gap: 6px; font-size: 13px; margin-right: 12px; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
.avatar-upload { display: flex; align-items: center; gap: 12px; }
.avatar-preview { width: 56px; height: 56px; border-radius: var(--radius-full); overflow: hidden; background: var(--bg-elevated); display: flex; align-items: center; justify-content: center; }
.avatar-preview-img { width: 100%; height: 100%; object-fit: cover; }
.avatar-preview-text { font-weight: 700; font-size: 22px; color: var(--text-muted); }
.btn-primary { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--accent); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-ghost { padding: 6px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; color: var(--text-primary); font-size: 13px; cursor: pointer; }
.btn-ghost--primary { border-color: var(--accent); color: var(--accent); }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); }
.btn-sm { padding: 4px 10px; font-size: 12px; }
.btn-danger { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--error); color: #fff; cursor: pointer; }

.preview-lightbox {
  position: fixed;
  inset: 0;
  z-index: 1100;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(0, 0, 0, 0.82);
  backdrop-filter: blur(8px);
}
.preview-lightbox__close {
  position: absolute;
  top: 16px;
  right: 20px;
  width: 40px;
  height: 40px;
  border: none;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.12);
  color: #fff;
  font-size: 28px;
  line-height: 1;
  cursor: pointer;
}
.preview-lightbox__close:hover { background: rgba(255, 255, 255, 0.22); }
.preview-lightbox__figure {
  margin: 0;
  max-width: min(92vw, 960px);
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
.preview-lightbox__figure img {
  max-width: 100%;
  max-height: calc(90vh - 48px);
  object-fit: contain;
  border-radius: var(--radius-md);
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.45);
}
.preview-lightbox__figure figcaption {
  color: rgba(255, 255, 255, 0.85);
  font-size: 14px;
  text-align: center;
}
</style>

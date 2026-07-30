<template>
  <div class="dh-picker">
    <button type="button" class="dh-picker__trigger" @click="openPicker">
        <div v-if="selected" class="dh-picker__selected">
        <div class="dh-picker__thumb">
          <img
            v-if="previewOf(selected) && !imgFailed.has(selected.id)"
            :src="previewOf(selected)"
            :alt="selected.name"
            @error="markFailed(selected.id)"
          />
          <span v-else>{{ (selected.name || '?').slice(0, 4) }}</span>
        </div>
        <div class="dh-picker__meta">
          <strong>
            {{ selected.name }}
            <span v-if="!isOnline(selected)" class="dh-picker__offline-warn">(已下线)</span>
          </strong>
          <span>{{ selected.code }}</span>
        </div>
      </div>
      <div v-else class="dh-picker__placeholder">
        <span>点击选择数字人</span>
        <small>从「数字人」模块已配置的角色卡中选择</small>
      </div>
      <svg class="dh-picker__chevron" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 18l6-6-6-6"/></svg>
    </button>
    <button v-if="modelValue" type="button" class="dh-picker__clear btn-ghost btn-sm" @click="clear">清除</button>

    <Teleport to="body">
      <div v-if="showPicker" class="modal-overlay" data-lenis-prevent @click.self="closePicker">
        <div class="modal dh-picker-modal">
          <div class="dh-picker-modal__head">
            <h3>选择数字人</h3>
            <button type="button" class="dh-picker-modal__close" @click="closePicker" aria-label="关闭">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
            </button>
          </div>
          <p class="dh-picker-modal__hint">以下为数字人模块中已配置的角色卡，仅显示已上线的数字人，点击卡片即可绑定</p>
          <div v-if="!onlineItems.length" class="dh-picker-modal__empty">
            <p>暂无可用数字人</p>
            <span>请先在「数字人」页面创建并上线数字人</span>
          </div>
          <div v-else class="dh-picker-grid">
            <button
              v-for="item in onlineItems"
              :key="item.id"
              type="button"
              class="dh-pick-card"
              :class="{ 'dh-pick-card--selected': item.id === modelValue, 'dh-pick-card--online': isOnline(item) }"
              @click="pick(item)"
            >
              <div class="dh-pick-card__preview">
                <img
                  v-if="previewOf(item) && !imgFailed.has(item.id)"
                  :src="previewOf(item)"
                  :alt="item.name"
                  @error="markFailed(item.id)"
                />
                <span v-else class="dh-pick-card__placeholder">{{ (item.name || '?').slice(0, 4) }}</span>
                <span class="dh-pick-card__badge" :class="statusClass(item)">{{ statusLabel(item) }}</span>
                <span v-if="item.id === modelValue" class="dh-pick-card__check">✓</span>
              </div>
              <div class="dh-pick-card__body">
                <h4>{{ item.name }}</h4>
                <p class="dh-pick-card__code">{{ item.code }}</p>
                <p class="dh-pick-card__path" :title="avatarNameOf(item)">{{ avatarNameOf(item) }}</p>
                <p v-if="!previewOf(item)" class="dh-pick-card__no-preview">未配置预览图</p>
                <a
                  v-if="previewOf(item) && imgFailed.has(item.id)"
                  class="dh-pick-card__preview-link"
                  :href="previewOf(item)"
                  target="_blank"
                  rel="noreferrer"
                >预览图打开失败，点此检查链接</a>
              </div>
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue';
import type { DigitalHuman } from '../types';
import { useModal } from '../composables/useModal';

const props = defineProps<{
  modelValue: string;
  items: DigitalHuman[];
}>();

const emit = defineEmits<{
  (e: 'update:modelValue', id: string): void;
}>();

const showPicker = ref(false);
const imgFailed = ref<Set<string>>(new Set());

const selected = computed(() =>
  props.items.find(d => d.id === props.modelValue) ?? null,
);

/** 只展示已上线的数字人 */
const onlineItems = computed(() =>
  props.items.filter(d => isOnline(d)),
);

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

function statusLabel(item: DigitalHuman) {
  if (isOnline(item)) return '在线';
  const rs = resourceStatusOf(item);
  if (rs === 'ready') return '资源就绪';
  if (rs === 'downloading' || rs === 'pending') return '下载中';
  if (rs === 'error') return '异常';
  return '未下载';
}

function statusClass(item: DigitalHuman) {
  if (isOnline(item)) return 'dh-pick-card__badge--online';
  const rs = resourceStatusOf(item);
  if (rs === 'ready') return 'dh-pick-card__badge--ready';
  if (rs === 'downloading' || rs === 'pending') return 'dh-pick-card__badge--pending';
  return 'dh-pick-card__badge--offline';
}

function openPicker() {
  // 重新打开时允许重试加载预览图（避免一次偶发失败后一直 fallback）
  imgFailed.value = new Set();
  showPicker.value = true;
}
function closePicker() { showPicker.value = false; }

function markFailed(id: string) {
  imgFailed.value = new Set(imgFailed.value).add(id);
}

function pick(item: DigitalHuman) {
  emit('update:modelValue', item.id);
  closePicker();
}

function clear() {
  emit('update:modelValue', '');
}

useModal(showPicker, closePicker);
</script>

<style scoped>
.dh-picker { display: flex; align-items: flex-start; gap: 8px; }
.dh-picker__trigger {
  flex: 1; display: flex; align-items: center; gap: 12px;
  padding: 10px 12px; border: 1px solid var(--border-light);
  border-radius: var(--radius-sm); background: var(--bg-elevated);
  cursor: pointer; text-align: left; transition: border-color 0.2s;
}
.dh-picker__trigger:hover { border-color: var(--accent); }
.dh-picker__selected { display: flex; align-items: center; gap: 12px; flex: 1; min-width: 0; }
.dh-picker__thumb {
  width: 48px; height: 48px; border-radius: var(--radius-sm);
  overflow: hidden; background: var(--bg-surface); flex-shrink: 0;
  display: flex; align-items: center; justify-content: center;
  font-weight: 700; color: var(--text-muted);
}
.dh-picker__thumb img { width: 100%; height: 100%; object-fit: cover; }
.dh-picker__meta { min-width: 0; }
.dh-picker__meta strong { display: block; font-size: 14px; color: var(--text-primary); }
.dh-picker__meta span { font-size: 12px; color: var(--text-muted); font-family: var(--font-mono); }
.dh-picker__offline-warn { color: #d97706; font-weight: 600; font-size: 12px; }
.dh-picker__placeholder { flex: 1; display: flex; flex-direction: column; gap: 2px; }
.dh-picker__placeholder span { font-size: 14px; color: var(--text-secondary); }
.dh-picker__placeholder small { font-size: 11px; color: var(--text-muted); }
.dh-picker__chevron { flex-shrink: 0; color: var(--text-muted); }
.dh-picker__clear { flex-shrink: 0; margin-top: 4px; }

.modal-overlay {
  position: fixed; inset: 0; background: rgba(0,0,0,0.5);
  backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1100;
}
.dh-picker-modal {
  width: min(860px, 94vw); max-height: 88vh; overflow: hidden;
  display: flex; flex-direction: column;
  background: var(--bg-surface); border: 1px solid var(--border-light);
  border-radius: var(--radius-lg); padding: 20px 24px; box-shadow: var(--shadow-float);
}
.dh-picker-modal__head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }
.dh-picker-modal__head h3 { margin: 0; font-size: 18px; }
.dh-picker-modal__close {
  border: none; background: transparent; color: var(--text-muted);
  cursor: pointer; padding: 4px; border-radius: 6px;
}
.dh-picker-modal__close:hover { background: var(--bg-elevated); color: var(--text-primary); }
.dh-picker-modal__hint { margin: 0 0 16px; font-size: 13px; color: var(--text-muted); }
.dh-picker-modal__empty { text-align: center; padding: 40px 20px; color: var(--text-muted); }
.dh-picker-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px; overflow-y: auto; padding: 2px;
}
.dh-pick-card {
  border: 2px solid var(--border-light); border-radius: var(--radius-md);
  background: var(--bg-elevated); padding: 0; cursor: pointer; text-align: left;
  overflow: hidden; transition: border-color 0.2s, box-shadow 0.2s;
}
.dh-pick-card:hover { border-color: var(--accent); box-shadow: var(--shadow-sm); }
.dh-pick-card--selected { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent-soft); }
.dh-pick-card--online { border-color: rgba(var(--accent-rgb), 0.35); }
.dh-pick-card__preview {
  position: relative;
  aspect-ratio: 3 / 4;
  min-height: 200px;
  background: var(--bg-surface);
  display: flex; align-items: center; justify-content: center;
  overflow: hidden;
}
.dh-pick-card__preview img {
  width: 100%; height: 100%;
  object-fit: cover;
  object-position: center top;
  display: block;
}
.dh-pick-card__placeholder { font-size: 36px; font-weight: 700; color: var(--text-muted); }
.dh-pick-card__badge {
  position: absolute; top: 6px; right: 6px; font-size: 10px;
  padding: 2px 7px; border-radius: 999px; background: rgba(0,0,0,0.55); color: #fff;
  z-index: 1;
}
.dh-pick-card__badge--online { background: #059669; }
.dh-pick-card__badge--ready { background: #0284c7; }
.dh-pick-card__badge--pending { background: #d97706; }
.dh-pick-card__badge--offline { background: #6b7280; }
.dh-pick-card__check {
  position: absolute; top: 6px; left: 6px; width: 22px; height: 22px;
  border-radius: 50%; background: var(--accent); color: #fff;
  display: flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 700;
  z-index: 1;
}
.dh-pick-card__body { padding: 8px 10px 10px; }
.dh-pick-card__body h4 {
  margin: 0 0 2px; font-size: 14px; color: var(--text-primary);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.dh-pick-card__code { margin: 0; font-size: 11px; color: var(--accent); font-family: var(--font-mono); }
.dh-pick-card__path {
  margin: 4px 0 0; font-size: 10px; color: var(--text-muted);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.dh-pick-card__no-preview { margin: 6px 0 0; font-size: 11px; color: var(--text-muted); }
.dh-pick-card__preview-link {
  display: inline-block;
  margin-top: 6px;
  font-size: 11px;
  color: var(--text-muted);
  text-decoration: underline;
}
.btn-ghost { padding: 6px 12px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; cursor: pointer; font-size: 12px; }
.btn-sm { padding: 4px 10px; }
</style>

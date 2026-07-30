<template>
  <div class="kv-editor">
    <div class="kv-editor__head">
      <span>键</span>
      <span>值</span>
      <span />
    </div>
    <div v-for="(row, index) in rows" :key="row.id" class="kv-editor__row">
      <input v-model="row.key" :placeholder="keyPlaceholder" @input="emitJson" />
      <input v-model="row.value" :placeholder="valuePlaceholder" @input="emitJson" />
      <button class="btn-icon" type="button" title="删除" @click="removeRow(index)">×</button>
    </div>
    <button class="btn-ghost btn-sm" type="button" @click="addRow">+ 添加</button>
    <details class="kv-editor__raw">
      <summary>原始 JSON</summary>
      <textarea
        :value="modelValue"
        rows="4"
        :placeholder="rawPlaceholder"
        @input="onRawInput(($event.target as HTMLTextAreaElement).value)"
      />
    </details>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue';

const props = withDefaults(
  defineProps<{
    modelValue: string;
    keyPlaceholder?: string;
    valuePlaceholder?: string;
    rawPlaceholder?: string;
  }>(),
  {
    keyPlaceholder: 'Key',
    valuePlaceholder: 'Value',
    rawPlaceholder: '{"key":"value"}',
  },
);

const emit = defineEmits<{
  'update:modelValue': [value: string];
}>();

interface KvRow {
  id: number;
  key: string;
  value: string;
}

let rowId = 0;
const rows = ref<KvRow[]>([{ id: ++rowId, key: '', value: '' }]);
let suppressWatch = false;

function parseToRows(json: string): KvRow[] {
  const trimmed = (json || '').trim();
  if (!trimmed) return [{ id: ++rowId, key: '', value: '' }];
  try {
    const parsed = JSON.parse(trimmed) as unknown;
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      const entries = Object.entries(parsed as Record<string, unknown>);
      if (!entries.length) return [{ id: ++rowId, key: '', value: '' }];
      return entries.map(([key, value]) => ({
        id: ++rowId,
        key,
        value: typeof value === 'string' ? value : JSON.stringify(value),
      }));
    }
  } catch {
    // keep empty editor when raw JSON is invalid; user can fix via raw textarea
  }
  return [{ id: ++rowId, key: '', value: '' }];
}

function rowsToJson(list: KvRow[]): string {
  const obj: Record<string, string> = {};
  for (const row of list) {
    const key = row.key.trim();
    if (!key) continue;
    obj[key] = row.value;
  }
  if (!Object.keys(obj).length) return '';
  return JSON.stringify(obj, null, 2);
}

function emitJson() {
  suppressWatch = true;
  emit('update:modelValue', rowsToJson(rows.value));
  queueMicrotask(() => {
    suppressWatch = false;
  });
}

function onRawInput(value: string) {
  suppressWatch = true;
  emit('update:modelValue', value);
  rows.value = parseToRows(value);
  queueMicrotask(() => {
    suppressWatch = false;
  });
}

function addRow() {
  rows.value.push({ id: ++rowId, key: '', value: '' });
  emitJson();
}

function removeRow(index: number) {
  if (rows.value.length <= 1) {
    rows.value = [{ id: ++rowId, key: '', value: '' }];
  } else {
    rows.value.splice(index, 1);
  }
  emitJson();
}

watch(
  () => props.modelValue,
  (value) => {
    if (suppressWatch) return;
    const current = rowsToJson(rows.value);
    if ((value || '').trim() === (current || '').trim()) return;
    rows.value = parseToRows(value || '');
  },
  { immediate: true },
);
</script>

<style scoped>
.kv-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.kv-editor__head,
.kv-editor__row {
  display: grid;
  grid-template-columns: 1fr 1.4fr 32px;
  gap: 8px;
  align-items: center;
}
.kv-editor__head {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.03em;
  padding: 0 2px;
}
.kv-editor__row input {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 13px;
  outline: none;
}
.kv-editor__row input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.btn-ghost {
  align-self: flex-start;
  padding: 5px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-secondary);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s, color 0.15s, background 0.15s;
}
.btn-ghost:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
}
.btn-ghost:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.btn-icon {
  width: 32px;
  height: 32px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  font-size: 18px;
  line-height: 1;
}
.btn-icon:hover {
  color: var(--error);
  border-color: var(--error);
}
.kv-editor__raw summary {
  cursor: pointer;
  font-size: 12px;
  color: var(--text-muted);
  user-select: none;
}
.kv-editor__raw textarea {
  margin-top: 6px;
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 12px;
  font-family: var(--font-mono);
  line-height: 1.45;
  resize: vertical;
  outline: none;
}
.kv-editor__raw textarea:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
</style>

<template>
  <div class="filter-tabs" role="tablist">
    <button
      v-for="tab in tabs"
      :key="tab.value"
      type="button"
      role="tab"
      class="filter-tabs__btn"
      :class="{ 'filter-tabs__btn--active': modelValue === tab.value }"
      :aria-selected="modelValue === tab.value"
      @click="$emit('update:modelValue', tab.value)"
    >
      {{ tab.label }}
      <span v-if="tab.count != null" class="filter-tabs__count">{{ tab.count }}</span>
    </button>
  </div>
</template>

<script setup lang="ts">
export interface FilterTab {
  value: string;
  label: string;
  count?: number;
}

defineProps<{
  tabs: FilterTab[];
  modelValue: string;
}>();

defineEmits<{
  'update:modelValue': [value: string];
}>();
</script>

<style scoped>
.filter-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: var(--space-4);
  padding: 4px;
  background: rgba(var(--bg-secondary-rgb), 0.65);
  border: 1px solid rgba(var(--border-rgb), 0.3);
  border-radius: var(--radius-lg);
  width: fit-content;
  max-width: 100%;
}
.filter-tabs__btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s var(--ease-out);
}
.filter-tabs__btn:hover {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
}
.filter-tabs__btn--active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
  box-shadow: 0 0 0 1px rgba(var(--accent-rgb), 0.15);
}
.filter-tabs__count {
  font-size: 11px;
  font-weight: 600;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--radius-full);
  background: var(--bg-elevated);
  color: var(--text-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.filter-tabs__btn--active .filter-tabs__count {
  background: rgba(var(--accent-rgb), 0.15);
  color: var(--accent);
}
</style>

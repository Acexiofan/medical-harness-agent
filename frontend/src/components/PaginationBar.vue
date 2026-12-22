<script setup lang="ts">
import { ChevronLeft, ChevronRight } from '@lucide/vue'

const props = withDefaults(
  defineProps<{
    page: number
    totalPages: number
    totalItems: number
    unit?: string
    loading?: boolean
  }>(),
  {
    unit: '条',
    loading: false,
  },
)

const emit = defineEmits<{
  change: [page: number]
}>()

function go(target: number) {
  if (props.loading) return
  if (target < 1 || target > props.totalPages || target === props.page) return
  emit('change', target)
}
</script>

<template>
  <nav v-if="totalPages > 1" class="pagination-bar" aria-label="分页">
    <span class="pagination-summary">
      共 {{ totalItems }} {{ unit }} · 第 {{ page }} / {{ totalPages }} 页
    </span>
    <div class="pagination-controls">
      <button
        type="button"
        class="pagination-button"
        :disabled="page <= 1 || loading"
        aria-label="上一页"
        @click="go(page - 1)"
      >
        <ChevronLeft :size="14" aria-hidden="true" />
        上一页
      </button>
      <span class="pagination-current" aria-current="page">{{ page }}</span>
      <button
        type="button"
        class="pagination-button"
        :disabled="page >= totalPages || loading"
        aria-label="下一页"
        @click="go(page + 1)"
      >
        下一页
        <ChevronRight :size="14" aria-hidden="true" />
      </button>
    </div>
  </nav>
</template>

<style scoped>
.pagination-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 16px;
  padding-top: 13px;
  border-top: 1px dashed var(--line);
}

.pagination-summary {
  color: var(--muted);
  font-size: 11px;
  line-height: 1.5;
}

.pagination-controls {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.pagination-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  min-height: 30px;
  padding: 0 9px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: #fffefa;
  color: var(--muted-strong);
  font: inherit;
  font-size: 10.5px;
  font-weight: 650;
  cursor: pointer;
  transition:
    border-color 140ms ease,
    background 140ms ease,
    color 140ms ease;
}

.pagination-button:hover:not(:disabled) {
  border-color: rgba(13, 107, 91, 0.28);
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.pagination-button:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}

.pagination-current {
  min-width: 29px;
  height: 29px;
  display: inline-grid;
  place-items: center;
  border-radius: 8px;
  background: var(--brand);
  color: #fffdf8;
  font-family: var(--font-serif);
  font-size: 11px;
  font-weight: 700;
  box-shadow: 0 4px 10px rgba(13, 107, 91, 0.16);
}

@media (max-width: 520px) {
  .pagination-bar {
    align-items: stretch;
    flex-direction: column;
  }

  .pagination-controls {
    justify-content: space-between;
  }
}
</style>

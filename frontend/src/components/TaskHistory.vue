<script setup lang="ts">
import {
  BadgeCheck,
  CircleAlert,
  Clock3,
  History,
  LoaderCircle,
  RefreshCw,
  ShieldCheck,
} from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'

import { getErrorMessage, getReviewTasks } from '../api/client'
import type { DoctorProfile, ReviewTaskFilter, ReviewTaskSummary } from '../types'
import PaginationBar from './PaginationBar.vue'

const props = withDefaults(
  defineProps<{
    doctor: DoctorProfile | null
    refreshKey?: number
  }>(),
  { refreshKey: 0 },
)

const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const tasks = ref<ReviewTaskSummary[]>([])
const counts = ref<Record<ReviewTaskFilter, number>>({
  all: 0,
  awaiting_review: 0,
  written: 0,
  blocked: 0,
})
const activeFilter = ref<ReviewTaskFilter>('all')
const page = ref(1)
const pageSize = 5
const total = ref(0)
const totalPages = ref(1)

let requestSequence = 0

const tabs = computed<{ key: ReviewTaskFilter; label: string; count: number }[]>(() => [
  { key: 'all', label: '全部', count: counts.value.all },
  { key: 'awaiting_review', label: '待审核', count: counts.value.awaiting_review },
  { key: 'written', label: '已写入', count: counts.value.written },
  { key: 'blocked', label: '已阻断', count: counts.value.blocked },
])

const emptyCopy = computed(() => {
  if (activeFilter.value === 'awaiting_review') {
    return { title: '当前没有等待审核的任务', description: '通过证据门禁与可信度评估的草案会进入这里，等待医生确认。' }
  }
  if (activeFilter.value === 'written') {
    return { title: '还没有写入病历的任务', description: '医生最终确认审核稿后，任务状态会更新为“已写入病历”。' }
  }
  if (activeFilter.value === 'blocked') {
    return { title: '没有被阻断的任务', description: '证据不足或可信度评估未通过的任务会留在这里备查。' }
  }
  if (!props.doctor) {
    return { title: '请先选择当前医生', description: '选择医生后，这里会显示该医生的审核任务记录。' }
  }
  return { title: '还没有审核任务记录', description: '发起一次问诊后，任务的状态、可信度评分与写入结果会记录在这里。' }
})

async function load() {
  if (!props.doctor) {
    requestSequence += 1
    tasks.value = []
    counts.value = { all: 0, awaiting_review: 0, written: 0, blocked: 0 }
    total.value = 0
    totalPages.value = 1
    error.value = ''
    loading.value = false
    loaded.value = true
    return
  }
  const sequence = ++requestSequence
  loading.value = true
  error.value = ''
  try {
    const response = await getReviewTasks(props.doctor.id, {
      status: activeFilter.value,
      page: page.value,
      pageSize,
    })
    if (sequence !== requestSequence) return
    tasks.value = response.tasks
    counts.value = response.counts
    page.value = response.page
    total.value = response.total
    totalPages.value = response.total_pages
    loaded.value = true
  } catch (requestError) {
    if (sequence !== requestSequence) return
    error.value = getErrorMessage(requestError, '审核任务记录加载失败，请稍后重试。')
    loaded.value = true
  } finally {
    if (sequence === requestSequence) loading.value = false
  }
}

function setFilter(filter: ReviewTaskFilter) {
  if (activeFilter.value === filter || loading.value) return
  activeFilter.value = filter
  page.value = 1
  void load()
}

function changePage(target: number) {
  if (loading.value) return
  page.value = target
  void load()
}

function reload() {
  if (loading.value) return
  void load()
}

function shortId(id: string): string {
  return id.slice(0, 8)
}

onMounted(() => {
  void load()
})

watch(
  () => props.doctor?.id,
  () => {
    activeFilter.value = 'all'
    page.value = 1
    tasks.value = []
    loaded.value = false
    void load()
  },
)

watch(
  () => props.refreshKey,
  () => {
    page.value = 1
    void load()
  },
)
</script>

<template>
  <section class="panel-card task-history" aria-labelledby="task-history-title">
    <div class="history-head">
      <div class="section-heading">
        <span class="section-icon is-warm" aria-hidden="true"><History :size="21" /></span>
        <div>
          <span class="eyebrow">REVIEW TASK LEDGER</span>
          <h2 id="task-history-title">审核任务记录</h2>
          <p>
            按时间倒序分页展示等待审核、已写入与已阻断的审核任务；包含可信度评分与写入结果。
          </p>
        </div>
      </div>
      <button
        type="button"
        class="history-refresh"
        :disabled="loading || !doctor"
        aria-label="刷新审核任务记录"
        @click="reload"
      >
        <LoaderCircle v-if="loading" class="spin" :size="14" aria-hidden="true" />
        <RefreshCw v-else :size="14" aria-hidden="true" />
        刷新
      </button>
    </div>

    <div class="history-tabs" role="tablist" aria-label="按任务状态筛选">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        role="tab"
        class="history-tab"
        :class="{ 'is-active': activeFilter === tab.key }"
        :aria-selected="activeFilter === tab.key"
        :disabled="loading"
        @click="setFilter(tab.key)"
      >
        <span>{{ tab.label }}</span>
        <span class="history-tab-count">{{ tab.count }}</span>
      </button>
    </div>

    <div v-if="error" class="history-state is-error" role="alert">
      <span class="history-state-icon"><CircleAlert :size="20" aria-hidden="true" /></span>
      <div>
        <strong>审核任务记录加载失败</strong>
        <p>{{ error }}</p>
      </div>
      <button type="button" class="btn btn-outline btn-small" @click="reload">重试</button>
    </div>

    <div v-else-if="!loaded && loading" class="history-state" aria-live="polite">
      <LoaderCircle class="spin" :size="18" aria-hidden="true" />
      <p>正在读取审核任务记录…</p>
    </div>

    <div v-else-if="tasks.length === 0" class="history-state is-empty">
      <span class="history-state-icon"><History :size="21" aria-hidden="true" /></span>
      <div>
        <strong>{{ emptyCopy.title }}</strong>
        <p>{{ emptyCopy.description }}</p>
      </div>
    </div>

    <template v-else>
      <ul class="history-list" aria-live="polite">
        <li v-for="task in tasks" :key="task.id" class="history-item">
          <div class="history-item-head">
            <div class="history-patient">
              <span class="history-avatar" aria-hidden="true">
                {{ (task.patient_name || task.patient_id || '任').slice(0, 1) }}
              </span>
              <div>
                <div class="history-patient-row">
                  <strong>{{ task.patient_name || '未绑定患者' }}</strong>
                  <span class="mono">{{ task.patient_id || '—' }}</span>
                </div>
                <small>
                  {{
                    [task.department, task.inpatient_no ? `住院号 ${task.inpatient_no}` : '']
                      .filter(Boolean)
                      .join(' · ') || '未记录患者信息'
                  }}
                </small>
              </div>
            </div>
            <span class="history-status" :class="`is-${task.status_tone}`">{{ task.status_label }}</span>
          </div>

          <p class="history-question">{{ task.question_preview }}</p>

          <div class="history-meta">
            <span><Clock3 :size="12" aria-hidden="true" />{{ task.created_at }}</span>
            <span
              v-if="task.credibility"
              class="history-score"
              :class="{ 'is-pass': task.credibility.pass }"
            >
              <ShieldCheck :size="12" aria-hidden="true" />
              可信度 {{ task.credibility.score }} 分
              <template v-if="task.credibility.grade">
                · {{ task.credibility.grade }} 级 {{ task.credibility.grade_label }}
              </template>
            </span>
            <span v-else class="history-unscored">未进入可信度评分</span>
            <span v-if="task.written_record_id" class="history-written">
              <BadgeCheck :size="12" aria-hidden="true" />病历记录 #{{ task.written_record_id }}
            </span>
            <span class="mono history-task-id" :title="task.id">任务 {{ shortId(task.id) }}</span>
          </div>
        </li>
      </ul>
      <PaginationBar
        :page="page"
        :total-pages="totalPages"
        :total-items="total"
        unit="条任务"
        :loading="loading"
        @change="changePage"
      />
    </template>
  </section>
</template>

<style scoped>
.task-history {
  margin-top: 20px;
}

.history-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.history-refresh {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 32px;
  padding: 0 11px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: #fffefa;
  color: var(--muted-strong);
  font: inherit;
  font-size: 11px;
  font-weight: 650;
  cursor: pointer;
  transition:
    border-color 140ms ease,
    background 140ms ease,
    color 140ms ease;
}

.history-refresh:hover:not(:disabled) {
  border-color: rgba(13, 107, 91, 0.26);
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.history-refresh:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.history-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 18px;
  padding: 4px;
  border: 1px solid var(--line-soft);
  border-radius: 12px;
  background: #f7f9f4;
  width: fit-content;
  max-width: 100%;
}

.history-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 32px;
  padding: 0 12px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--muted-strong);
  font: inherit;
  font-size: 11.5px;
  font-weight: 650;
  cursor: pointer;
  transition:
    background 140ms ease,
    color 140ms ease,
    box-shadow 140ms ease;
}

.history-tab:hover:not(:disabled):not(.is-active) {
  color: var(--brand-strong);
}

.history-tab.is-active {
  background: #fffefa;
  color: var(--brand-strong);
  box-shadow: 0 1px 2px rgba(15, 57, 49, 0.06);
}

.history-tab:disabled {
  cursor: wait;
  opacity: 0.7;
}

.history-tab-count {
  min-width: 20px;
  padding: 0 5px;
  border-radius: 999px;
  background: rgba(13, 107, 91, 0.08);
  color: var(--brand-strong);
  font-size: 10px;
  font-weight: 700;
  line-height: 1.7;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.history-state {
  display: flex;
  align-items: center;
  gap: 11px;
  margin-top: 14px;
  padding: 16px 17px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: #fafbf7;
  color: var(--muted-strong);
}

.history-state > div {
  flex: 1;
  min-width: 0;
}

.history-state strong {
  display: block;
  color: var(--ink-soft);
  font-size: 12.5px;
  font-weight: 700;
}

.history-state p {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.6;
}

.history-state.is-error {
  border-color: rgba(194, 85, 68, 0.18);
  background: #fdf5f0;
}

.history-state.is-error strong {
  color: #913b2e;
}

.history-state.is-error p {
  color: #9c5144;
}

.history-state-icon {
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 11px;
  background: var(--brand-wash);
  color: var(--brand);
}

.history-state.is-error .history-state-icon {
  background: #fbe6df;
  color: #b14e3d;
}

.history-state.is-empty {
  margin-top: 16px;
  padding: 20px 18px;
  border-style: dashed;
}

.history-list {
  display: flex;
  flex-direction: column;
  gap: 9px;
  margin: 14px 0 0;
  padding: 0;
  list-style: none;
}

.history-item {
  padding: 12px 14px;
  border: 1px solid var(--line-soft);
  border-radius: 13px;
  background: #fdfefb;
  transition: border-color 140ms ease;
}

.history-item:hover {
  border-color: rgba(13, 107, 91, 0.22);
}

.history-item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.history-patient {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.history-avatar {
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 10px;
  background: linear-gradient(145deg, #e3f1eb, #fbf6ec);
  color: var(--brand-strong);
  font-family: var(--font-serif);
  font-size: 15px;
  font-weight: 700;
}

.history-patient-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 8px;
}

.history-patient-row strong {
  color: var(--ink);
  font-size: 12.5px;
  font-weight: 750;
}

.history-patient-row span {
  color: var(--muted);
  font-size: 9.5px;
}

.history-patient small {
  display: block;
  margin-top: 1px;
  color: var(--muted);
  font-size: 10px;
  line-height: 1.5;
}

.history-status {
  flex: 0 0 auto;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 650;
  line-height: 1.6;
  white-space: nowrap;
}

.history-status.is-waiting {
  background: #fbf1df;
  color: #855f29;
}

.history-status.is-written {
  background: #e6f3ec;
  color: #246c5c;
}

.history-status.is-blocked {
  background: #fbe7e1;
  color: #9e4434;
}

.history-question {
  display: -webkit-box;
  margin: 8px 0 0 41px;
  overflow: hidden;
  color: var(--ink-soft);
  font-size: 11.5px;
  line-height: 1.65;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.history-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 12px;
  margin: 8px 0 0 41px;
  color: var(--muted);
  font-size: 10px;
  line-height: 1.6;
}

.history-meta > span {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.history-score {
  color: #855f29;
  font-weight: 650;
}

.history-score.is-pass {
  color: #246c5c;
}

.history-unscored {
  color: #9e4434;
  font-weight: 600;
}

.history-written {
  color: #246c5c;
  font-weight: 650;
}

.history-task-id {
  margin-left: auto;
  color: var(--muted);
  font-size: 9px;
}

@media (max-width: 640px) {
  .history-head {
    flex-direction: column;
  }

  .history-tabs {
    width: 100%;
  }

  .history-tab {
    flex: 1;
    justify-content: center;
    padding: 0 7px;
  }

  .history-question,
  .history-meta {
    margin-left: 0;
  }

  .history-task-id {
    margin-left: 0;
  }
}
</style>

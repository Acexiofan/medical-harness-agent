<script setup lang="ts">
import {
  BadgeCheck,
  CircleAlert,
  ClipboardList,
  Clock3,
  History,
  LoaderCircle,
  RefreshCw,
  Search,
  UserRound,
} from '@lucide/vue'
import { computed, nextTick, ref } from 'vue'

import { getErrorMessage, searchDiagnosisRecords } from '../api/client'
import type { DiagnosisRecord } from '../types'
import { renderMarkdown } from '../utils/markdown'
import PaginationBar from './PaginationBar.vue'

const keyword = ref('')
const error = ref('')
const touched = ref(false)
const loading = ref(false)
const loadError = ref('')
const records = ref<DiagnosisRecord[]>([])
const searched = ref(false)
const lastKeyword = ref('')
const inputRef = ref<HTMLInputElement | null>(null)
const page = ref(1)
const pageSize = 5
const total = ref(0)
const totalPages = ref(1)

const renderedRecords = computed(() =>
  records.value.map((record) => ({
    ...record,
    html: renderMarkdown(record.diagnosis_advice),
  })),
)

function validate(): boolean {
  const value = keyword.value.trim()
  let message = ''
  if (!value) {
    message = '请输入住院号、姓名或患者 ID 查询记录'
  } else if (value.length > 100) {
    message = '检索关键词不能超过 100 个字符'
  }
  error.value = message
  return !message
}

function onBlur() {
  touched.value = true
  validate()
}

function onInput() {
  if (touched.value) validate()
  if (loadError.value) loadError.value = ''
}

async function search(resetPage = true) {
  if (loading.value) return
  touched.value = true
  if (!validate()) {
    await nextTick()
    inputRef.value?.focus()
    return
  }
  if (resetPage) page.value = 1
  await loadCurrentPage()
}

async function loadCurrentPage() {
  loading.value = true
  loadError.value = ''
  try {
    const response = await searchDiagnosisRecords(keyword.value.trim(), page.value, pageSize)
    records.value = response.records
    lastKeyword.value = response.keyword ?? keyword.value.trim()
    page.value = response.page
    total.value = response.total
    totalPages.value = response.total_pages
    searched.value = true
  } catch (requestError) {
    loadError.value = getErrorMessage(requestError, '诊断记录加载失败，请稍后重试。')
  } finally {
    loading.value = false
  }
}

async function goToPage(target: number) {
  if (loading.value) return
  touched.value = true
  if (!validate()) {
    await nextTick()
    inputRef.value?.focus()
    return
  }
  page.value = target
  await loadCurrentPage()
}

async function loadByKeyword(value: string) {
  keyword.value = value
  touched.value = false
  error.value = ''
  await search(true)
}

defineExpose({ loadByKeyword })
</script>

<template>
  <section class="panel-card records-panel" aria-labelledby="diagnosis-records-title">
    <div class="records-heading-row">
      <div class="section-heading">
        <span class="section-icon is-warm" aria-hidden="true"><History :size="21" /></span>
        <div>
          <span class="eyebrow">CONFIRMED RECORDS</span>
          <h2 id="diagnosis-records-title">已确认的诊断记录</h2>
          <p>这里仅展示经医生人工确认后正式写入病历的建议。</p>
        </div>
      </div>
    </div>

    <form class="record-search-form" novalidate @submit.prevent="search(true)">
      <div class="record-search-field">
        <label class="field-label" for="records-keyword">
          记录检索关键词
          <span class="required-mark" aria-hidden="true">*</span>
          <span class="required-hint">必填</span>
        </label>
        <div class="record-search-control" :class="{ 'has-error': error }">
          <Search class="control-icon" :size="18" aria-hidden="true" />
          <input
            id="records-keyword"
            ref="inputRef"
            v-model="keyword"
            type="text"
            name="records-keyword"
            autocomplete="off"
            maxlength="100"
            required
            aria-required="true"
            :aria-invalid="Boolean(error)"
            :aria-describedby="error ? 'records-keyword-error' : 'records-keyword-help'"
            placeholder="按住院号 / 姓名 / 患者 ID 查询"
            @blur="onBlur"
            @input="onInput"
          />
          <button type="submit" class="btn btn-secondary btn-small" :disabled="loading">
            <LoaderCircle v-if="loading" class="spin" :size="16" aria-hidden="true" />
            <RefreshCw v-else-if="searched" :size="15" aria-hidden="true" />
            <Search v-else :size="15" aria-hidden="true" />
            <span>{{ loading ? '查询中…' : searched ? '刷新记录' : '查询记录' }}</span>
          </button>
        </div>
        <p v-if="error" id="records-keyword-error" class="field-error" role="alert">
          <CircleAlert :size="14" aria-hidden="true" />
          {{ error }}
        </p>
        <p v-else id="records-keyword-help" class="field-help">确认写入后会自动带入患者 ID 并刷新列表</p>
      </div>
    </form>

    <div class="records-content" aria-live="polite">
      <div v-if="loadError" class="feedback-state is-error" role="alert">
        <span class="feedback-icon"><CircleAlert :size="22" aria-hidden="true" /></span>
        <div>
          <h3>记录加载失败</h3>
          <p>{{ loadError }}</p>
        </div>
        <button type="button" class="btn btn-outline btn-small" @click="search(true)">重新查询</button>
      </div>

      <div v-else-if="loading" class="records-skeleton" aria-label="正在加载诊断记录">
        <div v-for="index in 2" :key="index" class="record-skeleton">
          <div class="skeleton-meta">
            <span class="skeleton skeleton-avatar"></span>
            <div>
              <span class="skeleton skeleton-line is-short"></span>
              <span class="skeleton skeleton-line is-tiny"></span>
            </div>
          </div>
          <span class="skeleton skeleton-line"></span>
          <span class="skeleton skeleton-line is-medium"></span>
        </div>
      </div>

      <template v-else-if="searched">
        <div v-if="renderedRecords.length > 0" class="records-list">
          <div class="records-summary">
            <span>患者「{{ lastKeyword }}」</span>
            <span class="result-count">共 {{ total }} 条已确认记录</span>
          </div>
          <article
            v-for="record in renderedRecords"
            :key="record.id"
            class="record-item"
          >
            <header class="record-item-header">
              <div class="record-patient">
                <span class="record-avatar" aria-hidden="true">
                  {{ (record.patient_name || record.patient_id).slice(0, 1) }}
                </span>
                <div>
                  <div class="record-name-row">
                    <h3>{{ record.patient_name || `患者 ${record.patient_id}` }}</h3>
                    <span class="confirmed-chip">
                      <BadgeCheck :size="13" aria-hidden="true" />
                      已确认
                    </span>
                  </div>
                  <div class="record-id-line">
                    <span class="mono">患者 ID {{ record.patient_id }}</span>
                    <span v-if="record.inpatient_no" aria-hidden="true">·</span>
                    <span v-if="record.inpatient_no" class="mono">住院号 {{ record.inpatient_no }}</span>
                  </div>
                </div>
              </div>
              <div class="record-meta">
                <span><UserRound :size="13" aria-hidden="true" />{{ record.confirmed_by || '医生' }}</span>
                <span><Clock3 :size="13" aria-hidden="true" />{{ record.created_at || '刚刚' }}</span>
              </div>
            </header>
            <div class="record-advice markdown-body" v-html="record.html"></div>
          </article>
          <PaginationBar
            :page="page"
            :total-pages="totalPages"
            :total-items="total"
            unit="条记录"
            :loading="loading"
            @change="goToPage"
          />
        </div>

        <div v-else class="records-empty">
          <span class="records-empty-icon" aria-hidden="true"><ClipboardList :size="24" /></span>
          <div>
            <h3>暂无已确认的诊断记录</h3>
            <p>没有找到与「{{ lastKeyword }}」关联且已由医生确认写入的记录。</p>
          </div>
        </div>
      </template>

      <div v-else class="records-empty">
        <span class="records-empty-icon" aria-hidden="true"><ClipboardList :size="24" /></span>
        <div>
          <h3>查询已确认的诊断记录</h3>
          <p>输入住院号、姓名或患者 ID，查看人工确认后写入病历的诊断建议。</p>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.records-panel {
  display: flex;
  flex-direction: column;
  gap: 22px;
}

.records-heading-row {
  display: flex;
  justify-content: space-between;
  gap: 16px;
}

.record-search-field {
  max-width: 680px;
}

.record-search-control {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 5px 5px 42px;
  border: 1px solid #d2ddd7;
  border-radius: 13px;
  background: #fff;
  transition:
    border-color 160ms ease,
    box-shadow 160ms ease;
}

.record-search-control:focus-within {
  border-color: rgba(12, 111, 95, 0.65);
  box-shadow: 0 0 0 4px rgba(12, 111, 95, 0.09);
}

.record-search-control.has-error {
  border-color: #c96255;
  box-shadow: 0 0 0 4px rgba(201, 98, 85, 0.09);
}

.record-search-control .control-icon {
  position: absolute;
  left: 15px;
  color: #789089;
  pointer-events: none;
}

.record-search-control input {
  width: 100%;
  min-width: 0;
  height: 38px;
  padding: 0 6px;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: 14px;
}

.record-search-control input::placeholder {
  color: #92a39d;
}

.records-content {
  border-top: 1px dashed var(--line);
  padding-top: 21px;
}

.records-summary {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-bottom: 13px;
  color: var(--muted-strong);
  font-size: 12.5px;
}

.result-count {
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--brand-wash);
  color: var(--brand-strong);
  font-size: 11.5px;
  font-weight: 650;
}

.records-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.record-item {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: #fdfefb;
}

.record-item-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 15px 18px;
  border-bottom: 1px solid var(--line-soft);
  background: linear-gradient(95deg, rgba(237, 246, 241, 0.7), rgba(251, 249, 242, 0.62));
}

.record-patient {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.record-avatar {
  width: 35px;
  height: 35px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 11px;
  background: rgba(255, 255, 252, 0.86);
  color: var(--brand-strong);
  font-family: var(--font-serif);
  font-size: 17px;
  font-weight: 700;
  box-shadow: inset 0 0 0 1px rgba(14, 111, 96, 0.1);
}

.record-name-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
}

.record-name-row h3 {
  margin: 0;
  color: var(--ink);
  font-size: 14.5px;
  font-weight: 750;
}

.confirmed-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(35, 137, 109, 0.11);
  color: #1c6d59;
  font-size: 10.5px;
  font-weight: 650;
}

.record-id-line {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 3px;
  color: var(--muted);
  font-size: 11px;
}

.record-meta {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 6px 12px;
  color: var(--muted);
  font-size: 11.5px;
}

.record-meta span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}

.record-advice {
  padding: 18px 20px 20px;
}

.records-empty {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 20px;
  border: 1px dashed #d3ded8;
  border-radius: 15px;
  background: rgba(249, 251, 247, 0.68);
}

.records-empty-icon {
  width: 44px;
  height: 44px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 13px;
  background: var(--brand-wash);
  color: var(--brand);
}

.records-empty h3 {
  margin: 0;
  color: var(--ink-soft);
  font-size: 14px;
  font-weight: 700;
}

.records-empty p {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.6;
}

.records-skeleton {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.record-skeleton {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 18px;
  border: 1px solid var(--line);
  border-radius: 16px;
}

.skeleton-meta {
  display: flex;
  align-items: center;
  gap: 11px;
  margin-bottom: 3px;
}

.skeleton-meta > div {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.skeleton {
  display: block;
  border-radius: 8px;
  background: linear-gradient(90deg, #edf1ed 25%, #f7f8f4 45%, #edf1ed 65%);
  background-size: 240% 100%;
  animation: shimmer 1.4s ease infinite;
}

.skeleton-avatar {
  width: 35px;
  height: 35px;
  border-radius: 11px;
}

.skeleton-line {
  width: 100%;
  height: 11px;
}

.skeleton-line.is-short {
  width: 32%;
  height: 14px;
}

.skeleton-line.is-tiny {
  width: 48%;
  height: 9px;
}

.skeleton-line.is-medium {
  width: 72%;
}

@keyframes shimmer {
  to {
    background-position: -240% 0;
  }
}

@media (max-width: 680px) {
  .record-item-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .record-meta {
    justify-content: flex-start;
  }

  .record-advice {
    padding: 16px;
  }

  .record-search-control {
    display: grid;
    grid-template-columns: 1fr;
    gap: 10px;
    padding: 0;
    border-color: transparent;
    background: transparent;
    box-shadow: none;
  }

  .record-search-control:focus-within,
  .record-search-control.has-error {
    border-color: transparent;
    box-shadow: none;
  }

  .record-search-control .control-icon {
    display: none;
  }

  .record-search-control input {
    flex: none;
    height: 44px;
    padding: 0 14px;
    border: 1px solid #d2ddd7;
    border-radius: 13px;
    background: #fff;
  }

  .record-search-control input:focus {
    border-color: rgba(12, 111, 95, 0.65);
    box-shadow: 0 0 0 4px rgba(12, 111, 95, 0.09);
  }

  .record-search-control.has-error input {
    border-color: #c96255;
    box-shadow: 0 0 0 4px rgba(201, 98, 85, 0.09);
  }

  .record-search-control .btn {
    width: 100%;
    justify-content: center;
    min-height: 43px;
  }
}
</style>

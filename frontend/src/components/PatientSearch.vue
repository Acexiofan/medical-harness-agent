<script setup lang="ts">
import {
  ArrowRight,
  CircleAlert,
  LoaderCircle,
  Search,
  SearchX,
  UserRound,
} from '@lucide/vue'
import { nextTick, ref } from 'vue'

import { getErrorMessage, searchPatients } from '../api/client'
import type { Patient } from '../types'
import PaginationBar from './PaginationBar.vue'
import PatientCard from './PatientCard.vue'

const emit = defineEmits<{
  selectPatient: [patient: Patient]
}>()

const keyword = ref('')
const error = ref('')
const touched = ref(false)
const loading = ref(false)
const loadError = ref('')
const results = ref<Patient[]>([])
const searched = ref(false)
const lastKeyword = ref('')
const inputRef = ref<HTMLInputElement | null>(null)
const page = ref(1)
const pageSize = 4
const total = ref(0)
const totalPages = ref(1)

function validate(): boolean {
  const value = keyword.value.trim()
  let message = ''
  if (!value) {
    message = '请输入住院号、姓名或患者 ID'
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
    const response = await searchPatients(keyword.value.trim(), page.value, pageSize)
    results.value = response.results
    lastKeyword.value = response.keyword
    page.value = response.page
    total.value = response.total
    totalPages.value = response.total_pages
    searched.value = true
  } catch (requestError) {
    loadError.value = getErrorMessage(requestError, '患者检索失败，请稍后重试。')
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
</script>

<template>
  <section class="panel-card search-panel" aria-labelledby="patient-search-title">
    <div class="section-heading">
      <span class="section-icon" aria-hidden="true"><UserRound :size="21" /></span>
      <div>
        <span class="eyebrow">PATIENT DIRECTORY</span>
        <h2 id="patient-search-title">患者信息检索</h2>
        <p>通过住院号、姓名或患者 ID 定位档案，选择患者后可直接进入 AI 问诊。</p>
      </div>
    </div>

    <form class="search-form" novalidate @submit.prevent="search(true)">
      <label class="field-label" for="patient-keyword">
        检索关键词
        <span class="required-mark" aria-hidden="true">*</span>
        <span class="required-hint">必填</span>
      </label>
      <div class="search-control" :class="{ 'has-error': error }">
        <Search class="control-icon" :size="19" aria-hidden="true" />
        <input
          id="patient-keyword"
          ref="inputRef"
          v-model="keyword"
          type="text"
          name="patient-keyword"
          autocomplete="off"
          maxlength="100"
          required
          aria-required="true"
          :aria-invalid="Boolean(error)"
          :aria-describedby="error ? 'patient-keyword-error' : 'patient-keyword-help'"
          placeholder="例如：P1001、住院号或姓名"
          @blur="onBlur"
          @input="onInput"
        />
        <button type="submit" class="btn btn-primary search-submit" :disabled="loading">
          <LoaderCircle v-if="loading" class="spin" :size="17" aria-hidden="true" />
          <span>{{ loading ? '检索中…' : '检索患者' }}</span>
          <ArrowRight v-if="!loading" :size="16" aria-hidden="true" />
        </button>
      </div>
      <p v-if="error" id="patient-keyword-error" class="field-error" role="alert">
        <CircleAlert :size="14" aria-hidden="true" />
        {{ error }}
      </p>
      <p v-else id="patient-keyword-help" class="field-help">
        支持患者 ID、住院号、姓名或科室，按 Enter 即可检索
      </p>
    </form>

    <div class="search-feedback" aria-live="polite">
      <div v-if="loadError" class="feedback-state is-error" role="alert">
        <span class="feedback-icon"><CircleAlert :size="22" aria-hidden="true" /></span>
        <div>
          <h3>检索未能完成</h3>
          <p>{{ loadError }}</p>
        </div>
        <button type="button" class="btn btn-outline btn-small" @click="search(true)">重新检索</button>
      </div>

      <div v-else-if="loading" class="patient-skeletons" aria-label="正在检索患者">
        <div v-for="index in 2" :key="index" class="patient-skeleton">
          <div class="skeleton-row">
            <span class="skeleton skeleton-avatar"></span>
            <div class="skeleton-stack">
              <span class="skeleton skeleton-line is-short"></span>
              <span class="skeleton skeleton-line is-tiny"></span>
            </div>
          </div>
          <span class="skeleton skeleton-block"></span>
          <span class="skeleton skeleton-line"></span>
        </div>
      </div>

      <template v-else-if="searched">
        <div v-if="results.length > 0" class="results-block">
          <div class="results-bar">
            <p>
              「<strong>{{ lastKeyword }}</strong>」的检索结果
              <span class="result-count">共 {{ total }} 位患者</span>
            </p>
            <span class="results-tip">点击卡片按钮选择患者</span>
          </div>
          <div class="patient-grid">
            <PatientCard
              v-for="patient in results"
              :key="patient.patient_id"
              :patient="patient"
              @select="emit('selectPatient', $event)"
            />
          </div>
          <PaginationBar
            :page="page"
            :total-pages="totalPages"
            :total-items="total"
            unit="位患者"
            :loading="loading"
            @change="goToPage"
          />
        </div>

        <div v-else class="feedback-state is-empty">
          <span class="feedback-icon"><SearchX :size="24" aria-hidden="true" /></span>
          <div>
            <h3>未找到匹配的患者</h3>
            <p>没有与「{{ lastKeyword }}」相关的档案，请检查关键词或尝试输入住院号。</p>
          </div>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.search-panel {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.search-form {
  display: flex;
  flex-direction: column;
}

.search-control {
  position: relative;
  display: flex;
  align-items: center;
  padding: 5px;
  border: 1px solid #cddbd4;
  border-radius: 15px;
  background: #fff;
  transition:
    border-color 160ms ease,
    box-shadow 160ms ease;
}

.search-control:focus-within {
  border-color: rgba(12, 111, 95, 0.7);
  box-shadow: 0 0 0 4px rgba(12, 111, 95, 0.1);
}

.search-control.has-error {
  border-color: #c96255;
  box-shadow: 0 0 0 4px rgba(201, 98, 85, 0.09);
}

.control-icon {
  position: absolute;
  left: 19px;
  color: #769089;
  pointer-events: none;
}

.search-control input {
  width: 100%;
  min-width: 0;
  height: 48px;
  padding: 0 16px 0 50px;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: 15px;
}

.search-control input::placeholder {
  color: #91a29c;
}

.search-submit {
  flex: 0 0 auto;
  min-height: 46px;
  margin: -1px;
  padding: 0 20px;
}

.search-feedback:empty {
  display: none;
}

.search-feedback {
  padding-top: 1px;
}

.patient-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 16px;
}

.results-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 13px;
}

.results-bar p {
  margin: 0;
  color: var(--muted-strong);
  font-size: 13px;
}

.results-bar strong {
  color: var(--ink);
  font-weight: 700;
}

.result-count {
  display: inline-block;
  margin-left: 8px;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--brand-wash);
  color: var(--brand-strong);
  font-size: 11.5px;
  font-weight: 650;
}

.results-tip {
  color: var(--muted);
  font-size: 11.5px;
}

.patient-skeletons {
  display: grid;
  grid-template-columns: 1fr;
  gap: 16px;
}

.patient-skeleton {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 22px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: var(--paper);
}

.skeleton-row {
  display: flex;
  align-items: center;
  gap: 13px;
}

.skeleton-stack {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.skeleton {
  display: block;
  border-radius: 8px;
  background: linear-gradient(90deg, #edf1ed 25%, #f7f8f4 45%, #edf1ed 65%);
  background-size: 240% 100%;
  animation: shimmer 1.4s ease infinite;
}

.skeleton-avatar {
  width: 46px;
  height: 46px;
  border-radius: 15px;
}

.skeleton-line {
  width: 100%;
  height: 12px;
}

.skeleton-line.is-short {
  width: 38%;
  height: 16px;
}

.skeleton-line.is-tiny {
  width: 62%;
  height: 10px;
}

.skeleton-block {
  width: 100%;
  height: 92px;
  border-radius: 13px;
}

@keyframes shimmer {
  to {
    background-position: -240% 0;
  }
}

@media (max-width: 600px) {
  .search-control {
    display: grid;
    grid-template-columns: 1fr;
    gap: 10px;
    padding: 0;
    border-color: transparent;
    background: transparent;
    box-shadow: none;
  }

  .search-control:focus-within,
  .search-control.has-error {
    border-color: transparent;
    box-shadow: none;
  }

  .search-control .control-icon {
    display: none;
  }

  .search-control input {
    height: 46px;
    padding: 0 14px;
    border: 1px solid #cddbd4;
    border-radius: 13px;
    background: #fff;
  }

  .search-control input:focus {
    border-color: rgba(12, 111, 95, 0.7);
    box-shadow: 0 0 0 4px rgba(12, 111, 95, 0.1);
  }

  .search-control.has-error input {
    border-color: #c96255;
    box-shadow: 0 0 0 4px rgba(201, 98, 85, 0.09);
  }

  .search-submit {
    width: 100%;
    margin: 0;
    min-height: 46px;
  }

  .results-bar {
    align-items: flex-start;
    flex-direction: column;
    gap: 4px;
  }
}
</style>

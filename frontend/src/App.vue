<script setup lang="ts">
import {
  CircleAlert,
  CircleCheck,
  Info,
  Search,
  Sparkles,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

import { checkHealth, getDoctorNotifications, getDoctors } from './api/client'
import AppHeader from './components/AppHeader.vue'
import ConsultationPanel from './components/ConsultationPanel.vue'
import DiagnosisRecords from './components/DiagnosisRecords.vue'
import DoctorBar from './components/DoctorBar.vue'
import EhrIntentModal from './components/EhrIntentModal.vue'
import NotificationCenterModal from './components/NotificationCenterModal.vue'
import PatientSearch from './components/PatientSearch.vue'
import { formatPatientLabel } from './utils/format'
import type {
  ApiStatus,
  ConfirmDiagnosisResponse,
  DoctorProfile,
  Patient,
  ReviewIntent,
  ToastTone,
} from './types'

type Tab = 'patients' | 'consult'
const DOCTOR_STORAGE_KEY = 'medical-harness.currentDoctorId'

interface ToastState {
  id: number
  message: string
  tone: ToastTone
}

const activeTab = ref<Tab>('patients')
const selectedPatient = ref<Patient | null>(null)
const pendingPatient = ref<Patient | null>(null)
const intentModalOpen = ref(false)
const reviewIntent = ref<ReviewIntent>('review')
const apiStatus = ref<ApiStatus>('checking')
const doctors = ref<DoctorProfile[]>([])
const doctorsLoading = ref(true)
const selectedDoctorId = ref('')
const selectedDoctor = computed(
  () => doctors.value.find((doctor) => doctor.id === selectedDoctorId.value) ?? null,
)
const unreadCount = ref(0)
const inboxTotalCount = ref(0)
const inboxOpen = ref(false)
const recordsRef = ref<{ loadByKeyword: (value: string) => Promise<void> } | null>(null)
const toast = ref<ToastState | null>(null)
const consultationKey = computed(
  () =>
    `${selectedDoctorId.value}:${selectedPatient.value?.patient_id ?? 'none'}:${reviewIntent.value}`,
)

let toastTimer: number | undefined
let toastSequence = 0

function showToast(message: string, tone: ToastTone = 'success') {
  toastSequence += 1
  toast.value = { id: toastSequence, message, tone }
  window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => {
    toast.value = null
  }, 4200)
}

function focusDoctorSelect() {
  void nextTick(() => document.getElementById('doctor-select')?.focus())
}

function requestPatientTask(patient: Patient) {
  if (!selectedDoctor.value) {
    showToast('请先选择当前医生，再选择患者发起审核任务。', 'info')
    focusDoctorSelect()
    return
  }
  pendingPatient.value = patient
  intentModalOpen.value = true
}

function handleIntentConfirm(intent: ReviewIntent) {
  if (!pendingPatient.value) return
  selectedPatient.value = pendingPatient.value
  reviewIntent.value = intent
  pendingPatient.value = null
  intentModalOpen.value = false
  activeTab.value = 'consult'
}

function handleIntentClose() {
  intentModalOpen.value = false
  pendingPatient.value = null
}

function handleNeedDoctor() {
  showToast('请先在页面顶部选择当前医生，再发起审核任务。', 'info')
  focusDoctorSelect()
}

function changeDoctor(value: string) {
  if (value === selectedDoctorId.value) return
  selectedDoctorId.value = value
  selectedPatient.value = null
  pendingPatient.value = null
  intentModalOpen.value = false
  inboxOpen.value = false
  unreadCount.value = 0
  inboxTotalCount.value = 0
  activeTab.value = 'patients'
  if (value) {
    localStorage.setItem(DOCTOR_STORAGE_KEY, value)
    void refreshUnread(value)
  } else {
    localStorage.removeItem(DOCTOR_STORAGE_KEY)
  }
}

async function refreshUnread(doctorId: string) {
  if (!doctorId) {
    unreadCount.value = 0
    inboxTotalCount.value = 0
    return
  }
  try {
    const result = await getDoctorNotifications(doctorId)
    if (doctorId === selectedDoctorId.value) {
      unreadCount.value = result.unread_count
      inboxTotalCount.value = result.total_count
    }
  } catch {
    // A notification count is non-critical; keep the last known value.
  }
}

function openInbox() {
  if (!selectedDoctor.value) {
    showToast('请先选择当前医生，再查看站内消息。', 'info')
    focusDoctorSelect()
    return
  }
  inboxOpen.value = true
}

function handleInboxChanged() {
  void refreshUnread(selectedDoctorId.value)
}

function handleSaved(response: ConfirmDiagnosisResponse) {
  const patientId = response.patient_id || selectedPatient.value?.patient_id || ''
  const patientLabel = formatPatientLabel(response.patient ?? selectedPatient.value) || patientId
  const hasDeliveryIssue = (response.notifications ?? []).some(
    (item) => item.requested && item.status !== 'sent',
  )
  showToast(
    hasDeliveryIssue
      ? patientLabel
        ? `已为 ${patientLabel} 写入病历；部分通知未送达，请查看任务结果`
        : '审核信息已写入病历；部分通知未送达，请查看任务结果'
      : patientLabel
        ? `已为 ${patientLabel} 写入 1 条诊断记录，审核任务已完成`
        : '诊断建议已确认并写入病历，审核任务已完成',
    hasDeliveryIssue ? 'info' : 'success',
  )
  if (patientId) void recordsRef.value?.loadByKeyword(patientId)
  void refreshUnread(selectedDoctorId.value)
}

async function refreshHealth() {
  try {
    const result = await checkHealth()
    apiStatus.value = result.status === 'ok' ? 'online' : 'offline'
  } catch {
    apiStatus.value = 'offline'
  }
}

async function loadDoctors() {
  doctorsLoading.value = true
  try {
    const result = await getDoctors()
    doctors.value = result.doctors
    const saved = localStorage.getItem(DOCTOR_STORAGE_KEY) || ''
    if (saved && result.doctors.some((doctor) => doctor.id === saved)) {
      selectedDoctorId.value = saved
      void refreshUnread(saved)
    }
  } catch {
    showToast('医生目录加载失败，请确认服务已启动后刷新页面。', 'error')
  } finally {
    doctorsLoading.value = false
  }
}

onMounted(() => {
  void refreshHealth()
  void loadDoctors()
})

onBeforeUnmount(() => {
  window.clearTimeout(toastTimer)
})
</script>

<template>
  <div class="app-shell">
    <AppHeader :api-status="apiStatus" @home="activeTab = 'patients'" />

    <main class="page-shell">
      <DoctorBar
        :doctors="doctors"
        :doctor-id="selectedDoctorId"
        :unread-count="unreadCount"
        :total-count="inboxTotalCount"
        :loading="doctorsLoading"
        @update:doctor-id="changeDoctor"
        @open-inbox="openInbox"
      />

      <section class="hero" aria-labelledby="hero-title">
        <div class="hero-copy">
          <span class="hero-kicker"><span aria-hidden="true"></span> CLINICAL DECISION WORKSPACE</span>
          <h1 id="hero-title">让每一次临床判断，<br /><span>都有据可循。</span></h1>
          <p>
            从患者档案到指南依据，再到由医生审核的诊断草案，把时间留给更重要的临床思考。
          </p>
        </div>

        <ol class="hero-flow" aria-label="临床辅助流程">
          <li>
            <span class="flow-index">01</span>
            <div>
              <strong>检索档案</strong>
              <small>核对患者信息与过敏史</small>
            </div>
          </li>
          <li class="flow-arrow" aria-hidden="true"></li>
          <li>
            <span class="flow-index">02</span>
            <div>
              <strong>生成草案</strong>
              <small>结合指南逐段输出建议</small>
            </div>
          </li>
          <li class="flow-arrow" aria-hidden="true"></li>
          <li>
            <span class="flow-index is-accent">03</span>
            <div>
              <strong>医生确认</strong>
              <small>审核写入 · 按选择发送通知</small>
            </div>
          </li>
        </ol>
      </section>

      <nav class="workspace-tabs" role="tablist" aria-label="工作区">
        <button
          id="tab-patients"
          type="button"
          role="tab"
          class="workspace-tab"
          :class="{ 'is-active': activeTab === 'patients' }"
          :aria-selected="activeTab === 'patients'"
          aria-controls="panel-patients"
          @click="activeTab = 'patients'"
        >
          <Search :size="17" aria-hidden="true" />
          <span>患者检索</span>
          <span class="tab-index">01</span>
        </button>
        <button
          id="tab-consult"
          type="button"
          role="tab"
          class="workspace-tab"
          :class="{ 'is-active': activeTab === 'consult' }"
          :aria-selected="activeTab === 'consult'"
          aria-controls="panel-consult"
          @click="activeTab = 'consult'"
        >
          <Sparkles :size="17" aria-hidden="true" />
          <span>AI 问诊与诊断建议</span>
          <span v-if="selectedPatient" class="tab-patient">
            {{ selectedPatient.name }}
          </span>
          <span class="tab-index">02</span>
        </button>
      </nav>

      <div
        v-show="activeTab === 'patients'"
        id="panel-patients"
        class="workspace-panel patients-workspace"
        role="tabpanel"
        aria-labelledby="tab-patients"
      >
        <PatientSearch @select-patient="requestPatientTask" />
        <DiagnosisRecords ref="recordsRef" />
      </div>

      <div
        v-show="activeTab === 'consult'"
        id="panel-consult"
        class="workspace-panel"
        role="tabpanel"
        aria-labelledby="tab-consult"
      >
        <ConsultationPanel
          :key="consultationKey"
          :patient="selectedPatient"
          :doctor="selectedDoctor"
          :review-intent="reviewIntent"
          @saved="handleSaved"
          @browse-patients="activeTab = 'patients'"
          @need-doctor="handleNeedDoctor"
          @open-inbox="openInbox"
        />
      </div>
    </main>

    <footer class="app-footer">
      <div>
        <span>临床智助 · 医疗智能知识库</span>
        <span class="footer-dot" aria-hidden="true"></span>
        <span>仅供医疗专业人员辅助参考</span>
      </div>
    </footer>

    <EhrIntentModal
      :open="intentModalOpen"
      :patient="pendingPatient"
      :doctor="selectedDoctor"
      @close="handleIntentClose"
      @confirm="handleIntentConfirm"
    />

    <NotificationCenterModal
      :open="inboxOpen"
      :doctor="selectedDoctor"
      @close="inboxOpen = false"
      @changed="handleInboxChanged"
    />

    <Transition name="toast">
      <div
        v-if="toast"
        :key="toast.id"
        class="app-toast"
        :class="`is-${toast.tone}`"
        role="status"
        aria-live="polite"
      >
        <CircleCheck v-if="toast.tone === 'success'" :size="18" aria-hidden="true" />
        <CircleAlert v-else-if="toast.tone === 'error'" :size="18" aria-hidden="true" />
        <Info v-else :size="18" aria-hidden="true" />
        <span>{{ toast.message }}</span>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.app-shell {
  position: relative;
  min-height: 100vh;
  overflow-x: clip;
}

.app-shell::before {
  content: '';
  position: absolute;
  z-index: -1;
  top: 60px;
  right: -160px;
  width: 520px;
  height: 520px;
  border: 1px solid rgba(15, 111, 95, 0.08);
  border-radius: 50%;
  box-shadow:
    0 0 0 56px rgba(15, 111, 95, 0.025),
    0 0 0 112px rgba(15, 111, 95, 0.018);
  pointer-events: none;
}

.page-shell {
  width: min(1180px, calc(100% - 40px));
  margin: 0 auto;
  padding: 26px 0 44px;
}

.hero {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 38px;
  padding: 3px 4px 34px;
}

.hero-copy {
  min-width: 0;
  flex: 1;
}

.hero-kicker {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--brand);
  font-size: 9.5px;
  font-weight: 750;
  letter-spacing: 0.2em;
}

.hero-kicker > span {
  width: 19px;
  height: 1px;
  background: var(--accent);
}

.hero h1 {
  margin: 12px 0 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: clamp(30px, 3.6vw, 43px);
  font-weight: 750;
  line-height: 1.3;
  letter-spacing: 0.015em;
  text-wrap: balance;
}

.hero h1 span {
  position: relative;
  display: block;
  width: fit-content;
  color: var(--brand);
}

.hero h1 span::after {
  content: '';
  position: absolute;
  right: 2px;
  bottom: 2px;
  left: 2px;
  z-index: -1;
  height: 8px;
  border-radius: 5px;
  background: linear-gradient(90deg, rgba(226, 164, 111, 0.3), rgba(226, 164, 111, 0.08));
}

.hero-copy > p {
  max-width: 590px;
  margin: 13px 0 0;
  color: var(--muted-strong);
  font-size: 13.5px;
  line-height: 1.8;
}

.hero-flow {
  display: flex;
  align-items: center;
  flex: 0 0 auto;
  gap: 7px;
  margin: 0;
  padding: 12px 14px;
  border: 1px solid rgba(21, 63, 55, 0.09);
  border-radius: 17px;
  background: rgba(255, 255, 251, 0.62);
  box-shadow: 0 12px 30px rgba(25, 60, 52, 0.04);
  list-style: none;
  backdrop-filter: blur(8px);
}

.hero-flow li:not(.flow-arrow) {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 2px;
}

.flow-index {
  width: 29px;
  height: 29px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: var(--brand-wash);
  color: var(--brand-strong);
  font-family: var(--font-serif);
  font-size: 10.5px;
  font-weight: 750;
}

.flow-index.is-accent {
  background: #fbefe4;
  color: #a65632;
}

.hero-flow li > div {
  display: flex;
  flex-direction: column;
  gap: 1px;
  white-space: nowrap;
}

.hero-flow strong {
  color: var(--ink-soft);
  font-size: 11.5px;
  font-weight: 750;
}

.hero-flow small {
  color: var(--muted);
  font-size: 9.5px;
}

.flow-arrow {
  width: 17px;
  height: 1px;
  background: repeating-linear-gradient(90deg, #b9c9c2 0 3px, transparent 3px 6px);
}

.workspace-tabs {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  margin-bottom: 22px;
  padding: 5px;
  border: 1px solid rgba(24, 68, 59, 0.09);
  border-radius: 15px;
  background: rgba(255, 255, 251, 0.7);
  box-shadow: 0 6px 20px rgba(23, 55, 47, 0.045);
}

.workspace-tab {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 0 15px;
  border: 0;
  border-radius: 11px;
  background: transparent;
  color: var(--muted-strong);
  font: inherit;
  font-size: 13px;
  font-weight: 650;
  cursor: pointer;
  white-space: nowrap;
  transition:
    background 160ms ease,
    color 160ms ease,
    box-shadow 160ms ease;
}

.workspace-tab:hover:not(.is-active) {
  background: rgba(227, 240, 234, 0.58);
  color: var(--ink);
}

.workspace-tab.is-active {
  background: #fffefb;
  color: var(--brand-strong);
  box-shadow:
    0 1px 2px rgba(15, 57, 49, 0.06),
    0 5px 14px rgba(15, 57, 49, 0.08);
}

.workspace-tab.is-active :deep(svg) {
  color: var(--brand);
}

.tab-index {
  margin-left: 2px;
  color: #9cacA6;
  font-family: var(--font-serif);
  font-size: 10px;
  font-weight: 700;
}

.workspace-tab.is-active .tab-index {
  color: var(--accent-strong);
}

.tab-patient {
  max-width: 92px;
  overflow: hidden;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--brand-wash);
  color: var(--brand-strong);
  font-size: 10.5px;
  font-weight: 650;
  text-overflow: ellipsis;
}

.workspace-panel {
  animation: panel-in 220ms ease both;
}

.patients-workspace {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.app-footer {
  padding: 0 20px 30px;
  color: var(--muted);
  font-size: 10.5px;
  letter-spacing: 0.02em;
  text-align: center;
}

.app-footer > div {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
}

.footer-dot {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: #a4b4ae;
}

.app-toast {
  position: fixed;
  z-index: 1100;
  bottom: 28px;
  left: 50%;
  display: flex;
  align-items: center;
  gap: 9px;
  max-width: min(92vw, 520px);
  padding: 12px 17px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 13px;
  background: #163b34;
  color: #f8fbf5;
  box-shadow: 0 16px 38px rgba(10, 40, 34, 0.28);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.5;
  transform: translateX(-50%);
}

.app-toast :deep(svg) {
  flex: 0 0 auto;
  color: #8bd5bd;
}

.app-toast.is-error :deep(svg) {
  color: #f0b5a8;
}

.toast-enter-active,
.toast-leave-active {
  transition:
    opacity 180ms ease,
    transform 180ms ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translate(-50%, 10px);
}

@keyframes panel-in {
  from {
    opacity: 0;
    transform: translateY(5px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (max-width: 1040px) {
  .hero {
    align-items: flex-start;
    flex-direction: column;
    gap: 22px;
  }

  .hero-flow {
    align-self: stretch;
    justify-content: space-between;
  }
}

@media (max-width: 720px) {
  .page-shell {
    width: min(100% - 28px, 1180px);
    padding: 18px 0 34px;
  }

  .hero {
    padding-bottom: 25px;
  }

  .hero-copy > p {
    font-size: 12.5px;
  }

  .hero-flow {
    align-items: stretch;
    flex-direction: column;
    gap: 5px;
    width: 100%;
    padding: 10px 13px;
    background: rgba(255, 255, 251, 0.76);
  }

  .hero-flow li:not(.flow-arrow) {
    padding: 5px 2px;
  }

  .flow-arrow {
    display: none;
  }

  .workspace-tabs {
    display: flex;
    width: 100%;
    margin-bottom: 16px;
  }

  .workspace-tab {
    flex: 1;
    justify-content: center;
    padding: 0 9px;
    font-size: 12px;
  }

  .tab-index {
    display: none;
  }

  .tab-patient {
    max-width: 52px;
  }
}

@media (max-width: 430px) {
  .workspace-tab {
    font-size: 11.5px;
    gap: 5px;
  }

  .workspace-tab :deep(svg) {
    width: 15px;
    height: 15px;
  }

  .tab-patient {
    display: none;
  }
}
</style>

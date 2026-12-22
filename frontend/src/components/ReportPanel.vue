<script setup lang="ts">
import {
  Check,
  CircleAlert,
  CircleCheck,
  ClipboardCheck,
  Copy,
  LoaderCircle,
  NotebookPen,
  RotateCcw,
  ShieldCheck,
  Square,
  Stethoscope,
  TriangleAlert,
  Workflow,
} from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

import type {
  BoundaryNotice,
  Evaluation,
  EvidenceAssessment,
  ReportState,
  ReviewIntent,
  ToolStep,
  WorkflowStep,
} from '../types'
import { renderMarkdown } from '../utils/markdown'
import EvaluationCard from './EvaluationCard.vue'
import SafetyBoundaryCard from './SafetyBoundaryCard.vue'

const props = withDefaults(
  defineProps<{
    answer: string
    state: ReportState
    statusMessage?: string
    tools?: ToolStep[]
    evaluation?: Evaluation | null
    errorMessage?: string
    cancelNotice?: string
    canConfirm?: boolean
    workflowSteps?: WorkflowStep[]
    boundary?: BoundaryNotice | null
    reviewIntent?: ReviewIntent
    patientLabel?: string
    evidence?: EvidenceAssessment | null
  }>(),
  {
    statusMessage: '',
    tools: () => [],
    evaluation: null,
    errorMessage: '',
    cancelNotice: '',
    canConfirm: false,
    workflowSteps: () => [],
    boundary: null,
    reviewIntent: 'review',
    patientLabel: '',
    evidence: null,
  },
)

const emit = defineEmits<{
  stop: []
  retry: []
  confirm: []
}>()

const bodyRef = ref<HTMLElement | null>(null)
const copied = ref(false)
let copyTimer: number | undefined
let stickToBottom = true

const isStreaming = computed(() => props.state === 'streaming')
const renderedAnswer = computed(() => renderMarkdown(props.answer))
const showResult = computed(
  () =>
    Boolean(props.boundary && props.state === 'completed') ||
    Boolean(props.answer && props.evaluation && !props.evaluation.blocked && !isStreaming.value) ||
    Boolean(props.canConfirm && props.state === 'completed') ||
    Boolean(
      props.state === 'completed' &&
        props.answer &&
        props.evaluation &&
        !props.evaluation.blocked &&
        props.reviewIntent === 'draft',
    ),
)
const displayTools = computed<ToolStep[]>(() => {
  const groups = new Map<string, ToolStep[]>()
  for (const tool of props.tools) {
    const group = groups.get(tool.name) ?? []
    group.push(tool)
    groups.set(tool.name, group)
  }
  return Array.from(groups.entries()).map(([name, steps]) => {
    const active = steps.some((step) => step.state === 'active')
    const preferred =
      steps.find((step) => step.status === 'success') ??
      steps.find((step) => step.status === 'error') ??
      steps.find((step) => step.status === 'not_found') ??
      steps[steps.length - 1]
    return {
      name,
      label: steps[0]?.label || name,
      state: active ? 'active' : 'done',
      status: active ? 'active' : preferred?.status,
      summary: active ? '正在检索…' : preferred?.summary || '已完成',
    }
  })
})
const blockedIssues = computed<string[]>(() => {
  const boundary = props.boundary
  if (!boundary) return []
  if (boundary.code === 'insufficient_evidence') {
    return props.evidence?.issues?.length ? props.evidence.issues : [boundary.message]
  }
  if (boundary.code === 'evaluation_failed') {
    return props.evaluation?.issues?.length ? props.evaluation.issues : [boundary.message]
  }
  return [boundary.message]
})

function workflowLabel(step: WorkflowStep): string {
  if (step.status !== 'skipped') return step.label
  if (step.key === 'human_review') return '未进入病历审核'
  if (step.key === 'ehr_write') return '未写入电子病历'
  if (step.key === 'notify') return '未发送通知'
  return step.label
}

const stateMeta = computed(() => {
  if (props.state === 'completed' && props.boundary) {
    return {
      label: props.boundary.code === 'evaluation_failed' ? '评估未通过 · 已阻断' : '安全边界已阻断',
      className: 'is-blocked',
    }
  }
  const states: Record<ReportState, { label: string; className: string }> = {
    idle: { label: '等待问诊', className: 'is-idle' },
    streaming: { label: '流式生成中', className: 'is-live' },
    completed: { label: '草案已生成', className: 'is-done' },
    cancelled: { label: '已停止生成', className: 'is-stopped' },
    error: { label: '生成中断', className: 'is-error' },
  }
  return states[props.state]
})

function onScroll() {
  const element = bodyRef.value
  if (!element) return
  stickToBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 96
}

function scrollToBottom() {
  const element = bodyRef.value
  if (element) element.scrollTop = element.scrollHeight
}

watch(
  () => props.answer,
  async () => {
    if (!isStreaming.value) return
    await nextTick()
    if (stickToBottom) scrollToBottom()
  },
  { flush: 'post' },
)

watch(
  () => props.state,
  async (state) => {
    if (state !== 'streaming') return
    stickToBottom = true
    await nextTick()
    scrollToBottom()
  },
)

function fallbackCopy(text: string): boolean {
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.select()
  let succeeded = false
  try {
    succeeded = document.execCommand('copy')
  } catch {
    succeeded = false
  }
  document.body.removeChild(textarea)
  return succeeded
}

async function copyAnswer() {
  let succeeded = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(props.answer)
      succeeded = true
    }
  } catch {
    succeeded = false
  }
  if (!succeeded) succeeded = fallbackCopy(props.answer)
  if (!succeeded) return
  copied.value = true
  window.clearTimeout(copyTimer)
  copyTimer = window.setTimeout(() => {
    copied.value = false
  }, 1800)
}

onBeforeUnmount(() => window.clearTimeout(copyTimer))
</script>

<template>
  <section class="report-card" aria-labelledby="report-title">
    <header class="report-header">
      <div class="report-heading">
        <div>
          <span class="eyebrow">CLINICAL DRAFT</span>
          <h2 id="report-title">临床建议草案</h2>
        </div>
        <span class="report-state" :class="stateMeta.className" role="status">
          <span class="state-dot" aria-hidden="true"></span>
          {{ stateMeta.label }}
        </span>
      </div>
      <div class="report-actions">
        <button
          v-if="answer && !isStreaming"
          type="button"
          class="btn btn-ghost btn-small"
          :aria-label="copied ? '已复制草案全文' : '复制草案全文'"
          @click="copyAnswer"
        >
          <Check v-if="copied" :size="15" aria-hidden="true" />
          <Copy v-else :size="15" aria-hidden="true" />
          <span>{{ copied ? '已复制' : '复制全文' }}</span>
        </button>
        <button
          v-if="isStreaming"
          type="button"
          class="btn btn-outline btn-small stop-button"
          @click="emit('stop')"
        >
          <Square :size="13" fill="currentColor" aria-hidden="true" />
          停止生成
        </button>
      </div>
    </header>

    <div ref="bodyRef" class="report-body" @scroll="onScroll">
      <div v-if="state === 'idle'" class="report-idle">
        <div class="idle-illustration" aria-hidden="true">
          <span class="idle-orbit"></span>
          <span class="idle-icon"><NotebookPen :size="31" :stroke-width="1.7" /></span>
          <span class="idle-plus plus-one"></span>
          <span class="idle-plus plus-two"></span>
        </div>
        <span class="eyebrow">READY WHEN YOU ARE</span>
        <h3>一份有依据的诊断草案</h3>
        <p>小医会先检索患者档案与医学知识库，再逐段生成可供医生审核的临床建议。</p>
        <div class="capability-grid">
          <div>
            <span>01</span>
            <strong>患者档案</strong>
            <small>核对基础信息与过敏史</small>
          </div>
          <div>
            <span>02</span>
            <strong>指南依据</strong>
            <small>检索医学知识库内容</small>
          </div>
          <div>
            <span>03</span>
            <strong>人工确认</strong>
            <small>医生审核后才可写入</small>
          </div>
        </div>
      </div>

      <template v-else>
        <section v-if="workflowSteps.length > 0" class="workflow-panel" aria-label="任务编排进度">
          <div class="workflow-heading">
            <span class="workflow-heading-title">
              <Workflow :size="15" aria-hidden="true" />
              任务编排
            </span>
            <small>证据门禁 · 人工审核 · 通知闭环</small>
          </div>
          <ol class="workflow-list">
            <li
              v-for="(step, index) in workflowSteps"
              :key="step.key"
              class="workflow-step"
              :class="`is-${step.status}`"
            >
              <span class="workflow-node" aria-hidden="true">
                <LoaderCircle v-if="step.status === 'active'" class="spin" :size="12" />
                <CircleCheck v-else-if="step.status === 'done'" :size="12" />
                <CircleAlert
                  v-else-if="step.status === 'blocked' || step.status === 'warning'"
                  :size="12"
                />
                <span v-else>{{ index + 1 }}</span>
              </span>
              <span class="workflow-label">{{ workflowLabel(step) }}</span>
            </li>
          </ol>
        </section>

        <div v-if="displayTools.length > 0" class="tool-trace" aria-label="检索进度">
          <div
            v-for="tool in displayTools"
            :key="tool.name"
            class="tool-step"
            :class="{
              'is-active': tool.state === 'active',
              'is-error': tool.status === 'error' || tool.status === 'not_found',
            }"
          >
            <span class="tool-step-icon" aria-hidden="true">
              <LoaderCircle v-if="tool.state === 'active'" class="spin" :size="17" />
              <CircleAlert
                v-else-if="tool.status === 'error' || tool.status === 'not_found'"
                :size="17"
              />
              <CircleCheck v-else :size="17" />
            </span>
            <span class="tool-step-copy">
              <strong>{{ tool.label }}</strong>
              <small>{{ tool.state === 'active' ? '正在检索…' : tool.summary }}</small>
            </span>
          </div>
        </div>

        <section
          v-if="state === 'completed' && boundary"
          class="blocked-detail-panel"
          role="alert"
          aria-label="安全边界未通过项"
        >
          <div class="blocked-detail-head">
            <span class="blocked-detail-icon" aria-hidden="true"><CircleAlert :size="19" /></span>
            <div>
              <strong>以下核验未通过，已阻止写入病历</strong>
              <small>
                {{ boundary.code === 'insufficient_evidence' ? '证据与安全边界门禁' : '质量与安全评估' }}
              </small>
            </div>
          </div>
          <ul>
            <li v-for="issue in blockedIssues" :key="issue">
              <CircleAlert :size="14" aria-hidden="true" />
              <span>{{ issue }}</span>
            </li>
          </ul>
        </section>

        <div v-if="!answer && isStreaming" class="thinking-panel">
          <div class="thinking-orb" aria-hidden="true">
            <span class="orb-halo"></span>
            <span class="orb-core"><Stethoscope :size="29" :stroke-width="1.7" /></span>
          </div>
          <h3>{{ statusMessage || '正在准备临床知识库…' }}</h3>
          <p>正在检索临床依据，回答将在此处逐段呈现。</p>
          <div class="typing-bars" aria-hidden="true">
            <i></i><i></i><i></i>
          </div>
        </div>

        <template v-if="answer">
          <article class="report-content markdown-body" v-html="renderedAnswer"></article>
          <div v-if="isStreaming" class="stream-tail" role="status">
            <span class="stream-tail-dots" aria-hidden="true"><i></i><i></i><i></i></span>
            <span>{{ statusMessage || '正在逐段生成建议…' }}</span>
          </div>
        </template>

        <div v-if="state === 'error'" class="inline-alert is-error" role="alert">
          <CircleAlert :size="20" aria-hidden="true" />
          <div>
            <strong>本次生成未完成</strong>
            <p>{{ errorMessage || '服务暂时无法响应，请稍后重试。' }}</p>
          </div>
          <button type="button" class="btn btn-outline btn-small" @click="emit('retry')">
            <RotateCcw :size="14" aria-hidden="true" />
            重新生成
          </button>
        </div>

        <div v-if="cancelNotice && state === 'cancelled'" class="inline-alert is-warning" role="status">
          <TriangleAlert :size="19" aria-hidden="true" />
          <div>
            <strong>已停止生成</strong>
            <p>{{ cancelNotice }}</p>
          </div>
        </div>

      </template>
    </div>

    <div v-if="showResult" class="report-result">
      <SafetyBoundaryCard v-if="state === 'completed' && boundary" :boundary="boundary" />
      <EvaluationCard
        v-if="answer && evaluation && !evaluation.blocked && !isStreaming"
        :evaluation="evaluation"
      />
      <div v-if="canConfirm && state === 'completed'" class="report-cta">
        <div class="report-cta-copy">
          <span class="report-cta-icon" aria-hidden="true"><ClipboardCheck :size="20" /></span>
          <div>
            <strong>
              {{ patientLabel ? `已为 ${patientLabel} 生成审核稿，尚未写入病历` : '草案已生成，尚未写入病历' }}
            </strong>
            <p>请由医生核对患者身份、过敏禁忌与建议内容后再确认。</p>
          </div>
        </div>
        <button type="button" class="btn btn-primary" @click="emit('confirm')">
          审核并写入病历
        </button>
      </div>
      <div
        v-if="
          state === 'completed' &&
          answer &&
          evaluation &&
          !evaluation.blocked &&
          reviewIntent === 'draft' &&
          !canConfirm
        "
        class="draft-only-note"
        role="status"
      >
        <NotebookPen :size="17" aria-hidden="true" />
        <div>
          <strong>当前为“仅生成参考草案”模式</strong>
          <p>本次任务不会进入病历审核，也不会写入病历或发送审核通知。</p>
        </div>
      </div>
    </div>

    <footer class="report-footnote">
      <ShieldCheck :size="14" aria-hidden="true" />
      <span>AI 生成内容仅供临床辅助参考，不替代执业医师的独立判断。</span>
    </footer>
  </section>
</template>

<style scoped>
.report-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--paper);
  box-shadow: var(--shadow-md);
}

.report-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 20px 24px 18px;
  border-bottom: 1px solid var(--line-soft);
  background:
    radial-gradient(circle at 100% 0%, rgba(219, 235, 227, 0.75), transparent 45%),
    #fdfefb;
}

.report-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.report-heading h2 {
  margin: 2px 0 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 23px;
  font-weight: 750;
  letter-spacing: 0.02em;
}

.report-state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 27px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: rgba(255, 255, 252, 0.72);
  color: var(--muted-strong);
  font-size: 11.5px;
  font-weight: 650;
}

.state-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #9baaa4;
}

.report-state.is-live {
  border-color: rgba(17, 120, 101, 0.2);
  background: var(--brand-wash);
  color: var(--brand-strong);
}

.report-state.is-live .state-dot {
  background: #179178;
  box-shadow: 0 0 0 3px rgba(23, 145, 120, 0.13);
  animation: pulse-dot 1.25s ease-in-out infinite;
}

.report-state.is-done {
  border-color: rgba(37, 131, 105, 0.16);
  background: #eff7f3;
  color: #246c5c;
}

.report-state.is-done .state-dot {
  background: #2a9478;
}

.report-state.is-stopped {
  border-color: rgba(180, 132, 63, 0.2);
  background: #fbf4e8;
  color: #8d6428;
}

.report-state.is-stopped .state-dot {
  background: #c58c3e;
}

.report-state.is-error {
  border-color: rgba(190, 80, 65, 0.2);
  background: #fcf0ec;
  color: #a14736;
}

.report-state.is-error .state-dot {
  background: #bd5747;
}

.report-state.is-blocked {
  border-color: rgba(190, 71, 54, 0.28);
  background: #fcece7;
  color: #a03c2e;
  box-shadow: 0 4px 12px rgba(168, 66, 49, 0.08);
}

.report-state.is-blocked .state-dot {
  background: #c34837;
  box-shadow: 0 0 0 3px rgba(195, 72, 55, 0.13);
}

.report-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.report-body {
  display: flex;
  flex-direction: column;
  gap: 20px;
  flex: 1;
  min-height: 540px;
  max-height: min(78vh, 980px);
  padding: 24px;
  overflow-y: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-color: #c3d4cc transparent;
  background:
    linear-gradient(rgba(247, 249, 244, 0.52), rgba(247, 249, 244, 0.52)),
    radial-gradient(circle at 1px 1px, rgba(20, 66, 57, 0.07) 1px, transparent 0);
  background-size: auto, 19px 19px;
}

.report-idle {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  padding: 20px 14px 28px;
  text-align: center;
}

.idle-illustration {
  position: relative;
  width: 112px;
  height: 112px;
  display: grid;
  place-items: center;
  margin-bottom: 24px;
}

.idle-orbit {
  position: absolute;
  inset: 7px;
  border: 1px dashed rgba(15, 111, 95, 0.26);
  border-radius: 50%;
  animation: slow-turn 26s linear infinite;
}

.idle-orbit::before {
  content: '';
  position: absolute;
  top: 5px;
  right: 15px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 0 4px rgba(213, 132, 86, 0.13);
}

.idle-icon {
  width: 72px;
  height: 72px;
  display: grid;
  place-items: center;
  border: 1px solid rgba(13, 104, 90, 0.15);
  border-radius: 25px;
  background: linear-gradient(150deg, #edf6f1, #fbf8ef);
  color: var(--brand);
  box-shadow: 0 14px 28px rgba(13, 78, 66, 0.09);
}

.idle-plus {
  position: absolute;
  width: 12px;
  height: 12px;
  opacity: 0.5;
}

.idle-plus::before,
.idle-plus::after {
  content: '';
  position: absolute;
  top: 5px;
  left: 0;
  width: 12px;
  height: 2px;
  border-radius: 2px;
  background: var(--brand);
}

.idle-plus::after {
  transform: rotate(90deg);
}

.plus-one {
  top: 16px;
  left: 8px;
}

.plus-two {
  right: 6px;
  bottom: 13px;
  transform: scale(0.72);
}

.report-idle h3 {
  margin: 7px 0 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 23px;
  font-weight: 750;
  letter-spacing: 0.02em;
}

.report-idle > p {
  max-width: 450px;
  margin: 9px 0 0;
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.8;
}

.capability-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 9px;
  width: min(100%, 500px);
  margin-top: 25px;
}

.capability-grid > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 13px 9px;
  border: 1px solid var(--line-soft);
  border-radius: 13px;
  background: rgba(255, 255, 252, 0.78);
}

.capability-grid span {
  color: var(--accent-strong);
  font-family: var(--font-serif);
  font-size: 12px;
  font-weight: 700;
}

.capability-grid strong {
  color: var(--ink-soft);
  font-size: 12.5px;
  font-weight: 700;
}

.capability-grid small {
  color: var(--muted);
  font-size: 10.5px;
  line-height: 1.45;
}

.workflow-panel {
  padding: 12px 13px 13px;
  border: 1px solid rgba(27, 102, 86, 0.12);
  border-radius: 14px;
  background: rgba(255, 255, 252, 0.78);
  box-shadow: 0 5px 16px rgba(24, 68, 58, 0.035);
}

.workflow-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 9px;
}

.workflow-heading-title {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--ink);
  font-size: 11.5px;
  font-weight: 750;
}

.workflow-heading-title :deep(svg) {
  color: var(--brand);
}

.workflow-heading small {
  color: var(--muted);
  font-size: 9.5px;
}

.workflow-list {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.workflow-step {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 6px 7px;
  border: 1px solid transparent;
  border-radius: 9px;
  background: #f5f8f4;
  color: var(--muted);
  font-size: 10px;
  line-height: 1.4;
}

.workflow-node {
  width: 19px;
  height: 19px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border: 1px solid #d7e0da;
  border-radius: 50%;
  background: #fffefa;
  color: #899b94;
  font-family: var(--font-serif);
  font-size: 8.5px;
  font-weight: 700;
}

.workflow-label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.workflow-step.is-active {
  border-color: rgba(16, 119, 100, 0.19);
  background: #e7f4ee;
  color: var(--brand-strong);
  font-weight: 650;
}

.workflow-step.is-active .workflow-node {
  border-color: rgba(13, 107, 91, 0.2);
  color: var(--brand);
}

.workflow-step.is-done {
  background: #eef7f2;
  color: #2c6d5e;
}

.workflow-step.is-done .workflow-node {
  border-color: transparent;
  background: #2b9279;
  color: #fff;
}

.workflow-step.is-waiting {
  border-color: rgba(195, 137, 65, 0.24);
  background: #fcf4e5;
  color: #855f29;
  font-weight: 650;
}

.workflow-step.is-waiting .workflow-node {
  border-color: rgba(178, 126, 60, 0.28);
  background: #fff8ec;
  color: #98682b;
}

.workflow-step.is-warning {
  border-color: rgba(195, 137, 65, 0.23);
  background: #fcf4e5;
  color: #855f29;
}

.workflow-step.is-warning .workflow-node {
  border-color: transparent;
  background: #c48a43;
  color: #fff;
}

.workflow-step.is-blocked {
  border-color: rgba(190, 85, 66, 0.19);
  background: #fcf0ea;
  color: #9e4434;
  font-weight: 650;
}

.workflow-step.is-blocked .workflow-node {
  border-color: transparent;
  background: #be5948;
  color: #fff;
}

.workflow-step.is-skipped {
  background: #f4f5f1;
  color: #7f8d87;
}

.tool-trace {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.tool-step {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 154px;
  padding: 9px 11px;
  border: 1px solid rgba(36, 128, 105, 0.14);
  border-radius: 12px;
  background: rgba(240, 248, 244, 0.86);
}

.tool-step-icon {
  width: 27px;
  height: 27px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: #fff;
  color: #238068;
}

.tool-step-copy {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.tool-step-copy strong {
  color: var(--ink-soft);
  font-size: 12px;
  font-weight: 700;
}

.tool-step-copy small {
  color: var(--muted);
  font-size: 10.5px;
}

.tool-step.is-active {
  border-color: rgba(17, 120, 101, 0.28);
  background: #eaf6f1;
}

.tool-step.is-error {
  border-color: rgba(186, 82, 66, 0.22);
  background: #fcf0eb;
}

.tool-step.is-error .tool-step-icon {
  color: #b45242;
}

.blocked-detail-panel {
  padding: 13px 14px;
  border: 1px solid rgba(193, 77, 57, 0.28);
  border-radius: 14px;
  background:
    linear-gradient(105deg, rgba(253, 235, 229, 0.94), rgba(255, 249, 245, 0.9));
  box-shadow: 0 6px 16px rgba(159, 66, 49, 0.06);
  color: #943a2c;
}

.blocked-detail-head {
  display: flex;
  align-items: center;
  gap: 9px;
}

.blocked-detail-icon {
  width: 31px;
  height: 31px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 10px;
  background: #fff8f4;
  color: #ba4736;
  box-shadow: inset 0 0 0 1px rgba(183, 68, 49, 0.12);
}

.blocked-detail-head strong {
  display: block;
  color: #862f23;
  font-size: 12.5px;
  font-weight: 750;
  line-height: 1.5;
}

.blocked-detail-head small {
  display: block;
  color: #a95b4d;
  font-size: 9.5px;
  line-height: 1.5;
}

.blocked-detail-panel ul {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 10px 0 0;
  padding: 9px 11px 0;
  border-top: 1px dashed rgba(179, 74, 55, 0.24);
  list-style: none;
}

.blocked-detail-panel li {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  color: #a03527;
  font-size: 12px;
  font-weight: 650;
  line-height: 1.6;
}

.blocked-detail-panel li :deep(svg) {
  flex: 0 0 auto;
  margin-top: 3px;
  color: #c24736;
}

.thinking-panel {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  min-height: 330px;
  padding: 24px 16px;
  text-align: center;
}

.thinking-orb {
  position: relative;
  width: 92px;
  height: 92px;
  display: grid;
  place-items: center;
  margin-bottom: 22px;
}

.orb-halo {
  position: absolute;
  inset: 0;
  border: 1px solid rgba(17, 124, 103, 0.17);
  border-radius: 50%;
  animation: ripple 2.1s ease-out infinite;
}

.orb-halo::before {
  content: '';
  position: absolute;
  inset: 11px;
  border: 1px dashed rgba(17, 124, 103, 0.26);
  border-radius: 50%;
  animation: slow-turn 18s linear infinite;
}

.orb-core {
  width: 58px;
  height: 58px;
  display: grid;
  place-items: center;
  border-radius: 20px;
  background: linear-gradient(145deg, #107766, #0a574a);
  color: #f8f4e9;
  box-shadow: 0 12px 24px rgba(12, 93, 79, 0.22);
}

.thinking-panel h3 {
  margin: 0;
  color: var(--ink);
  font-family: var(--font-serif);
  font-size: 20px;
  font-weight: 750;
}

.thinking-panel p {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 13px;
}

.typing-bars {
  display: flex;
  align-items: center;
  gap: 4px;
  height: 18px;
  margin-top: 20px;
}

.typing-bars i {
  width: 4px;
  height: 8px;
  border-radius: 4px;
  background: var(--brand);
  animation: equalize 0.9s ease-in-out infinite;
}

.typing-bars i:nth-child(2) {
  animation-delay: 0.12s;
}

.typing-bars i:nth-child(3) {
  animation-delay: 0.24s;
}

.report-content {
  color: var(--ink-soft);
}

.report-result {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 24px 20px;
  border-top: 1px solid var(--line-soft);
  background: #fffefa;
}

.draft-only-note {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 12px 14px;
  border: 1px solid rgba(182, 128, 63, 0.2);
  border-radius: 13px;
  background: #fcf5e9;
  color: #805b29;
}

.draft-only-note :deep(svg) {
  flex: 0 0 auto;
  margin-top: 2px;
}

.draft-only-note strong {
  display: block;
  font-size: 12.5px;
  font-weight: 750;
}

.draft-only-note p {
  margin: 2px 0 0;
  font-size: 11px;
  line-height: 1.6;
}

.stream-tail {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 2px;
  color: var(--brand-strong);
  font-size: 12px;
  font-weight: 600;
}

.stream-tail-dots {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.stream-tail-dots i {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--brand);
  animation: bounce-dot 1.1s ease-in-out infinite;
}

.stream-tail-dots i:nth-child(2) {
  animation-delay: 0.15s;
}

.stream-tail-dots i:nth-child(3) {
  animation-delay: 0.3s;
}

.inline-alert {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 14px 15px;
  border: 1px solid transparent;
  border-radius: 14px;
  font-size: 12.5px;
  line-height: 1.6;
}

.inline-alert > :deep(svg) {
  flex: 0 0 auto;
  margin-top: 1px;
}

.inline-alert > div {
  flex: 1;
  min-width: 0;
}

.inline-alert strong {
  display: block;
  font-size: 13px;
  font-weight: 750;
}

.inline-alert p {
  margin: 2px 0 0;
  opacity: 0.9;
}

.inline-alert.is-error {
  border-color: rgba(194, 85, 68, 0.2);
  background: #fdf0eb;
  color: #9f4132;
}

.inline-alert.is-warning {
  border-color: rgba(184, 133, 58, 0.22);
  background: #fcf5e8;
  color: #865f26;
}

.inline-alert .btn {
  flex: 0 0 auto;
  align-self: center;
}

.report-cta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 17px 18px;
  border: 1px solid rgba(26, 113, 94, 0.17);
  border-radius: 16px;
  background:
    radial-gradient(circle at 0% 0%, rgba(227, 243, 235, 0.9), transparent 55%),
    rgba(252, 253, 249, 0.94);
}

.report-cta-copy {
  display: flex;
  align-items: center;
  gap: 11px;
}

.report-cta-icon {
  width: 37px;
  height: 37px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border-radius: 11px;
  background: #fff;
  color: var(--brand);
  box-shadow: 0 4px 12px rgba(12, 85, 72, 0.08);
}

.report-cta strong {
  display: block;
  color: var(--ink);
  font-size: 13.5px;
  font-weight: 750;
}

.report-cta p {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 11.5px;
  line-height: 1.5;
}

.report-footnote {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 11px 18px;
  border-top: 1px solid var(--line-soft);
  background: #f7f9f4;
  color: var(--muted);
  font-size: 11px;
  line-height: 1.5;
  text-align: center;
}

.report-footnote :deep(svg) {
  flex: 0 0 auto;
  color: var(--brand);
}

@keyframes slow-turn {
  to {
    transform: rotate(360deg);
  }
}

@keyframes pulse-dot {
  50% {
    box-shadow: 0 0 0 5px rgba(23, 145, 120, 0.06);
    opacity: 0.72;
  }
}

@keyframes ripple {
  0% {
    transform: scale(0.86);
    opacity: 0.85;
  }
  100% {
    transform: scale(1.2);
    opacity: 0;
  }
}

@keyframes equalize {
  0%,
  100% {
    height: 6px;
    opacity: 0.5;
  }
  50% {
    height: 15px;
    opacity: 1;
  }
}

@keyframes bounce-dot {
  0%,
  80%,
  100% {
    transform: translateY(0);
    opacity: 0.45;
  }
  40% {
    transform: translateY(-3px);
    opacity: 1;
  }
}

@media (max-width: 1024px) {
  .report-body {
    max-height: none;
    min-height: 440px;
  }
}

@media (max-width: 640px) {
  .report-header {
    padding: 18px;
  }

  .workflow-list {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .workflow-heading {
    align-items: flex-start;
    flex-direction: column;
    gap: 2px;
  }

  .report-body {
    min-height: 390px;
    padding: 18px;
  }

  .report-result {
    padding: 16px 18px 18px;
  }

  .capability-grid {
    grid-template-columns: 1fr;
    max-width: 290px;
  }

  .capability-grid > div {
    align-items: center;
    text-align: center;
  }

  .report-cta {
    align-items: stretch;
    flex-direction: column;
  }

  .report-cta .btn {
    justify-content: center;
  }

  .inline-alert {
    flex-wrap: wrap;
  }

  .inline-alert .btn {
    width: 100%;
    justify-content: center;
  }
}
</style>

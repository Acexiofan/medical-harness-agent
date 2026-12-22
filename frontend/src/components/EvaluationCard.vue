<script setup lang="ts">
import {
  ChevronDown,
  ChevronUp,
  CircleAlert,
  CircleCheck,
  Info,
  ShieldAlert,
  ShieldCheck,
} from '@lucide/vue'
import { computed, ref } from 'vue'

import type { CredibilityDimension, Evaluation } from '../types'

const props = defineProps<{
  evaluation: Evaluation
}>()

const detailsOpen = ref(false)

const scoring = computed(() => props.evaluation.scoring ?? null)
const isScored = computed(() => Boolean(scoring.value) && scoring.value?.kind !== 'not_scored')
const maxPoints = computed(() =>
  isScored.value ? scoring.value?.max_points ?? 100 : 100,
)
const points = computed(() => {
  if (isScored.value && scoring.value) return Math.max(0, scoring.value.points)
  return Math.max(0, Math.min(100, Math.round(props.evaluation.score * 100)))
})
const scoreAngle = computed(() => {
  const ratio = maxPoints.value > 0 ? Math.min(1, points.value / maxPoints.value) : 0
  return `${ratio * 360}deg`
})
const grade = computed(() => {
  if (scoring.value?.grade) return scoring.value.grade
  return props.evaluation.pass ? 'A' : '—'
})
const gradeLabel = computed(() => {
  if (scoring.value?.grade_label) return scoring.value.grade_label
  return props.evaluation.pass ? '高可信' : '需修订'
})
const headline = computed(() => {
  if (scoring.value?.headline) return scoring.value.headline
  return props.evaluation.pass
    ? '确定性规则校验通过，可进入人工复核'
    : '确定性规则校验未通过，请先修订草案'
})
const disclaimer = computed(() => {
  return (
    scoring.value?.disclaimer ??
    '可信度评分只反映本次草案对确定性质量与安全规则的符合程度，不代表诊断结论的正确率，也不替代医生的独立判断。'
  )
})
const dimensions = computed<CredibilityDimension[]>(() => {
  if (scoring.value?.dimensions?.length) return scoring.value.dimensions
  return (props.evaluation.checks ?? []).map((check) => ({
    key: check.key,
    label: check.label,
    weight: check.weight ?? 0,
    earned: check.earned ?? 0,
    passed: check.passed,
    critical: Boolean(check.critical),
    detail: check.detail,
  }))
})
const dimensionsWithWeight = computed(() => dimensions.value.some((item) => item.weight > 0))
const deductions = computed(() => scoring.value?.deductions ?? [])
const vetoReasons = computed(() => scoring.value?.veto_reasons ?? [])
const passedCount = computed(() => dimensions.value.filter((item) => item.passed).length)
const breakdownSummary = computed(() => {
  if (scoring.value?.veto) {
    return `规则本身通过 ${passedCount.value} / ${dimensions.value.length} 项 · 关键安全项一票否决，记 0 分`
  }
  return `通过 ${passedCount.value} / ${dimensions.value.length} 项规则 · 满分 ${maxPoints.value} 分`
})
const SHORT_DIMENSION_LABELS: Record<string, string> = {
  patient_identity: '患者身份',
  document_structure: '病历结构',
  source_traceability: '来源追溯',
  allergy_safety: '过敏禁忌',
  write_boundary: '写入边界',
}

function shortLabel(item: CredibilityDimension): string {
  return SHORT_DIMENSION_LABELS[item.key] ?? item.label
}

const vitalLabel = computed(() => {
  if (props.evaluation.pass) return '可进入人工复核'
  if (scoring.value?.veto) return '关键安全项否决 · 已阻断'
  return '暂不可进入审核 · 请修订'
})
</script>

<template>
  <section
    class="evaluation-card"
    :class="evaluation.pass ? 'is-pass' : 'is-fail'"
    aria-label="可信度评估"
  >
    <div class="evaluation-top">
      <div
        class="score-ring"
        :class="{ 'is-veto': scoring?.veto }"
        :style="{ '--score-angle': scoreAngle }"
        role="img"
        :aria-label="`可信度评分 ${points} / ${maxPoints} 分，${grade} 级 ${gradeLabel}`"
      >
        <div class="score-ring-inner">
          <strong>{{ points }}</strong>
          <span>/ {{ maxPoints }}</span>
        </div>
      </div>

      <div class="evaluation-copy">
        <div class="evaluation-title-row">
          <span class="evaluation-icon" aria-hidden="true">
            <ShieldCheck v-if="evaluation.pass" :size="19" />
            <ShieldAlert v-else :size="19" />
          </span>
          <h3>{{ evaluation.pass ? '可信度评估 · 通过' : '可信度评估 · 未通过' }}</h3>
          <span class="grade-badge" :class="`is-grade-${grade === '—' ? 'na' : grade.toLowerCase()}`">
            {{ grade === '—' ? gradeLabel : `${grade} 级 · ${gradeLabel}` }}
          </span>
          <span class="evaluation-badge">{{ vitalLabel }}</span>
        </div>
        <p class="evaluation-headline">{{ headline }}</p>
        <p class="evaluation-disclaimer">
          <Info :size="13" aria-hidden="true" />
          <span>{{ disclaimer }}</span>
        </p>

        <ul v-if="evaluation.issues.length > 0" class="issue-list" aria-label="未通过项">
          <li v-for="(issue, index) in evaluation.issues" :key="index">
            <CircleAlert :size="14" aria-hidden="true" />
            <span>{{ issue }}</span>
          </li>
        </ul>
      </div>
    </div>

    <div v-if="dimensions.length" class="evaluation-breakdown">
      <div class="breakdown-head">
        <span class="breakdown-title">
          评分构成
          <small v-if="dimensionsWithWeight">
            {{ breakdownSummary }}
          </small>
        </span>
        <button
          type="button"
          class="breakdown-toggle"
          :aria-expanded="detailsOpen"
          aria-controls="credibility-breakdown-details"
          @click="detailsOpen = !detailsOpen"
        >
          {{ detailsOpen ? '收起评分明细' : '查看评分明细' }}
          <ChevronUp v-if="detailsOpen" :size="14" aria-hidden="true" />
          <ChevronDown v-else :size="14" aria-hidden="true" />
        </button>
      </div>

      <ul class="dimension-grid" aria-label="各维度得分">
        <li
          v-for="item in dimensions"
          :key="item.key"
          class="dimension-chip"
          :class="{ 'is-failed': !item.passed, 'is-vetoed': scoring?.veto && !item.passed && item.critical }"
          :title="`${item.label}：${item.detail}`"
        >
          <span class="dimension-head">
            <span class="dimension-state" aria-hidden="true">
              <CircleCheck v-if="item.passed" :size="13" />
              <CircleAlert v-else :size="13" />
            </span>
            <span class="dimension-label">{{ shortLabel(item) }}</span>
          </span>
          <span class="dimension-foot">
            <span v-if="item.weight > 0" class="dimension-points">
              {{ item.earned }} / {{ item.weight }} 分
            </span>
            <span v-if="item.critical" class="dimension-critical">关键项</span>
          </span>
        </li>
      </ul>

      <div v-if="detailsOpen" id="credibility-breakdown-details" class="breakdown-details">
        <ul class="detail-list">
          <li v-for="item in dimensions" :key="item.key" :class="{ 'is-failed': !item.passed }">
            <span class="detail-mark" aria-hidden="true">
              <CircleCheck v-if="item.passed" :size="14" />
              <CircleAlert v-else :size="14" />
            </span>
            <div class="detail-copy">
              <div class="detail-title-row">
                <strong>{{ item.label }}</strong>
                <span v-if="item.critical" class="detail-tag is-critical">安全关键项</span>
                <span v-if="item.weight > 0" class="detail-weight">
                  {{ item.earned }} / {{ item.weight }} 分
                </span>
              </div>
              <p>{{ item.detail }}</p>
            </div>
          </li>
        </ul>

        <div v-if="deductions.length" class="scoring-notes is-deduction">
          <strong>本次扣分</strong>
          <ul>
            <li v-for="item in deductions" :key="item.key">
              <span>{{ item.label }}</span>
              <span class="note-points">−{{ item.points }} 分</span>
              <small>{{ item.reason }}</small>
            </li>
          </ul>
        </div>
        <div v-if="scoring?.veto" class="scoring-notes is-veto">
          <strong>一票否决已生效</strong>
          <p>
            {{ vetoReasons.length ? vetoReasons.join('、') : '关键安全项未通过' }}
            属于安全关键项，本次可信度记 0 分，不能进入人工审核与病历写入。
          </p>
        </div>
        <p class="scoring-formula">
          计分规则：5 项规则通过即得对应权重分（患者身份 20 · 病历结构 25 · 来源追溯 20 ·
          过敏禁忌 25 · 写入边界 10），合计 100 分；关键安全项未通过时一票否决记 0 分。
          规则校验全部通过且达到 {{ scoring?.pass_threshold ?? 80 }} 分才可进入人工复核。
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.evaluation-card {
  display: flex;
  flex-direction: column;
  gap: 13px;
  padding: 18px 20px;
  border: 1px solid rgba(42, 129, 108, 0.17);
  border-radius: 16px;
  background: linear-gradient(120deg, rgba(234, 245, 239, 0.85), rgba(249, 248, 241, 0.82));
}

.evaluation-card.is-fail {
  border-color: rgba(190, 80, 65, 0.24);
  background: linear-gradient(120deg, rgba(253, 238, 234, 0.93), rgba(250, 247, 240, 0.85));
}

.evaluation-top {
  display: flex;
  align-items: flex-start;
  gap: 18px;
}

.score-ring {
  --ring-color: #19806b;
  width: 76px;
  height: 76px;
  flex: 0 0 auto;
  padding: 5px;
  border-radius: 50%;
  background: conic-gradient(
    var(--ring-color) var(--score-angle),
    rgba(25, 128, 107, 0.12) 0deg
  );
}

.is-fail .score-ring {
  --ring-color: #bd5948;
  background: conic-gradient(var(--ring-color) var(--score-angle), rgba(189, 89, 72, 0.13) 0deg);
}

.score-ring-inner {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 1px;
  padding-top: 17px;
  border-radius: 50%;
  background: #fbfcf8;
  color: var(--brand-strong);
}

.is-fail .score-ring-inner {
  color: #9e4032;
}

.score-ring-inner strong {
  font-family: var(--font-serif);
  font-size: 25px;
  font-weight: 750;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.score-ring-inner span {
  font-size: 9px;
  font-weight: 650;
  opacity: 0.78;
}

.evaluation-copy {
  min-width: 0;
  flex: 1;
}

.evaluation-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
}

.evaluation-icon {
  display: inline-grid;
  place-items: center;
  color: var(--brand);
}

.is-fail .evaluation-icon {
  color: #b24e3d;
}

.evaluation-title-row h3 {
  margin: 0;
  color: var(--ink);
  font-size: 14.5px;
  font-weight: 750;
}

.grade-badge {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--brand);
  color: #f8fcf6;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.grade-badge.is-grade-b {
  background: #b07a35;
}

.grade-badge.is-grade-c,
.grade-badge.is-grade-d,
.grade-badge.is-grade-na {
  background: #a44839;
}

.evaluation-badge {
  padding: 3px 8px;
  border-radius: 999px;
  background: rgba(25, 128, 107, 0.09);
  color: var(--brand-strong);
  font-size: 10.5px;
  font-weight: 650;
}

.is-fail .evaluation-badge {
  background: rgba(189, 89, 72, 0.1);
  color: #9e4032;
}

.evaluation-headline {
  margin: 6px 0 0;
  color: var(--ink-soft);
  font-size: 12.5px;
  font-weight: 650;
  line-height: 1.6;
}

.evaluation-disclaimer {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin: 5px 0 0;
  color: var(--muted-strong);
  font-size: 11px;
  line-height: 1.65;
}

.evaluation-disclaimer :deep(svg) {
  flex: 0 0 auto;
  margin-top: 3px;
  color: var(--muted);
}

.issue-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin: 9px 0 0;
  padding: 0;
  list-style: none;
}

.issue-list li {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  color: #983f33;
  font-size: 12.5px;
  line-height: 1.5;
}

.issue-list :deep(svg) {
  flex: 0 0 auto;
  margin-top: 2px;
}

.evaluation-breakdown {
  padding-top: 12px;
  border-top: 1px dashed rgba(35, 112, 94, 0.2);
}

.breakdown-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-bottom: 8px;
}

.breakdown-title {
  display: inline-flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
  color: var(--ink-soft);
  font-size: 12px;
  font-weight: 750;
}

.breakdown-title small {
  color: var(--muted);
  font-size: 10px;
  font-weight: 500;
}

.breakdown-toggle {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px 8px;
  border: 1px solid rgba(13, 107, 91, 0.16);
  border-radius: 8px;
  background: rgba(255, 254, 250, 0.7);
  color: var(--brand-strong);
  font: inherit;
  font-size: 10.5px;
  font-weight: 650;
  cursor: pointer;
  transition:
    background 140ms ease,
    border-color 140ms ease;
}

.breakdown-toggle:hover {
  border-color: rgba(13, 107, 91, 0.3);
  background: #fffefa;
}

.dimension-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.dimension-chip {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding: 8px 9px;
  border: 1px solid rgba(30, 118, 97, 0.11);
  border-radius: 10px;
  background: rgba(255, 254, 250, 0.72);
}

.dimension-head {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.dimension-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  min-width: 0;
  padding-left: 18px;
}

.dimension-state {
  display: inline-grid;
  place-items: center;
  flex: 0 0 auto;
  color: #23836b;
}

.dimension-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--ink-soft);
  font-size: 11px;
  font-weight: 700;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dimension-points {
  color: var(--brand-strong);
  font-size: 10px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.dimension-critical {
  padding: 0 4px;
  border-radius: 4px;
  background: rgba(183, 123, 55, 0.12);
  color: #8a612d;
  font-size: 8.5px;
  font-weight: 650;
  line-height: 1.5;
}

.dimension-chip.is-failed {
  border-color: rgba(190, 85, 66, 0.24);
  background: rgba(253, 239, 234, 0.82);
}

.dimension-chip.is-failed .dimension-state,
.dimension-chip.is-failed .dimension-points {
  color: #a74636;
}

.dimension-chip.is-vetoed {
  box-shadow: inset 0 0 0 1px rgba(180, 71, 53, 0.22);
}

.breakdown-details {
  margin-top: 10px;
  padding: 11px 12px 12px;
  border: 1px solid rgba(23, 101, 84, 0.1);
  border-radius: 12px;
  background: rgba(255, 254, 250, 0.72);
}

.detail-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.detail-list > li {
  display: flex;
  align-items: flex-start;
  gap: 7px;
}

.detail-mark {
  flex: 0 0 auto;
  display: inline-grid;
  place-items: center;
  margin-top: 1px;
  color: #23836b;
}

.detail-list > li.is-failed .detail-mark {
  color: #b24e3d;
}

.detail-copy {
  flex: 1;
  min-width: 0;
}

.detail-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 7px;
}

.detail-title-row strong {
  color: var(--ink-soft);
  font-size: 11.5px;
  font-weight: 750;
}

.detail-tag {
  padding: 0 5px;
  border-radius: 4px;
  font-size: 8.5px;
  font-weight: 650;
  line-height: 1.6;
}

.detail-tag.is-critical {
  background: rgba(183, 123, 55, 0.12);
  color: #8a612d;
}

.detail-weight {
  margin-left: auto;
  color: var(--muted-strong);
  font-size: 10px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.detail-copy p {
  margin: 2px 0 0;
  color: var(--muted-strong);
  font-size: 10.5px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.scoring-notes {
  margin-top: 10px;
  padding: 9px 10px;
  border-radius: 10px;
  font-size: 10.5px;
  line-height: 1.6;
}

.scoring-notes strong {
  display: block;
  font-size: 11px;
  font-weight: 750;
}

.scoring-notes.is-deduction {
  border: 1px solid rgba(187, 120, 53, 0.2);
  background: #fcf4e7;
  color: #805b2a;
}

.scoring-notes.is-deduction ul {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 5px 0 0;
  padding: 0;
  list-style: none;
}

.scoring-notes.is-deduction li {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 7px;
}

.scoring-notes.is-deduction small {
  flex-basis: 100%;
  color: #95723e;
  font-size: 10px;
  line-height: 1.55;
}

.note-points {
  font-weight: 700;
  white-space: nowrap;
}

.scoring-notes.is-veto {
  border: 1px solid rgba(190, 80, 65, 0.25);
  background: #fcf0ea;
  color: #913b2f;
}

.scoring-notes.is-veto p {
  margin: 3px 0 0;
}

.scoring-formula {
  margin: 10px 0 0;
  padding-top: 8px;
  border-top: 1px dashed rgba(35, 112, 94, 0.16);
  color: var(--muted);
  font-size: 10px;
  line-height: 1.65;
}

@media (max-width: 700px) {
  .dimension-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .evaluation-card {
    padding: 16px;
  }

  .evaluation-top {
    gap: 12px;
  }

  .score-ring {
    width: 62px;
    height: 62px;
  }

  .score-ring-inner {
    padding-top: 14px;
  }

  .score-ring-inner strong {
    font-size: 20px;
  }

  .dimension-grid {
    grid-template-columns: 1fr;
  }
}
</style>

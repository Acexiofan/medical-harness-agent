<script setup lang="ts">
import { CircleAlert, CircleCheck, ShieldAlert, ShieldCheck } from '@lucide/vue'
import { computed } from 'vue'

import type { Evaluation } from '../types'

const props = defineProps<{
  evaluation: Evaluation
}>()

const scorePercent = computed(() =>
  Math.max(0, Math.min(100, Math.round(props.evaluation.score * 100))),
)
</script>

<template>
  <section
    class="evaluation-card"
    :class="evaluation.pass ? 'is-pass' : 'is-fail'"
    aria-label="回答质量评估"
  >
    <div
      class="score-ring"
      :style="{ '--score-angle': `${scorePercent * 3.6}deg` }"
      :aria-label="`评测得分 ${scorePercent} 分`"
    >
      <div class="score-ring-inner">
        <strong>{{ scorePercent }}</strong>
        <span>分</span>
      </div>
    </div>

    <div class="evaluation-copy">
      <div class="evaluation-title-row">
        <span class="evaluation-icon" aria-hidden="true">
          <ShieldCheck v-if="evaluation.pass" :size="19" />
          <ShieldAlert v-else :size="19" />
        </span>
        <h3>{{ evaluation.pass ? '质量评估通过' : '质量评估未通过' }}</h3>
        <span class="evaluation-badge">{{ evaluation.pass ? '可进入人工复核' : '请重点复核' }}</span>
      </div>
      <p>
        {{
          evaluation.pass
            ? '评测未发现明显安全问题。结果仍须由医生结合床旁情况独立判断。'
            : '评测发现需要关注的问题，请先核对并修订草案内容。'
        }}
      </p>
      <ul v-if="evaluation.issues.length > 0" class="issue-list">
        <li v-for="(issue, index) in evaluation.issues" :key="index">
          <CircleAlert :size="14" aria-hidden="true" />
          <span>{{ issue }}</span>
        </li>
      </ul>
      <ul
        v-if="evaluation.checks?.length"
        class="evaluation-checks"
        aria-label="评估检查项"
      >
        <li
          v-for="check in evaluation.checks"
          :key="check.key"
          :class="{ 'is-failed': !check.passed }"
          :title="check.detail"
        >
          <CircleCheck v-if="check.passed" :size="13" aria-hidden="true" />
          <CircleAlert v-else :size="13" aria-hidden="true" />
          <span>{{ check.label }}</span>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.evaluation-card {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 18px 20px;
  border: 1px solid rgba(42, 129, 108, 0.17);
  border-radius: 16px;
  background: linear-gradient(120deg, rgba(234, 245, 239, 0.85), rgba(249, 248, 241, 0.82));
}

.evaluation-card.is-fail {
  border-color: rgba(190, 80, 65, 0.24);
  background: linear-gradient(120deg, rgba(253, 238, 234, 0.93), rgba(250, 247, 240, 0.85));
}

.score-ring {
  --ring-color: #19806b;
  width: 68px;
  height: 68px;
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
  font-size: 23px;
  font-weight: 750;
  line-height: 1;
}

.score-ring-inner span {
  font-size: 10px;
  font-weight: 600;
}

.evaluation-copy {
  min-width: 0;
  flex: 1;
}

.evaluation-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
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

.evaluation-copy p {
  margin: 6px 0 0;
  color: var(--muted-strong);
  font-size: 12.5px;
  line-height: 1.65;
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

.evaluation-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 12px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.evaluation-checks li {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #3c7466;
  font-size: 10.5px;
  font-weight: 650;
  line-height: 1.5;
}

.evaluation-checks li :deep(svg) {
  flex: 0 0 auto;
}

.evaluation-checks li.is-failed {
  color: #a14a3c;
}

@media (max-width: 560px) {
  .evaluation-card {
    align-items: flex-start;
    padding: 16px;
  }

  .score-ring {
    width: 56px;
    height: 56px;
  }

  .score-ring-inner {
    padding-top: 13px;
  }

  .score-ring-inner strong {
    font-size: 19px;
  }
}
</style>

<script setup lang="ts">
import { LockKeyhole, ShieldAlert, ShieldCheck } from '@lucide/vue'
import { computed } from 'vue'

import type { BoundaryNotice } from '../types'

const props = defineProps<{
  boundary: BoundaryNotice
}>()

const isEvidenceGate = computed(() => props.boundary.code === 'insufficient_evidence')

const guarantees = computed(() =>
  isEvidenceGate.value
    ? [
        '未基于缺失证据输出具体诊断、检查或用药建议',
        '本次任务已阻断，不能进入病历审核',
        '未写入电子病历，也未发送任何审核通知',
      ]
    : [
        '草案未通过质量与安全评估，已阻止进入病历审核',
        '未写入电子病历，也未发送任何审核通知',
        '请由医生修订后重新生成，或按院内规范线下处理',
      ],
)
</script>

<template>
  <section class="boundary-card" role="alert" aria-labelledby="boundary-title">
    <div class="boundary-emblem" aria-hidden="true">
      <span class="boundary-emblem-ring"></span>
      <ShieldAlert :size="27" :stroke-width="1.8" />
    </div>
    <div class="boundary-copy">
      <span class="boundary-eyebrow">SAFETY BOUNDARY · 安全边界已生效</span>
      <h3 id="boundary-title">{{ boundary.title }}</h3>
      <p>{{ boundary.message }}</p>
      <ul>
        <li v-for="item in guarantees" :key="item">
          <ShieldCheck :size="14" aria-hidden="true" />
          <span>{{ item }}</span>
        </li>
      </ul>
      <div class="boundary-lock">
        <LockKeyhole :size="13" aria-hidden="true" />
        <span>当前任务不具备写入电子病历的资格，服务端会再次拦截任何绕过页面的提交。</span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.boundary-card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 16px;
  padding: 18px 20px;
  overflow: hidden;
  border: 1px solid rgba(187, 84, 61, 0.24);
  border-radius: 17px;
  background:
    radial-gradient(circle at 0 0, rgba(251, 219, 207, 0.8), transparent 48%),
    linear-gradient(135deg, #fff8f4, #fffdf9);
  color: #733a2e;
}

.boundary-card::after {
  content: '';
  position: absolute;
  top: 0;
  right: 0;
  width: 120px;
  height: 120px;
  border: 1px dashed rgba(187, 84, 61, 0.12);
  border-radius: 50%;
  transform: translate(43%, -43%);
  pointer-events: none;
}

.boundary-emblem {
  position: relative;
  width: 52px;
  height: 52px;
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  border: 1px solid rgba(187, 84, 61, 0.19);
  border-radius: 16px;
  background: rgba(255, 251, 247, 0.86);
  color: #b64f3c;
  box-shadow: 0 8px 18px rgba(150, 67, 48, 0.08);
}

.boundary-emblem-ring {
  position: absolute;
  inset: -5px;
  border: 1px dashed rgba(187, 84, 61, 0.2);
  border-radius: 19px;
}

.boundary-copy {
  min-width: 0;
  flex: 1;
}

.boundary-eyebrow {
  display: block;
  color: #b0513c;
  font-size: 9px;
  font-weight: 750;
  letter-spacing: 0.12em;
}

.boundary-copy h3 {
  margin: 4px 0 0;
  color: #673126;
  font-family: var(--font-serif);
  font-size: 18px;
  font-weight: 750;
  line-height: 1.45;
}

.boundary-copy > p {
  margin: 6px 0 0;
  color: #84493d;
  font-size: 12.5px;
  line-height: 1.7;
}

.boundary-copy ul {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}

.boundary-copy li {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  color: #743e32;
  font-size: 12px;
  line-height: 1.55;
}

.boundary-copy li :deep(svg) {
  flex: 0 0 auto;
  margin-top: 2px;
  color: #2b7b66;
}

.boundary-lock {
  display: inline-flex;
  align-items: flex-start;
  gap: 5px;
  margin-top: 12px;
  padding: 7px 10px;
  border-radius: 9px;
  background: rgba(255, 255, 252, 0.64);
  color: #875043;
  font-size: 10.5px;
  line-height: 1.55;
}

.boundary-lock :deep(svg) {
  flex: 0 0 auto;
  margin-top: 2px;
}

@media (max-width: 560px) {
  .boundary-card {
    flex-direction: column;
    padding: 16px;
  }
}
</style>

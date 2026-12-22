<script setup lang="ts">
import { Activity } from '@lucide/vue'
import { computed } from 'vue'

import type { ApiStatus } from '../types'

const props = defineProps<{
  apiStatus: ApiStatus
}>()

defineEmits<{
  home: []
}>()

const statusCopy = computed(() => {
  if (props.apiStatus === 'online') return '服务运行中'
  if (props.apiStatus === 'offline') return '服务连接异常'
  return '正在连接服务'
})
</script>

<template>
  <header class="app-header">
    <div class="header-inner">
      <button type="button" class="brand" aria-label="返回患者检索首页" @click="$emit('home')">
        <span class="brand-mark" aria-hidden="true">
          <Activity :size="24" :stroke-width="2.3" />
        </span>
        <span class="brand-copy">
          <span class="brand-name">临床智助</span>
          <span class="brand-sub">MEDICAL COPILOT</span>
        </span>
      </button>

      <div class="header-meta">
        <span class="service-pill" :class="`is-${apiStatus}`" role="status">
          <span class="service-dot" aria-hidden="true"></span>
          {{ statusCopy }}
        </span>
        <span class="header-note">辅助决策 · 不替代医生判断</span>
      </div>
    </div>
  </header>
</template>

<style scoped>
.app-header {
  position: relative;
  z-index: 20;
  border-bottom: 1px solid rgba(21, 56, 50, 0.08);
  background: rgba(245, 246, 241, 0.82);
  backdrop-filter: blur(16px);
}

.header-inner {
  width: min(1180px, calc(100% - 40px));
  height: 76px;
  margin: 0 auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  cursor: pointer;
  text-align: left;
}

.brand:focus-visible {
  outline: 3px solid rgba(14, 111, 96, 0.3);
  outline-offset: 6px;
  border-radius: 10px;
}

.brand-mark {
  width: 42px;
  height: 42px;
  display: grid;
  place-items: center;
  border-radius: 13px;
  color: #f8f4ea;
  background: linear-gradient(145deg, #0f7463, #084d43);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.2),
    0 8px 18px rgba(11, 95, 81, 0.2);
}

.brand-copy {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.brand-name {
  font-size: 19px;
  font-weight: 750;
  letter-spacing: 0.06em;
  color: var(--ink);
}

.brand-sub {
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.21em;
  color: var(--muted);
}

.header-meta {
  display: flex;
  align-items: center;
  gap: 18px;
}

.service-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 30px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: rgba(255, 255, 252, 0.7);
  color: var(--muted-strong);
  font-size: 12px;
  font-weight: 600;
}

.service-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #c79745;
  box-shadow: 0 0 0 3px rgba(199, 151, 69, 0.14);
}

.service-pill.is-online .service-dot {
  background: #2c9b7b;
  box-shadow: 0 0 0 3px rgba(44, 155, 123, 0.14);
}

.service-pill.is-offline .service-dot {
  background: #c25a50;
  box-shadow: 0 0 0 3px rgba(194, 90, 80, 0.14);
}

.header-note {
  color: var(--muted);
  font-size: 12.5px;
  letter-spacing: 0.02em;
}

@media (max-width: 720px) {
  .header-inner {
    width: min(100% - 28px, 1180px);
    height: 66px;
  }

  .header-note {
    display: none;
  }

  .brand-name {
    font-size: 18px;
  }
}
</style>

<template>
  <section class="cache-adjust" data-testid="cache-adjust-panel">
    <h3>网关缓存空间测算与续办配置调整</h3>
    <p class="panel-desc">
      测算按同轮健康与缓存配置快照估算条数与释放容量；以查到的空间发起续办调整后，
      办结时按实际生效轮次核定办理依据，边缘缓存按最终证据执行。
    </p>

    <div class="analysis-form">
      <label>
        <span>网关节点</span>
        <select v-model="selectedGateway" data-testid="estimate-gateway">
          <option value="" disabled>请选择网关</option>
          <option v-for="gw in gatewayOptions" :key="gw" :value="gw">{{ gw }}</option>
        </select>
      </label>
      <button class="btn primary" type="button" data-testid="estimate-run" :disabled="!selectedGateway || estimating" @click="runEstimate">
        {{ estimating ? '测算中…' : '测算缓存空间' }}
      </button>
      <button class="btn ghost" type="button" data-testid="adjustment-reload" @click="reloadAdjustments">刷新调整单</button>
    </div>

    <!-- 一次测算只展示同轮健康与缓存配置快照，不与其它轮次混排 -->
    <article v-if="estimate" class="stat-card estimate-card" data-testid="estimate-result">
      <header class="estimate-head">
        <strong>测算证据 {{ estimate.测算编号 }}</strong>
        <span class="stat-label">{{ estimate.测算时间 }}</span>
      </header>
      <div class="estimate-grid">
        <div>
          <span class="stat-label">同轮健康</span>
          <p>{{ estimate.网关状态 }} / {{ estimate.健康状态 }}<template v-if="estimate.异常状态">（异常）</template></p>
        </div>
        <div>
          <span class="stat-label">同轮缓存配置</span>
          <p>{{ estimate.配置编号 }} · {{ estimate.缓存大小 }} · {{ estimate.配置状态 }}</p>
        </div>
        <div>
          <span class="stat-label">测算条数</span>
          <p class="estimate-number" data-testid="estimate-entries">{{ estimate.测算条数 }} 条</p>
        </div>
        <div>
          <span class="stat-label">释放容量</span>
          <p class="estimate-number" data-testid="estimate-release">{{ estimate.释放容量MB }} MB</p>
        </div>
      </div>
      <p class="explain-text">网关管理·健康：{{ estimateHealthText }}</p>
      <p class="explain-text">边缘缓存·容量：{{ estimateCapacityText }}</p>
      <div class="page-actions">
        <button class="btn primary" type="button" data-testid="adjustment-submit" :disabled="submitting" @click="submitAdjustment">
          {{ submitting ? '提交中…' : '以此测算发起续办调整' }}
        </button>
      </div>
    </article>

    <table class="data-table" data-testid="adjustment-table">
      <thead>
        <tr>
          <th>调整编号</th>
          <th>网关编号</th>
          <th>测算编号</th>
          <th>状态</th>
          <th>冲突</th>
          <th>申请时间</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="adj in adjustments" :key="adj.调整编号" :data-testid="`adjustment-${adj.调整编号}`">
          <td>{{ adj.调整编号 }}</td>
          <td>{{ adj.网关编号 }}</td>
          <td>{{ adj.测算编号 }}</td>
          <td>{{ adj.status }}</td>
          <td>{{ adj.冲突标记 ? `与 ${adj.冲突单号.join('、')} 冲突` : '—' }}</td>
          <td>{{ adj.申请时间 }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`detail-${adj.调整编号}`" @click="openDetail(adj.调整编号)">详情</button>
            <button v-if="adj.status === '待办理'" class="link" type="button" :data-testid="`settle-${adj.调整编号}`" @click="settle(adj.调整编号)">办结</button>
            <button v-if="adj.status === '待办理'" class="link" type="button" :data-testid="`abort-${adj.调整编号}`" @click="abort(adj.调整编号)">中止</button>
          </td>
        </tr>
        <tr v-if="!adjustments.length">
          <td colspan="7" class="empty-state">暂无续办配置调整单，可先测算缓存空间</td>
        </tr>
      </tbody>
    </table>

    <div v-if="detail" class="modal-backdrop" data-testid="adjustment-detail" @click.self="detail = null">
      <div class="modal">
        <h3>调整详情 {{ detail.调整编号 }}（{{ detail.status }}）</h3>
        <div class="detail-columns">
          <section>
            <h4>原测算证据（服务端保留）</h4>
            <dl class="detail-list">
              <dt>测算编号</dt><dd>{{ detail.原测算证据.测算编号 }}</dd>
              <dt>同轮健康</dt><dd>{{ detail.原测算证据.网关状态 }} / {{ detail.原测算证据.健康状态 }}</dd>
              <dt>同轮配置</dt><dd>{{ detail.原测算证据.配置编号 }} · {{ detail.原测算证据.缓存大小 }}</dd>
              <dt>测算条数</dt><dd data-testid="detail-evidence-entries">{{ detail.原测算证据.测算条数 }} 条</dd>
              <dt>释放容量</dt><dd data-testid="detail-evidence-release">{{ detail.原测算证据.释放容量MB }} MB</dd>
              <dt>测算时间</dt><dd>{{ detail.原测算证据.测算时间 }}</dd>
            </dl>
          </section>
          <section v-if="detail.办理依据">
            <h4>实际办理依据（最终证据）</h4>
            <dl class="detail-list">
              <dt>生效配置</dt><dd>{{ detail.办理依据.配置编号 }} · {{ detail.办理依据.缓存大小 }}</dd>
              <dt>生效健康</dt><dd>{{ detail.办理依据.网关状态 }} / {{ detail.办理依据.健康状态 }}</dd>
              <dt>核定条数</dt><dd data-testid="detail-basis-entries">{{ detail.办理依据.测算条数 }} 条</dd>
              <dt>核定释放</dt><dd data-testid="detail-basis-release">{{ detail.办理依据.释放容量MB }} MB</dd>
              <dt>核定时间</dt><dd>{{ detail.办理依据.核定时间 }}</dd>
            </dl>
          </section>
          <section v-else-if="detail.当前轮次">
            <h4>当前轮次（未办结，供核对）</h4>
            <dl class="detail-list">
              <dt>当前配置</dt><dd>{{ detail.当前轮次.配置编号 }} · {{ detail.当前轮次.缓存大小 }}</dd>
              <dt>当前健康</dt><dd>{{ detail.当前轮次.网关状态 }} / {{ detail.当前轮次.健康状态 }}</dd>
              <dt>配置状态</dt><dd>{{ detail.当前轮次.配置状态 }}</dd>
            </dl>
          </section>
        </div>

        <p v-if="detail.核对结果" class="explain-text" data-testid="detail-round-check">
          轮次核对：{{ detail.核对结果.轮次一致 ? '与原测算同轮' : '已切换到实际生效轮次' }}
          （原 {{ detail.核对结果.原测算轮次.缓存大小 }} → 实际 {{ detail.核对结果.实际生效轮次.缓存大小 }}）
        </p>
        <p v-if="detail.执行结果" class="explain-text" data-testid="detail-execution">
          边缘缓存已按最终证据执行：失效 {{ detail.执行结果.失效条目数 }} 条，释放 {{ detail.执行结果.释放空间MB }} MB
        </p>
        <p class="explain-text">网关管理·健康：{{ detail.健康解释.健康解释 }}</p>
        <p class="explain-text">边缘缓存·容量：{{ detail.容量解释.容量解释 }}</p>

        <div v-if="detail.冲突对方.length" class="conflict-box" data-testid="detail-conflicts">
          <h4>相遇的其它调整</h4>
          <p v-for="other in detail.冲突对方" :key="other.调整编号">
            {{ other.调整编号 }}（{{ other.status }}，测算 {{ other.测算编号 }}<template v-if="other.办理依据">，核定 {{ other.办理依据.测算条数 }} 条 / {{ other.办理依据.释放容量MB }} MB</template>）
          </p>
        </div>

        <div class="page-actions">
          <button class="btn" type="button" data-testid="detail-close" @click="detail = null">关闭</button>
        </div>
      </div>
    </div>

    <p v-if="errorMessage" class="error-text" data-testid="panel-error">{{ errorMessage }}</p>
    <p v-if="notice" class="panel-notice" data-testid="panel-notice">{{ notice }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import {
  abortCacheAdjustment,
  estimateCacheSpace,
  getCacheAdjustment,
  listCacheAdjustments,
  settleCacheAdjustment,
  submitCacheAdjustment,
} from '@/domain/gateway_cache'
import type {
  CacheAdjustment,
  CacheAdjustmentDetail,
  CacheEstimate,
  EstimateResult,
} from '@/domain/gateway_cache'

const gatewayOptions = ref<string[]>([])
const selectedGateway = ref('')
const estimating = ref(false)
const submitting = ref(false)
const estimate = ref<CacheEstimate | null>(null)
const estimateExplain = ref<Pick<EstimateResult, '健康解释' | '容量解释'>>({})
const adjustments = ref<CacheAdjustment[]>([])
const detail = ref<CacheAdjustmentDetail | null>(null)
const errorMessage = ref('')
const notice = ref('')

const estimateHealthText = computed(() => estimateExplain.value.健康解释?.健康解释 ?? '')
const estimateCapacityText = computed(() => estimateExplain.value.容量解释?.容量解释 ?? '')

async function runEstimate() {
  if (!selectedGateway.value) return
  estimating.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await estimateCacheSpace(selectedGateway.value)
    if (!result.ok || !result.estimate) throw new Error(result.message)
    estimate.value = result.estimate
    estimateExplain.value = { 健康解释: result.健康解释, 容量解释: result.容量解释 }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '测算失败'
  } finally {
    estimating.value = false
  }
}

async function submitAdjustment() {
  if (!estimate.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await submitCacheAdjustment(estimate.value.网关编号, estimate.value.测算编号)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    estimate.value = null
    await reloadAdjustments()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提交失败'
  } finally {
    submitting.value = false
  }
}

async function openDetail(adjustmentId: string) {
  errorMessage.value = ''
  try {
    const result = await getCacheAdjustment(adjustmentId)
    if (!result.ok || !result.adjustment) throw new Error(result.message ?? '详情读取失败')
    detail.value = result.adjustment
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '详情读取失败'
  }
}

async function settle(adjustmentId: string) {
  errorMessage.value = ''
  try {
    const result = await settleCacheAdjustment(adjustmentId)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    await reloadAdjustments()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办结失败'
  }
}

async function abort(adjustmentId: string) {
  errorMessage.value = ''
  try {
    const result = await abortCacheAdjustment(adjustmentId)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    await reloadAdjustments()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '中止失败'
  }
}

async function reloadAdjustments() {
  try {
    adjustments.value = await listCacheAdjustments()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '调整单读取失败'
  }
}

onMounted(async () => {
  try {
    const payload = await listEntries('gateway_mgmt')
    gatewayOptions.value = payload.items.map((row) => String(row['网关编号'] ?? '')).filter(Boolean)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '网关列表读取失败'
  }
  await reloadAdjustments()
})
</script>

<style scoped>
.cache-adjust { margin-top: 20px; border-top: 1px solid var(--border); padding-top: 12px; }
.panel-desc { color: var(--muted); font-size: 12px; margin: 4px 0 12px; }
.estimate-card { margin-bottom: 12px; }
.estimate-head { display: flex; justify-content: space-between; margin-bottom: 8px; }
.estimate-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
.estimate-grid p { margin: 2px 0; font-size: 13px; }
.estimate-number { font-weight: 600; }
.explain-text { color: var(--muted); font-size: 12px; margin: 6px 0; }
.detail-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.detail-columns h4, .conflict-box h4 { margin: 0 0 6px; font-size: 13px; }
.detail-list { margin: 0; }
.detail-list dt { font-size: 12px; color: var(--muted); }
.detail-list dd { margin: 0 0 6px; font-size: 13px; }
.conflict-box { border: 1px dashed var(--border); border-radius: 6px; padding: 8px 10px; margin-top: 8px; }
.conflict-box p { margin: 4px 0; font-size: 12px; }
.panel-notice { color: #16794c; font-size: 12px; }
</style>

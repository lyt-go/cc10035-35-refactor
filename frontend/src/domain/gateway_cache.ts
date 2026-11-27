import { request } from '@/api/client'

/** 同轮快照：一次测算只采用同一轮读到的健康与缓存配置。 */
export interface CacheRoundSnapshot {
  网关编号: string
  网关状态: string
  健康状态: string
  配置编号: string
  缓存大小: string
  淘汰策略: string
  配置状态: string
  最近刷新: string
}

/** 网关缓存空间测算证据（服务端保留）。 */
export interface CacheEstimate extends CacheRoundSnapshot {
  测算编号: string
  解析MB: number
  异常状态: boolean
  测算条数: number
  释放容量MB: number
  测算时间: string
}

/** 办结时按实际生效轮次核定的办理依据（最终证据）。 */
export interface CacheBasis extends CacheRoundSnapshot {
  解析MB: number
  异常状态: boolean
  测算条数: number
  释放容量MB: number
  核定时间: string
}

export interface CacheRoundCheck {
  轮次一致: boolean
  原测算轮次: Record<string, string | number | boolean | null>
  实际生效轮次: Record<string, string | number | boolean | null>
}

export interface CacheExecution {
  配置编号: string
  失效条目数: number
  释放空间MB: number
  最近刷新: string
}

export interface CacheAdjustment {
  调整编号: string
  网关编号: string
  配置编号: string
  测算编号: string
  原测算证据: CacheEstimate
  办理依据: CacheBasis | null
  核对结果: CacheRoundCheck | null
  执行结果: CacheExecution | null
  冲突标记: boolean
  冲突单号: string[]
  status: string
  申请时间: string
  办结时间: string
  中止时间: string
}

export interface CacheAdjustmentDetail extends CacheAdjustment {
  冲突对方: { 调整编号: string; status: string; 测算编号: string; 办理依据: CacheBasis | null }[]
  当前轮次?: CacheRoundSnapshot
  健康解释: { 网关状态: string; 健康状态: string; 异常状态: boolean; 健康解释: string }
  容量解释: { 缓存大小: string; 解析MB: number; 异常状态: boolean; 测算条数: number; 释放容量MB: number; 容量解释: string }
}

export interface EstimateResult {
  ok: boolean
  message: string
  estimate?: CacheEstimate
  健康解释?: CacheAdjustmentDetail['健康解释']
  容量解释?: CacheAdjustmentDetail['容量解释']
}

export interface AdjustmentResult {
  ok: boolean
  message: string
  adjustment?: CacheAdjustment
}

export interface AdjustmentDetailResult {
  ok: boolean
  message?: string
  adjustment?: CacheAdjustmentDetail
}

async function postJson<T>(path: string): Promise<T> {
  const response = await request(path, { method: 'POST' })
  return (await response.json()) as T
}

/** 网关缓存空间测算：同轮健康+缓存配置快照，证据由服务端保留。 */
export function estimateCacheSpace(gatewayId: string): Promise<EstimateResult> {
  return postJson<EstimateResult>(`/api/cross/flow7/estimate?gateway_id=${encodeURIComponent(gatewayId)}`)
}

/** 以查到的空间发起续办配置调整申请。 */
export function submitCacheAdjustment(gatewayId: string, estimateId: string): Promise<AdjustmentResult> {
  const query = new URLSearchParams({ gateway_id: gatewayId, estimate_id: estimateId })
  return postJson<AdjustmentResult>(`/api/cross/flow7/adjustments?${query}`)
}

export async function listCacheAdjustments(gatewayId?: string): Promise<CacheAdjustment[]> {
  const query = gatewayId ? `?gateway_id=${encodeURIComponent(gatewayId)}` : ''
  const response = await request(`/api/cross/flow7/adjustments${query}`)
  const payload = (await response.json()) as { data: CacheAdjustment[] }
  return payload.data
}

export async function getCacheAdjustment(adjustmentId: string): Promise<AdjustmentDetailResult> {
  const response = await request(`/api/cross/flow7/adjustments/${encodeURIComponent(adjustmentId)}`)
  return (await response.json()) as AdjustmentDetailResult
}

/** 办结调整：核对实际生效轮次，边缘缓存按最终证据执行。 */
export function settleCacheAdjustment(adjustmentId: string): Promise<AdjustmentResult> {
  return postJson<AdjustmentResult>(`/api/cross/flow7/adjustments/${encodeURIComponent(adjustmentId)}/settle`)
}

/** 中止调整：其他调整单不继承本单未生效的容量。 */
export function abortCacheAdjustment(adjustmentId: string): Promise<AdjustmentResult> {
  return postJson<AdjustmentResult>(`/api/cross/flow7/adjustments/${encodeURIComponent(adjustmentId)}/abort`)
}

import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  CoveragePreview,
  CredentialResult,
  EntryRow,
  OverviewResult,
  PageResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export type ActionContext = {
  actor?: string
  region?: string
  deviceCode?: string
  remark?: string
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  context: ActionContext = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({
      action,
      actor: context.actor,
      region: context.region,
      device_code: context.deviceCode,
      remark: context.remark,
    }),
  })
  return await response.json()
}

export async function loadCoverage(
  key: string,
  id: number,
): Promise<CoveragePreview> {
  const response = await request(`/api/${key}/${id}/coverage`)
  if (!response.ok) throw new Error('覆盖核查读取失败')
  return await response.json()
}

export async function loadCredential(
  key: string,
  id: number,
): Promise<CredentialResult> {
  const response = await request(`/api/${key}/${id}/credential`)
  if (!response.ok) throw new Error('发布凭据读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

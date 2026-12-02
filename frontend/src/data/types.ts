/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  coverageActions?: {
    target: string
    checkAction: string
    publishAction: string
  }
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

export type CoverageDevice = {
  设备记录ID?: number
  设备编号: string
  佩戴对象: string
  实际物种: string
  现场组?: string
  部署代号?: string
  部署日期?: string
  设备状态?: string
  原稿已核?: boolean
  待生效更正?: { 申请ID: number; 拟更正为: string; 状态: string }
  原因?: string
}

export type CoverageSpecies = {
  物种: string
  已覆盖: boolean
  缺口: boolean
  可用设备: CoverageDevice[]
  不可用设备: CoverageDevice[]
}

export type CoveragePreview = {
  ok: boolean
  message?: string
  entry_id?: number
  报告年份?: string
  报告期间?: { 开始: string; 结束: string }
  覆盖物种?: string[]
  物种总数?: number
  缺口数?: number
  缺失超过半数?: boolean
  可提交?: boolean
  可发布?: boolean
  拦截口径?: string
  原稿已核设备?: string[]
  物种核查?: CoverageSpecies[]
}

export type CredentialResult = {
  ok: boolean
  message?: string
  entry_id?: number
  status?: string
  已发布?: boolean
  覆盖证据?: CoverageDevice[]
  审核采用设备?: {
    物种: string
    设备编号: string
    部署代号: string
    佩戴对象: string
    现场组: string
    原稿已核: boolean
    归属更正: string
  }[]
  覆盖复核状态?: string
  复核现场组?: string
  复核事项?: Record<string, string | number | boolean>[]
  说明?: string
  发布覆盖凭据?: {
    凭据编号: string
    报告期间: { 开始: string; 结束: string }
    发布时间: string
    发布人: string
    采证口径: string
    缺口?: { 物种: string; 原因: string[] }[]
  } | null
}

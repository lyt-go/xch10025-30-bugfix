<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <select v-model="currentRole" class="role-select">
          <option value="">全部角色</option>
          <option v-for="r in availableRoles" :key="r" :value="r">{{ r }}</option>
        </select>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate" :disabled="!canCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows" :disabled="rows.length === 0">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <!-- 数据链路导航 -->
    <div v-if="crossRefs.length" class="link-nav">
      <span class="link-nav-label">数据链路：</span>
      <template v-for="(ref, i) in crossRefs" :key="ref.module">
        <span v-if="i > 0" class="link-arrow">→</span>
        <a :href="`#/${ref.module}`" class="link-tag">{{ ref.label }}</a>
      </template>
    </div>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item" :class="{ 'legend-active': item.count > 0 }">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <label class="filter-item">
        <span>状态筛选</span>
        <select v-model="filters.status" data-testid="filter-status">
          <option value="">全部状态</option>
          <option v-for="s in meta.statuses" :key="s" :value="s">{{ s }}</option>
        </select>
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块引用</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`"
            :data-status="String(row.status)" :class="{ 'row-abnormal': row.abnormal, 'row-pending': row.pending }">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>
            <span class="status-badge" :class="`status-${String(row.status).replace(/\s/g,'-')}`">
              {{ row.status }}
            </span>
          </td>
          <td class="cross-refs">
            <span v-if="getRowRefs(row).length" class="ref-count" @click="toggleRowRefs(row)">
              {{ getRowRefs(row).length }}个关联
            </span>
            <span v-else class="no-ref">—</span>
          </td>
          <td class="row-actions">
            <button
              v-for="action in getAvailableActions(row)"
              :key="action"
              class="link"
              :class="{ 'action-warn': isWarnAction(action), 'action-disabled': isActionDisabled(action, row) }"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              :disabled="isActionDisabled(action, row)"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="hasCoverageCheck"
              class="link"
              type="button"
              :data-testid="`coverage-${row.id}`"
              @click="openCoverage(row)"
            >
              覆盖核查
            </button>
            <button
              v-if="hasCoverageCheck && row.status === '已发布'"
              class="link"
              type="button"
              :data-testid="`credential-${row.id}`"
              @click="openCredential(row)"
            >
              发布凭据
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 登记表单 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}
            <template v-if="createWarnings[field]">
              <span class="field-warn">{{ createWarnings[field] }}</span>
            </template>
          </span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :required="meta.fields.slice(0, 3).includes(field)"
            @input="onFieldChange(field)"
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 跨模块引用详情面板 -->
    <div v-if="expandedRow" class="ref-panel">
      <h4>{{ meta.entity }} {{ expandedRow.id }} 的跨模块关联</h4>
      <div v-if="getRowRefs(expandedRow).length" class="ref-grid">
        <div v-for="ref in getRowRefs(expandedRow)" :key="ref.module + ref.id" class="ref-card">
          <span class="ref-module">{{ ref.module }}</span>
          <span>#{{ ref.id }}</span>
          <span class="ref-status">{{ ref.status }}</span>
        </div>
      </div>
      <p v-else class="empty-state">暂无跨模块关联</p>
      <button class="btn" @click="expandedRow = null">关闭</button>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="actionMessage" class="action-text">{{ actionMessage }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <!-- 年度总结：逐物种覆盖核查 -->
    <div v-if="coveragePreview" class="panel coverage-panel" data-testid="coverage-preview">
      <header class="panel-head">
        <h4>覆盖核查 · {{ coveragePreview.报告年份 }}（{{ coveragePreview.报告期间?.开始 }} ~ {{ coveragePreview.报告期间?.结束 }}）</h4>
        <button class="btn ghost" type="button" @click="closeCoverage">关闭</button>
      </header>
      <p v-if="!coveragePreview.ok" class="error-text">{{ coveragePreview.message }}</p>
      <template v-else>
        <p class="coverage-summary" :class="{ 'coverage-blocked': coveragePreview.缺失超过半数 }">
          覆盖 {{ coveragePreview.物种总数! - coveragePreview.缺口数! }}/{{ coveragePreview.物种总数 }}，
          缺口 {{ coveragePreview.缺口数 }}
          · {{ coveragePreview.拦截口径 }}
          <strong v-if="coveragePreview.缺失超过半数">已拒绝（缺口超过半数），稿件保留</strong>
          <strong v-else>可发布</strong>
        </p>
        <table class="data-table">
          <thead>
            <tr><th>物种</th><th>结果</th><th>可用设备（佩戴对象 / 部署 / 现场组）</th><th>不可用设备与原因</th></tr>
          </thead>
          <tbody>
            <tr v-for="sp in coveragePreview.物种核查" :key="sp.物种" :class="{ 'row-pending': sp.缺口 }">
              <td>{{ sp.物种 }}</td>
              <td>
                <span class="status-badge" :class="sp.已覆盖 ? 'status-已审核' : 'status-异常数据'">
                  {{ sp.已覆盖 ? '已覆盖' : '缺口' }}
                </span>
              </td>
              <td>
                <div v-for="d in sp.可用设备" :key="d.设备编号" class="device-line">
                  <strong>{{ d.设备编号 }}</strong>
                  {{ d.佩戴对象 }}
                  <span v-if="d.部署代号" class="chip">{{ d.部署代号 }}</span>
                  <span v-if="d.现场组" class="chip">{{ d.现场组 }}</span>
                  <span v-if="d.原稿已核" class="chip chip-ok">原稿已核</span>
                  <span v-if="d.待生效更正" class="chip chip-warn">
                    更正复核中→{{ d.待生效更正.拟更正为 }}（未生效）
                  </span>
                </div>
                <span v-if="!sp.可用设备.length" class="no-ref">无可核设备</span>
              </td>
              <td class="excluded-cell">
                <div v-for="d in sp.不可用设备" :key="d.设备编号" class="excluded-line">
                  {{ d.设备编号 }}（{{ d.佩戴对象 || '—' }}）：{{ d.原因 }}
                </div>
                <span v-if="!sp.不可用设备.length" class="no-ref">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </template>
    </div>

    <!-- 已发布报告：发布覆盖凭据（当次快照，不随设备更新改变） -->
    <div v-if="credential" class="panel coverage-panel" data-testid="credential-panel">
      <header class="panel-head">
        <h4>发布覆盖凭据</h4>
        <button class="btn ghost" type="button" @click="closeCredential">关闭</button>
      </header>
      <p v-if="!credential.ok" class="error-text">{{ credential.message }}</p>
      <template v-else-if="credential.发布覆盖凭据">
        <p class="coverage-summary">
          凭据编号 {{ credential.发布覆盖凭据.凭据编号 }} · 发布人 {{ credential.发布覆盖凭据.发布人 }}
          · {{ credential.发布覆盖凭据.发布时间 }} · {{ credential.发布覆盖凭据.采证口径 }}
        </p>
        <p class="coverage-summary">
          复核：{{ credential.覆盖复核状态 }}
          <span v-if="credential.复核现场组"> · 采证现场组 {{ credential.复核现场组 }}</span>
          · {{ credential.说明 }}
        </p>
        <table class="data-table">
          <thead>
            <tr><th>物种</th><th>设备编号</th><th>实际佩戴对象</th><th>部署</th><th>现场组</th><th>归属状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="u in credential.审核采用设备" :key="u.设备编号">
              <td>{{ u.物种 }}</td>
              <td>{{ u.设备编号 }}</td>
              <td>{{ u.佩戴对象 }}</td>
              <td>{{ u.部署代号 || '—' }}<span v-if="u.原稿已核" class="chip chip-ok">原稿已核</span></td>
              <td>{{ u.现场组 || '—' }}</td>
              <td>{{ u.归属更正 }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="credential.复核事项?.length" class="review-list">
          <h5>复核事项</h5>
          <div v-for="(item, i) in credential.复核事项" :key="i" class="review-item">
            <span class="chip">{{ item['类型'] }}</span>
            <span>{{ item['设备编号'] }}</span>
            <span class="chip" :class="item['状态'] === '已完成' ? 'chip-ok' : 'chip-warn'">{{ item['状态'] }}</span>
            <span v-if="item['更正为新物种']">→ {{ item['更正为新物种'] }}</span>
            <span v-if="item['原因']" class="no-ref">{{ item['原因'] }}</span>
          </div>
        </div>
        <p v-else class="no-ref">暂无复核事项</p>
      </template>
    </div>
  </section>
</template>

<script setup lang="ts">
import { availableRoles, useWorkbench } from '@/composables/useWorkbench'

const props = defineProps<{ moduleKey: string; currentRole?: string }>()
const {
  meta, rows, total, errorMessage, actionMessage, filters, filterFields, showCreate, creating,
  createValues, createWarnings, expandedRow, currentRole, canCreate, crossRefs,
  stats, statusSummary, getRowRefs, toggleRowRefs, getAvailableActions,
  isWarnAction, isActionDisabled, onFieldChange, resetFilters, exportRows,
  openCreate, submitCreate, runAction, reload,
  coveragePreview, coverageEntryId, credential, hasCoverageCheck,
  openCoverage, closeCoverage, openCredential, closeCredential,
} = useWorkbench(() => props.moduleKey, () => props.currentRole ?? '')
</script>

<style scoped>
.link-nav {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 8px 0 12px;
  font-size: 13px;
}
.link-nav-label { color: #50665e; }
.link-arrow { color: #94a3b8; }
.link-tag {
  background: #e6ede7;
  padding: 2px 8px;
  border-radius: 4px;
  color: #175849;
  text-decoration: none;
  font-size: 12px;
}
.link-tag:hover { background: #dce9cc; }
.role-select {
  padding: 6px 10px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  font-size: 13px;
}
.status-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 500;
}
.status-badge.status-已入库, .status-badge.status-信号正常, .status-badge.status-已归档,
.status-badge.status-已审核, .status-badge.status-已报到, .status-badge.status-已确认,
.status-badge.status-已康复, .status-badge.status-已放归, .status-badge.status-已发表,
.status-badge.status-已引用, .status-badge.status-已签发, .status-badge.status-已发布 {
  background: #dcfce7; color: #166534;
}
.status-badge.status-待登记, .status-badge.status-待部署, .status-badge.status-待调查,
.status-badge.status-待普查, .status-badge.status-待救护, .status-badge.status-待采集,
.status-badge.status-待填写, .status-badge.status-待整理, .status-badge.status-待评估,
.status-badge.status-待更新, .status-badge.status-待补充, .status-badge.status-待标注,
.status-badge.status-待复核, .status-badge.status-待分析, .status-badge.status-待立项,
.status-badge.status-待绘制 {
  background: #fef3c7; color: #92400e;
}
.status-badge.status-异常数据, .status-badge.status-需复查, .status-badge.status-需重查,
.status-badge.status-需跟进, .status-badge.status-需更新, .status-badge.status-待维修,
.status-badge.status-待更新 {
  background: #fee2e2; color: #991b1b;
}
.row-abnormal { background: #fff5f5; }
.row-pending { background: #fffbeb; }
.cross-refs { min-width: 6em; }
.ref-count {
  color: #1f6feb;
  cursor: pointer;
  font-size: 12px;
  border-bottom: 1px dashed #1f6feb;
}
.no-ref { color: #94a3b8; }
.ref-panel {
  margin: 12px 0;
  padding: 16px;
  background: #fff;
  border: 1px solid #d8dee6;
  border-radius: 8px;
}
.ref-panel h4 { margin: 0 0 10px; }
.ref-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
.ref-card {
  padding: 6px 10px;
  background: #f1f5f9;
  border-radius: 6px;
  font-size: 12px;
  display: flex;
  gap: 8px;
}
.ref-module { font-weight: 600; color: #175849; }
.ref-status { color: #94a3b8; }
.action-warn { color: #b42318 !important; }
.action-disabled { opacity: 0.4; cursor: not-allowed; }
.field-warn { color: #b45309; font-weight: normal; }
.legend-item { margin-right: 12px; color: #94a3b8; font-size: 12px; }
.legend-active { color: #1f2937; font-weight: 500; }
.action-text { color: #175849; font-size: 12px; flex: 1; }
.panel { margin: 12px 0; padding: 16px; background: #fff; border: 1px solid #d8dee6; border-radius: 8px; }
.panel-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.panel-head h4 { margin: 0; }
.coverage-summary { font-size: 13px; color: #50665e; margin: 6px 0; }
.coverage-summary strong { margin-left: 8px; color: #166534; }
.coverage-blocked strong, .coverage-blocked { color: #b42318; }
.device-line, .excluded-line { font-size: 12px; margin: 2px 0; }
.excluded-line { color: #92400e; }
.excluded-cell { max-width: 26em; }
.chip {
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  border-radius: 8px;
  background: #eef2f6;
  font-size: 11px;
  color: #475569;
}
.chip-ok { background: #dcfce7; color: #166534; }
.chip-warn { background: #fee2e2; color: #991b1b; }
.review-list h5 { margin: 12px 0 6px; }
.review-item { font-size: 12px; margin: 4px 0; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
</style>
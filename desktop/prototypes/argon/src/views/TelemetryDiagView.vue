<script setup>
import { computed } from 'vue';
import {
    AgBadge,
    AgButton,
    AgCard,
    AgEmptyState,
    AgInput,
    AgNotice,
    AgPathPlate,
    AgTabs,
} from '../components/ui';
import { useSyntheticEngine } from '../composables/useSyntheticEngine';
import { REQUEST_LOG_CACHE_LIMIT, REQUEST_LOG_PAGE_LIMIT, REQUEST_LOG_SLOW_MS } from '../contracts/validation';

const engine = useSyntheticEngine();

const tabs = [
    { id: 'events', label: '状态事件', code: 'EVT' },
    { id: 'requests', label: '请求流水', code: 'REQ' },
    { id: 'diagnostics', label: '材料与制品诊断', code: 'DIAG' },
];

const canFollowRequests = computed(() => {
    return ['PREFLIGHT', 'READY', 'DRAINING'].includes(engine.serviceState.value);
});

const followButtonLabel = computed(() => {
    if (!canFollowRequests.value) {
        return '实时跟随已停止';
    }
    return engine.requestFollowPaused.value ? '恢复实时跟随' : '暂停实时跟随';
});

const filteredRequests = computed(() => {
    const filter = engine.requestFilterState;
    const rawQuery = filter.search.trim().toLowerCase();
    const numericTarget = rawQuery.replace(/^#/, '');
    return engine.currentRequestEntries.value.filter((entry) => {
        if (filter.failedOnly && !['error', 'rejected'].includes(entry.status)) {
            return false;
        }
        if (filter.slowOnly && entry.durationMs < REQUEST_LOG_SLOW_MS) {
            return false;
        }
        if (rawQuery) {
            const matchName = entry.name.toLowerCase().includes(rawQuery);
            const matchCmd = entry.command !== null && String(entry.command).includes(numericTarget);
            const matchId = String(entry.id).includes(numericTarget);
            if (!matchName && !matchCmd && !matchId) {
                return false;
            }
        }
        return true;
    });
});

const totalReqPages = computed(() => Math.max(1, Math.ceil(filteredRequests.value.length / REQUEST_LOG_PAGE_LIMIT)));

const safeReqPage = computed(() => {
    const p = engine.requestFilterState.pageIndex;
    return Math.min(Math.max(0, p), totalReqPages.value - 1);
});

const pageRequests = computed(() => {
    const start = safeReqPage.value * REQUEST_LOG_PAGE_LIMIT;
    return filteredRequests.value.slice(start, start + REQUEST_LOG_PAGE_LIMIT);
});

function setSearch(val) {
    engine.requestFilterState.search = val;
    engine.requestFilterState.pageIndex = 0;
}

function toggleFailedOnly() {
    engine.requestFilterState.failedOnly = !engine.requestFilterState.failedOnly;
    engine.requestFilterState.pageIndex = 0;
}

function toggleSlowOnly() {
    engine.requestFilterState.slowOnly = !engine.requestFilterState.slowOnly;
    engine.requestFilterState.pageIndex = 0;
}

function resetReqFilters() {
    engine.requestFilterState.search = '';
    engine.requestFilterState.failedOnly = false;
    engine.requestFilterState.slowOnly = false;
    engine.requestFilterState.pageIndex = 0;
}

function formatClock(iso) {
    return new Date(iso).toLocaleTimeString('zh-CN', { hour12: false });
}

const diagStateTone = computed(() => {
    const st = engine.diagState.value;
    if (st === 'READY') {
        return 'success';
    }
    if (st === 'PREFLIGHT' || st === 'DRAINING') {
        return 'telemetry';
    }
    if (st === 'FAILED') {
        return 'danger';
    }
    return 'neutral';
});
</script>

<template>
    <div class="tel-view">
        <header class="tel-view__head">
            <div>
                <p class="tel-view__eyebrow ag-mono">04 // OBSERVABILITY & READ-ONLY DIAGNOSTICS</p>
                <h1 class="tel-view__title">观测与诊断</h1>
            </div>
            <div class="tel-view__meta">
                <AgBadge tone="neutral">
                    服务实例 · {{ engine.serviceInstanceId.value || '未建立' }}
                </AgBadge>
                <AgBadge :tone="diagStateTone">
                    独立诊断工作进程 · {{ engine.diagState.value }}
                </AgBadge>
            </div>
        </header>

        <AgTabs v-model="engine.telemetryTab.value" :items="tabs" label="观测与诊断分页">
            <!-- TAB 1: EVENTS -->
            <div v-if="engine.telemetryTab.value === 'events'" class="tel-section">
                <AgCard
                    index-label="LEDGER // RUNTIME EVENTS"
                    title="服务与客户端运行事件流"
                    description="记录服务生命周期检查、绑定更新、客户端凭据确认与故障恢复节点。"
                >
                    <ul v-if="engine.events.value.length" class="tel-events">
                        <li v-for="evt in engine.events.value" :key="evt.id" class="tel-events__row">
                            <div class="tel-events__head">
                                <div class="tel-events__badges">
                                    <AgBadge
                                        size="sm"
                                        :tone="evt.level === 'error' ? 'danger' : evt.level === 'warning' ? 'warning' : evt.level === 'success' ? 'success' : 'neutral'"
                                    >
                                        {{ evt.level.toUpperCase() }}
                                    </AgBadge>
                                    <code class="ag-mono tel-events__code">{{ evt.code }}</code>
                                </div>
                                <span class="ag-mono tel-events__time">{{ evt.at }}</span>
                            </div>
                            <strong class="tel-events__title">{{ evt.title }}</strong>
                            <p class="tel-events__detail">{{ evt.detail }}</p>
                        </li>
                    </ul>
                    <AgEmptyState v-else title="暂无运行事件" description="启动服务或刷新状态后将在此按时间倒序呈现。" />
                </AgCard>
            </div>

            <!-- TAB 2: REQUEST LOG -->
            <div v-else-if="engine.telemetryTab.value === 'requests'" class="tel-section">
                <AgCard
                    index-label="TRACE // LOCAL REQUEST STREAM"
                    title="本机请求摘要流水"
                    :description="`保留上限 ${REQUEST_LOG_CACHE_LIMIT.toLocaleString('zh-CN')} 条 · 每页 ${REQUEST_LOG_PAGE_LIMIT} 条`"
                >
                    <template #action>
                        <AgButton
                            :variant="engine.requestFollowPaused.value ? 'primary' : 'secondary'"
                            size="sm"
                            :disabled="!canFollowRequests"
                            @click="engine.requestFollowPaused.value = !engine.requestFollowPaused.value"
                        >
                            {{ followButtonLabel }}
                        </AgButton>
                        <AgButton
                            variant="secondary"
                            size="sm"
                            :busy="engine.requestLoading.value"
                            :disabled="engine.requestLoading.value || !engine.serviceInstanceId.value"
                            @click="engine.refreshRequests"
                        >
                            刷新流水
                        </AgButton>
                    </template>

                    <AgNotice
                        v-if="!canFollowRequests"
                        tone="neutral"
                        title="实时跟随已随服务停止"
                    >
                        服务停止后已保存最终排空尾日志，实时跟随自动停用；再次启动新服务实例后将恢复。
                    </AgNotice>

                    <AgNotice
                        v-if="engine.requestDropped.value > 0"
                        tone="warning"
                        :title="`缓冲区裁剪提示（保留上限 ${REQUEST_LOG_CACHE_LIMIT.toLocaleString('zh-CN')} 条）`"
                    >
                        本次实例运行期间累计丢弃更早的 {{ engine.requestDropped.value }} 条历史摘要条目，完整细节可查阅本地运行日志目录。
                    </AgNotice>

                    <div class="req-toolbar">
                        <div class="req-toolbar__search">
                            <AgInput
                                :model-value="engine.requestFilterState.search"
                                label="按 #指令号 或 端点名称 过滤"
                                placeholder="如：4102 / inventory / graceful"
                                @update:model-value="setSearch"
                            />
                        </div>
                        <div class="req-toolbar__toggles" role="group" aria-label="快捷筛选">
                            <AgButton
                                :variant="engine.requestFilterState.failedOnly ? 'danger' : 'secondary'"
                                size="sm"
                                :aria-pressed="engine.requestFilterState.failedOnly ? 'true' : 'false'"
                                @click="toggleFailedOnly"
                            >
                                仅看失败请求
                            </AgButton>
                            <AgButton
                                :variant="engine.requestFilterState.slowOnly ? 'telemetry' : 'secondary'"
                                size="sm"
                                :aria-pressed="engine.requestFilterState.slowOnly ? 'true' : 'false'"
                                @click="toggleSlowOnly"
                            >
                                慢请求 (≥ {{ REQUEST_LOG_SLOW_MS }} ms)
                            </AgButton>
                        </div>
                    </div>

                    <div v-if="pageRequests.length" class="req-table-wrap">
                        <table class="req-table" aria-label="请求摘要流水表">
                            <thead>
                                <tr>
                                    <th>序号</th>
                                    <th>时间</th>
                                    <th>通道 / 指令</th>
                                    <th>接口摘要名称</th>
                                    <th>状态</th>
                                    <th>耗时</th>
                                    <th>结果码 / 原因</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-for="item in pageRequests" :key="item.id">
                                    <td class="ag-mono">#{{ item.id }}</td>
                                    <td class="ag-mono">{{ formatClock(item.at) }}</td>
                                    <td class="ag-mono">
                                        {{ item.transport.toUpperCase() }}{{ item.command !== null ? ` #${item.command}` : '' }}
                                    </td>
                                    <td class="req-table__name ag-mono">{{ item.name }}</td>
                                    <td>
                                        <AgBadge
                                            size="sm"
                                            :tone="item.status === 'ok' ? 'success' : item.status === 'rejected' ? 'warning' : 'danger'"
                                        >
                                            {{ item.status === 'ok' ? 'OK' : item.status === 'rejected' ? 'REJECTED' : 'ERROR' }}
                                        </AgBadge>
                                    </td>
                                    <td
                                        class="ag-mono"
                                        :class="{ 'req-table__slow': item.durationMs >= REQUEST_LOG_SLOW_MS }"
                                    >
                                        {{ item.durationMs.toLocaleString('zh-CN') }} ms
                                    </td>
                                    <td class="ag-mono req-table__err">
                                        {{ item.error ? item.error : (item.resultCode !== null ? `code=${item.resultCode}` : '—') }}
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                    <AgEmptyState
                        v-else
                        title="无匹配请求条目"
                        description="请调整搜索关键字或关闭失败/慢请求筛选条件。"
                    >
                        <template #action>
                            <AgButton variant="secondary" size="sm" @click="resetReqFilters">
                                清除筛选条件
                            </AgButton>
                        </template>
                    </AgEmptyState>

                    <footer class="req-foot">
                        <span class="ag-mono req-foot__meta">
                            匹配 {{ filteredRequests.length }} 条 · 最近更新 {{ engine.requestLastUpdated.value }}
                        </span>
                        <div class="req-foot__pager">
                            <AgButton
                                variant="secondary"
                                size="sm"
                                :disabled="safeReqPage <= 0"
                                @click="engine.requestFilterState.pageIndex = Math.max(0, safeReqPage - 1)"
                            >
                                上一页
                            </AgButton>
                            <span class="ag-mono req-foot__page">{{ safeReqPage + 1 }} / {{ totalReqPages }}</span>
                            <AgButton
                                variant="secondary"
                                size="sm"
                                :disabled="safeReqPage >= totalReqPages - 1"
                                @click="engine.requestFilterState.pageIndex = Math.min(totalReqPages - 1, safeReqPage + 1)"
                            >
                                下一页
                            </AgButton>
                        </div>
                    </footer>
                </AgCard>
            </div>

            <!-- TAB 3: INDEPENDENT DIAGNOSTICS -->
            <div v-else class="tel-section">
                <AgCard
                    index-label="WORKER // INDEPENDENT SANDBOX"
                    title="独立只读诊断进程"
                    description="独立生命周期只读诊断，不改变当前游戏服务与正式绑定。"
                >
                    <template #action>
                        <AgButton
                            v-if="engine.diagState.value !== 'READY'"
                            variant="telemetry"
                            size="sm"
                            :busy="engine.diagBusy.value === 'start'"
                            :disabled="Boolean(engine.diagBusy.value)"
                            @click="engine.startDiagWorker"
                        >
                            启动诊断进程
                        </AgButton>
                        <AgButton
                            v-else
                            variant="secondary"
                            size="sm"
                            :busy="engine.diagBusy.value === 'stop'"
                            :disabled="Boolean(engine.diagBusy.value)"
                            @click="engine.stopDiagWorker"
                        >
                            停止诊断进程
                        </AgButton>
                    </template>

                    <AgNotice
                        v-if="engine.diagError.value"
                        tone="danger"
                        title="只读诊断反馈"
                    >
                        {{ engine.diagError.value.detail }}
                    </AgNotice>

                    <div class="diag-worker-meta">
                        <div class="diag-kv">
                            <span>DIAG WORKER ID</span>
                            <strong class="ag-mono">{{ engine.diagInstanceId.value || '—' }}</strong>
                        </div>
                        <div class="diag-kv">
                            <span>ISOLATION INVARIANT</span>
                            <strong>只读校验 · 不写入正式目录、存档或游戏进程</strong>
                        </div>
                    </div>
                </AgCard>

                <!-- Client Read-Only Inventory -->
                <AgCard
                    index-label="INVENTORY // CLIENT READ-ONLY"
                    title="客户端清单与 SHA-256 摘要检查"
                >
                    <template #action>
                        <AgButton
                            variant="secondary"
                            size="sm"
                            :busy="engine.diagBusy.value === 'client'"
                            :disabled="engine.diagState.value !== 'READY' || Boolean(engine.diagBusy.value)"
                            @click="engine.inspectDiagClient(false)"
                        >
                            读取客户端清单
                        </AgButton>
                        <AgButton
                            variant="ghost"
                            size="sm"
                            :disabled="engine.diagState.value !== 'READY' || Boolean(engine.diagBusy.value)"
                            @click="engine.inspectDiagClient(true)"
                        >
                            模拟缺索引目录
                        </AgButton>
                    </template>

                    <template v-if="engine.diagClientInventory.value">
                        <AgPathPlate
                            label="已诊断客户端根目录"
                            :path="engine.diagClientInventory.value.root"
                            status="verified"
                            :status-text="`版本 ${engine.diagClientInventory.value.identity.versionName} (${engine.diagClientInventory.value.identity.appVersion}/${engine.diagClientInventory.value.identity.buildCode})`"
                        />

                        <div class="diag-cards">
                            <div class="diag-box">
                                <span class="ag-mono diag-box__label">INDEX64 MANIFEST</span>
                                <strong class="ag-mono">{{ engine.diagClientInventory.value.index.path }}</strong>
                                <span class="ag-mono diag-box__sub">
                                    {{ engine.diagClientInventory.value.index.entryCount.toLocaleString('zh-CN') }} 条索引 ·
                                    {{ (engine.diagClientInventory.value.index.size / 1048576).toFixed(2) }} MiB
                                </span>
                                <code class="ag-mono diag-box__hash">sha256: {{ engine.diagClientInventory.value.index.sha256 }}</code>
                            </div>

                            <div class="diag-box">
                                <span class="ag-mono diag-box__label">SCRIPTS PAYLOAD</span>
                                <strong class="ag-mono">{{ engine.diagClientInventory.value.scripts.path }}</strong>
                                <span class="ag-mono diag-box__sub">
                                    MD5 一致 ({{ engine.diagClientInventory.value.scripts.md5 === engine.diagClientInventory.value.scripts.expectedMd5 ? 'MATCH' : 'MISMATCH' }})
                                </span>
                                <code class="ag-mono diag-box__hash">sha256: {{ engine.diagClientInventory.value.scripts.sha256 }}</code>
                            </div>
                        </div>

                        <ul class="diag-candidates">
                            <li v-for="c in engine.diagClientInventory.value.indexCandidates" :key="c.path" class="diag-candidates__row">
                                <code class="ag-mono">{{ c.path }}</code>
                                <AgBadge size="sm" :tone="c.canonicalMatch ? 'success' : 'neutral'">
                                    {{ c.canonicalMatch ? '标准主匹配' : '历史备份候选' }}
                                </AgBadge>
                            </li>
                        </ul>
                    </template>
                    <AgEmptyState
                        v-else
                        title="未获取到客户端只读清单"
                        description="请先启动独立诊断进程并选择完整的官服客户端目录。"
                    />
                </AgCard>

                <!-- Bundle Static Manifest & Schema Closure -->
                <AgCard
                    index-label="BUNDLE // STATIC & SCHEMA CLOSURE"
                    title="制品清单元组与协议闭环校验"
                    :accent="true"
                >
                    <template #action>
                        <AgButton
                            variant="secondary"
                            size="sm"
                            :busy="engine.diagBusy.value === 'bundle'"
                            :disabled="engine.diagState.value !== 'READY' || Boolean(engine.diagBusy.value)"
                            @click="engine.inspectDiagBundle(false)"
                        >
                            校验完整制品 (10/10)
                        </AgButton>
                        <AgButton
                            variant="ghost"
                            size="sm"
                            :disabled="engine.diagState.value !== 'READY' || Boolean(engine.diagBusy.value)"
                            @click="engine.inspectDiagBundle(true)"
                        >
                            模拟缺 role 降级态
                        </AgButton>
                    </template>

                    <AgNotice
                        tone="warning"
                        title="核心边界声明：manifest 摘要齐全 ≠ 大厅或业务通过"
                    >
                        当前报告 <code class="ag-mono">businessReady: {{ String(engine.diagBundleReport.value.businessReady) }}</code>，
                        <code class="ag-mono">declaredHallPassed: {{ String(engine.diagBundleReport.value.declaredHallPassed) }}</code>。
                        静态闭环仅证明 10 个制品角色摘要齐全与 Schema 引用闭合，不代表真实客户端已完成实机大厅验收。
                    </AgNotice>

                    <div class="diag-bundle-grid">
                        <div class="diag-box">
                            <span class="ag-mono diag-box__label">TUPLE & STATE</span>
                            <strong class="ag-mono">{{ engine.diagBundleReport.value.tupleId }}</strong>
                            <div class="diag-bundle-badges">
                                <AgBadge size="sm" :tone="engine.diagBundleReport.value.manifestComplete ? 'success' : 'warning'">
                                    制品角色 {{ engine.diagBundleReport.value.artifactsVerified }} / 10
                                </AgBadge>
                                <AgBadge size="sm" tone="warning">
                                    businessReady: false
                                </AgBadge>
                            </div>
                        </div>

                        <div class="diag-box">
                            <span class="ag-mono diag-box__label">SCHEMA CLOSURE</span>
                            <strong class="ag-mono">
                                {{ engine.diagBundleReport.value.schema.messages.toLocaleString('zh-CN') }} Messages ·
                                {{ engine.diagBundleReport.value.schema.fields.toLocaleString('zh-CN') }} Fields ·
                                {{ engine.diagBundleReport.value.schema.closedRefs.toLocaleString('zh-CN') }} Closed Refs
                            </strong>
                            <code class="ag-mono diag-box__hash">sha256: {{ engine.diagBundleReport.value.schema.sha256 }}</code>
                        </div>
                    </div>

                    <ul v-if="engine.diagBundleReport.value.issues.length" class="diag-issues">
                        <li v-for="issue in engine.diagBundleReport.value.issues" :key="issue" class="diag-issues__item ag-mono">
                            ▲ {{ issue }}
                        </li>
                    </ul>
                </AgCard>
            </div>
        </AgTabs>
    </div>
</template>

<style scoped>
.tel-view {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.tel-view__head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding-bottom: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.tel-view__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.tel-view__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.tel-view__meta {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.tel-section {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.tel-events {
    display: grid;
    gap: 10px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.tel-events__row {
    display: grid;
    gap: 5px;
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.tel-events__head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
}

.tel-events__badges {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.tel-events__code,
.tel-events__time {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.tel-events__title {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
}

.tel-events__detail {
    margin: 0;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    line-height: 1.55;
}

.req-toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--ag-space-3);
}

.req-toolbar__search {
    min-width: 220px;
    flex: 1 1 260px;
}

.req-toolbar__toggles {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.req-table-wrap {
    overflow-x: auto;
    min-width: 0;
}

.req-table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--ag-text-xs);
}

.req-table th,
.req-table td {
    padding: 9px 10px;
    border-bottom: 1px solid var(--ag-border);
    text-align: left;
    white-space: nowrap;
}

.req-table th {
    color: var(--ag-ink-muted);
    font-weight: 600;
}

.req-table__name {
    min-width: 170px;
    white-space: normal;
    overflow-wrap: anywhere;
    color: var(--ag-ink-primary);
}

.req-table__slow {
    color: var(--ag-warning);
    font-weight: 700;
}

.req-table__err {
    color: var(--ag-ink-secondary);
}

.req-foot {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding-top: var(--ag-space-2);
}

.req-foot__meta,
.req-foot__page {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.req-foot__pager {
    display: flex;
    align-items: center;
    gap: var(--ag-space-2);
}

.diag-worker-meta {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-3);
}

.diag-kv {
    display: grid;
    gap: 4px;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.diag-kv span {
    color: var(--ag-ink-muted);
    font-family: var(--ag-font-mono);
    font-size: var(--ag-text-micro);
}

.diag-kv strong {
    font-size: var(--ag-text-xs);
    color: var(--ag-ink-primary);
}

.diag-cards,
.diag-bundle-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-3);
}

.diag-box {
    display: grid;
    min-width: 0;
    gap: 6px;
    padding: 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.diag-box__label {
    color: var(--ag-telemetry);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.1em;
}

.diag-box__sub {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
}

.diag-box__hash {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    overflow-wrap: anywhere;
}

.diag-candidates {
    display: grid;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.diag-candidates__row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 8px 10px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
    font-size: var(--ag-text-xs);
}

.diag-bundle-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}

.diag-issues {
    display: grid;
    gap: 4px;
    margin: 0;
    padding: 10px 12px;
    border: 1px solid color-mix(in srgb, var(--ag-warning) 50%, var(--ag-border));
    border-radius: var(--ag-radius-sm);
    background: var(--ag-warning-soft);
    list-style: none;
}

.diag-issues__item {
    color: var(--ag-warning);
    font-size: var(--ag-text-xs);
}

@media (max-width: 760px) {
    .diag-worker-meta,
    .diag-cards,
    .diag-bundle-grid {
        grid-template-columns: minmax(0, 1fr);
    }
}
</style>
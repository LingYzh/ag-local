<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApEmptyState from './ApEmptyState.vue'
import ApNotice from './ApNotice.vue'
import { REQUEST_LOG_CACHE_LIMIT, REQUEST_LOG_PAGE_LIMIT, REQUEST_LOG_SLOW_MS } from '../../shared/request-log-contracts'
import type { RequestLogEntry } from '../../shared/request-log-contracts'

interface Props {
    entries: RequestLogEntry[]
    sessionAvailable: boolean
    paused: boolean
    busy?: boolean
    dropped?: number
    errorText?: string | null
    lastUpdatedLabel?: string | null
    canFollow?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    busy: false,
    dropped: 0,
    errorText: null,
    lastUpdatedLabel: null,
    canFollow: true,
})

const emit = defineEmits<{
    refresh: []
    'update:paused': [paused: boolean]
}>()

const search = ref('')
const failedOnly = ref(false)
const slowOnly = ref(false)
const pageIndex = ref(0)
const hasFilters = computed(() => search.value.trim().length > 0 || failedOnly.value || slowOnly.value)
const emptyTitle = computed(() => props.sessionAvailable ? '本次实例暂无请求记录' : '尚无服务会话')
const emptyDescription = computed(() => props.sessionAvailable
    ? '收到本地接口请求后，安全元信息会显示在这里。'
    : '启动本地服务后，请求流水会按实例单独记录。')
const retainedEntries = computed(() => [...props.entries]
    .sort((left, right) => right.id - left.id)
    .slice(0, REQUEST_LOG_CACHE_LIMIT))

const filteredEntries = computed(() => {
    const rawNeedle = search.value.trim().toLocaleLowerCase()
    const needle = rawNeedle.replace(/^#/, '')
    return retainedEntries.value.filter((entry) => {
        if (failedOnly.value && entry.status === 'ok') return false
        if (slowOnly.value && entry.durationMs < REQUEST_LOG_SLOW_MS) return false
        if (!needle) return true
        return [entry.command === null ? '' : String(entry.command), entry.name]
            .some((value) => value.toLocaleLowerCase().includes(needle))
    })
})
const pageCount = computed(() => Math.max(1, Math.ceil(filteredEntries.value.length / REQUEST_LOG_PAGE_LIMIT)))
const visibleEntries = computed(() => filteredEntries.value.slice(
    pageIndex.value * REQUEST_LOG_PAGE_LIMIT,
    (pageIndex.value + 1) * REQUEST_LOG_PAGE_LIMIT,
))

watch([search, failedOnly, slowOnly], () => { pageIndex.value = 0 })
watch(filteredEntries, () => {
    pageIndex.value = Math.min(pageIndex.value, Math.max(0, pageCount.value - 1))
})

function formatTime(value: string): string {
    const timestamp = Date.parse(value)
    if (!Number.isFinite(timestamp)) return '—'
    return new Date(timestamp).toLocaleString('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
    })
}

function transportLabel(transport: RequestLogEntry['transport']): string {
    const labels: Record<RequestLogEntry['transport'], string> = {
        game: '游戏协议',
        http: 'HTTP',
        battle: '战斗',
    }
    return labels[transport]
}

function statusLabel(status: RequestLogEntry['status']): string {
    const labels: Record<RequestLogEntry['status'], string> = {
        ok: '成功',
        rejected: '拒绝',
        error: '错误',
    }
    return labels[status]
}

function statusTone(status: RequestLogEntry['status']) {
    if (status === 'ok') return 'success'
    return status === 'rejected' ? 'warning' : 'danger'
}
</script>

<template>
    <section class="ap-request-log" aria-labelledby="request-log-title">
        <header class="ap-request-log__heading">
            <div>
                <p class="ap-request-log__eyebrow ag-mono">TELEMETRY // LOOPBACK REQUESTS</p>
                <h2 id="request-log-title">请求流水</h2>
                <p class="ap-request-log__description">
                    仅显示安全接口标识与结果元信息；不包含原始内容、令牌或账号信息。
                </p>
            </div>
            <ApBadge tone="telemetry">只读 · 保留 {{ REQUEST_LOG_CACHE_LIMIT.toLocaleString('zh-CN') }} 条</ApBadge>
        </header>

        <div class="ap-request-log__toolbar">
            <label class="ap-request-log__search">
                <span>检索编号或安全名称</span>
                <input
                    v-model="search"
                    type="search"
                    class="ag-mono"
                    placeholder="输入编号（如 #7204）或安全名称"
                    autocomplete="off"
                    spellcheck="false"
                />
            </label>

            <div class="ap-request-log__filters" aria-label="请求过滤器">
                <button
                    type="button"
                    class="ap-request-log__filter"
                    :class="{ 'ap-request-log__filter--active': failedOnly }"
                    :aria-pressed="failedOnly"
                    @click="failedOnly = !failedOnly"
                >
                    失败请求
                </button>
                <button
                    type="button"
                    class="ap-request-log__filter"
                    :class="{ 'ap-request-log__filter--active': slowOnly }"
                    :aria-pressed="slowOnly"
                    @click="slowOnly = !slowOnly"
                >
                    慢请求 ≥ 1 秒
                </button>
            </div>

            <div class="ap-request-log__actions">
                <ApButton
                    variant="ghost"
                    size="sm"
                    :disabled="props.busy || !props.sessionAvailable"
                    @click="emit('refresh')"
                >
                    刷新流水
                </ApButton>
                <ApButton
                    variant="secondary"
                    size="sm"
                    :disabled="!props.sessionAvailable || !props.canFollow"
                    :aria-label="!props.canFollow ? '实时跟随已停止' : props.paused ? '继续跟随请求流水' : '暂停跟随请求流水'"
                    @click="emit('update:paused', !props.paused)"
                >
                    {{ !props.canFollow ? '实时跟随已停止' : props.paused ? '继续跟随' : '暂停跟随' }}
                </ApButton>
            </div>
        </div>

        <p class="ap-request-log__meta ag-mono" aria-live="polite">
            当前显示 {{ visibleEntries.length }} 条 · 筛选 {{ filteredEntries.length }} 条 · 保留 {{ retainedEntries.length }} 条（最多 {{ REQUEST_LOG_CACHE_LIMIT }}） · 慢请求阈值 1 秒
            <span v-if="props.lastUpdatedLabel">· 更新于 {{ props.lastUpdatedLabel }}</span>
        </p>

        <div v-if="pageCount > 1" class="ap-request-log__pagination" aria-label="请求流水分页">
            <ApButton variant="secondary" size="sm" :disabled="pageIndex === 0" @click="pageIndex -= 1">上一页</ApButton>
            <span class="ag-mono">第 {{ pageIndex + 1 }} / {{ pageCount }} 页</span>
            <ApButton variant="secondary" size="sm" :disabled="pageIndex + 1 >= pageCount" @click="pageIndex += 1">下一页</ApButton>
        </div>

        <ApNotice v-if="props.errorText" tone="warning" title="请求流水暂不可用">
            {{ props.errorText }}
        </ApNotice>
        <ApNotice v-if="props.dropped > 0" tone="warning" title="部分未读记录已轮换">
            本次会话有 {{ props.dropped }} 条记录早于当前保留窗口；当前已显示的流水仍可继续检索。
        </ApNotice>

        <div v-if="visibleEntries.length" class="ap-request-log__table-wrap">
            <table class="ap-request-log__table">
                <thead>
                    <tr>
                        <th scope="col">时间</th>
                        <th scope="col">接口</th>
                        <th scope="col">结果</th>
                        <th scope="col" class="ap-request-log__duration-heading">耗时</th>
                    </tr>
                </thead>
                <tbody>
                    <tr v-for="entry in visibleEntries" :key="entry.id">
                        <td>
                            <time class="ag-mono ap-request-log__time" :datetime="entry.at">{{ formatTime(entry.at) }}</time>
                        </td>
                        <td>
                            <div class="ap-request-log__interface">
                                <ApBadge size="sm" tone="telemetry">{{ transportLabel(entry.transport) }}</ApBadge>
                                <code class="ag-mono">
                                    <template v-if="entry.command !== null">#{{ entry.command }}</template>
                                    <span v-if="entry.command !== null"> · </span>{{ entry.name }}
                                </code>
                            </div>
                        </td>
                        <td>
                            <div class="ap-request-log__result">
                                <ApBadge size="sm" :tone="statusTone(entry.status)">{{ statusLabel(entry.status) }}</ApBadge>
                                <span v-if="entry.resultCode !== null" class="ap-request-log__result-code ag-mono">
                                    结果码 {{ entry.resultCode }}
                                </span>
                                <code v-if="entry.error" class="ap-request-log__error ag-mono">{{ entry.error }}</code>
                            </div>
                        </td>
                        <td class="ap-request-log__duration ag-mono">
                            <span :class="{ 'ap-request-log__duration--slow': entry.durationMs >= REQUEST_LOG_SLOW_MS }">
                                {{ entry.durationMs.toLocaleString('zh-CN') }} ms
                            </span>
                        </td>
                    </tr>
                </tbody>
            </table>
        </div>

        <ApEmptyState
            v-else
            :title="props.busy ? '正在读取请求流水' : hasFilters ? '没有匹配的请求' : emptyTitle"
            :description="props.busy
                ? '正在读取本次实例的安全接口摘要。'
                : hasFilters
                    ? '调整检索条件或关闭过滤器后查看其他记录。'
                    : emptyDescription"
        />
    </section>
</template>

<style scoped>
.ap-request-log {
    display: grid;
    min-width: 0;
    gap: 14px;
}

.ap-request-log__heading,
.ap-request-log__toolbar,
.ap-request-log__actions,
.ap-request-log__filters {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 12px;
}

.ap-request-log__heading {
    flex-wrap: wrap;
    justify-content: space-between;
    padding-bottom: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.ap-request-log__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ap-request-log__heading h2 {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.45rem;
    font-weight: 600;
}

.ap-request-log__description,
.ap-request-log__meta {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
}

.ap-request-log__toolbar {
    flex-wrap: wrap;
    align-items: flex-end;
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
}

.ap-request-log__search {
    display: grid;
    min-width: min(240px, 100%);
    flex: 1 1 220px;
    gap: 6px;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    font-weight: 600;
}

.ap-request-log__search input {
    width: 100%;
    min-height: 38px;
    padding: 8px 10px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    outline: none;
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
}

.ap-request-log__search input:focus-visible {
    border-color: var(--ag-focus-color);
    box-shadow: var(--ag-focus-ring);
}

.ap-request-log__filters {
    flex: 0 1 auto;
    flex-wrap: wrap;
    gap: 8px;
}

.ap-request-log__filter {
    min-height: 36px;
    padding: 6px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    font-weight: 600;
    transition: background-color var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease, border-color var(--ag-duration-fast) ease;
}

.ap-request-log__filter:hover {
    border-color: var(--ag-border-strong);
    color: var(--ag-ink-primary);
}

.ap-request-log__filter--active {
    border-color: var(--ag-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.ap-request-log__actions {
    flex-wrap: wrap;
}

.ap-request-log__pagination {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 10px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-request-log__table-wrap {
    overflow-x: auto;
    min-width: 0;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
}

.ap-request-log__table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--ag-text-sm);
}

.ap-request-log__table th,
.ap-request-log__table td {
    padding: 10px 14px;
    border-bottom: 1px solid var(--ag-border);
    text-align: left;
    vertical-align: middle;
}

.ap-request-log__table th {
    background: var(--ag-bg-recessed);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    font-weight: 600;
    white-space: nowrap;
}

.ap-request-log__table tbody tr:last-child td {
    border-bottom: 0;
}

.ap-request-log__table tbody tr:hover {
    background: var(--ag-bg-hover);
}

.ap-request-log__time {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    white-space: nowrap;
}

.ap-request-log__interface,
.ap-request-log__result {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ap-request-log__interface code {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-xs);
    overflow-wrap: anywhere;
}

.ap-request-log__result-code {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ap-request-log__error {
    color: var(--ag-danger);
    font-size: var(--ag-text-xs);
}

.ap-request-log__duration-heading,
.ap-request-log__duration {
    text-align: right;
    white-space: nowrap;
}

.ap-request-log__duration {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
}

.ap-request-log__duration--slow {
    color: var(--ag-warning);
    font-weight: 700;
}
</style>

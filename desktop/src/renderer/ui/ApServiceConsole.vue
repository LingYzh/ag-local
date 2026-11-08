<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, useId, watch } from 'vue'
import { UButton, UCard, UDialog, UListItem, UScrollArea } from '@lingyzh/ui'
import { UList } from './library-list'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApClientLauncher from './ApClientLauncher.vue'
import ApEmptyState from './ApEmptyState.vue'
import ApEventList from './ApEventList.vue'
import ApIcon from './ApIcon.vue'
import ApTabs from './ApTabs.vue'
import ApNotice from './ApNotice.vue'
import type { ApBadgeTone } from './ApBadge.vue'
import type { ApServiceEvent } from './ApEventList.vue'
import type { ApIconName } from './ApIcon.vue'
import type { ApClientLaunchState } from './ApClientLauncher.vue'

export type ApServiceConsoleState =
    | 'stopped'
    | 'checking'
    | 'starting'
    | 'running'
    | 'stopping'
    | 'failed'
    | 'external'

export interface ApServiceEndpoint {
    id: string
    label: string
    address: string
    ready: boolean
}

export type ApServiceConsoleSection = 'overview' | 'gm' | 'events' | 'environment' | 'materials'

interface Props {
    state: ApServiceConsoleState
    canStart: boolean
    canStop: boolean
    endpoints: ApServiceEndpoint[]
    events: ApServiceEvent[]
    busy?: boolean
    instanceId?: string | null
    manifestShort?: string | null
    uptimeLabel?: string
    targetVersion?: string | null
    saveRevision?: number | null
    transactionCount?: number | null
    saveUpdatedLabel?: string
    saveVerified?: boolean
    errorText?: string | null
    preview?: boolean
    dark?: boolean
    clientState?: ApClientLaunchState
    clientCanLaunch?: boolean
    clientBusy?: boolean
    clientErrorText?: string | null
    clientStartedAtLabel?: string | null
    serviceReady?: boolean
    canConfigure?: boolean
    previewSection?: ApServiceConsoleSection
}

const props = withDefaults(defineProps<Props>(), {
    busy: false,
    instanceId: null,
    manifestShort: null,
    uptimeLabel: '—',
    targetVersion: null,
    saveRevision: null,
    transactionCount: null,
    saveUpdatedLabel: '—',
    saveVerified: false,
    errorText: null,
    preview: false,
    dark: false,
    clientState: 'idle',
    clientCanLaunch: false,
    clientBusy: false,
    clientErrorText: null,
    clientStartedAtLabel: null,
    serviceReady: false,
    canConfigure: false,
    previewSection: undefined,
})

const emit = defineEmits<{
    start: []
    stop: []
    refresh: []
    help: []
    components: []
    theme: [dark: boolean]
    'launch-client': []
    configure: []
    'requests-visible': [visible: boolean]
    'section-change': [section: ApServiceConsoleSection]
}>()

defineSlots<{
    environment?: () => unknown
    materials?: () => unknown
    gm?: () => unknown
    requests?: () => unknown
}>()

const sections: Array<{ id: ApServiceConsoleSection; label: string; icon: ApIconName }> = [
    { id: 'overview', label: '服务总览', icon: 'overview' },
    { id: 'gm', label: 'GM 工作台', icon: 'archive' },
    { id: 'events', label: '运行记录', icon: 'events' },
    { id: 'environment', label: '环境与存档', icon: 'archive' },
    { id: 'materials', label: '材料检查', icon: 'materials' },
]

const activeSection = ref<ApServiceConsoleSection>(props.previewSection ?? 'overview')
const activeLogSection = ref('events')
const logSections = [
    { id: 'events', label: '状态事件' },
    { id: 'requests', label: '请求流水' },
]
const helpOpen = ref(false)
const helpTrigger = ref<HTMLElement | null>(null)
const helpDialogContent = ref<HTMLElement | null>(null)
const activeTab = computed(() => sections.find((section) => section.id === activeSection.value) ?? sections[0])
const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const tabPanelId = `ap-service-console-panel-${safeId}`
const progressSteps = ['检查环境', '启动服务', '更新绑定', '可以启动客户端']
const clientServiceLockStates: ApClientLaunchState[] = ['checking', 'credentials', 'launching', 'running', 'unknown']
let focusRestoreTimer: number | undefined

watch([activeSection, activeLogSection], ([section, logSection]) => {
    emit('requests-visible', section === 'events' && logSection === 'requests')
}, { immediate: true })

watch(() => props.previewSection, (section) => {
    if (section && section !== activeSection.value) {
        activeSection.value = section
    }
})

watch(activeSection, (section) => {
    emit('section-change', section)
})

watch(helpOpen, async (open) => {
    if (focusRestoreTimer !== undefined) {
        window.clearTimeout(focusRestoreTimer)
        focusRestoreTimer = undefined
    }

    if (open) {
        await nextTick()
        requestAnimationFrame(() => {
            helpDialogContent.value?.querySelector<HTMLElement>('button:not(:disabled)')?.focus()
        })
        return
    }

    focusRestoreTimer = window.setTimeout(() => {
        helpTrigger.value?.querySelector<HTMLElement>('button:not(:disabled)')?.focus()
    }, 250)
})

onUnmounted(() => {
    if (focusRestoreTimer !== undefined) {
        window.clearTimeout(focusRestoreTimer)
    }
})

function tabId(section: ApServiceConsoleSection) {
    return `ap-service-console-tab-${safeId}-${section}`
}

const stateLabel = computed(() => {
    const labels: Record<ApServiceConsoleState, string> = {
        stopped: '已停止',
        checking: '正在检查',
        starting: '正在启动',
        running: '运行中',
        stopping: '正在停止',
        failed: '需要处理',
        external: '由其他窗口运行',
    }

    return labels[props.state]
})

const stateTone = computed<ApBadgeTone>(() => {
    if (props.state === 'running') {
        return 'success'
    }

    if (props.state === 'failed') {
        return 'danger'
    }

    if (props.state === 'checking' || props.state === 'starting' || props.state === 'stopping') {
        return 'accent'
    }

    return 'neutral'
})

const stateDescription = computed(() => {
    if (props.state === 'running') {
        return '服务与客户端绑定已就绪，可以启动本地客户端。'
    }

    if (props.state === 'checking') {
        return '正在检查本机运行环境。'
    }

    if (props.state === 'starting') {
        return '服务启动请求正在处理。'
    }

    if (props.state === 'stopping') {
        return '服务停止请求正在处理。'
    }

    if (props.state === 'failed') {
        return props.errorText || '启动流程未完成。查看运行记录或重新检查。'
    }

    if (props.state === 'external') {
        return '检测到由另一窗口管理的实例；当前窗口无法停止该实例。'
    }

    return '服务尚未运行。'
})

const isTransitioning = computed(() => {
    return props.state === 'checking' || props.state === 'starting' || props.state === 'stopping'
})

const clientPreventsServiceStop = computed(() => {
    return props.clientBusy || clientServiceLockStates.includes(props.clientState)
})

const mainActionLabel = computed(() => {
    if (props.state === 'running') {
        return clientPreventsServiceStop.value ? '请先退出游戏客户端' : '停止服务'
    }

    if (props.state === 'checking') {
        return '正在检查…'
    }

    if (props.state === 'starting') {
        return '正在启动…'
    }

    if (props.state === 'stopping') {
        return '正在停止…'
    }

    if (props.state === 'failed') {
        return props.canStart ? '重试启动' : '重新检查'
    }

    if (props.state === 'external') {
        return '其他窗口运行中'
    }

    return props.canStart ? '启动服务' : '暂不可启动'
})

const mainActionDisabled = computed(() => {
    if (props.busy || isTransitioning.value) {
        return true
    }

    if (props.state === 'running') {
        return !props.canStop || clientPreventsServiceStop.value
    }

    if (props.state === 'stopped') {
        return !props.canStart
    }

    return props.state === 'external'
}
)

const mainActionIcon = computed<ApIconName>(() => {
    if (props.state === 'running') {
        return 'stop'
    }

    if (props.state === 'failed' && !props.canStart) {
        return 'refresh'
    }

    return 'play'
})

const progressActiveIndex = computed(() => {
    const active: Partial<Record<ApServiceConsoleState, number>> = {
        checking: 0,
        starting: 1,
        stopping: 2,
        failed: 0,
    }

    return active[props.state] ?? -1
})

function progressStatus(index: number) {
    if (props.state === 'running') {
        return 'complete'
    }

    if (props.state === 'external') {
        return 'pending'
    }

    if (props.state === 'stopping' && index < 2) {
        return 'complete'
    }

    if (progressActiveIndex.value >= 0 && index < progressActiveIndex.value) {
        return 'complete'
    }

    if (props.state === 'failed' && index === 0) {
        return 'error'
    }

    if (progressActiveIndex.value === index) {
        return 'active'
    }

    return 'pending'
}

function handleMainAction() {
    if (mainActionDisabled.value) {
        return
    }

    if (props.state === 'running') {
        emit('stop')
    } else if (props.state === 'failed' && !props.canStart) {
        emit('refresh')
    } else {
        emit('start')
    }
}

function displayLocalAddress(address: string) {
    try {
        const normalized = address.includes('://') ? address : `http://${address}`
        const parsed = new URL(normalized)
        const host = parsed.hostname.replace(/^\[|\]$/g, '').toLowerCase()
        const ipv4Parts = host.split('.')
        const isIpv4Loopback = ipv4Parts.length === 4
            && ipv4Parts[0] === '127'
            && ipv4Parts.every((part) => /^\d{1,3}$/.test(part) && Number(part) <= 255)
        const isLocal = host === 'localhost' || host === '::1' || isIpv4Loopback

        if (!isLocal) {
            return null
        }

        const path = parsed.pathname === '/' ? '' : parsed.pathname
        return `${parsed.protocol}//${parsed.host}${path}`
    } catch {
        return null
    }
}

const localEndpoints = computed(() => {
    return props.endpoints.map((endpoint) => ({
        ...endpoint,
        displayAddress: displayLocalAddress(endpoint.address),
    }))
})

const recentEvents = computed(() => props.events.slice(0, 4))

function setSection(section: ApServiceConsoleSection) {
    activeSection.value = section
}

function openHelp() {
    helpOpen.value = true
    emit('help')
}

function closeHelp() {
    helpOpen.value = false
}

</script>

<template>
    <div class="ap-service-console">
        <aside class="ap-service-console__sidebar" aria-label="Masurca Regulus 本机服务控制台">
            <div class="ap-service-console__brand">
                <span class="ap-service-console__brand-mark">
                    <ApIcon name="brand" :size="27" />
                </span>
                <span class="ap-service-console__brand-copy">
                    <strong>
                        <span>Masurca</span>
                        <span>Regulus</span>
                    </strong>
                    <span>ATELIER LOCAL</span>
                </span>
            </div>

            <UScrollArea class="ap-service-console__nav-scroll" label="服务导航滚动区域" height="100%" axis="both" :rounded="false">
                <UList class="ap-service-console__nav" nav activatable :activated="[activeSection]" role="tablist" aria-label="服务控制台页面" aria-orientation="vertical">
                <UListItem
                    v-for="section in sections"
                    :key="section.id"
                    :id="tabId(section.id)"
                    :value="section.id"
                    :title="section.label"
                    :selectable="false"
                    :active="activeSection === section.id"
                    class="ap-service-console__nav-item"
                    role="tab"
                    :aria-selected="activeSection === section.id"
                    :aria-controls="tabPanelId"
                    :tabindex="activeSection === section.id ? 0 : -1"
                    @click="setSection(section.id)"
                >
                    <template #prepend><ApIcon :name="section.icon" :size="18" /></template>
                    <template #append>
                        <ApIcon v-if="activeSection === section.id" name="chevron-right" :size="16" class="ap-service-console__nav-arrow" />
                    </template>
                </UListItem>
                </UList>
            </UScrollArea>

            <div class="ap-service-console__sidebar-footer">
                <div class="ap-service-console__local-note">
                    <span class="ap-service-console__local-indicator" aria-hidden="true" />
                    <strong>本机隔离</strong>
                </div>
                <p>服务与客户端材料仅在本机处理。</p>
                <span class="ap-service-console__version">Masurca Regulus · 0.1.0</span>
            </div>
        </aside>

        <div class="ap-service-console__main-column">
            <header class="ap-service-console__topbar">
                <nav aria-label="面包屑">
                    <ol class="ap-service-console__breadcrumbs">
                        <li>本机服务</li>
                        <li aria-hidden="true"><ApIcon name="chevron-right" :size="14" /></li>
                        <li aria-current="page">{{ activeTab.label }}</li>
                    </ol>
                </nav>
                <div class="ap-service-console__top-actions">
                    <ApButton
                        variant="ghost"
                        class="ap-service-console__top-button"
                        aria-label="组件预览"
                        @click="emit('components')"
                    >
                        <ApIcon name="overview" :size="17" />
                        <span>组件预览</span>
                    </ApButton>
                    <ApButton
                        variant="ghost"
                        class="ap-service-console__top-button"
                        :aria-label="props.dark ? '切换到浅色主题' : '切换到深色主题'"
                        :aria-pressed="props.dark"
                        @click="emit('theme', !props.dark)"
                    >
                        <ApIcon :name="props.dark ? 'sun' : 'moon'" :size="18" />
                        <span class="ap-service-console__theme-label">{{ props.dark ? '浅色' : '深色' }}</span>
                    </ApButton>
                </div>
            </header>

            <main class="ap-service-console__main">
                <UScrollArea class="ap-service-console__content-scroll" label="服务内容滚动区域" height="100%" :rounded="false">
                <div class="ap-service-console__workspace">
                    <div class="ap-service-console__sr-only" role="status" aria-live="polite">
                        {{ stateLabel }}。{{ stateDescription }}
                    </div>

                    <div
                        :id="tabPanelId"
                        class="ap-service-console__panel"
                        role="tabpanel"
                        :aria-labelledby="tabId(activeSection)"
                        tabindex="0"
                    >
                        <template v-if="activeSection === 'overview'">
                            <section class="ap-service-console__page-heading" aria-labelledby="service-console-title">
                                <div>
                                    <p class="ap-service-console__eyebrow">服务控制台</p>
                                    <h1 id="service-console-title">服务总览</h1>
                                    <p class="ap-service-console__page-description">
                                        管理本机服务，查看运行状态、存档信息与本地接口。
                                    </p>
                                </div>
                                <div class="ap-service-console__heading-actions">
                                    <ApBadge v-if="props.preview" tone="neutral">组件预览</ApBadge>
                                    <ApButton
                                        variant="ghost"
                                        class="ap-service-console__refresh-button"
                                        aria-label="刷新状态"
                                        :disabled="props.busy"
                                        @click="emit('refresh')"
                                    >
                                        <ApIcon name="refresh" :size="18" />
                                        <span>刷新</span>
                                    </ApButton>
                                </div>
                            </section>

                            <UCard class="ap-service-console__hero" flush>
                                <div class="ap-service-console__hero-main">
                                    <div class="ap-service-console__hero-copy">
                                        <div class="ap-service-console__hero-status-row">
                                            <ApBadge :tone="stateTone">{{ stateLabel }}</ApBadge>
                                            <span v-if="props.instanceId" class="ap-service-console__instance">
                                                实例 {{ props.instanceId }}
                                            </span>
                                        </div>
                                        <h2>{{ stateLabel }}</h2>
                                        <p>{{ stateDescription }}</p>
                                        <ApNotice
                                            v-if="props.errorText"
                                            class="ap-service-console__error"
                                            tone="danger"
                                            title="服务操作未完成"
                                        >
                                            {{ props.errorText }}
                                        </ApNotice>
                                        <div class="ap-service-console__hero-actions">
                                            <ApButton
                                                :variant="props.state === 'running' ? 'secondary' : 'primary'"
                                                :busy="props.busy || isTransitioning"
                                                :disabled="mainActionDisabled"
                                                @click="handleMainAction"
                                            >
                                                <ApIcon :name="mainActionIcon" :size="17" />
                                                {{ mainActionLabel }}
                                            </ApButton>
                                            <ApButton
                                                variant="secondary"
                                                :disabled="props.busy"
                                                @click="openHelp"
                                            >
                                                客户端启动步骤
                                            </ApButton>
                                        </div>
                                    </div>

                                    <div class="ap-service-console__topology-wrap">
                                        <p class="ap-service-console__topology-label">本机服务连接</p>
                                        <svg
                                            class="ap-service-console__topology"
                                            viewBox="0 0 300 154"
                                            role="img"
                                            aria-labelledby="service-topology-title service-topology-description"
                                        >
                                            <title id="service-topology-title">本机服务连接示意</title>
                                            <desc id="service-topology-description">本机服务与 SDK、网关、游戏认证端点的连接关系。</desc>
                                            <path d="M150 75 54 35M150 75 246 35M150 75v48" class="ap-service-console__topology-line" />
                                            <path
                                                v-if="props.state === 'running'"
                                                d="M150 75 54 35M150 75 246 35M150 75v48"
                                                class="ap-service-console__topology-line ap-service-console__topology-line--ready"
                                            />
                                            <circle cx="150" cy="75" r="25" class="ap-service-console__topology-center" />
                                            <circle cx="150" cy="75" r="17" class="ap-service-console__topology-core" />
                                            <path d="M150 65v20M140 75h20" class="ap-service-console__topology-cross" />
                                            <text x="150" y="40" text-anchor="middle" class="ap-service-console__topology-center-label">LOCAL</text>
                                            <circle cx="54" cy="35" r="8" class="ap-service-console__topology-node" />
                                            <circle cx="246" cy="35" r="8" class="ap-service-console__topology-node" />
                                            <circle cx="150" cy="123" r="8" class="ap-service-console__topology-node" />
                                            <circle
                                                v-if="props.state === 'running'"
                                                cx="150"
                                                cy="75"
                                                r="2.5"
                                                class="ap-service-console__topology-ready-dot"
                                            />
                                        </svg>
                                        <div class="ap-service-console__topology-labels" aria-hidden="true">
                                            <span class="ap-service-console__topology-label-item ap-service-console__topology-label-item--sdk">SDK</span>
                                            <span class="ap-service-console__topology-label-item ap-service-console__topology-label-item--gateway">网关</span>
                                            <span class="ap-service-console__topology-label-item ap-service-console__topology-label-item--auth">游戏认证</span>
                                        </div>
                                    </div>
                                </div>

                                <div class="ap-service-console__hero-progress">
                                    <p class="ap-service-console__progress-title">启动流程</p>
                                    <ol class="ap-service-console__stepper">
                                        <li
                                            v-for="(step, index) in progressSteps"
                                            :key="step"
                                            class="ap-service-console__step"
                                            :class="`ap-service-console__step--${progressStatus(index)}`"
                                        >
                                            <span class="ap-service-console__step-marker">
                                                <ApIcon v-if="progressStatus(index) === 'complete'" name="check" :size="14" />
                                                <ApIcon v-else-if="progressStatus(index) === 'error'" name="alert" :size="14" />
                                                <span v-else>{{ index + 1 }}</span>
                                            </span>
                                            <span class="ap-service-console__step-copy">
                                                <strong>{{ step }}</strong>
                                            </span>
                                        </li>
                                    </ol>
                                </div>
                            </UCard>

                            <ApClientLauncher
                                :state="props.clientState"
                                :can-launch="props.clientCanLaunch"
                                :busy="props.clientBusy"
                                :error-text="props.clientErrorText"
                                :started-at-label="props.clientStartedAtLabel"
                                :service-ready="props.serviceReady"
                                @launch="emit('launch-client')"
                            />

                            <div class="ap-service-console__overview-grid">
                                <div class="ap-service-console__overview-primary">
                                    <ApCard title="运行指标" description="当前窗口已确认的服务与客户端信息。" variant="flat" border rounded="lg">
                                        <div class="ap-service-console__metrics" aria-label="运行指标">
                                            <div class="ap-service-console__metric">
                                                <span>运行时长</span>
                                                <strong>{{ props.state === 'running' ? props.uptimeLabel : '—' }}</strong>
                                            </div>
                                            <div class="ap-service-console__metric">
                                                <span>存档 Revision</span>
                                                <strong>{{ props.saveRevision === null || props.saveRevision === undefined ? '—' : `r${props.saveRevision}` }}</strong>
                                            </div>
                                            <div class="ap-service-console__metric">
                                                <span>目标客户端</span>
                                                <strong>{{ props.targetVersion || '—' }}</strong>
                                            </div>
                                        </div>
                                    </ApCard>

                                    <ApCard class="ap-service-console__recent-card" title="最近运行事件" description="经过归纳的状态信息，不包含原始日志。" variant="flat" border rounded="lg">
                                        <template #action>
                                            <ApButton variant="ghost" @click="setSection('events')">
                                                全部记录
                                                <ApIcon name="chevron-right" :size="15" />
                                            </ApButton>
                                        </template>
                                        <ApEventList :events="recentEvents" compact />
                                    </ApCard>
                                </div>

                                <aside class="ap-service-console__overview-aside" aria-label="本机数据与连接">
                                    <ApCard title="本地存档" description="已读取的数据摘要。" variant="flat" border rounded="lg">
                                        <div class="ap-service-console__save-state">
                                            <ApBadge :tone="props.saveVerified ? 'success' : 'neutral'">
                                                {{ props.saveVerified ? '已校验' : '等待读取' }}
                                            </ApBadge>
                                        </div>
                                        <dl class="ap-service-console__detail-list">
                                            <div>
                                                <dt>Revision</dt>
                                                <dd>{{ props.saveRevision === null || props.saveRevision === undefined ? '—' : `r${props.saveRevision}` }}</dd>
                                            </div>
                                            <div>
                                                <dt>交易条数</dt>
                                                <dd>{{ props.transactionCount === null || props.transactionCount === undefined ? '—' : props.transactionCount }}</dd>
                                            </div>
                                            <div>
                                                <dt>最近写入</dt>
                                                <dd>{{ props.saveUpdatedLabel || '—' }}</dd>
                                            </div>
                                        </dl>
                                    </ApCard>

                                    <ApCard title="本机接口" description="只显示回环地址。" variant="flat" border rounded="lg">
                                        <ul v-if="localEndpoints.length" class="ap-service-console__endpoint-list">
                                            <li v-for="endpoint in localEndpoints" :key="endpoint.id">
                                                <div class="ap-service-console__endpoint-heading">
                                                    <span>{{ endpoint.label }}</span>
                                                    <ApBadge :tone="endpoint.displayAddress ? (endpoint.ready ? 'success' : 'neutral') : 'warning'">
                                                        {{ endpoint.displayAddress ? (endpoint.ready ? '就绪' : '等待') : '本机地址待确认' }}
                                                    </ApBadge>
                                                </div>
                                                <code>{{ endpoint.displayAddress || '本机地址待确认' }}</code>
                                            </li>
                                        </ul>
                                        <ApEmptyState
                                            v-else
                                            title="接口尚未读取"
                                            description="服务启动后会显示本机接口状态。"
                                        />
                                    </ApCard>
                                </aside>
                            </div>
                        </template>

                        <section v-else-if="activeSection === 'gm'" class="ap-service-console__subpage">
                            <slot name="gm">
                                <ApEmptyState title="GM 工作台" description="从这里管理本地邮件和修正者消息。" />
                            </slot>
                        </section>

                        <section v-else-if="activeSection === 'events'" class="ap-service-console__subpage" aria-labelledby="service-events-title">
                            <div class="ap-service-console__page-heading">
                                <div>
                                    <p class="ap-service-console__eyebrow">服务状态</p>
                                    <h1 id="service-events-title">运行记录</h1>
                                    <p class="ap-service-console__page-description">查看服务状态变化与安全接口结果摘要。</p>
                                </div>
                                <ApButton v-if="activeLogSection === 'events'" variant="ghost" :disabled="props.busy" @click="emit('refresh')">
                                    <ApIcon name="refresh" :size="17" />
                                    刷新状态
                                </ApButton>
                            </div>
                            <ApTabs v-model="activeLogSection" :items="logSections" label="运行记录类别">
                                <template #default="{ activeId }">
                                    <ApCard v-if="activeId === 'events'" title="运行事件" description="按最新时间优先显示。" variant="flat" border rounded="lg">
                                        <ApEventList :events="props.events" />
                                    </ApCard>
                                    <slot v-else name="requests" />
                                </template>
                            </ApTabs>
                        </section>

                        <section v-else-if="activeSection === 'environment'" class="ap-service-console__subpage" aria-labelledby="service-environment-title">
                            <div class="ap-service-console__page-heading">
                                <div>
                                    <p class="ap-service-console__eyebrow">本机数据</p>
                                    <h1 id="service-environment-title">环境与存档</h1>
                                    <p class="ap-service-console__page-description">查看本机运行摘要、存档与配置状态；凭据与原始日志不在此显示。</p>
                                </div>
                            </div>
                            <slot v-if="$slots.environment" name="environment" />
                            <ApCard v-else title="环境检查" description="查看本机配置与启动校验结果。" variant="flat" border rounded="lg">
                                <ApEmptyState
                                    title="等待环境检查"
                                    description="连接诊断结果后，这里会展示路径、清单、模块与校验摘要。"
                                />
                            </ApCard>
                            <ApNotice tone="neutral" title="本机状态说明">
                                客户端设置只保存路径。服务与客户端绑定就绪后，可在服务总览手动启动游戏。
                            </ApNotice>
                            <div class="ap-service-console__environment-grid">
                                <ApCard title="服务摘要" description="本机运行和客户端版本信息。" variant="flat" border rounded="lg">
                                    <dl class="ap-service-console__environment-list">
                                        <div>
                                            <dt>运行实例</dt>
                                            <dd>{{ props.instanceId || '—' }}</dd>
                                        </div>
                                        <div>
                                            <dt>清单摘要</dt>
                                            <dd>{{ props.manifestShort || '—' }}</dd>
                                        </div>
                                        <div>
                                            <dt>目标客户端</dt>
                                            <dd>{{ props.targetVersion || '—' }}</dd>
                                        </div>
                                    </dl>
                                </ApCard>
                            </div>
                        </section>

                        <section v-else class="ap-service-console__subpage" aria-labelledby="service-materials-title">
                            <div class="ap-service-console__page-heading">
                                <div>
                                    <p class="ap-service-console__eyebrow">诊断入口</p>
                                    <h1 id="service-materials-title">材料检查</h1>
                                    <p class="ap-service-console__page-description">保存客户端路径、识别版本并检查协议和运行材料；保存不会启动游戏。</p>
                                </div>
                            </div>
                            <slot v-if="$slots.materials" name="materials" />
                            <ApCard v-else title="材料检查入口" description="只读识别客户端与运行材料。" variant="flat" border rounded="lg">
                                <ApEmptyState
                                    title="尚未连接材料检查"
                                    description="连接检查流程后，结果会显示在这里。"
                                />
                            </ApCard>
                        </section>
                    </div>
                </div>
                </UScrollArea>
            </main>
        </div>

        <UDialog
            v-model:open="helpOpen"
            label="客户端启动步骤"
            max-width="680"
            scrollable
            @keydown.capture.esc.prevent="closeHelp"
        >
            <UCard class="ap-service-console__help-card" flush>
                <div ref="helpDialogContent">
                <div class="ap-service-console__help-heading">
                    <div>
                        <p class="ap-service-console__eyebrow">客户端初始化</p>
                        <h2>客户端启动步骤</h2>
                    </div>
                    <UButton icon variant="text" aria-label="关闭客户端启动步骤" @click="helpOpen = false">
                        <ApIcon name="close" :size="19" />
                    </UButton>
                </div>
                <div class="ap-service-console__help-body">
                    <ol>
                        <li>点击“启动服务”，等待服务状态显示“运行中”。开服不会自动打开游戏。</li>
                        <li>在“游戏客户端”卡片点击“启动客户端”，等待游戏窗口打开。</li>
                        <li>游戏结束后先正常退出客户端，再停止服务或关闭管理窗口。</li>
                    </ol>
                    <ApNotice tone="neutral" title="客户端启动">
                        启动方式由当前实例配置决定。需要 Windows 身份验证时，请在系统窗口完成；本界面不接收或保存口令。
                    </ApNotice>
                </div>
                <div class="ap-service-console__help-actions">
                    <ApButton @click="helpOpen = false">关闭</ApButton>
                </div>
                </div>
            </UCard>
        </UDialog>
    </div>
</template>

<style scoped>
.ap-service-console {
    display: grid;
    min-width: var(--ap-layout-min-width);
    min-height: 0;
    height: 100dvh;
    overflow: hidden;
    grid-template-columns: var(--ap-console-sidebar-width) minmax(0, 1fr);
    background: var(--ap-color-page);
    color: var(--ap-color-text);
    font-family: var(--ap-console-font-display);
}

.ap-service-console__sidebar {
    display: flex;
    min-width: 0;
    min-height: 0;
    flex-direction: column;
    padding: 24px 14px 18px;
    border-right: 1px solid var(--ap-color-border);
    background: var(--ap-color-surface);
}

.ap-service-console__brand {
    display: flex;
    flex-shrink: 0;
    align-items: center;
    gap: 11px;
    padding: 2px 8px 26px;
}

.ap-service-console__brand-mark {
    display: grid;
    width: 42px;
    height: 42px;
    flex: 0 0 auto;
    place-items: center;
    border: 1px solid var(--ap-color-border);
    border-radius: 8px;
    color: var(--ui-theme-primary);
}

.ap-service-console__brand-copy {
    display: grid;
    min-width: 0;
    gap: 2px;
}

.ap-service-console__brand-copy strong {
    display: grid;
    gap: 0;
    font-family: var(--ap-console-font-editorial);
    font-size: 1.12rem;
    font-weight: 600;
    letter-spacing: -0.035em;
    line-height: 0.96;
    white-space: nowrap;
}

.ap-service-console__brand-copy > span {
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.58rem;
    letter-spacing: 0.1em;
}

.ap-service-console__nav-scroll {
    flex: 1;
    min-height: 0;
}

.ap-service-console__nav-scroll :deep(.ui-scroll-viewport),
.ap-service-console__content-scroll :deep(.ui-scroll-viewport) {
    overscroll-behavior: contain;
}

.ap-service-console__nav {
    display: grid;
    gap: 4px;
    padding: 2px;
    border: 0;
    background: transparent;
}

.ap-service-console__nav-item {
    display: flex;
    min-width: 0;
    min-height: 42px;
    align-items: center;
    gap: 11px;
    padding: 0 11px;
    border: 1px solid transparent;
    border-radius: 6px;
    background: transparent;
    color: var(--ap-color-muted);
    cursor: pointer;
    font: inherit;
    font-size: 0.88rem;
    text-align: left;
    transition: color 120ms ease, background-color 120ms ease, border-color 120ms ease;
}

.ap-service-console__nav-item:hover {
    background: color-mix(in srgb, var(--ui-theme-on-surface) calc(0.04 * 100%), transparent);
    color: var(--ap-color-text);
}

.ap-service-console__nav-item.is-active {
    border-color: var(--ap-color-border);
    background: color-mix(in srgb, var(--ui-theme-primary) calc(0.07 * 100%), transparent);
    color: var(--ui-theme-primary);
    font-weight: 600;
}

.ap-service-console__nav-arrow {
    margin-left: auto;
}

.ap-service-console__nav-item:focus-visible,
.ap-service-console__topbar :deep(.ui-button:focus-visible),
.ap-service-console__refresh-button:focus-visible {
    outline: 2px solid var(--ui-theme-primary);
    outline-offset: 2px;
}

.ap-service-console__sidebar-footer {
    display: grid;
    flex-shrink: 0;
    gap: 7px;
    margin-top: auto;
    padding: 18px 9px 2px;
    border-top: 1px solid var(--ap-color-border);
}

.ap-service-console__local-note {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 0.78rem;
}

.ap-service-console__local-indicator {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--ui-theme-primary);
}

.ap-service-console__sidebar-footer p,
.ap-service-console__version {
    margin: 0;
    color: var(--ap-color-muted);
    font-size: 0.72rem;
    line-height: 1.5;
}

.ap-service-console__version {
    margin-top: 5px;
    font-family: var(--ap-console-font-mono);
    font-size: 0.66rem;
}

.ap-service-console__main-column {
    display: flex;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    flex-direction: column;
}

.ap-service-console__topbar {
    display: flex;
    flex-shrink: 0;
    min-height: 66px;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 0 32px;
    border-bottom: 1px solid var(--ap-color-border);
    background: var(--ap-color-surface);
}

.ap-service-console__breadcrumbs {
    display: flex;
    align-items: center;
    gap: 9px;
    margin: 0;
    padding: 0;
    color: var(--ap-color-muted);
    font-size: 0.82rem;
    list-style: none;
}

.ap-service-console__breadcrumbs li[aria-current="page"] {
    color: var(--ap-color-text);
    font-weight: 550;
}

.ap-service-console__top-actions {
    display: flex;
    align-items: center;
    gap: 4px;
}

.ap-service-console__top-button {
    min-width: 0;
}

.ap-service-console__main {
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    flex: 1;
}

.ap-service-console__content-scroll {
    height: 100%;
}

.ap-service-console__workspace {
    width: min(100%, var(--ap-console-page-width));
    margin: 0 auto;
    padding: 30px var(--ap-console-content-padding) 42px;
}

.ap-service-console__panel {
    min-width: 0;
    outline: none;
}

.ap-service-console__page-heading {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 18px;
    margin-bottom: 20px;
}

.ap-service-console__eyebrow {
    margin: 0 0 6px;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.68rem;
    letter-spacing: 0.075em;
    text-transform: uppercase;
}

.ap-service-console__page-heading h1 {
    margin: 0;
    font-family: var(--ap-console-font-editorial);
    font-size: clamp(1.62rem, 2.1vw, 1.95rem);
    font-weight: 550;
    letter-spacing: -0.025em;
    line-height: 1.2;
}

.ap-service-console__page-description {
    margin: 8px 0 0;
    color: var(--ap-color-muted);
    font-size: 0.9rem;
    line-height: 1.55;
}

.ap-service-console__heading-actions {
    display: flex;
    align-items: center;
    gap: 8px;
}

.ap-service-console__hero {
    overflow: hidden;
}

.ap-service-console :deep(.ap-card),
.ap-service-console__hero {
    border-radius: 8px;
    background: var(--ap-color-surface);
}

.ap-service-console :deep(.ap-card .ui-card-title) {
    font-family: var(--ap-console-font-editorial);
    font-size: 1.06rem;
    font-weight: 600;
    letter-spacing: -0.015em;
}

.ap-service-console :deep(.ap-card .ui-card-subtitle) {
    color: var(--ap-color-muted);
    opacity: 1;
}

.ap-service-console__hero-main {
    display: grid;
    min-height: 216px;
    grid-template-columns: minmax(0, 1.3fr) minmax(260px, 0.8fr);
    align-items: center;
    gap: 24px;
    padding: 24px 28px 20px;
}

.ap-service-console__hero-copy {
    min-width: 0;
}

.ap-service-console__hero-status-row {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 10px;
}

.ap-service-console__instance {
    overflow: hidden;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.72rem;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-service-console__hero-copy h2 {
    margin: 12px 0 0;
    font-family: var(--ap-console-font-editorial);
    font-size: clamp(1.65rem, 2.5vw, 2.2rem);
    font-weight: 550;
    letter-spacing: -0.025em;
    line-height: 1.15;
}

.ap-service-console__hero-copy > p {
    max-width: 520px;
    margin: 8px 0 0;
    color: var(--ap-color-muted);
    font-size: 0.92rem;
    line-height: 1.55;
}

.ap-service-console__error {
    margin-top: 14px;
}

.ap-service-console__hero-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 19px;
}

.ap-service-console__hero-actions :deep(.ap-icon) {
    margin-right: 2px;
}

.ap-service-console__topology-wrap {
    position: relative;
    min-width: 0;
    height: 168px;
    justify-self: stretch;
}

.ap-service-console__topology-label {
    position: absolute;
    top: 0;
    left: 0;
    margin: 0;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.64rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
}

.ap-service-console__topology {
    position: absolute;
    inset: 6px 0 0;
    width: 100%;
    height: 154px;
    overflow: visible;
}

.ap-service-console__topology-line {
    fill: none;
    stroke: var(--ap-color-border);
    stroke-dasharray: 3 5;
    stroke-width: 1.25;
}

.ap-service-console__topology-line--ready {
    stroke: var(--ui-theme-success);
    stroke-dasharray: none;
    stroke-width: 1.5;
}

.ap-service-console__topology-center {
    fill: var(--ap-color-surface);
    stroke: var(--ap-color-border);
    stroke-width: 1.25;
}

.ap-service-console__topology-core {
    fill: color-mix(in srgb, var(--ui-theme-primary) calc(0.08 * 100%), transparent);
    stroke: var(--ui-theme-primary);
    stroke-width: 1.4;
}

.ap-service-console__topology-cross {
    stroke: var(--ui-theme-primary);
    stroke-linecap: round;
    stroke-width: 1.3;
}

.ap-service-console__topology-node {
    fill: var(--ap-color-surface);
    stroke: var(--ap-color-muted);
    stroke-width: 1.5;
}

.ap-service-console__topology-ready-dot {
    fill: var(--ui-theme-success);
}

.ap-service-console__topology-labels {
    position: absolute;
    inset: 0;
    pointer-events: none;
}

.ap-service-console__topology-label-item {
    position: absolute;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.63rem;
    letter-spacing: 0.025em;
    white-space: nowrap;
}

.ap-service-console__topology-label-item--sdk {
    top: 34px;
    left: 4px;
}

.ap-service-console__topology-label-item--gateway {
    top: 34px;
    right: 3px;
}

.ap-service-console__topology-label-item--auth {
    bottom: 0;
    left: 50%;
    transform: translateX(-50%);
}

.ap-service-console__topology-center-label {
    fill: var(--ui-theme-primary);
    font-family: var(--ap-console-font-mono);
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 0.6px;
}

.ap-service-console__hero-progress {
    padding: 16px 28px 17px;
    border-top: 1px solid var(--ap-color-border);
}

.ap-service-console__progress-title {
    margin: 0 0 12px;
    color: var(--ap-color-muted);
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.02em;
}

.ap-service-console__stepper {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    margin: 0;
    padding: 0;
    list-style: none;
}

.ap-service-console__step {
    position: relative;
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 9px;
    color: var(--ap-color-muted);
}

.ap-service-console__step:not(:last-child)::after {
    position: absolute;
    top: 12px;
    right: 8px;
    left: 36px;
    border-top: 1px solid var(--ap-color-border);
    content: '';
}

.ap-service-console__step--complete:not(:last-child)::after {
    border-color: var(--ui-theme-success);
}

.ap-service-console__step-marker {
    z-index: 1;
    display: grid;
    width: 25px;
    height: 25px;
    flex: 0 0 auto;
    place-items: center;
    border: 1px solid var(--ap-color-border);
    border-radius: 50%;
    background: var(--ap-color-surface);
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.68rem;
}

.ap-service-console__step-copy {
    z-index: 1;
    display: grid;
    min-width: 0;
    gap: 1px;
    padding-right: 8px;
    background: var(--ap-color-surface);
}

.ap-service-console__step-copy strong {
    overflow: hidden;
    font-size: 0.75rem;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-service-console__step-copy small {
    color: var(--ap-color-muted);
    font-size: 0.64rem;
    white-space: nowrap;
}

.ap-service-console__step--complete {
    color: var(--ui-theme-success);
}

.ap-service-console__step--complete .ap-service-console__step-marker {
    border-color: var(--ui-theme-success);
    color: var(--ui-theme-success);
}

.ap-service-console__step--active {
    color: var(--ui-theme-primary);
}

.ap-service-console__step--active .ap-service-console__step-marker {
    border-color: var(--ui-theme-primary);
    background: color-mix(in srgb, var(--ui-theme-primary) calc(0.08 * 100%), transparent);
    color: var(--ui-theme-primary);
}

.ap-service-console__step--error,
.ap-service-console__step--error .ap-service-console__step-marker {
    color: var(--ui-theme-error);
}

.ap-service-console__step--error .ap-service-console__step-marker {
    border-color: var(--ui-theme-error);
}

.ap-service-console__overview-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.65fr) minmax(250px, 0.9fr);
    align-items: start;
    gap: 18px;
    margin-top: 20px;
}

.ap-service-console__overview-primary,
.ap-service-console__overview-aside {
    display: grid;
    min-width: 0;
    gap: 18px;
}

.ap-service-console__metrics {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
}

.ap-service-console__metric {
    display: grid;
    min-width: 0;
    gap: 7px;
    padding: 2px 14px 3px;
    border-right: 1px solid var(--ap-color-border);
}

.ap-service-console__metric:first-child {
    padding-left: 0;
}

.ap-service-console__metric:last-child {
    padding-right: 0;
    border-right: 0;
}

.ap-service-console__metric span {
    overflow: hidden;
    color: var(--ap-color-muted);
    font-size: 0.75rem;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-service-console__metric strong {
    overflow: hidden;
    font-family: var(--ap-console-font-mono);
    font-size: 1.1rem;
    font-weight: 600;
    letter-spacing: -0.03em;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-service-console__save-state {
    margin-bottom: 12px;
}

.ap-service-console__detail-list,
.ap-service-console__environment-list {
    display: grid;
    gap: 0;
    margin: 0;
}

.ap-service-console__detail-list > div,
.ap-service-console__environment-list > div {
    display: flex;
    min-width: 0;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    padding: 9px 0;
    border-bottom: 1px solid var(--ap-color-border);
}

.ap-service-console__detail-list > div:first-child,
.ap-service-console__environment-list > div:first-child {
    padding-top: 0;
}

.ap-service-console__detail-list > div:last-child,
.ap-service-console__environment-list > div:last-child {
    padding-bottom: 0;
    border-bottom: 0;
}

.ap-service-console__detail-list dt,
.ap-service-console__environment-list dt {
    flex: 0 0 auto;
    color: var(--ap-color-muted);
    font-size: 0.78rem;
}

.ap-service-console__detail-list dd,
.ap-service-console__environment-list dd {
    min-width: 0;
    margin: 0;
    font-family: var(--ap-console-font-mono);
    font-size: 0.77rem;
    text-align: right;
    overflow-wrap: anywhere;
}

.ap-service-console__endpoint-list {
    display: grid;
    gap: 13px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.ap-service-console__endpoint-list li {
    min-width: 0;
}

.ap-service-console__endpoint-heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 4px;
    font-size: 0.78rem;
    font-weight: 550;
}

.ap-service-console__endpoint-list code {
    display: block;
    overflow: hidden;
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-mono);
    font-size: 0.68rem;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-service-console__subpage {
    display: grid;
    gap: 20px;
}

.ap-service-console__subpage > .ap-service-console__page-heading {
    margin-bottom: 0;
}

.ap-service-console__environment-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    align-items: start;
    gap: 18px;
}

.ap-service-console__sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    clip-path: inset(50%);
}

.ap-service-console__help-card {
    padding: 22px 24px 20px;
    background: var(--ap-color-surface);
}

.ap-service-console__help-heading,
.ap-service-console__help-actions {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
}

.ap-service-console__help-heading h2 {
    margin: 0;
    font-family: var(--ap-console-font-editorial);
    font-size: 1.24rem;
    font-weight: 550;
    letter-spacing: -0.015em;
}

.ap-service-console__help-body {
    display: grid;
    gap: 15px;
    padding: 16px 0 19px;
}

.ap-service-console__help-body > p {
    margin: 0;
    color: var(--ap-color-muted);
    font-size: 0.88rem;
    line-height: 1.55;
}

.ap-service-console__command {
    overflow: auto;
    max-height: 150px;
    margin: 0;
    padding: 13px 14px;
    border: 1px solid var(--ap-color-border);
    border-radius: 4px;
    background: var(--ap-color-page);
    color: var(--ap-color-text);
    font-family: var(--ap-console-font-mono);
    font-size: 0.75rem;
    line-height: 1.55;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

.ap-service-console__copy-feedback {
    color: var(--ui-theme-success);
}

.ap-service-console__help-actions {
    justify-content: flex-end;
    padding-top: 14px;
    border-top: 1px solid var(--ap-color-border);
}

@media (max-width: 1200px) {
    .ap-service-console {
        grid-template-columns: var(--ap-console-sidebar-compact-width) minmax(0, 1fr);
    }

    .ap-service-console__topbar {
        padding-inline: 24px;
    }

    .ap-service-console__workspace {
        padding-inline: 24px;
    }

    .ap-service-console__hero-main {
        grid-template-columns: minmax(0, 1.15fr) minmax(220px, 0.85fr);
        gap: 12px;
        padding-inline: 22px;
    }

    .ap-service-console__hero-progress {
        padding-inline: 22px;
    }

    .ap-service-console__overview-grid {
        grid-template-columns: minmax(0, 1.4fr) minmax(235px, 0.9fr);
        gap: 14px;
    }

    .ap-service-console__overview-primary,
    .ap-service-console__overview-aside {
        gap: 14px;
    }
}

@media (max-width: 900px) {
    .ap-service-console__hero-main {
        grid-template-columns: minmax(0, 1fr) 220px;
    }

    .ap-service-console__topology-wrap {
        transform: scale(0.94);
        transform-origin: center right;
    }

    .ap-service-console__overview-grid {
        grid-template-columns: minmax(0, 1.2fr) minmax(220px, 0.9fr);
    }

    .ap-service-console__metric {
        padding-inline: 9px;
    }

    .ap-service-console__metric strong {
        font-size: 0.98rem;
    }
}

@media (max-width: 760px) {
    .ap-service-console {
        grid-template-columns: minmax(0, 1fr);
        grid-template-rows: auto minmax(0, 1fr);
    }

    .ap-service-console__sidebar {
        min-height: 0;
        padding: 12px 18px 9px;
        border-right: 0;
        border-bottom: 1px solid var(--ap-color-border);
    }

    .ap-service-console__brand {
        padding: 0 0 10px;
    }

    .ap-service-console__brand-mark {
        width: 36px;
        height: 36px;
    }

    .ap-service-console__nav {
        display: flex;
        flex-direction: row;
        min-width: max-content;
        overflow-x: auto;
        gap: 4px;
        padding-bottom: 2px;
        scrollbar-width: thin;
    }

    .ap-service-console__nav-scroll {
        flex: 0 0 auto;
        height: 44px;
    }

    .ap-service-console__nav-scroll :deep(.ui-scroll-viewport) {
        overflow-x: auto;
    }

    .ap-service-console__nav-item {
        min-height: 38px;
        flex: 0 0 auto;
        gap: 7px;
        padding-inline: 9px;
        font-size: 0.78rem;
        white-space: nowrap;
    }

    .ap-service-console__nav-arrow {
        display: none;
    }

    .ap-service-console__sidebar-footer {
        display: flex;
        min-width: 0;
        align-items: center;
        gap: 8px;
        margin-top: 8px;
        padding: 7px 0 0;
        border-top: 0;
    }

    .ap-service-console__sidebar-footer p,
    .ap-service-console__sidebar-footer .ap-service-console__version {
        display: none;
    }

    .ap-service-console__local-note {
        font-size: 0.7rem;
    }

    .ap-service-console__main-column {
        min-height: 0;
    }

    .ap-service-console__topbar {
        min-height: 54px;
        padding-inline: 18px;
    }

    .ap-service-console__workspace {
        padding: 23px 18px 32px;
    }
}

@media (max-width: 680px) {
    .ap-service-console__hero-main {
        grid-template-columns: minmax(0, 1fr);
        padding: 21px 20px 16px;
    }

    .ap-service-console__topology-wrap {
        width: min(100%, 300px);
        height: 146px;
        margin: 0 auto;
        transform: none;
    }

    .ap-service-console__topology-label {
        top: -1px;
    }

    .ap-service-console__hero-progress {
        padding: 15px 20px;
    }

    .ap-service-console__overview-grid {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-service-console__overview-aside {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .ap-service-console__environment-grid {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-service-console__step {
        align-items: flex-start;
        flex-direction: column;
        gap: 6px;
    }

    .ap-service-console__step:not(:last-child)::after {
        top: 12px;
        left: 32px;
    }

    .ap-service-console__step-copy {
        padding-right: 3px;
    }
}

@media (max-width: 520px) {
    .ap-service-console__sidebar {
        padding-inline: 12px;
    }

    .ap-service-console__brand {
        padding-bottom: 9px;
    }

    .ap-service-console__brand-copy strong {
        font-size: 1.04rem;
    }

    .ap-service-console__nav-item {
        min-height: 36px;
        gap: 6px;
        padding-inline: 7px;
        font-size: 0.72rem;
    }

    .ap-service-console__nav-item :deep(.ap-icon) {
        width: 15px;
        height: 15px;
    }

    .ap-service-console__topbar {
        min-height: 48px;
        gap: 6px;
        padding-inline: 12px;
    }

    .ap-service-console__breadcrumbs {
        gap: 4px;
        font-size: 0.7rem;
    }

    .ap-service-console__top-actions {
        gap: 0;
    }

    .ap-service-console__top-button :deep(.ui-button-content) {
        gap: 5px;
    }

    .ap-service-console__top-button span {
        font-size: 0.7rem;
    }

    .ap-service-console__theme-label {
        display: none;
    }

    .ap-service-console__workspace {
        padding: 19px var(--ap-console-mobile-padding) 28px;
    }

    .ap-service-console__page-heading {
        align-items: flex-start;
        flex-direction: column;
        gap: 10px;
        margin-bottom: 16px;
    }

    .ap-service-console__heading-actions {
        width: 100%;
        justify-content: space-between;
    }

    .ap-service-console__hero-main {
        gap: 4px;
        padding: 19px 16px 14px;
    }

    .ap-service-console__hero-copy h2 {
        font-size: 1.75rem;
    }

    .ap-service-console__hero-actions {
        gap: 8px;
    }

    .ap-service-console__hero-actions :deep(.ui-button) {
        min-width: 0;
        padding-inline: 12px;
    }

    .ap-service-console__topology-wrap {
        width: 100%;
        margin-top: 8px;
    }

    .ap-service-console__hero-progress {
        padding: 14px 16px;
    }

    .ap-service-console__stepper {
        row-gap: 13px;
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .ap-service-console__step {
        display: grid;
        grid-template-columns: 25px minmax(0, 1fr);
        align-items: center;
        flex-direction: row;
        gap: 7px;
    }

    .ap-service-console__step:not(:last-child)::after {
        display: none;
    }

    .ap-service-console__overview-aside {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-service-console__metrics {
        grid-template-columns: repeat(3, minmax(0, 1fr));
    }

    .ap-service-console__metric {
        gap: 6px;
        padding-inline: 7px;
    }

    .ap-service-console__metric strong {
        font-size: 0.9rem;
    }

    .ap-service-console__help-card {
        padding: 18px 16px 16px;
    }

    .ap-service-console__help-actions {
        flex-wrap: wrap;
    }
}

@media (prefers-reduced-motion: reduce) {
    .ap-service-console__nav-item {
        transition: none;
    }
}
</style>

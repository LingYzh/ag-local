<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import BrandMark from '../design-system/BrandMark.vue'
import OrbitalTelemetryCanvas from '../design-system/OrbitalTelemetryCanvas.vue'
import { useSpringValue } from '../design-system/physics'
import { useArgonTheme } from '../design-system/theme'
import AgModal from './AgModal.vue'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApCharacterLauncher from './ApCharacterLauncher.vue'
import ApCard from './ApCard.vue'
import ApEmptyState from './ApEmptyState.vue'
import ApEventList from './ApEventList.vue'
import ApIcon from './ApIcon.vue'
import ApNotice from './ApNotice.vue'
import ApTabs from './ApTabs.vue'
import type { ApBadgeTone } from './ApBadge.vue'
import type { ApClientLaunchState } from './ApClientLauncher.vue'
import type { ApServiceEvent } from './ApEventList.vue'
import type { ApIconName } from './ApIcon.vue'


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

type MainConsoleSection = 'overview' | 'environment' | 'gm' | 'events'
type ObservabilityTab = 'requests' | 'events' | 'diagnostics'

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
    pollErrorText?: string | null
    preview?: boolean
    dark?: boolean
    clientState?: ApClientLaunchState
    clientCanLaunch?: boolean
    clientBusy?: boolean
    clientErrorText?: string | null
    clientPollErrorText?: string | null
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
    pollErrorText: null,
    preview: false,
    dark: false,
    clientState: 'idle',
    clientCanLaunch: false,
    clientBusy: false,
    clientErrorText: null,
    clientPollErrorText: null,
    clientStartedAtLabel: null,
    serviceReady: false,
    canConfigure: false,
    previewSection: undefined,
})

const emit = defineEmits<{
    start: []
    stop: []
    refresh: []
    'poll-retry': []
    help: []
    components: []
    theme: [dark: boolean]
    'launch-client': []
    configure: []
    'requests-visible': [visible: boolean]
    'section-change': [section: ApServiceConsoleSection]
}>()

defineSlots<{
    'client-settings'?: () => unknown
    environment?: () => unknown
    materials?: () => unknown
    diagnostics?: () => unknown
    gm?: () => unknown
    requests?: () => unknown
}>()

const { applyThemeFromDark } = useArgonTheme()

watch(
    () => props.dark,
    (isDark) => {
        applyThemeFromDark(Boolean(isDark))
    },
    { immediate: true },
)

const sections: Array<{ id: MainConsoleSection; code: string; label: string; short: string }> = [
    { id: 'overview', code: '01', label: '指挥台', short: '总览' },
    { id: 'environment', code: '02', label: '环境与存档', short: '存档' },
    { id: 'gm', code: '03', label: 'GM 工作台', short: 'GM' },
    { id: 'events', code: '04', label: '观测与诊断', short: '诊断' },
]

function resolveMainSection(section?: ApServiceConsoleSection): MainConsoleSection {
    if (!section || section === 'overview') return 'overview'
    if (section === 'environment' || section === 'gm' || section === 'events') return section
    if (section === 'materials') return 'events'
    return 'overview'
}

const activeSection = ref<MainConsoleSection>(resolveMainSection(props.previewSection))
const visitedSections = ref(new Set<MainConsoleSection>([activeSection.value]))
const activeObservabilityTab = ref<ObservabilityTab>(props.previewSection === 'materials' ? 'diagnostics' : 'requests')

const observabilityTabs = [
    { id: 'requests', label: '请求流水', code: 'REQ' },
    { id: 'events', label: '状态事件', code: 'EVT' },
    { id: 'diagnostics', label: '材料与制品诊断', code: 'DIAG' },
]

const helpOpen = ref(false)
const helpTrigger = ref<HTMLElement | null>(null)
const stageRef = ref<HTMLElement | null>(null)
const canvasComponent = ref<{
    setPointerNormalized: (nx: number, ny: number, active?: boolean) => void
    clearPointer: () => void
} | null>(null)

const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const tabPanelId = `ap-service-console-panel-${safeId}`
const clientServiceLockStates: ApClientLaunchState[] = ['checking', 'credentials', 'launching', 'running', 'unknown']

const helpButtonEl = computed(() => helpTrigger.value?.querySelector<HTMLElement>('button:not(:disabled)') ?? null)

const revisionNumber = computed(() => props.saveRevision ?? 0)
const txNumber = computed(() => props.transactionCount ?? 0)
const animatedRevision = useSpringValue(revisionNumber, { stiffness: 130, damping: 20 })
const animatedTx = useSpringValue(txNumber, { stiffness: 130, damping: 20 })

watch(
    [activeSection, activeObservabilityTab],
    ([section, subTab]) => {
        emit('requests-visible', section === 'events' && subTab === 'requests')
    },
    { immediate: true },
)

watch(
    () => props.previewSection,
    (section) => {
        if (!section) return
        const mapped = resolveMainSection(section)
        activeSection.value = mapped
        visitedSections.value.add(mapped)
        if (section === 'materials') {
            activeObservabilityTab.value = 'diagnostics'
        }
    },
)

watch(activeSection, (section) => {
    visitedSections.value.add(section)
    emit('section-change', section)
})

function tabId(section: MainConsoleSection) {
    return `ap-service-console-tab-${safeId}-${section}`
}

function handleTabKeydown(event: KeyboardEvent, index: number) {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) {
        return
    }
    event.preventDefault()
    const total = sections.length
    let nextIndex = index
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
        nextIndex = (index + 1) % total
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
        nextIndex = (index - 1 + total) % total
    } else if (event.key === 'Home') {
        nextIndex = 0
    } else if (event.key === 'End') {
        nextIndex = total - 1
    }
    const target = sections[nextIndex]
    if (target) {
        activeSection.value = target.id
        document.getElementById(tabId(target.id))?.focus()
    }
}

const stateMeta = computed<{ label: string; code: string; tone: ApBadgeTone; desc: string }>(() => {
    const map: Record<ApServiceConsoleState, { label: string; code: string; tone: ApBadgeTone; desc: string }> = {
        stopped: { label: '已停止', code: 'STANDBY', tone: 'neutral', desc: '服务尚未运行，环境与存档可自由配置。' },
        checking: { label: '正在检查', code: 'PREFLIGHT', tone: 'telemetry', desc: '正在核验本机运行环境与回环端口。' },
        starting: { label: '正在启动', code: 'IGNITION', tone: 'telemetry', desc: '正在启动本地服务并绑定回环端点。' },
        running: { label: '运行中', code: 'READY', tone: 'success', desc: '服务与客户端绑定已就绪，可以手动启动本地客户端。' },
        stopping: { label: '正在停止', code: 'DRAINING', tone: 'accent', desc: '正在安全停止服务并保存当前存档终态。' },
        failed: { label: '需要处理', code: 'FAULT', tone: 'danger', desc: '启停流程未完成，请按下方提示处理后重新检查。' },
        external: { label: '由其他窗口运行', code: 'EXTERNAL', tone: 'warning', desc: '检测到由另一窗口托管的实例；当前窗口仅可只读观测。' },
    }
    const meta = map[props.state]
    return props.state === 'stopped' && props.busy
        ? { ...meta, desc: '服务已停止，正在处理本机操作，请稍候。' }
        : meta
})

const clientMeta = computed<{ label: string; tone: ApBadgeTone; desc: string }>(() => {
    const map: Record<ApClientLaunchState, { label: string; tone: ApBadgeTone; desc: string }> = {
        idle: { label: '待启动', tone: 'neutral', desc: '服务就绪后可手动启动客户端。' },
        checking: { label: '正在检查', tone: 'telemetry', desc: '正在核验客户端目录与运行绑定。' },
        credentials: { label: '等待凭据', tone: 'warning', desc: '请在 Windows 原生弹窗内确认凭据，切勿在此输入密码。' },
        launching: { label: '正在启动', tone: 'telemetry', desc: '正在启动游戏客户端窗口。' },
        running: { label: '运行中', tone: 'success', desc: '游戏客户端运行中；结束后请先正常退出客户端，再停止服务。' },
        closed: { label: '已关闭', tone: 'neutral', desc: '客户端已关闭，可随时再次启动或停止服务。' },
        cancelled: { label: '已取消', tone: 'neutral', desc: '客户端启动已取消，可重新发起启动。' },
        failed: { label: '需要处理', tone: 'danger', desc: '客户端启动未完成，请查看下方提示后重试。' },
        unknown: { label: '状态未知', tone: 'warning', desc: '请先确认游戏窗口状态后再执行停服或重开。' },
    }
    return map[props.clientState] ?? map.idle
})

const isTransitioning = computed(() => {
    return props.state === 'checking' || props.state === 'starting' || props.state === 'stopping'
})

const clientPreventsServiceStop = computed(() => {
    return props.clientBusy || clientServiceLockStates.includes(props.clientState)
})

const clientTagText = computed(() => {
    return props.clientState.toUpperCase()
})

const mainActionLabel = computed(() => {
    if (props.state === 'stopped' && props.busy) return '正在完成操作…'
    if (props.state === 'running') {
        return clientPreventsServiceStop.value ? '请先退出游戏客户端' : '停止服务'
    }
    if (props.state === 'checking') return '正在检查…'
    if (props.state === 'starting') return '正在启动…'
    if (props.state === 'stopping') return '正在停止…'
    if (props.state === 'failed') return props.canStart ? '重试启动' : '重新检查'
    if (props.state === 'external') return '其他窗口运行中'
    return props.canStart ? '启动服务' : '暂不可启动'
})

const mainActionDisabled = computed(() => {
    if (props.busy || isTransitioning.value) return true
    if (props.state === 'running') return !props.canStop || clientPreventsServiceStop.value
    if (props.state === 'stopped') return !props.canStart
    return props.state === 'external'
})

const mainActionIcon = computed<ApIconName>(() => {
    if (props.state === 'running') return 'stop'
    if (props.state === 'failed' && !props.canStart) return 'refresh'
    return 'play'
})

const serviceLockReason = computed(() => {
    if (props.state === 'running' && clientPreventsServiceStop.value) {
        return '客户端活动期间锁定停服，请先退出游戏客户端'
    }
    if (props.state === 'external') {
        return '外部进程托管实例中，本窗口无法停止'
    }
    if (props.busy) {
        return '正在处理本机操作，请稍候'
    }
    if (props.state === 'stopped' && !props.canStart) {
        return '请先在“环境与存档”完成客户端与存档配置'
    }
    return ''
})

const clientLaunchDisabled = computed(() => {
    return props.clientBusy || !props.serviceReady || !props.clientCanLaunch
})

const clientLockNote = computed(() => {
    if (!props.serviceReady) {
        return '请先启动服务后再手动启动客户端'
    }
    if (props.clientStartedAtLabel && (props.clientState === 'running' || props.clientState === 'launching')) {
        return `启动于 ${props.clientStartedAtLabel} · ${clientMeta.value.desc}`
    }
    return clientMeta.value.desc
})

const steps = [
    { id: 'check', label: '01 环境校验' },
    { id: 'boot', label: '02 服务就绪' },
    { id: 'bind', label: '03 客户端绑定' },
    { id: 'play', label: '04 手动启游' },
]

function stepState(index: number): 'done' | 'ready' | 'active' | 'error' | 'pending' {
    if (props.state === 'running') {
        if (index < 3) return 'done'
        return props.clientState === 'running' ? 'done' : 'ready'
    }
    if (props.state === 'checking') {
        return index === 0 ? 'active' : 'pending'
    }
    if (props.state === 'starting') {
        if (index === 0) return 'done'
        return index === 1 ? 'active' : 'pending'
    }
    if (props.state === 'stopping') {
        return index < 2 ? 'done' : 'pending'
    }
    if (props.state === 'failed') {
        return index === 0 ? 'error' : 'pending'
    }
    return 'pending'
}

function handleMainAction() {
    if (mainActionDisabled.value) return
    if (props.state === 'running') {
        emit('stop')
    } else if (props.state === 'failed' && !props.canStart) {
        emit('refresh')
    } else {
        emit('start')
    }
}

function forwardStagePointer(event: PointerEvent) {
    const el = stageRef.value
    if (!el || !canvasComponent.value) return
    const rect = el.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    canvasComponent.value.setPointerNormalized(
        (event.clientX - rect.left) / rect.width,
        (event.clientY - rect.top) / rect.height,
        true,
    )
}

function clearStagePointer() {
    canvasComponent.value?.clearPointer()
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
        if (!isLocal) return null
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

const recentEvents = computed(() => props.events.slice(0, 3))

function setSection(section: ApServiceConsoleSection) {
    const mapped = resolveMainSection(section)
    activeSection.value = mapped
    if (section === 'materials') {
        activeObservabilityTab.value = 'diagnostics'
    }
}

function jumpToAllEvents() {
    activeSection.value = 'events'
    activeObservabilityTab.value = 'events'
}

function openHelp() {
    helpOpen.value = true
    emit('help')
}
</script>

<template>
    <div class="ap-service-console ag-grid-backdrop">
        <!-- Sticky Horizontal Horizon Header -->
        <header class="ap-horizon">
            <div class="ap-masthead">
                <div class="ap-masthead__brand">
                    <BrandMark :active="props.state === 'running' || isTransitioning" />
                    <div class="ap-masthead__titles">
                        <span class="ap-masthead__wordmark">MASURCA REGULUS</span>
                        <span class="ap-masthead__sub ag-mono">CHRONOMETRIC OBSERVATORY · 0.1.0</span>
                    </div>
                </div>

                <div class="ap-masthead__telemetry">
                    <ApBadge :tone="stateMeta.tone" size="sm" :pulse="props.state === 'running' || isTransitioning">
                        SVC · {{ stateMeta.code }}
                    </ApBadge>
                    <span class="ap-masthead__client ag-mono">CLIENT · {{ clientTagText }}</span>
                    <ApBadge v-if="props.preview" size="sm" tone="telemetry">预览</ApBadge>
                </div>

                <div class="ap-masthead__actions">
                    <ApButton
                        variant="ghost"
                        size="sm"
                        class="ap-service-console__top-button"
                        aria-label="组件预览"
                        @click="emit('components')"
                    >
                        <ApIcon name="overview" :size="15" />
                        <span>组件预览</span>
                    </ApButton>
                    <ApButton
                        variant="secondary"
                        size="sm"
                        class="ap-service-console__top-button"
                        :aria-label="props.dark ? '切换到浅色主题' : '切换到深色主题'"
                        :aria-pressed="props.dark"
                        @click="emit('theme', !props.dark)"
                    >
                        <ApIcon :name="props.dark ? 'sun' : 'moon'" :size="15" />
                        <span>{{ props.dark ? '浅色' : '深色' }}</span>
                    </ApButton>
                </div>
            </div>

            <!-- 4-Tab Accepted Horizon Navigation Ribbon -->
            <nav class="ap-subnav" aria-label="控制台主导航">
                <div class="ap-subnav__inner" role="tablist" aria-label="控制台功能区">
                    <button
                        v-for="(section, idx) in sections"
                        :id="tabId(section.id)"
                        :key="section.id"
                        type="button"
                        role="tab"
                        class="ap-subnav__item"
                        :class="{ 'ap-subnav__item--active': activeSection === section.id }"
                        :aria-label="section.label"
                        :aria-selected="activeSection === section.id ? 'true' : 'false'"
                        :aria-controls="tabPanelId"
                        :tabindex="activeSection === section.id ? 0 : -1"
                        @click="setSection(section.id)"
                        @keydown="handleTabKeydown($event, idx)"
                    >
                        <span class="ag-mono ap-subnav__code" aria-hidden="true">{{ section.code }}</span>
                        <span class="ap-subnav__label" aria-hidden="true">{{ section.label }}</span>
                        <span class="ap-subnav__short" aria-hidden="true">{{ section.short }}</span>
                    </button>
                </div>
            </nav>
        </header>

        <!-- Main Full-Document Stage -->
        <main class="ap-service-console__main">
            <div class="ap-service-console__workspace">
                <div class="ag-sr-only" role="status" aria-live="polite">
                    {{ stateMeta.label }}。{{ stateMeta.desc }}
                </div>

                <div
                    :id="tabPanelId"
                    class="ap-service-console__panel"
                    role="tabpanel"
                    :aria-labelledby="tabId(activeSection)"
                >
                    <!-- 01 COMMAND STAGE (Unboxed Open Astrolabe Canvas + Dual Dock + Hairline Ledger) -->
                    <div v-show="activeSection === 'overview'" class="cmd-page">
                        <section
                            ref="stageRef"
                            class="ap-service-console__hero cmd-stage"
                            data-ag-motion-boundary
                            aria-label="星枢控制台实时舞台"
                            @pointermove="forwardStagePointer"
                            @pointerleave="clearStagePointer"
                        >
                            <!-- Ambient Full-Stage Kinetic Astrolabe Layer -->
                            <div class="cmd-stage__canvas-layer" aria-hidden="true">
                                <OrbitalTelemetryCanvas
                                    ref="canvasComponent"
                                    :frameless="true"
                                    :focus-x="0.72"
                                    :focus-y="0.5"
                                    :service-state="props.state"
                                    :client-state="props.clientState"
                                    :listeners="props.endpoints"
                                />
                            </div>

                            <!-- Asymmetric Editorial Foreground Layer -->
                            <div class="cmd-stage__foreground">
                                <header class="cmd-stage__topbar">
                                    <div class="cmd-stage__kicker">
                                        <span class="ag-mono cmd-stage__index">01 // COMMAND STAGE</span>
                                        <span v-if="props.instanceId" class="ag-mono cmd-stage__inst">
                                            INSTANCE · {{ props.instanceId }}
                                        </span>
                                        <span v-if="props.manifestShort" class="ag-mono cmd-stage__inst">
                                            {{ props.manifestShort }}
                                        </span>
                                    </div>
                                    <div class="cmd-stage__util-actions">
                                        <span ref="helpTrigger" class="cmd-stage__help-wrap">
                                            <ApButton variant="ghost" size="sm" @click="openHelp">
                                                客户端启动步骤
                                            </ApButton>
                                        </span>
                                        <ApButton
                                            variant="secondary"
                                            size="sm"
                                            :busy="props.busy"
                                            :disabled="props.busy"
                                            @click="emit('refresh')"
                                        >
                                            <ApIcon name="refresh" :size="15" />
                                            <span>刷新状态</span>
                                        </ApButton>
                                    </div>
                                </header>

                                <!-- Monumental Split Typographic Readout + Dual Control Dock -->
                                <div class="cmd-hero-type">
                                    <div class="cmd-hero-type__headline">
                                        <div class="cmd-hero-type__status-row">
                                            <ApBadge :tone="stateMeta.tone" :pulse="props.state === 'running' || isTransitioning">
                                                {{ stateMeta.code }}
                                            </ApBadge>
                                            <span class="cmd-hero-type__uptime ag-mono">
                                                {{ props.state === 'running' || props.state === 'external' ? props.uptimeLabel : '—' }}
                                            </span>
                                        </div>
                                        <h1 class="cmd-hero-type__title">{{ stateMeta.label }}</h1>
                                        <p class="cmd-hero-type__desc">{{ stateMeta.desc }}</p>
                                    </div>

                                    <!-- Separated Service Action & Poll Notices -->
                                    <div v-if="props.errorText || props.pollErrorText" class="cmd-notices">
                                        <ApNotice
                                            v-if="props.errorText"
                                            class="ap-service-console__error"
                                            tone="danger"
                                            title="服务操作未完成"
                                        >
                                            {{ props.errorText }}
                                        </ApNotice>
                                        <ApNotice
                                            v-if="props.pollErrorText"
                                            tone="warning"
                                            title="后台状态轮询读取失败"
                                        >
                                            {{ props.pollErrorText }}
                                            <template #action>
                                                <ApButton variant="ghost" size="sm" @click="emit('poll-retry')">
                                                    重试读取
                                                </ApButton>
                                            </template>
                                        </ApNotice>
                                    </div>

                                    <!-- Dual Manual Control Instrument Strip (Hairline Translucent Dock) -->
                                    <div class="ap-service-console__hero-actions cmd-dock">
                                        <div class="cmd-dock__group">
                                            <span class="ag-mono cmd-dock__cap">LOCAL SERVICE // 手动开服</span>
                                            <div class="cmd-dock__row">
                                                <ApButton
                                                    :variant="props.state === 'running' ? 'secondary' : 'primary'"
                                                    size="lg"
                                                    :busy="props.busy || isTransitioning"
                                                    :disabled="mainActionDisabled"
                                                    @click="handleMainAction"
                                                >
                                                    <ApIcon :name="mainActionIcon" :size="16" />
                                                    {{ mainActionLabel }}
                                                </ApButton>
                                                <span v-if="serviceLockReason" class="cmd-dock__reason">
                                                    {{ serviceLockReason }}
                                                </span>
                                            </div>
                                        </div>

                                        <div class="cmd-dock__divider" aria-hidden="true" />

                                        <div class="cmd-dock__group">
                                            <div class="cmd-dock__head">
                                                <span class="ag-mono cmd-dock__cap">GAME CLIENT // 独立启动</span>
                                                <ApBadge
                                                    size="sm"
                                                    :tone="clientMeta.tone"
                                                    :pulse="props.clientState === 'running' || props.clientBusy"
                                                >
                                                    {{ clientMeta.label }}
                                                </ApBadge>
                                            </div>
                                            <div class="cmd-dock__row">
                                                <ApButton
                                                    variant="telemetry"
                                                    size="lg"
                                                    :busy="props.clientBusy"
                                                    :disabled="clientLaunchDisabled"
                                                    @click="emit('launch-client')"
                                                >
                                                    <ApIcon name="play" :size="16" />
                                                    启动客户端
                                                </ApButton>
                                                <ApCharacterLauncher />
                                                <span class="cmd-dock__client-note">
                                                    {{ clientLockNote }}
                                                </span>
                                            </div>
                                        </div>
                                    </div>

                                    <!-- Client Feedback Notices (Separated from Action & Poll Errors) -->
                                    <ApNotice
                                        v-if="props.clientErrorText"
                                        tone="danger"
                                        title="客户端启动未完成"
                                    >
                                        {{ props.clientErrorText }}
                                    </ApNotice>
                                    <ApNotice
                                        v-if="props.clientPollErrorText"
                                        tone="warning"
                                        title="客户端状态读取暂时超时"
                                    >
                                        {{ props.clientPollErrorText }}
                                    </ApNotice>
                                    <ApNotice
                                        v-if="props.clientState === 'credentials'"
                                        tone="warning"
                                        title="Windows 原生系统凭据"
                                    >
                                        请在 Windows 原生弹窗内确认账户凭据，本界面不采集或缓存密码。
                                    </ApNotice>
                                    <ApNotice
                                        v-else-if="props.clientState === 'running'"
                                        tone="warning"
                                        title="请先在游戏内正常退出"
                                    >
                                        结束游玩后请从游戏内退出，待状态回归“已关闭”再停止服务。
                                    </ApNotice>
                                </div>

                                <!-- Continuous Horizon Timeline Baseline -->
                                <ol class="cmd-timeline" aria-label="启动流程节点">
                                    <li
                                        v-for="(step, idx) in steps"
                                        :key="step.id"
                                        class="cmd-timeline__step"
                                        :class="`cmd-timeline__step--${stepState(idx)}`"
                                    >
                                        <span class="cmd-timeline__node" aria-hidden="true" />
                                        <span class="ag-mono">{{ step.label }}</span>
                                    </li>
                                </ol>
                            </div>
                        </section>

                        <!-- Open Architectural Hairline Ledger Grid (Zero Card Wrapper Box) -->
                        <section class="cmd-ledger" aria-label="运行遥测清单">
                            <!-- Col 1: Active Save Metrics -->
                            <div class="cmd-ledger__col">
                                <header class="cmd-ledger__head">
                                    <span class="ag-mono cmd-ledger__eyebrow">02 // ACTIVE ARCHIVE</span>
                                    <ApBadge size="sm" :tone="props.saveVerified ? 'success' : 'neutral'">
                                        {{ props.saveVerified ? '已校验' : '等待读取' }}
                                    </ApBadge>
                                </header>
                                <div class="cmd-ledger__stats">
                                    <div>
                                        <span class="ag-mono cmd-ledger__k">REVISION</span>
                                        <strong class="cmd-ledger__num ag-mono">
                                            {{ props.saveRevision === null || props.saveRevision === undefined ? '—' : `r${Math.round(animatedRevision)}` }}
                                        </strong>
                                    </div>
                                    <div>
                                        <span class="ag-mono cmd-ledger__k">TX COUNT</span>
                                        <strong class="cmd-ledger__num ag-mono">
                                            {{ props.transactionCount === null || props.transactionCount === undefined ? '—' : Math.round(animatedTx) }}
                                        </strong>
                                    </div>
                                </div>
                                <p class="cmd-ledger__meta ag-mono">LAST WRITE · {{ props.saveUpdatedLabel || '—' }}</p>
                                <div class="cmd-ledger__actions">
                                    <ApButton variant="ghost" size="sm" @click="setSection('environment')">
                                        管理存档与目录 →
                                    </ApButton>
                                    <ApButton v-if="props.canConfigure" variant="ghost" size="sm" @click="emit('configure')">
                                        校准向导
                                    </ApButton>
                                </div>
                            </div>

                            <!-- Col 2: Loopback Channels -->
                            <div class="cmd-ledger__col">
                                <header class="cmd-ledger__head">
                                    <span class="ag-mono cmd-ledger__eyebrow">03 // LOOPBACK PORTS</span>
                                    <span class="ag-mono cmd-ledger__sub">{{ props.targetVersion || '127.0.0.1' }}</span>
                                </header>
                                <ul v-if="localEndpoints.length" class="cmd-ports">
                                    <li v-for="endpoint in localEndpoints" :key="endpoint.id" class="cmd-ports__row">
                                        <span class="cmd-ports__label">{{ endpoint.label }}</span>
                                        <code class="ag-mono cmd-ports__addr">
                                            {{ endpoint.displayAddress || '本机地址待确认' }}
                                        </code>
                                        <span
                                            class="ag-mono cmd-ports__state"
                                            :class="{ 'cmd-ports__state--on': endpoint.displayAddress && endpoint.ready }"
                                        >
                                            {{ endpoint.displayAddress ? (endpoint.ready ? '● READY' : '○ IDLE') : 'WAIT' }}
                                        </span>
                                    </li>
                                </ul>
                                <ApEmptyState v-else title="接口尚未读取" description="服务启动后会显示本机回环接口。" />
                            </div>

                            <!-- Col 3: Recent Event Stream -->
                            <div class="cmd-ledger__col">
                                <header class="cmd-ledger__head">
                                    <span class="ag-mono cmd-ledger__eyebrow">04 // EVENT STREAM</span>
                                    <ApButton variant="ghost" size="sm" @click="jumpToAllEvents">
                                        全部记录 →
                                    </ApButton>
                                </header>
                                <ul v-if="recentEvents.length" class="cmd-events">
                                    <li v-for="evt in recentEvents" :key="evt.id" class="cmd-events__row">
                                        <div class="cmd-events__top">
                                            <ApBadge
                                                size="sm"
                                                :tone="evt.level === 'error' ? 'danger' : evt.level === 'warning' ? 'warning' : evt.level === 'success' ? 'success' : 'neutral'"
                                            >
                                                {{ evt.level.toUpperCase() }}
                                            </ApBadge>
                                            <span class="ag-mono cmd-events__time">{{ evt.time }}</span>
                                        </div>
                                        <strong class="cmd-events__title">{{ evt.title }}</strong>
                                        <p v-if="evt.detail" class="cmd-events__detail">{{ evt.detail }}</p>
                                    </li>
                                </ul>
                                <ApEmptyState v-else title="暂无状态事件" description="启动服务或刷新状态后将记录关键阶段。" />
                            </div>
                        </section>
                    </div>

                    <!-- 02 ENVIRONMENT & SAVES (Client Settings + Save Manager) -->
                    <section
                        v-if="visitedSections.has('environment')"
                        v-show="activeSection === 'environment'"
                        class="ap-service-console__subpage"
                        aria-labelledby="service-environment-title"
                    >
                        <header class="ap-service-console__page-heading">
                            <div>
                                <p class="ap-service-console__eyebrow ag-mono">02 // ENVIRONMENT & ARCHIVES</p>
                                <h1 id="service-environment-title">环境与存档</h1>
                                <p class="ap-service-console__page-description">
                                    配置官服客户端目录、管理与切换本地存档；凭据与原始日志文件不在此显示。
                                </p>
                            </div>
                        </header>

                        <slot name="client-settings" />
                        <slot v-if="$slots.environment" name="environment" />

                        <template v-else>
                            <ApCard index="ENV" title="环境检查" description="查看本机配置与启动校验结果。">
                                <ApEmptyState
                                    title="等待环境检查"
                                    description="连接诊断结果后，这里会展示路径、清单与校验摘要。"
                                />
                            </ApCard>
                            <ApNotice tone="neutral" title="本机状态说明">
                                客户端设置仅保存路径。服务与客户端绑定就绪后，可在指挥台手动启动游戏。
                            </ApNotice>
                        </template>
                    </section>

                    <!-- 03 GM WORKSPACE -->
                    <section
                        v-if="visitedSections.has('gm')"
                        v-show="activeSection === 'gm'"
                        class="ap-service-console__subpage"
                    >
                        <slot name="gm">
                            <ApEmptyState title="GM 工作台" description="从这里管理本地邮件和修正者消息。" />
                        </slot>
                    </section>

                    <!-- 04 OBSERVABILITY & DIAGNOSTICS (Requests + Events + Diagnostics) -->
                    <section
                        v-if="visitedSections.has('events')"
                        v-show="activeSection === 'events'"
                        class="ap-service-console__subpage"
                        aria-labelledby="service-events-title"
                    >
                        <header class="ap-service-console__page-heading">
                            <div>
                                <p class="ap-service-console__eyebrow ag-mono">04 // OBSERVABILITY & READ-ONLY DIAGNOSTICS</p>
                                <h1 id="service-events-title">观测与诊断</h1>
                                <p class="ap-service-console__page-description">
                                    查看安全请求摘要流水、服务运行事件以及独立只读材料诊断。
                                </p>
                            </div>
                            <div class="ap-service-console__heading-actions">
                                <ApBadge tone="neutral">
                                    INSTANCE · {{ props.instanceId || '未建立' }}
                                </ApBadge>
                                <ApButton
                                    v-if="activeObservabilityTab === 'events'"
                                    variant="ghost"
                                    size="sm"
                                    :disabled="props.busy"
                                    @click="emit('refresh')"
                                >
                                    <ApIcon name="refresh" :size="15" />
                                    刷新状态
                                </ApButton>
                            </div>
                        </header>

                        <ApTabs v-model="activeObservabilityTab" :items="observabilityTabs" label="观测与诊断分页">
                            <template #requests>
                                <slot name="requests">
                                    <ApEmptyState title="暂无请求流水" description="连接请求摘要流后将在这里展示。" />
                                </slot>
                            </template>

                            <template #events>
                                <ApCard index="EVENTS" title="运行事件" description="按最新时间优先显示。">
                                    <ApEventList :events="props.events" />
                                </ApCard>
                            </template>

                            <template #diagnostics>
                                <slot v-if="$slots.diagnostics" name="diagnostics" />
                                <slot v-else-if="$slots.materials" name="materials" />
                                <ApCard v-else index="DIAG" title="材料与制品诊断" description="只读检查客户端清单与协议闭环。">
                                    <ApEmptyState
                                        title="尚未连接只读诊断"
                                        description="接入独立诊断工作进程后，校验摘要与诊断报告将显示在这里。"
                                    />
                                </ApCard>
                            </template>
                        </ApTabs>
                    </section>
                </div>
            </div>
        </main>

        <!-- Client Launch Protocol Modal (Deterministic focus return) -->
        <AgModal
            v-model:open="helpOpen"
            title="客户端启动步骤"
            eyebrow="OPERATION // PROTOCOL"
            :return-focus-to="helpButtonEl"
        >
            <ol class="cmd-help-list">
                <li>
                    <strong>第一步 · 手动启动服务：</strong>
                    点击“启动服务”，等待服务状态显示“运行中”。开服不会自动打开游戏。
                </li>
                <li>
                    <strong>第二步 · 手动启动客户端：</strong>
                    点击“启动客户端”；如触发 Windows 凭据确认，请仅在系统原生窗口完成验证。
                </li>
                <li>
                    <strong>第三步 · 安全退出顺序：</strong>
                    游戏结束后先正常退出客户端，待状态回到“已关闭”再停止服务或关闭管理窗口。
                </li>
            </ol>
            <ApNotice tone="warning" title="客户端启动安全约束">
                需要 Windows 身份验证时，请在系统窗口完成；本界面不接收或缓存口令。
            </ApNotice>
        </AgModal>
    </div>
</template>

<style scoped>
.ap-service-console {
    display: grid;
    min-height: 100dvh;
    min-width: 0;
    grid-template-rows: auto minmax(0, 1fr);
    background-color: var(--ag-bg-canvas);
    color: var(--ag-ink-primary);
}

/* Sticky Horizontal Horizon Header */
.ap-horizon {
    position: sticky;
    top: 0;
    z-index: var(--ag-z-nav);
    background: color-mix(in srgb, var(--ag-bg-canvas) 88%, transparent);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--ag-border);
}

.ap-masthead {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 16px;
    max-width: var(--ag-content-max);
    margin: 0 auto;
    min-height: var(--ag-topbar-height);
    padding: 8px var(--ag-space-5);
}

.ap-masthead__brand {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
}

.ap-masthead__titles {
    display: grid;
    line-height: 1.1;
}

.ap-masthead__wordmark {
    font-family: var(--ag-font-editorial);
    font-size: 1.05rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: var(--ag-ink-primary);
}

.ap-masthead__sub {
    color: var(--ag-ink-muted);
    font-size: 0.62rem;
    letter-spacing: 0.14em;
}

.ap-masthead__telemetry {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
}

.ap-masthead__client {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.ap-masthead__actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ap-subnav {
    border-top: 1px solid color-mix(in srgb, var(--ag-border) 68%, transparent);
    background: color-mix(in srgb, var(--ag-bg-surface) 58%, transparent);
}

.ap-subnav__inner {
    display: flex;
    flex-wrap: wrap;
    align-items: stretch;
    max-width: var(--ag-content-max);
    margin: 0 auto;
    padding: 0 var(--ag-space-5);
    gap: 4px;
}

.ap-subnav__item {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 10px 16px;
    border: 0;
    background: transparent;
    color: var(--ag-ink-muted);
    font-family: var(--ag-font-display);
    font-size: var(--ag-text-sm);
    font-weight: 600;
    letter-spacing: 0.02em;
    transition: color var(--ag-duration-fast) ease, background-color var(--ag-duration-fast) ease;
}

.ap-subnav__item:hover {
    color: var(--ag-ink-primary);
    background: var(--ag-bg-hover);
}

.ap-subnav__item--active {
    color: var(--ag-ink-primary);
}

.ap-subnav__item--active::after {
    content: "";
    position: absolute;
    inset-inline: 12px;
    bottom: 0;
    height: 2px;
    background: var(--ag-accent);
}

.ap-subnav__code {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
}

.ap-subnav__short {
    display: none;
}

/* Main Open Stage */
.ap-service-console__main {
    width: 100%;
    min-width: 0;
    max-width: var(--ag-content-max);
    margin: 0 auto;
    padding: var(--ag-space-5) var(--ag-space-5) var(--ag-space-7);
}

.ap-service-console__workspace,
.ap-service-console__panel,
.ap-service-console__subpage {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-5);
}

.cmd-page {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-6);
}

/* Open Kinetic Canvas Stage — Zero Enclosing Rectangular Card Box */
.cmd-stage {
    position: relative;
    min-height: clamp(380px, 56vh, 520px);
    padding: var(--ag-space-2) 0 var(--ag-space-4);
    border-bottom: 1px solid var(--ag-border);
    overflow: visible;
}

.cmd-stage__canvas-layer {
    position: absolute;
    inset: 0;
    z-index: 0;
    pointer-events: auto;
    overflow: hidden;
}

.cmd-stage__foreground {
    position: relative;
    z-index: 2;
    display: grid;
    min-height: inherit;
    grid-template-rows: auto minmax(0, 1fr) auto;
    gap: var(--ag-space-5);
    overflow: visible;
    pointer-events: none;
}

.cmd-stage__foreground button,
.cmd-stage__foreground a,
.cmd-stage__foreground [role="region"],
.cmd-stage__topbar,
.cmd-hero-type__headline,
.cmd-timeline {
    pointer-events: auto;
}

.cmd-stage__topbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--ag-space-3);
}

.cmd-stage__kicker {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
}

.cmd-stage__index {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.16em;
}

.cmd-stage__inst {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.cmd-stage__util-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-2);
}

.cmd-stage__help-wrap {
    display: inline-flex;
}

.cmd-hero-type {
    display: grid;
    max-width: min(100%, 660px);
    align-content: center;
    gap: var(--ag-space-4);
    padding-left: var(--ag-space-4);
    border-left: 2px solid var(--ag-accent);
    background: linear-gradient(
        90deg,
        color-mix(in srgb, var(--ag-bg-canvas) 82%, transparent) 0%,
        color-mix(in srgb, var(--ag-bg-canvas) 45%, transparent) 72%,
        transparent 100%
    );
}

.cmd-hero-type__headline {
    display: grid;
    gap: 8px;
}

.cmd-hero-type__status-row {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 16px;
}

.cmd-hero-type__uptime {
    color: var(--ag-telemetry);
    font-size: clamp(1.1rem, 2vw, 1.45rem);
    font-weight: 700;
    letter-spacing: 0.04em;
}

.cmd-hero-type__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-hero);
    font-weight: 700;
    letter-spacing: -0.025em;
    line-height: 1.02;
    color: var(--ag-ink-primary);
}

.cmd-hero-type__desc {
    margin: 0;
    max-width: 48ch;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-body);
    line-height: 1.55;
}

.cmd-notices {
    display: grid;
    gap: 8px;
    pointer-events: auto;
}

/* Hairline Translucent Dual Control Dock */
.cmd-dock {
    display: flex;
    flex-wrap: wrap;
    align-items: stretch;
    gap: var(--ag-space-4) var(--ag-space-5);
    padding: var(--ag-space-3) var(--ag-space-4);
    border-top: 1px solid var(--ag-border-strong);
    border-bottom: 1px solid var(--ag-border);
    background: color-mix(in srgb, var(--ag-bg-surface) 84%, transparent);
    backdrop-filter: blur(10px);
    pointer-events: auto;
}

.cmd-dock__group {
    display: grid;
    min-width: 0;
    flex: 1 1 220px;
    align-content: start;
    gap: 8px;
}

.cmd-dock__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
}

.cmd-dock__cap {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.1em;
}

.cmd-dock__row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px 14px;
}

.cmd-dock__reason,
.cmd-dock__client-note {
    font-size: var(--ag-text-xs);
    line-height: 1.45;
    color: var(--ag-ink-secondary);
    flex: 1 1 150px;
}

.cmd-dock__reason {
    color: var(--ag-warning);
}

.cmd-dock__divider {
    width: 1px;
    background: var(--ag-border);
}

/* Continuous 4-Step Horizon Timeline */
.cmd-timeline {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
    margin: 0;
    padding: var(--ag-space-3) 0 0;
    border-top: 1px solid color-mix(in srgb, var(--ag-border) 75%, transparent);
    list-style: none;
}

.cmd-timeline__step {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--ag-ink-faint);
    font-size: var(--ag-text-micro);
}

.cmd-timeline__node {
    width: 8px;
    height: 8px;
    flex: 0 0 auto;
    border: 1px solid currentColor;
    border-radius: 50%;
}

.cmd-timeline__step--done {
    color: var(--ag-success);
}

.cmd-timeline__step--done .cmd-timeline__node {
    background: var(--ag-success);
}

.cmd-timeline__step--active,
.cmd-timeline__step--ready {
    color: var(--ag-telemetry);
}

.cmd-timeline__step--active .cmd-timeline__node {
    background: var(--ag-telemetry);
}

.cmd-timeline__step--error {
    color: var(--ag-danger);
}

.cmd-timeline__step--error .cmd-timeline__node {
    background: var(--ag-danger);
}

/* Open Architectural Hairline Ledger Grid — Zero Enclosing Card Boxes */
.cmd-ledger {
    display: grid;
    min-width: 0;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--ag-space-5);
    align-items: start;
}

.cmd-ledger__col {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-3);
    padding-top: var(--ag-space-3);
    border-top: 1px solid var(--ag-border-strong);
}

.cmd-ledger__head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
}

.cmd-ledger__eyebrow {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    font-weight: 700;
    letter-spacing: 0.12em;
}

.cmd-ledger__sub {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.cmd-ledger__stats {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-3);
}

.cmd-ledger__k {
    display: block;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.cmd-ledger__num {
    font-size: 2.1rem;
    font-weight: 700;
    line-height: 1.1;
    color: var(--ag-ink-primary);
}

.cmd-ledger__meta {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.cmd-ledger__actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
}

.cmd-ports {
    display: grid;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.cmd-ports__row {
    display: grid;
    grid-template-columns: 76px minmax(0, 1fr) auto;
    align-items: center;
    gap: 8px;
    padding: 7px 0;
    border-bottom: 1px solid color-mix(in srgb, var(--ag-border) 68%, transparent);
    font-size: var(--ag-text-xs);
}

.cmd-ports__label {
    color: var(--ag-ink-secondary);
    font-weight: 600;
}

.cmd-ports__addr {
    color: var(--ag-ink-primary);
    overflow-wrap: anywhere;
}

.cmd-ports__state {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.cmd-ports__state--on {
    color: var(--ag-success);
}

.cmd-events {
    display: grid;
    gap: 10px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.cmd-events__row {
    display: grid;
    gap: 4px;
    padding-bottom: 10px;
    border-bottom: 1px solid color-mix(in srgb, var(--ag-border) 68%, transparent);
}

.cmd-events__top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
}

.cmd-events__time {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.cmd-events__title {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
}

.cmd-events__detail {
    margin: 0;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
}

/* Subpages */
.ap-service-console__page-heading {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 12px 16px;
    padding-bottom: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.ap-service-console__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ap-service-console__page-heading h1 {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.ap-service-console__page-description {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
}

.ap-service-console__heading-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.cmd-help-list {
    margin: 0;
    padding-left: 20px;
    display: grid;
    gap: 10px;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-sm);
    line-height: 1.6;
}

@media (max-width: 1040px) {
    .cmd-ledger {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}

@media (max-width: 820px) {
    .cmd-stage {
        min-height: 430px;
    }

    .cmd-stage__canvas-layer {
        opacity: 0.42;
    }

    .cmd-hero-type {
        max-width: 100%;
    }

    .cmd-dock__divider {
        width: 100%;
        height: 1px;
    }

    .cmd-timeline {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .cmd-ledger {
        grid-template-columns: minmax(0, 1fr);
    }
}

@media (max-width: 640px) {
    .ap-masthead {
        padding: 8px 12px;
    }

    .ap-masthead__sub,
    .ap-masthead__client {
        display: none;
    }

    .ap-subnav__inner {
        padding: 0 8px;
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
    }

    .ap-subnav__item {
        justify-content: center;
        padding: 9px 4px;
        gap: 4px;
    }

    .ap-subnav__label {
        display: none;
    }

    .ap-subnav__short {
        display: inline;
        font-size: var(--ag-text-xs);
    }

    .ap-service-console__main {
        padding: 14px 12px 48px;
    }
}

@media (max-width: 480px) {
    .cmd-hero-type {
        padding-left: var(--ag-space-3);
    }

    .cmd-ports__row {
        grid-template-columns: minmax(0, 1fr) auto;
    }

    .cmd-ports__addr {
        grid-column: 1 / -1;
    }
}
</style>

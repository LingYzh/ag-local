<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import DiagnosticsDemo from './DiagnosticsDemo.vue'
import { UApp } from '@lingyzh/ui'
import { useArgonTheme } from '../design-system/theme'
import {
    AgBadge,
    AgButton,
    AgSelect,
    AgToast,
    ApCard,
    ApClientSettings,
    ApEmptyState,
    ApGmWorkspace,
    ApNotice,
    ApRequestLog,
    ApSaveManager,
    ApServiceConsole,
} from '../ui'
import type {
    ApClientLaunchState,
    ApClientSettingsModel,
    ApSaveManagerModel,
    ApSaveManagerSave,
    ApServiceConsoleSection,
    ApServiceConsoleState,
    ApServiceEvent,
    GmHistoryEntry,
    GmSubmitPayload,
} from '../ui'
import type { RequestLogEntry } from '../../shared/request-log-contracts'

const emit = defineEmits<{
    components: []
}>()

const { applyThemeFromDark, reducedMotion, manualReducedMotion, setManualReducedMotion } = useArgonTheme()

const dark = ref(false)
const controlsExpanded = ref(false)
const demoSection = ref<ApServiceConsoleSection>('overview')
const clientSettingsPreview = ref('recognized')
const savePreviewState = ref<'multiple' | 'empty' | 'single' | 'long' | 'missing-meta' | 'pending' | 'failed' | 'busy'>('multiple')
const state = ref<ApServiceConsoleState>('running')
const clientState = ref<ApClientLaunchState>('closed')
const busy = ref(false)
const clientBusy = ref(false)
const simulatePollFault = ref(false)
const simulateMaterialsFault = ref(false)
const activeGmSaveId = ref<'preview-inherited-save' | 'preview-weekend-save'>('preview-inherited-save')
const feedback = ref('')
const feedbackOpen = ref(false)
const isDisposed = ref(false)
let nextEventId = 5
const requestBusy = ref(false)
const requestPaused = ref(false)
const requestDropped = ref(3)
const requestUpdatedLabel = ref(new Date().toLocaleTimeString('zh-CN', { hour12: false }))
let nextRequestId = 107

watch(
    dark,
    (isDark) => {
        applyThemeFromDark(isDark)
    },
    { immediate: true },
)

const requestEntries = ref<RequestLogEntry[]>([
    { id: 106, at: new Date(Date.now() - 3_000).toISOString(), transport: 'game', command: 4102,
        name: 'player.summary', status: 'ok', durationMs: 48, resultCode: 0, error: null },
    { id: 105, at: new Date(Date.now() - 8_000).toISOString(), transport: 'http', command: null,
        name: 'inventory.snapshot', status: 'ok', durationMs: 126, resultCode: 200, error: null },
    { id: 104, at: new Date(Date.now() - 15_000).toISOString(), transport: 'battle', command: 7204,
        name: 'station_updated', status: 'rejected', durationMs: 1_240, resultCode: 409, error: 'revision-conflict' },
    { id: 103, at: new Date(Date.now() - 23_000).toISOString(), transport: 'game', command: 4102,
        name: 'player.summary', status: 'ok', durationMs: 61, resultCode: 0, error: null },
    { id: 102, at: new Date(Date.now() - 31_000).toISOString(), transport: 'http', command: null,
        name: 'local_chat_room_created', status: 'error', durationMs: 3_820, resultCode: null, error: 'upstream-timeout' },
    { id: 101, at: new Date(Date.now() - 45_000).toISOString(), transport: 'game', command: 2301,
        name: 'character.list', status: 'ok', durationMs: 74, resultCode: 0, error: null },
    ...Array.from({ length: 100 }, (_, index): RequestLogEntry => ({
        id: index + 1,
        at: new Date(Date.now() - (60 + index) * 1_000).toISOString(),
        transport: 'game',
        command: 4102,
        name: index === 0 ? 'story_chat' : 'player.summary',
        status: index === 0 ? 'error' : 'ok',
        durationMs: index === 0 ? 80 : 45,
        resultCode: index === 0 ? null : 0,
        error: index === 0 ? 'upstream-timeout' : null,
    })),
])

const gmHistoryBySave = ref<Record<string, GmHistoryEntry[]>>({
    'preview-inherited-save': [
        { id: 'preview-mail', kind: 'mail', title: '用于最小窗口验收的本地系统邮件', createdAt: Date.now() - 12 * 60_000, delivery: 'saved' },
    ],
    'preview-weekend-save': [
        { id: 'weekend-msg', kind: 'message', title: '修正者消息 · 薇儿丹蒂', createdAt: Date.now() - 36 * 60_000, delivery: 'saved' },
    ],
})
let nextGmId = 2

const states: Array<{ label: string; value: ApServiceConsoleState }> = [
    { label: '已停止', value: 'stopped' },
    { label: '正在检查', value: 'checking' },
    { label: '正在启动', value: 'starting' },
    { label: '运行中', value: 'running' },
    { label: '正在停止', value: 'stopping' },
    { label: '需要处理', value: 'failed' },
    { label: '由其他窗口运行', value: 'external' },
]

const clientStates: Array<{ label: string; value: ApClientLaunchState }> = [
    { label: '待启动', value: 'idle' },
    { label: '正在检查', value: 'checking' },
    { label: '等待凭据', value: 'credentials' },
    { label: '正在启动', value: 'launching' },
    { label: '运行中', value: 'running' },
    { label: '已关闭', value: 'closed' },
    { label: '已取消', value: 'cancelled' },
    { label: '需要处理', value: 'failed' },
    { label: '状态未知', value: 'unknown' },
]

const demoSections: Array<{ label: string; value: ApServiceConsoleSection }> = [
    { label: '指挥台', value: 'overview' },
    { label: '环境与存档', value: 'environment' },
    { label: 'GM 工作台', value: 'gm' },
    { label: '观测与诊断', value: 'events' },
    { label: '兼容测试：materials', value: 'materials' },
]

const savePreviewStates: Array<{ label: string; value: typeof savePreviewState.value }> = [
    { label: '多档', value: 'multiple' },
    { label: '空列表', value: 'empty' },
    { label: '单档', value: 'single' },
    { label: '长列表（创建测试）', value: 'long' },
    { label: '元数据缺失', value: 'missing-meta' },
    { label: '继续上次创建', value: 'pending' },
    { label: '失败 + 进度', value: 'failed' },
    { label: '处理中', value: 'busy' },
]

const gmSaveScopes = [
    { label: 'GM 目标：本地继承存档', value: 'preview-inherited-save' },
    { label: 'GM 目标：周末挑战', value: 'preview-weekend-save' },
]

const serviceReady = computed(() => state.value === 'running' && !busy.value)
const clientActive = computed(() => {
    return clientBusy.value
        || clientState.value === 'checking'
        || clientState.value === 'credentials'
        || clientState.value === 'launching'
        || clientState.value === 'running'
        || clientState.value === 'unknown'
})
const canStart = computed(() => state.value === 'stopped' || state.value === 'failed')
const canStop = computed(() => state.value === 'running' && !clientActive.value)
const canLaunchClient = computed(() => {
    return serviceReady.value
        && !clientActive.value
        && (clientState.value === 'idle'
            || clientState.value === 'closed'
            || clientState.value === 'cancelled'
            || clientState.value === 'failed')
})
const clientErrorText = computed(() => {
    return clientState.value === 'failed'
        ? '示例：客户端启动未完成。此状态由预览选择器模拟。'
        : null
})
const instanceId = computed(() => {
    return state.value === 'running' || state.value === 'external' ? 'preview-local-01' : null
})
const uptimeLabel = computed(() => {
    return state.value === 'running' || state.value === 'external' ? '00:24:18' : '—'
})
const errorText = computed(() => {
    return state.value === 'failed' ? '示例：服务未能完成启动。检查必要材料后重试。' : null
})
const pollErrorText = computed(() => {
    return simulatePollFault.value ? '示例：服务状态轮询暂时无响应，上次健康状态已保留。' : null
})
const clientPollErrorText = computed(() => {
    return simulatePollFault.value ? '示例：客户端进程探测超时；重启服务操作不会覆盖该轮询提示。' : null
})
const activeGmTargetName = computed(() => {
    return activeGmSaveId.value === 'preview-weekend-save' ? '周末挑战' : '本地继承存档'
})
const activeGmRevision = computed(() => {
    return activeGmSaveId.value === 'preview-weekend-save' ? 92 : 184
})
const activeGmHistory = computed(() => gmHistoryBySave.value[activeGmSaveId.value] ?? [])

const clientSettings = ref<ApClientSettingsModel>({
    directory: 'D:\\Games\\Aether Gazer\\Official\\Game',
    versionLabel: '5.3.1 · 客户端308 / 资源321',
    state: 'idle',
    pendingDirectory: null,
    pendingVersionLabel: null,
    canEdit: false,
    hint: '运行预览状态下为只读；请将服务切换为已停止后编辑。',
})

const initialSaves: ApSaveManagerSave[] = [
    {
        id: 'preview-inherited-save',
        name: '本地继承存档',
        level: 98,
        nickname: '奥西里斯试炼',
        updatedLabel: '今天 14:32 · 预览',
        isActive: true,
    },
    {
        id: 'preview-weekend-save',
        name: '周末挑战',
        level: 42,
        nickname: '白曜',
        updatedLabel: '昨天 20:16 · 预览',
        isActive: false,
    },
]

const saveManager = ref<ApSaveManagerModel>({
    saves: initialSaves.map((save) => ({ ...save })),
    isCreating: false,
    newSaveName: '新的本地存档',
    skipPrologue: false,
    dataDirectory: null,
    busy: false,
    canEdit: false,
    progress: undefined,
    stage: null,
    errorText: null,
    pendingPreparation: null,
})
let saveOperationId = 0

const localConfigEditable = computed(() => {
    return state.value === 'stopped' && !busy.value && !clientActive.value
})

watch(localConfigEditable, (canEdit) => {
    clientSettings.value.canEdit = canEdit
    clientSettings.value.hint = canEdit
        ? '预览操作仅更新当前页面状态。'
        : '运行预览状态下为只读；请将服务切换为已停止后编辑。'
    saveManager.value.canEdit = canEdit
}, { immediate: true })

const endpoints = computed(() => {
    const ready = state.value === 'running'

    return [
        { id: 'sdk', label: 'SDK', address: 'http://127.0.0.1:19100', ready },
        { id: 'gateway', label: '网关', address: 'tcp://127.0.0.1:19101', ready },
        { id: 'auth', label: '游戏认证', address: 'tcp://127.0.0.1:19102', ready },
    ]
})

const events = ref<ApServiceEvent[]>([
    {
        id: 'event-1',
        time: '14:32:08',
        level: 'success',
        title: '本机服务已就绪',
        detail: '示例服务 127.0.0.1:19100 已开始响应。',
    },
    {
        id: 'event-2',
        time: '14:32:04',
        level: 'info',
        title: '存档摘要已读取',
        detail: '示例 Revision 184，交易 263 条。',
    },
    {
        id: 'event-3',
        time: '14:31:52',
        level: 'success',
        title: '环境检查完成',
        detail: '此记录仅用于预览状态列表，不代表真实环境检查。',
    },
    {
        id: 'event-4',
        time: '14:31:49',
        level: 'info',
        title: '预览数据已载入',
        detail: '组件预览不会连接服务或读取本地存档。',
    },
])

function showFeedback(message: string) {
    feedback.value = message
    feedbackOpen.value = true
}

function addEvent(level: ApServiceEvent['level'], title: string, detail: string) {
    const now = new Intl.DateTimeFormat('zh-HK', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
    }).format(new Date())

    events.value = [
        {
            id: `preview-event-${nextEventId}`,
            time: now,
            level,
            title,
            detail,
        },
        ...events.value,
    ]
    nextEventId += 1
}

function pause(duration: number) {
    return new Promise<void>((resolve) => {
        window.setTimeout(resolve, duration)
    })
}

async function startPreviewService() {
    if (busy.value || !canStart.value) {
        return
    }

    busy.value = true
    try {
        state.value = 'checking'
        addEvent('info', '预览：开始检查环境', '正在展示本地交互状态，不会访问服务端。')
        showFeedback('示例：正在检查环境。')
        await pause(480)
        if (isDisposed.value) return

        state.value = 'starting'
        addEvent('info', '预览：服务启动中', '此状态由 demo 定时切换。')
        await pause(560)
        if (isDisposed.value) return

        state.value = 'running'
        addEvent('success', '预览：服务运行中', '示例接口使用回环地址。')
        showFeedback('示例：服务状态已切换为运行中。')
    } catch {
        if (isDisposed.value) return
        state.value = 'failed'
        addEvent('error', '预览：服务启动未完成', '此错误状态仅用于演示。')
        showFeedback('示例：服务启动未完成。')
    } finally {
        if (!isDisposed.value) busy.value = false
    }
}

async function stopPreviewService() {
    if (busy.value || !canStop.value) {
        return
    }

    busy.value = true
    try {
        state.value = 'stopping'
        addEvent('info', '预览：服务停止中', '此操作只改变组件预览状态。')
        showFeedback('示例：正在停止服务。')
        await pause(500)
        if (isDisposed.value) return

        state.value = 'stopped'
        addEvent('success', '预览：服务已停止', '没有启动或停止真实服务。')
        // The real view refreshes metadata after shutdown before releasing its lock.
        await pause(600)
        if (isDisposed.value) return
        showFeedback('示例：服务状态已切换为已停止。')
    } catch {
        if (isDisposed.value) return
        state.value = 'failed'
        addEvent('error', '预览：服务停止未完成', '此错误状态仅用于演示。')
        showFeedback('示例：服务停止未完成。')
    } finally {
        if (!isDisposed.value) busy.value = false
    }
}

async function launchPreviewClient() {
    if (clientBusy.value || !canLaunchClient.value) return

    clientBusy.value = true
    try {
        clientState.value = 'checking'
        addEvent('info', '预览：检查客户端启动条件', '只展示交互步骤，不调用客户端或系统凭据窗口。')
        showFeedback('示例：正在检查客户端启动条件。')
        await pause(420)
        if (isDisposed.value) return

        clientState.value = 'credentials'
        addEvent('info', '预览：等待系统凭据', '此预览不会读取或保存任何凭据。')
        showFeedback('示例：等待 Windows 系统凭据窗口；不会收集密码。')
        await pause(480)
        if (isDisposed.value) return

        clientState.value = 'launching'
        addEvent('info', '预览：客户端启动中', '示例状态，不会启动真实游戏客户端。')
        showFeedback('示例：正在模拟客户端启动。')
        await pause(520)
        if (isDisposed.value) return

        clientState.value = 'running'
        addEvent('success', '预览：客户端进程运行中', '仅表示预览状态为运行中，不代表已登录或进入游戏大厅。')
        showFeedback('示例：客户端预览状态已切换为运行中。')
    } catch {
        if (isDisposed.value) return
        clientState.value = 'failed'
        addEvent('error', '预览：客户端启动未完成', '此错误状态仅用于演示。')
        showFeedback('示例：客户端启动未完成。')
    } finally {
        if (!isDisposed.value) clientBusy.value = false
    }
}

function noteClientPreviewState(value: string | number) {
    if (clientBusy.value || isDisposed.value) return
    const next = String(value) as ApClientLaunchState
    clientState.value = next
    const label = clientStates.find((option) => option.value === next)?.label ?? '未知'
    addEvent('info', `预览：客户端状态设为${label}`, '由状态选择器指定的合成演示状态。')
    showFeedback(`示例：客户端预览状态已设为${label}。`)
}

function refreshPreview() {
    addEvent('info', '预览：状态已刷新', '此刷新只更新本地示例记录。')
    showFeedback('示例：已刷新预览状态。')
}

function recoverPollFault() {
    simulatePollFault.value = false
    addEvent('success', '预览：状态轮询已重连', '轮询健康状态已恢复，此前变更状态保持不变。')
    showFeedback('示例：状态轮询已恢复正常。')
}

function submitGmPreview(payload: GmSubmitPayload) {
    const title = payload.kind === 'mail'
        ? payload.title + (payload.attachments.length ? ` · ${payload.attachments.length} 项附件` : '')
        : `修正者消息 · ${payload.characterId === '90001' ? '薇儿丹蒂' : '托特'}`
    const target = activeGmSaveId.value
    gmHistoryBySave.value[target] = [
        {
            id: `preview-gm-${nextGmId}`,
            kind: payload.kind,
            title,
            createdAt: Date.now(),
            delivery: 'saved',
        },
        ...(gmHistoryBySave.value[target] ?? []),
    ]
    nextGmId += 1
    showFeedback('组件预览仅展示操作，没有写入本地存档。')
}

function refreshPreviewRequests() {
    if (requestBusy.value || isDisposed.value) return
    requestBusy.value = true
    window.setTimeout(() => {
        if (isDisposed.value) return
        const entry: RequestLogEntry = {
            id: nextRequestId,
            at: new Date().toISOString(),
            transport: 'game',
            command: 4102,
            name: 'player.summary',
            status: 'ok',
            durationMs: 53,
            resultCode: 0,
            error: null,
        }
        requestEntries.value = [
            entry,
            ...requestEntries.value,
        ].slice(0, 100)
        nextRequestId += 1
        requestUpdatedLabel.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
        requestBusy.value = false
        showFeedback('合成请求流水已刷新。')
    }, 300)
}

function previewClientSettings(value: string | number) {
    const val = String(value)
    clientSettingsPreview.value = val
    clientSettings.value.state = 'idle'
    clientSettings.value.pendingDirectory = val === 'unknown' ? 'E:\\Preview Unknown\\Game' : null
    clientSettings.value.pendingVersionLabel = null
    clientSettings.value.errorText = null
}

function chooseClientDirectory() {
    if (!clientSettings.value.canEdit || clientSettings.value.state === 'checking' || clientSettings.value.state === 'saving') {
        return
    }

    const nextDirectory = clientSettings.value.directory === 'D:\\Games\\Aether Gazer\\Official\\Game'
        ? 'E:\\Preview Client\\AetherGazer'
        : 'D:\\Games\\Aether Gazer\\Official\\Game'
    clientSettings.value.state = 'checking'
    clientSettingsPreview.value = 'recognized'
    clientSettings.value.errorText = null
    showFeedback('演示：正在识别所选客户端目录。')
    window.setTimeout(() => {
        if (isDisposed.value) return
        clientSettings.value.pendingDirectory = nextDirectory
        clientSettings.value.pendingVersionLabel = '5.3.1 · 客户端308 / 资源321'
        clientSettings.value.state = 'idle'
        showFeedback('演示：目录和版本识别完成，尚未保存。')
    }, 450)
}

async function saveClientDirectory() {
    const settings = clientSettings.value
    if (!settings.canEdit || settings.state === 'checking' || settings.state === 'saving' || !settings.pendingDirectory) {
        return
    }

    settings.state = 'saving'
    settings.errorText = null
    showFeedback('演示：正在保存客户端路径，不会启动服务或游戏。')
    await pause(550)
    if (isDisposed.value) return

    settings.directory = settings.pendingDirectory
    settings.versionLabel = settings.pendingVersionLabel ?? null
    settings.pendingDirectory = null
    settings.pendingVersionLabel = null
    settings.state = 'idle'
    showFeedback('演示：客户端路径已保存，服务和客户端状态未改变。')
}

function cancelClientDirectory() {
    if (!clientSettings.value.canEdit || clientSettings.value.state === 'checking' || clientSettings.value.state === 'saving') {
        return
    }

    clientSettings.value.pendingDirectory = null
    clientSettings.value.pendingVersionLabel = null
}

function makeLongSaveList(): ApSaveManagerSave[] {
    return Array.from({ length: 18 }, (_, index) => ({
        id: 'preview-long-save-' + (index + 1),
        name: index === 0 ? '本地继承存档' : '演示存档 ' + String(index + 1).padStart(2, '0'),
        level: index === 7 ? null : Math.max(1, 98 - index * 3),
        nickname: index === 0 ? '奥西里斯试炼' : '演示角色 ' + (index + 1),
        updatedLabel: index === 0 ? '今天 14:32 · 预览' : index + ' 天前 · 预览',
        isActive: index === 0,
    }))
}

function makeMissingMetaSaves(): ApSaveManagerSave[] {
    return [
        {
            id: 'preview-missing-1',
            name: '未知摘要存档（不可读元数据示例）',
            level: null,
            nickname: null,
            updatedLabel: null,
            isActive: true,
        },
        initialSaves[1],
    ]
}

function applySavePreviewState(raw: string | number) {
    const value = String(raw) as typeof savePreviewState.value
    saveOperationId += 1
    savePreviewState.value = value
    saveManager.value = {
        ...saveManager.value,
        saves: value === 'empty'
            ? []
            : value === 'single'
                ? initialSaves.slice(0, 1).map((save) => ({ ...save }))
                : value === 'long'
                    ? makeLongSaveList()
                    : value === 'missing-meta'
                        ? makeMissingMetaSaves()
                        : initialSaves.map((save) => ({ ...save })),
        isCreating: value === 'pending',
        newSaveName: value === 'pending' ? '待继续的本地存档' : '新的本地存档',
        skipPrologue: value === 'pending',
        busy: value === 'busy',
        progress: value === 'failed' || value === 'pending'
            ? { percent: 53, detail: '演示模拟：已处理部分示例存档数据。', elapsedSeconds: 12 }
            : value === 'busy'
                ? { percent: 41, detail: '演示模拟：正在准备本地存档文件。', elapsedSeconds: 8 }
                : undefined,
        stage: value === 'failed' || value === 'pending'
            ? '添加存档时中断'
            : value === 'busy'
                ? '正在创建本地存档'
                : null,
        errorText: value === 'failed'
            ? '示例失败：预览操作在处理过程中中断，进度已保留。'
            : value === 'pending'
                ? '上次创建在系统确认阶段中断，已锁定原有参数，点击继续即可完成。'
                : null,
        pendingPreparation: value === 'pending'
            ? { name: '待继续的本地存档', skipPrologue: true }
            : null,
    }
}

function toggleCreateSave() {
    if (!saveManager.value.canEdit || saveManager.value.busy || saveManager.value.pendingPreparation) return
    saveManager.value.isCreating = !saveManager.value.isCreating
    saveManager.value.errorText = null
    saveManager.value.progress = undefined
    saveManager.value.stage = null
    if (saveManager.value.isCreating) {
        saveManager.value.newSaveName = '新的本地存档'
        saveManager.value.skipPrologue = false
    }
}

async function runSaveOperation(stage: string, detail: string, onComplete: () => void) {
    if (!saveManager.value.canEdit || saveManager.value.busy || isDisposed.value) return

    const operationId = ++saveOperationId
    saveManager.value.busy = true
    saveManager.value.stage = stage
    saveManager.value.errorText = null
    saveManager.value.progress = { percent: 10, detail, elapsedSeconds: 0 }

    for (const percent of [38, 72, 94]) {
        await pause(200)
        if (isDisposed.value || operationId !== saveOperationId) return
        saveManager.value.progress = {
            percent,
            detail: '演示模拟：操作正在进行，不会访问真实存档。',
            elapsedSeconds: Math.round(percent / 20),
        }
    }

    if (isDisposed.value || operationId !== saveOperationId) return
    onComplete()
    saveManager.value.busy = false
    saveManager.value.pendingPreparation = null
    saveManager.value.progress = {
        percent: 100,
        detail: '演示模拟：操作已完成。',
        elapsedSeconds: 12,
    }
    showFeedback('演示操作已完成；服务和游戏状态未改变。')
}

function addExistingSave() {
    runSaveOperation('正在添加已有存档', '演示模拟：正在导入一个示例存档。', () => {
        const nextSave: ApSaveManagerSave = {
            id: 'preview-imported-' + Date.now(),
            name: '本地添加的存档',
            level: null,
            nickname: null,
            updatedLabel: '刚添加 · 预览',
            isActive: false,
        }
        saveManager.value.saves = [nextSave, ...saveManager.value.saves]
    })
}

function createSave() {
    if (!saveManager.value.newSaveName.trim()) return
    const name = saveManager.value.newSaveName.trim()
    runSaveOperation('正在创建本地存档', '演示模拟：正在准备新存档数据。', () => {
        saveManager.value.saves = [
            {
                id: 'preview-created-' + Date.now(),
                name,
                level: null,
                nickname: null,
                updatedLabel: '刚创建 · 预览',
                isActive: false,
            },
            ...saveManager.value.saves,
        ]
        saveManager.value.isCreating = false
    })
}

function activateSave(id: string) {
    runSaveOperation('正在切换当前存档', '演示模拟：正在更新预览存档选择。', () => {
        saveManager.value.saves = saveManager.value.saves.map((save) => ({
            ...save,
            isActive: save.id === id,
        }))
    })
}

function refreshSaves() {
    runSaveOperation('正在刷新存档列表', '演示模拟：正在读取示例存档摘要。', () => {
        showFeedback('示例存档列表已刷新。')
    })
}

function chooseSaveDataDirectory() {
    if (!saveManager.value.canEdit || saveManager.value.busy || saveManager.value.pendingPreparation) return
    saveManager.value.dataDirectory = saveManager.value.dataDirectory
        ? null
        : 'E:\\MR Preview Data\\Saves'
    showFeedback(saveManager.value.dataDirectory
        ? '演示：新存档位置已更改，现有存档不会迁移。'
        : '演示：已恢复默认新存档位置。')
}

onUnmounted(() => {
    isDisposed.value = true
    saveOperationId += 1
})
</script>

<template>
    <UApp class="service-console-demo" :theme="dark ? 'dark' : 'light'">
        <div class="service-console-demo__controls" role="region" aria-label="交互预览控制">
            <div class="service-console-demo__bar">
                <div class="service-console-demo__notice">
                    <AgBadge tone="telemetry" size="sm">交互预览</AgBadge>
                    <span class="service-console-demo__notice-text">全部路径、版本与存档均为合成状态</span>
                </div>

                <div class="service-console-demo__quick-controls">
                    <AgSelect
                        v-model="state"
                        class="service-console-demo__select"
                        label="服务状态"
                        hide-label
                        :options="states"
                        aria-label="切换服务预览状态"
                        :disabled="busy || clientActive"
                    />
                    <AgSelect
                        :model-value="clientState"
                        class="service-console-demo__select"
                        label="客户端状态"
                        hide-label
                        :options="clientStates"
                        aria-label="切换客户端预览状态"
                        :disabled="clientBusy"
                        @update:model-value="noteClientPreviewState"
                    />
                    <AgButton
                        variant="ghost"
                        size="sm"
                        :aria-expanded="controlsExpanded"
                        aria-controls="service-demo-advanced-controls"
                        @click="controlsExpanded = !controlsExpanded"
                    >
                        {{ controlsExpanded ? '收起模拟选项' : '模拟选项' }}
                    </AgButton>
                </div>
            </div>

            <div
                v-if="controlsExpanded"
                id="service-demo-advanced-controls"
                class="service-console-demo__drawer"
            >
                <AgSelect
                    v-model="demoSection"
                    class="service-console-demo__select"
                    label="页面"
                    hide-label
                    :options="demoSections"
                    aria-label="快速切换预览页面"
                />
                <AgSelect
                    :model-value="savePreviewState"
                    class="service-console-demo__select"
                    label="存档状态"
                    hide-label
                    :options="savePreviewStates"
                    aria-label="选择存档管理预览状态"
                    @update:model-value="applySavePreviewState"
                />
                <AgSelect
                    :model-value="clientSettingsPreview"
                    class="service-console-demo__select"
                    label="目录识别"
                    hide-label
                    :options="[{ label: '正常识别', value: 'recognized' }, { label: '未知版本（不可保存）', value: 'unknown' }]"
                    aria-label="选择客户端设置预览状态"
                    @update:model-value="previewClientSettings"
                />
                <AgSelect
                    v-model="activeGmSaveId"
                    class="service-console-demo__select"
                    label="GM 存档作用域"
                    hide-label
                    :options="gmSaveScopes"
                    aria-label="切换模拟存档作用域"
                />
                <AgButton
                    :variant="simulatePollFault ? 'telemetry' : 'ghost'"
                    size="sm"
                    :aria-pressed="simulatePollFault"
                    @click="simulatePollFault = !simulatePollFault"
                >
                    {{ simulatePollFault ? '轮询故障：模拟中' : '模拟轮询中断' }}
                </AgButton>
                <AgButton
                    :variant="simulateMaterialsFault ? 'danger' : 'ghost'"
                    size="sm"
                    :aria-pressed="simulateMaterialsFault"
                    @click="simulateMaterialsFault = !simulateMaterialsFault"
                >
                    {{ simulateMaterialsFault ? '材料诊断错误：开' : '模拟材料诊断失败' }}
                </AgButton>
                <AgButton
                    :variant="reducedMotion ? 'telemetry' : 'ghost'"
                    size="sm"
                    :aria-pressed="reducedMotion"
                    @click="setManualReducedMotion(manualReducedMotion === true ? false : true)"
                >
                    {{ reducedMotion ? '减弱动效：开' : '减弱动效：关' }}
                </AgButton>
            </div>
        </div>

        <ApServiceConsole
            :state="state"
            :can-start="canStart && !busy"
            :can-stop="canStop"
            :busy="busy"
            :preview-section="demoSection"
            :client-state="clientState"
            :client-can-launch="canLaunchClient"
            :client-busy="clientBusy"
            :client-error-text="clientErrorText"
            :poll-error-text="pollErrorText"
            :client-poll-error-text="clientPollErrorText"
            :service-ready="serviceReady"
            :instance-id="instanceId"
            :manifest-short="clientSettings.versionLabel"
            :uptime-label="uptimeLabel"
            :target-version="clientSettings.versionLabel"
            :save-revision="184"
            :transaction-count="263"
            save-updated-label="14:32 · 预览"
            :save-verified="true"
            :endpoints="endpoints"
            :events="events"
            :error-text="errorText"
            :preview="true"
            :dark="dark"
            @start="startPreviewService"
            @stop="stopPreviewService"
            @launch-client="launchPreviewClient"
            @refresh="refreshPreview"
            @poll-retry="recoverPollFault"
            @help="showFeedback('已打开客户端启动步骤。')"
            @components="emit('components')"
            @theme="dark = $event"
            @section-change="demoSection = $event"
        >
            <template #client-settings>
                <ApClientSettings
                    :model="clientSettings"
                    @choose="chooseClientDirectory"
                    @save="saveClientDirectory"
                    @cancel="cancelClientDirectory"
                />
            </template>

            <template #environment>
                <ApSaveManager
                    :model="saveManager"
                    @create-toggle="toggleCreateSave"
                    @update:newSaveName="saveManager.newSaveName = $event"
                    @update:skipPrologue="saveManager.skipPrologue = $event"
                    @add-existing="addExistingSave"
                    @create="createSave"
                    @activate="activateSave"
                    @refresh="refreshSaves"
                    @choose-data="chooseSaveDataDirectory"
                />
            </template>

            <template #gm>
                <ApGmWorkspace
                    embedded
                    :ready="state === 'running'"
                    :busy="busy"
                    :revision="activeGmRevision"
                    :save-key="activeGmSaveId"
                    :target-save-name="activeGmTargetName"
                    :items="[
                        { id: '1', name: '艾因索菲币', category: 'currency', categoryName: '货币' },
                        { id: '20001', name: '相位稳定剂', category: 'material', categoryName: '养成材料' },
                        { id: '20002', name: '冷却剂', category: 'material', categoryName: '养成材料' },
                        { id: '20003', name: '神格经验结晶', category: 'material', categoryName: '养成材料' },
                    ]"
                    :characters="[{ id: '90001', name: '薇儿丹蒂' }, { id: '90002', name: '托特' }]"
                    :can-refresh="state === 'running'"
                    :history="activeGmHistory"
                    @submit="submitGmPreview"
                    @refresh="showFeedback('组件预览已刷新目录与记录。')"
                />
            </template>

            <template #requests>
                <ApRequestLog
                    :entries="requestEntries"
                    :session-available="true"
                    :can-follow="serviceReady"
                    :paused="requestPaused"
                    :busy="requestBusy"
                    :dropped="requestDropped"
                    :last-updated-label="requestUpdatedLabel"
                    @refresh="refreshPreviewRequests"
                    @update:paused="requestPaused = $event"
                />
            </template>

            <template #diagnostics>
                <DiagnosticsDemo :failure="simulateMaterialsFault" />
            </template>
        </ApServiceConsole>

        <AgToast v-model:open="feedbackOpen" :message="feedback" tone="info" />
    </UApp>
</template>

<style scoped>
.service-console-demo {
    display: flex;
    flex-direction: column;
    height: auto;
    min-height: 100dvh;
    overflow: visible;
    background: var(--ag-bg-canvas);
}

.service-console-demo :deep(.ap-service-console) {
    flex: 1 1 auto;
}

.service-console-demo__controls {
    display: grid;
    gap: 8px;
    padding: 5px 20px;
    border-bottom: 1px dashed var(--ag-border-strong);
    background: var(--ag-bg-recessed);
}

.service-console-demo__bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 12px;
}

.service-console-demo__notice {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 8px;
    color: var(--ag-ink-muted);
    font-size: 0.74rem;
}

.service-console-demo__quick-controls,
.service-console-demo__drawer {
    display: flex;
    min-width: 0;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 8px;
}

.service-console-demo__drawer {
    padding-top: 6px;
    border-top: 1px solid color-mix(in srgb, var(--ag-border) 65%, transparent);
}

.service-console-demo__select {
    min-width: 112px;
    max-width: 170px;
    flex: 1 1 118px;
}

@media (max-width: 880px) {
    .service-console-demo__controls {
        padding: 5px 14px;
    }

    .service-console-demo__notice-text {
        display: none;
    }
}

@media (max-width: 640px) {
    .service-console-demo__quick-controls {
        flex: 1 1 100%;
        justify-content: flex-start;
    }

    .service-console-demo__select {
        max-width: none;
    }
}
</style>

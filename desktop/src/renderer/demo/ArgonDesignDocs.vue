<script setup lang="ts">
import { computed, ref } from 'vue'
import { isDeploymentSaveName } from '../../shared/deployment-contracts'
import { useSpringValue } from '../design-system/physics'
import OrbitalTelemetryCanvas from '../design-system/OrbitalTelemetryCanvas.vue'
import { useArgonTheme } from '../design-system/theme'
import SaveBackupDemo from './SaveBackupDemo.vue'
import InventorySummaryDemo from './InventorySummaryDemo.vue'
import ApViewerDialog from '../ui/ApViewerDialog.vue'
import ApCharacterPlayback from '../ui/ApCharacterPlayback.vue'
import ApCharacterRoster from '../ui/ApCharacterRoster.vue'
import ApPreviewHeader from '../ui/ApPreviewHeader.vue'
import ApCharacterDock from '../ui/ApCharacterDock.vue'
import ApMotionLibrary from '../ui/ApMotionLibrary.vue'
import ApStudioSettingsPanel from '../ui/ApStudioSettingsPanel.vue'
import { DEFAULT_STUDIO_SETTINGS } from '../ui/studio-settings'
import ApCharacterChoice from '../ui/ApCharacterChoice.vue'
import {
    AgBadge,
    AgButton,
    AgCard,
    AgEmptyState,
    AgInput,
    AgModal,
    AgNotice,
    AgNumberInput,
    AgPathPlate,
    AgProgressTrack,
    AgSelect,
    AgTabs,
    AgTextarea,
    AgToast,
    ApBadge,
    ApButton,
} from '../ui'
import type { ApServiceConsoleState } from '../ui'

const emit = defineEmits<{
    preview: [hash: '#service-preview' | '#setup-preview' | '#gm-preview']
}>()

const {
    themeMode,
    setTheme,
    reducedMotion,
    manualReducedMotion,
    setManualReducedMotion,
} = useArgonTheme()

const demoTab = ref<'tokens' | 'components'>('tokens')
const demoBusy = ref(false)
const demoModalOpen = ref(false)
const viewerDialogOpen = ref(false)
const demoClip = ref('idle')
const demoPlaying = ref(false)
const demoRosterCollapsed = ref(false)
const demoHero = ref(1076)
const demoForm = ref('base')
const demoSound = ref('zh')
const demoQualityOpen = ref(false)
const demoQuality = ref({ ...DEFAULT_STUDIO_SETTINGS })
const modalTriggerEl = ref<HTMLElement | null>(null)
const toastOpen = ref(false)
const toastMessage = ref('')

const demoInput = ref('测试　全角空格校验')
const demoNumber = ref<number | null>(1.5)
const demoCategory = ref('telemetry')
const demoBody = ref('星枢仪生产设计系统：支持字符数与 UTF-8 字节实时双重校验。')
const demoProgressMode = ref<'determinate' | 'indeterminate' | 'confirming' | 'failed' | 'complete'>('indeterminate')
const canvasState = ref<ApServiceConsoleState>('running')
const springTarget = ref(36)

const springLive = useSpringValue(springTarget, { stiffness: 140, damping: 14 })

const demoInputErr = computed(() => {
    const val = demoInput.value
    if (!val.trim()) {
        return '请输入存档名称。'
    }
    if (!isDeploymentSaveName(val)) {
        return '名称支持文字、数字、符号和半角空格；请替换全角空格或不可见字符。'
    }
    return ''
})

const demoNumErr = computed(() => {
    const val = demoNumber.value
    if (val === null || !Number.isInteger(val) || val < 1 || val > 365) {
        return '有效天数须为 1 到 365 的整数。'
    }
    return ''
})

const encoder = typeof TextEncoder !== 'undefined' ? new TextEncoder() : null
const demoBodyErr = computed(() => {
    const val = demoBody.value
    if ([...val].length > 1000) {
        return `正文最多允许 1000 个字符（当前 ${[...val].length} 字）。`
    }
    const bytes = encoder ? encoder.encode(val).length : val.length
    if (bytes > 4000) {
        return `正文超出 4000 UTF-8 字节上限（当前 ${bytes} B）。`
    }
    return ''
})

const progressProps = computed(() => {
    const modes = {
        determinate: { percent: 68, stage: '正在核验客户端制品摘要', detail: '8 / 12 项已完成校验', elapsedSeconds: 9, status: 'active' as const },
        indeterminate: { percent: null, stage: '正在统计本地文件总量', detail: '暂不可计算百分比时显示脉冲校准轨道', elapsedSeconds: 5, status: 'active' as const },
        confirming: { percent: 88, stage: '等待 Windows 系统确认', detail: '请在原生系统窗口完成确认', elapsedSeconds: 14, status: 'confirming' as const },
        failed: { percent: 42, stage: '准备流程已中断', detail: '已保留参数与进度，可直接继续恢复', elapsedSeconds: 18, status: 'failed' as const },
        complete: { percent: 100, stage: '初始化完成', detail: '服务与客户端不会自动启动', elapsedSeconds: 21, status: 'complete' as const },
    }
    return modes[demoProgressMode.value]
})

const colorTokens = [
    { name: '--ag-bg-canvas', role: '画布基底 CANVAS' },
    { name: '--ag-bg-surface', role: '主表面层级 SURFACE' },
    { name: '--ag-bg-elevated', role: '浮层与输入控件 ELEVATED' },
    { name: '--ag-bg-recessed', role: '内凹路径与槽位 RECESSED' },
    { name: '--ag-accent', role: '朱砂核心强调 ACCENT' },
    { name: '--ag-telemetry', role: '天青物理遥测 TELEMETRY' },
    { name: '--ag-success', role: '运行就绪语义 READY' },
    { name: '--ag-warning', role: '系统等待或只读 WARNING' },
    { name: '--ag-danger', role: '阻断级错误 DANGER' },
]

const spacingScale = [
    { token: '--ag-space-1', px: '4px' },
    { token: '--ag-space-2', px: '8px' },
    { token: '--ag-space-3', px: '12px' },
    { token: '--ag-space-4', px: '16px' },
    { token: '--ag-space-5', px: '24px' },
    { token: '--ag-space-6', px: '32px' },
]

const showcaseTabs = [
    { id: 'tokens', label: 'Tokens 与物理动效', code: '01' },
    { id: 'components', label: 'Ag* / Ap* 交互原语', code: '02' },
]

const canvasStates: Array<{ value: ApServiceConsoleState; label: string }> = [
    { value: 'stopped', label: '已停止 STOPPED' },
    { value: 'checking', label: '检查环境 CHECKING' },
    { value: 'starting', label: '启动中 IGNITION' },
    { value: 'running', label: '运行中 PHASE LOCK' },
    { value: 'stopping', label: '停止中 DRAINING' },
    { value: 'failed', label: '异常 FAULT' },
    { value: 'external', label: '外部实例 EXTERNAL' },
]

function triggerDemoBusy() {
    demoBusy.value = true
    toastMessage.value = '正在执行异步校验预览…'
    toastOpen.value = true
    window.setTimeout(() => {
        demoBusy.value = false
    }, 850)
}

function openFocusModal(event: MouseEvent) {
    if (event.currentTarget instanceof HTMLElement) {
        modalTriggerEl.value = event.currentTarget
    }
    demoModalOpen.value = true
}

function toggleReduced() {
    setManualReducedMotion(manualReducedMotion.value === true ? false : true)
}
</script>

<template>
    <div class="ag-docs ag-grid-backdrop">
        <div class="ag-docs__container">
            <header class="ag-docs__hero">
                <div>
                    <p class="ag-docs__eyebrow ag-mono">MASURCA REGULUS // DESIGN SYSTEM PRODUCTION ATLAS</p>
                    <h1 class="ag-docs__title">星枢仪生产设计系统与组件文档</h1>
                    <p class="ag-docs__subtitle">
                        Titanium / Eclipse 双光学主题 Tokens、阻尼动力学曲线、Canvas 天体遥测画布、Ag* 原语与向后兼容的 Ap* 生产组件。
                    </p>
                </div>

                <div class="ag-docs__controls">
                    <div class="ag-docs__control-row">
                        <AgButton
                            :variant="themeMode === 'light' ? 'primary' : 'secondary'"
                            size="sm"
                            @click="setTheme('light')"
                        >
                            Daylight · 钛白浅色
                        </AgButton>
                        <AgButton
                            :variant="themeMode === 'dark' ? 'primary' : 'secondary'"
                            size="sm"
                            @click="setTheme('dark')"
                        >
                            Eclipse · 曜石深色
                        </AgButton>
                        <AgButton
                            :variant="reducedMotion ? 'telemetry' : 'ghost'"
                            size="sm"
                            :aria-pressed="reducedMotion"
                            @click="toggleReduced"
                        >
                            {{ reducedMotion ? '静态减弱动效：开' : '减弱动效：系统/关' }}
                        </AgButton>
                    </div>

                    <div class="ag-docs__preview-links">
                        <span class="ag-mono ag-docs__link-tag">JUMP TO STAGE-A DEMOS:</span>
                        <ApButton variant="ghost" size="sm" @click="emit('preview', '#service-preview')">
                            #service-preview
                        </ApButton>
                        <ApButton variant="ghost" size="sm" @click="emit('preview', '#setup-preview')">
                            #setup-preview
                        </ApButton>
                        <ApButton variant="ghost" size="sm" @click="emit('preview', '#gm-preview')">
                            #gm-preview
                        </ApButton>
                    </div>
                </div>
            </header>

            <AgTabs v-model="demoTab" :items="showcaseTabs" label="Argon 设计文档栏目">
                <template #tokens>
                    <div class="ag-docs__stack">
                        <AgCard
                            index="01 // OPTICS"
                            title="双光学语义色彩系统"
                            description="Light（Titanium Draft 钛白工程图纸）与 Dark（Eclipse Observatory 曜石星穹）共享同一套语义 Tokens，正文字号对比度均 ≥ 4.5:1。"
                        >
                            <div class="ag-docs__swatches">
                                <div v-for="tok in colorTokens" :key="tok.name" class="ag-docs__swatch">
                                    <span class="ag-docs__swatch-chip" :style="{ backgroundColor: `var(${tok.name})` }" />
                                    <div class="ag-docs__swatch-meta">
                                        <code class="ag-mono">{{ tok.name }}</code>
                                        <span>{{ tok.role }}</span>
                                    </div>
                                </div>
                            </div>
                        </AgCard>

                        <div class="ag-docs__two-col">
                            <AgCard index="02 // TYPOGRAPHY" title="三轨排印等级与等宽对齐">
                                <div class="ag-docs__type-scale">
                                    <div class="ag-docs__type-row">
                                        <span class="ag-mono ag-docs__type-tag">EDITORIAL SERIF</span>
                                        <p class="ag-docs__type-editorial">Masurca Regulus · 星枢仪观测台</p>
                                    </div>
                                    <div class="ag-docs__type-row">
                                        <span class="ag-mono ag-docs__type-tag">ARCHITECTURAL DISPLAY</span>
                                        <p class="ag-docs__type-display">PHASE LOCK · 本地回环服务就绪</p>
                                    </div>
                                    <div class="ag-docs__type-row">
                                        <span class="ag-mono ag-docs__type-tag">TABULAR MONO</span>
                                        <p class="ag-mono ag-docs__type-mono">
                                            rev:0184 · tx=263 · 127.0.0.1:19100 · sha256:4b9c71e8
                                        </p>
                                    </div>
                                </div>
                            </AgCard>

                            <AgCard index="03 // SPATIAL" title="4px 栅格标尺与全局焦点环">
                                <div class="ag-docs__spacing-list">
                                    <div v-for="sp in spacingScale" :key="sp.token" class="ag-docs__spacing-row">
                                        <code class="ag-mono">{{ sp.token }}</code>
                                        <span class="ag-docs__spacing-bar" :style="{ width: `var(${sp.token})` }" />
                                        <span class="ag-mono">{{ sp.px }}</span>
                                    </div>
                                </div>
                                <div class="ag-docs__focus-check">
                                    <span class="ag-mono">FOCUS RING CHECK (TAB KEY)</span>
                                    <button type="button" class="ag-docs__focus-btn">
                                        使用 Tab 键盘聚焦检验双色焦点环
                                    </button>
                                </div>
                            </AgCard>
                        </div>

                        <AgCard
                            index="04 // KINETIC"
                            title="阻尼谐振、磁吸边界与 OrbitalTelemetryCanvas"
                            description="磁吸交互使用 data-ag-motion-boundary 与视口钳位保证按钮永不越出容器；Prefers Reduced Motion 自动切换为高对比静态校准态。"
                        >
                            <div class="ag-docs__physics-grid">
                                <div class="ag-docs__physics-ctrl">
                                    <span class="ag-mono ag-docs__spring-val">{{ Math.round(springLive) }}%</span>
                                    <div class="ag-docs__btn-row">
                                        <AgButton variant="secondary" size="sm" @click="springTarget = 12">12%</AgButton>
                                        <AgButton variant="secondary" size="sm" @click="springTarget = 64">64%</AgButton>
                                        <AgButton variant="primary" size="sm" @click="springTarget = 98">98%</AgButton>
                                    </div>
                                    <AgProgressTrack
                                        stage="弹簧阻尼进度演示"
                                        :percent="Math.round(springLive)"
                                        detail="stiffness=140, damping=14（启用减弱动效时零延迟直达）"
                                    />
                                    <div class="ag-docs__boundary-box" data-ag-motion-boundary>
                                        <span class="ag-mono ag-docs__boundary-tag">MOTION BOUNDARY CLAMP TEST</span>
                                        <AgButton variant="primary" size="sm">左侧贴边磁吸</AgButton>
                                        <AgButton variant="telemetry" size="sm">右侧贴边磁吸</AgButton>
                                    </div>
                                </div>

                                <div class="ag-docs__canvas-demo">
                                    <AgSelect
                                        v-model="canvasState"
                                        label="画布状态驱动"
                                        :options="canvasStates"
                                    />
                                    <OrbitalTelemetryCanvas
                                        :service-state="canvasState"
                                        client-state="idle"
                                        :listeners="[
                                            { id: 'sdk', label: 'SDK', address: 'http://127.0.0.1:19100', ready: canvasState === 'running' },
                                            { id: 'gateway', label: 'GW', address: 'tcp://127.0.0.1:19101', ready: canvasState === 'running' },
                                            { id: 'auth', label: 'AUTH', address: 'tcp://127.0.0.1:19102', ready: canvasState === 'running' },
                                        ]"
                                    />
                                </div>
                            </div>
                        </AgCard>
                    </div>
                </template>

                <template #components>
                    <div class="ag-docs__stack">
                        <AgCard
                            index="UI // 01"
                            title="AgButton / ApButton 与非颜色独占状态徽章"
                            description="兼容现有 ApButton 全部 variants，并增强磁吸微动反馈与明暗对比度（Dark 主按钮采用亮朱砂配深墨前景色）。"
                        >
                            <div class="ag-docs__btn-row">
                                <AgButton variant="primary">主操作 Primary</AgButton>
                                <AgButton variant="telemetry">遥测 Telemetry</AgButton>
                                <AgButton variant="secondary">次操作 Secondary</AgButton>
                                <AgButton variant="ghost">幽灵 Ghost</AgButton>
                                <AgButton variant="danger">阻断 Danger</AgButton>
                                <AgButton variant="primary" :busy="demoBusy" @click="triggerDemoBusy">
                                    {{ demoBusy ? '异步处理中…' : '触发加载态与 Toast' }}
                                </AgButton>
                                <AgButton variant="secondary" disabled>禁用 Locked</AgButton>
                            </div>

                            <div class="ag-docs__badge-row">
                                <AgBadge tone="neutral">待机 STANDBY</AgBadge>
                                <AgBadge tone="accent" pulse>核心 ACCENT</AgBadge>
                                <AgBadge tone="telemetry" pulse>校准 CHECKING</AgBadge>
                                <AgBadge tone="success">就绪 READY</AgBadge>
                                <AgBadge tone="warning">只读锁定 READONLY</AgBadge>
                                <AgBadge tone="danger">需要处理 FAULT</AgBadge>
                                <ApBadge tone="accent">ApBadge 兼容导出</ApBadge>
                            </div>
                        </AgCard>

                        <AgCard
                            index="UI // 02"
                            title="受控输入、整数严格校验与超长路径铭牌"
                            description="AgNumberInput 绝不对 1.5 静默取整，而是标红并提供无障碍 aria-invalid 与字段校验文本；AgPathPlate 支持完整换行与键盘聚焦选中。"
                        >
                            <div class="ag-docs__form-grid">
                                <AgInput
                                    v-model="demoInput"
                                    label="存档名称校验（含全角空格示例）"
                                    :maxlength="60"
                                    show-count
                                    required
                                    :error="demoInputErr"
                                />
                                <AgNumberInput
                                    v-model="demoNumber"
                                    label="整数严格校验（输入 1.5 报错）"
                                    suffix="天"
                                    :min="1"
                                    :max="365"
                                    required
                                    :error="demoNumErr"
                                />
                                <AgSelect
                                    v-model="demoCategory"
                                    label="分类选择 AgSelect"
                                    :options="[
                                        { value: 'telemetry', label: '遥测通道 / Telemetry' },
                                        { value: 'archive', label: '本地存档 / Archive' },
                                    ]"
                                />
                            </div>

                            <AgTextarea
                                v-model="demoBody"
                                label="多行文本与 UTF-8 字节双重计数"
                                :max-chars="1000"
                                :max-bytes="4000"
                                :error="demoBodyErr"
                            />

                            <AgPathPlate
                                label="超长 Windows 路径容器（overflow-wrap: anywhere）"
                                path="D:\Games\AetherGazer\Official_CN_Production_Build\Client_Windows_x64_Release_5.3.1\VeryLongNestedSubfolderName\Data\AssetBundles"
                                status="verified"
                                status-text="已识别 · 可用"
                            />
                        </AgCard>

                        <AgCard
                            index="UI // 03"
                            title="进度轨道、分离提示与确定性焦点恢复弹窗"
                            description="AgModal 关闭或按下 Escape 后在 nextTick 立即归还焦点至触发按钮，避免固定超时竞争。"
                        >
                            <div class="ag-docs__btn-row">
                                <AgButton
                                    v-for="mode in (['determinate', 'indeterminate', 'confirming', 'failed', 'complete'] as const)"
                                    :key="mode"
                                    :variant="demoProgressMode === mode ? 'primary' : 'secondary'"
                                    size="sm"
                                    @click="demoProgressMode = mode"
                                >
                                    {{ mode }}
                                </AgButton>
                                <AgButton variant="telemetry" size="sm" @click="openFocusModal">
                                    打开焦点恢复弹窗演示
                                </AgButton>
                                <ApButton variant="secondary" size="sm" @click="demoQualityOpen = !demoQualityOpen">查看器画质面板</ApButton>
                                <ApStudioSettingsPanel v-if="demoQualityOpen" mode="settings" :settings="demoQuality" :caps="{ samples: [2, 4, 8], maxAnisotropy: 16, hdr: true }" @patch="Object.assign(demoQuality, $event)" @reset-settings="demoQuality = { ...DEFAULT_STUDIO_SETTINGS }" @close="demoQualityOpen = false" />
                                <ApButton variant="secondary" size="sm" @click="viewerDialogOpen = true">查看器确认框</ApButton>
                                <ApCharacterChoice label="战斗形态" :options="[{ id: 'base', label: '默认' }, { id: 'skill', label: '技能形态' }]" :selected="demoForm" @select="demoForm = $event" />
                                <ApCharacterPlayback label="动作" :tracks="[{ id: 'idle', label: '待机', group: '展示' }, { id: 'attack1', label: '普攻 1', group: '普攻' }]"
                                    :selected="demoClip" :playing="demoPlaying" @select="demoClip = $event" @toggle="demoPlaying = !demoPlaying" />
                                <ApCharacterChoice label="动作声音" :options="[{ id: 'zh', label: '中文' }, { id: 'ja', label: '日文' }, { id: 'off', label: '关闭' }]" :selected="demoSound" @select="demoSound = $event" />
                            </div>

                            <div class="studio" style="background: #e8e7e3; border-radius: var(--studio-round)">
                                <ApPreviewHeader title="太一·庚辰" :collapsed="demoRosterCollapsed" @toggle="demoRosterCollapsed = !demoRosterCollapsed">
                                    <ApCharacterChoice label="换装" :options="[{ id: '107602', label: '海上的私语' }]" selected="107602" />
                                </ApPreviewHeader>
                            </div>
                            <ApCharacterRoster v-if="!demoRosterCollapsed" style="width: 240px" :ids="[1076, 1170, 1095]"
                                :names="{ 1076: '太一·庚辰', 1170: '昭阳·金乌', 1095: '颤蛇·托特' }" :active="demoHero" :portraits="{}" @select="demoHero = $event" />
                            <ApCharacterDock audition>
                                <ApMotionLibrary :options="[{ id: 'idle', label: '展示待机' }, { id: 'jump', label: '跳跃', group: '连贯动作' }, { id: 'start', label: '起跳 · jump_start', segment: true }]"
                                    :selected="demoClip" :playing="demoPlaying" :busy="false" @select="demoClip = $event; demoPlaying = true" @toggle="demoPlaying = !demoPlaying" />
                                <template #audio>
                                    <ApCharacterPlayback label="声音" :tracks="[{ id: 'voice', label: '问候' }]" selected="voice" :playing="demoPlaying" @toggle="demoPlaying = !demoPlaying" />
                                </template>
                            </ApCharacterDock>
                            <AgProgressTrack v-bind="progressProps" />

                            <div class="ag-docs__two-col">
                                <AgNotice tone="warning" title="系统窗口凭据说明">
                                    需要 Windows 身份验证时由系统原生窗口接管；本组件体系绝不采集密码或令牌。
                                </AgNotice>
                                <AgEmptyState
                                    title="空数据标准准星空态"
                                    description="所有空目录、无匹配筛选结果均附清晰下一步操作提示。"
                                />
                            </div>
                        </AgCard>
                        <SaveBackupDemo />
                        <InventorySummaryDemo />
                    </div>
                </template>
            </AgTabs>
        </div>

        <AgModal
            v-model:open="demoModalOpen"
            title="无障碍焦点托管演示弹窗"
            eyebrow="A11Y // FOCUS RESTORATION"
            :return-focus-to="modalTriggerEl"
        >
            <p class="ag-docs__modal-copy">
                开启弹窗后焦点将自动进入对话框并在内部按钮间循环；按下 <code class="ag-mono">Escape</code> 或点击关闭按钮会确定性地将焦点归还至触发按钮。
            </p>
        </AgModal>

        <ApViewerDialog v-if="viewerDialogOpen" title="清除预缓存" @cancel="viewerDialogOpen = false">
            <span>清除当前客户端版本的模型预缓存。已另存的导出文件会保留。</span>
            <template #actions>
                <ApButton variant="secondary" @click="viewerDialogOpen = false">取消</ApButton>
                <ApButton variant="danger" @click="viewerDialogOpen = false">确认清除</ApButton>
            </template>
        </ApViewerDialog>
        <AgToast v-model:open="toastOpen" :message="toastMessage" tone="info" />
    </div>
</template>

<style scoped>
.ag-docs {
    min-height: 100dvh;
    padding: 28px 28px 64px;
    background-color: var(--ag-bg-canvas);
    color: var(--ag-ink-primary);
}

.ag-docs__container {
    display: grid;
    width: 100%;
    max-width: 1220px;
    margin: 0 auto;
    min-width: 0;
    gap: var(--ag-space-5);
}

.ag-docs__hero {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--ag-space-4);
    padding-bottom: var(--ag-space-4);
    border-bottom: 1px solid var(--ag-border-strong);
}

.ag-docs__eyebrow {
    margin: 0 0 6px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ag-docs__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: clamp(1.6rem, 2.8vw, 2.3rem);
    font-weight: 600;
    line-height: 1.15;
}

.ag-docs__subtitle {
    margin: 8px 0 0;
    max-width: 66ch;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-sm);
    line-height: 1.6;
}

.ag-docs__controls {
    display: grid;
    justify-items: end;
    gap: 8px;
}

.ag-docs__control-row,
.ag-docs__preview-links,
.ag-docs__btn-row,
.ag-docs__badge-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ag-docs__link-tag {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.ag-docs__stack {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.ag-docs__swatches {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: var(--ag-space-3);
}

.ag-docs__swatch {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.ag-docs__swatch-chip {
    width: 34px;
    height: 34px;
    flex: 0 0 auto;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-xs);
}

.ag-docs__swatch-meta {
    display: grid;
    min-width: 0;
    gap: 2px;
    font-size: var(--ag-text-xs);
}

.ag-docs__swatch-meta code {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-micro);
}

.ag-docs__swatch-meta span {
    color: var(--ag-ink-muted);
}

.ag-docs__two-col {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-4);
}

.ag-docs__type-scale,
.ag-docs__spacing-list {
    display: grid;
    gap: 12px;
}

.ag-docs__type-row {
    display: grid;
    gap: 4px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--ag-border);
}

.ag-docs__type-tag {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
}

.ag-docs__type-editorial {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.45rem;
    font-weight: 600;
}

.ag-docs__type-display {
    margin: 0;
    font-family: var(--ag-font-display);
    font-size: 1.15rem;
    font-weight: 700;
}

.ag-docs__type-mono {
    margin: 0;
    font-size: var(--ag-text-xs);
    color: var(--ag-telemetry);
    overflow-wrap: anywhere;
}

.ag-docs__spacing-row {
    display: grid;
    grid-template-columns: 108px minmax(40px, 1fr) 44px;
    align-items: center;
    gap: 10px;
    font-size: var(--ag-text-xs);
}

.ag-docs__spacing-bar {
    height: 8px;
    background: var(--ag-accent);
    border-radius: 1px;
}

.ag-docs__focus-check {
    display: grid;
    justify-items: start;
    gap: 8px;
    padding-top: 8px;
}

.ag-docs__focus-check span {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ag-docs__focus-btn {
    padding: 8px 14px;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-xs);
}

.ag-docs__physics-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.15fr) minmax(260px, 1fr);
    gap: var(--ag-space-4);
    align-items: start;
}

.ag-docs__physics-ctrl,
.ag-docs__canvas-demo {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-3);
}

.ag-docs__spring-val {
    font-size: 2.1rem;
    font-weight: 700;
    color: var(--ag-telemetry);
}

.ag-docs__boundary-box {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 10px 0;
    border-top: 1px dashed var(--ag-border-strong);
    border-bottom: 1px dashed var(--ag-border-strong);
}

.ag-docs__boundary-tag {
    width: 100%;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ag-docs__form-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--ag-space-3);
}

.ag-docs__modal-copy {
    margin: 0;
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-secondary);
    line-height: 1.7;
}

@media (max-width: 880px) {
    .ag-docs {
        padding: 18px 16px 48px;
    }

    .ag-docs__controls {
        justify-items: start;
    }

    .ag-docs__two-col,
    .ag-docs__physics-grid,
    .ag-docs__form-grid {
        grid-template-columns: minmax(0, 1fr);
    }
}
</style>

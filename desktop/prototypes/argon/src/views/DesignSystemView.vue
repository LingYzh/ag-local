<script setup>
import { computed, ref } from 'vue';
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
} from '../components/ui';
import OrbitalTelemetryCanvas from '../components/visual/OrbitalTelemetryCanvas.vue';
import { useTheme } from '../composables/useTheme';
import { useSpringValue } from '../composables/usePhysics';
import { validateGmInteger, validateSaveName } from '../contracts/validation';

const { themeMode, setTheme, reducedMotion, manualReducedMotion, setManualReducedMotion } = useTheme();

const demoBusy = ref(false);
const demoModalOpen = ref(false);
const demoInput = ref('测试　全角空格校验');
const demoNumber = ref(1.5);
const demoCategory = ref('telemetry');
const demoBody = ref('星枢观测原型组件集：支持实时字符与 UTF-8 字节计数。');
const demoProgressMode = ref('indeterminate');
const demoTab = ref('spec');
const springTarget = ref(36);

const springLive = useSpringValue(springTarget, { stiffness: 140, damping: 14 });

const demoInputErr = computed(() => validateSaveName(demoInput.value) ?? '');
const demoNumErr = computed(() => validateGmInteger(demoNumber.value, { min: 1, max: 365, label: '天数值' }) ?? '');

const progressProps = computed(() => {
    const modes = {
        determinate: { percent: 68, stage: '正在核验客户端制品摘要', detail: '8 / 12 项已完成校验', elapsedSeconds: 9, status: 'active' },
        indeterminate: { percent: null, stage: '正在统计本地文件总量', detail: '暂无法准确估算总百分比', elapsedSeconds: 5, status: 'active' },
        confirming: { percent: 88, stage: '等待 Windows 系统确认', detail: '请在系统原生窗口完成核验', elapsedSeconds: 14, status: 'confirming' },
        failed: { percent: 42, stage: '准备流程已中断', detail: '参数与文件已锁定保留，可直接继续恢复', elapsedSeconds: 18, status: 'failed' },
        complete: { percent: 100, stage: '初始化完成', detail: '服务与客户端未自动启动', elapsedSeconds: 21, status: 'complete' },
    };
    return modes[demoProgressMode.value] ?? modes.determinate;
});

const colorTokens = [
    { name: '--ag-bg-canvas', role: '画布基底' },
    { name: '--ag-bg-surface', role: '主表面层级' },
    { name: '--ag-bg-elevated', role: '浮层 / 输入控件' },
    { name: '--ag-bg-recessed', role: '内凹路径 / 槽位' },
    { name: '--ag-accent', role: '朱砂核心强调' },
    { name: '--ag-telemetry', role: '天青物理遥测' },
    { name: '--ag-success', role: '运行就绪语义' },
    { name: '--ag-warning', role: '系统等待 / 只读警示' },
    { name: '--ag-danger', role: '阻断级错误语义' },
];

const spacingScale = [
    { token: '--ag-space-1', px: '4px' },
    { token: '--ag-space-2', px: '8px' },
    { token: '--ag-space-3', px: '12px' },
    { token: '--ag-space-4', px: '16px' },
    { token: '--ag-space-5', px: '24px' },
    { token: '--ag-space-6', px: '32px' },
];

const showcaseTabs = [
    { id: 'spec', label: 'Tokens 与视觉语言', code: 'TOKEN' },
    { id: 'components', label: '交互原语图库', code: 'UI' },
];

function triggerDemoBusy() {
    demoBusy.value = true;
    setTimeout(() => {
        demoBusy.value = false;
    }, 900);
}
</script>

<template>
    <div class="ds-shell">
        <header class="ds-head">
            <div>
                <p class="ds-head__eyebrow ag-mono">ARGON DESIGN SYSTEM // TOKENS & COMPONENT ATLAS</p>
                <h1 class="ds-head__title">星枢仪设计语言与组件文档</h1>
            </div>
            <div class="ds-head__controls">
                <AgButton
                    :variant="themeMode === 'dark' ? 'primary' : 'secondary'"
                    size="sm"
                    @click="setTheme('dark')"
                >
                    曜石星穹 · Dark
                </AgButton>
                <AgButton
                    :variant="themeMode === 'light' ? 'primary' : 'secondary'"
                    size="sm"
                    @click="setTheme('light')"
                >
                    钛白星盘 · Light
                </AgButton>
                <AgButton
                    :variant="reducedMotion ? 'telemetry' : 'ghost'"
                    size="sm"
                    @click="setManualReducedMotion(manualReducedMotion === true ? false : true)"
                >
                    {{ reducedMotion ? '静态减弱动效：开' : '减弱动效：跟随系统/关' }}
                </AgButton>
            </div>
        </header>

        <AgTabs v-model="demoTab" :items="showcaseTabs" label="设计系统导航">
            <!-- TAB 1: TOKENS & PHYSICS -->
            <div v-if="demoTab === 'spec'" class="ds-section">
                <AgCard
                    index-label="01 // COLOR OPTICS"
                    title="双光学语义色彩系统"
                    description="所有主题值统一通过 CSS Tokens 驱动，满足 ≥ 4.5:1 可读对比度与非颜色独占语义。"
                >
                    <div class="ds-swatches">
                        <div v-for="tok in colorTokens" :key="tok.name" class="ds-swatch">
                            <span class="ds-swatch__chip" :style="{ backgroundColor: `var(${tok.name})` }" />
                            <div class="ds-swatch__meta">
                                <code class="ag-mono">{{ tok.name }}</code>
                                <span>{{ tok.role }}</span>
                            </div>
                        </div>
                    </div>
                </AgCard>

                <div class="ds-two-col">
                    <AgCard index-label="02 // TYPOGRAPHY" title="三轨字体排版体系">
                        <div class="ds-type-scale">
                            <div class="ds-type-row">
                                <span class="ag-mono ds-type-row__tag">EDITORIAL SERIF</span>
                                <p class="ds-type-editorial">Masurca Regulus · 星枢仪观测台</p>
                            </div>
                            <div class="ds-type-row">
                                <span class="ag-mono ds-type-row__tag">ARCHITECTURAL DISPLAY</span>
                                <p class="ds-type-display">READY · 本地回环服务就绪</p>
                            </div>
                            <div class="ds-type-row">
                                <span class="ag-mono ds-type-row__tag">TABULAR MONO</span>
                                <p class="ag-mono ds-type-mono">r0184 · tx=263 · 127.0.0.1:19100 · sha256:4b9c71e8</p>
                            </div>
                        </div>
                    </AgCard>

                    <AgCard index-label="03 // SPATIAL & FOCUS" title="4px 栅格标尺与焦点环">
                        <div class="ds-spacing-list">
                            <div v-for="sp in spacingScale" :key="sp.token" class="ds-spacing-row">
                                <code class="ag-mono">{{ sp.token }}</code>
                                <span class="ds-spacing-bar" :style="{ width: `var(${sp.token})` }" />
                                <span class="ag-mono">{{ sp.px }}</span>
                            </div>
                        </div>
                        <div class="ds-focus-demo">
                            <span class="ag-mono">FOCUS RING CHECK (TAB KEY)</span>
                            <button type="button" class="ds-focus-btn">用键盘 Tab 聚焦到此按钮检验焦点环</button>
                        </div>
                    </AgCard>
                </div>

                <AgCard
                    index-label="04 // KINETIC PHYSICS"
                    title="阻尼谐振物理曲线与天体图腾画布"
                    description="数值跃迁、微磁按钮与 2D Canvas 星轨共用一套阻尼动力学；当 prefers-reduced-motion 启用时自动切换为高对比静态校准态。"
                >
                    <div class="ds-physics-grid">
                        <div class="ds-physics-ctrl">
                            <span class="ag-mono ds-physics-ctrl__val">{{ Math.round(springLive) }}%</span>
                            <div class="ds-physics-ctrl__btns">
                                <AgButton variant="secondary" size="sm" @click="springTarget = 12">12%</AgButton>
                                <AgButton variant="secondary" size="sm" @click="springTarget = 64">64%</AgButton>
                                <AgButton variant="primary" size="sm" @click="springTarget = 98">98%</AgButton>
                            </div>
                            <AgProgressTrack
                                stage="弹簧阻尼同步演示"
                                :percent="Math.round(springLive)"
                                detail="stiffness=140, damping=14（启用减弱动效时零延迟直达）"
                            />
                        </div>
                        <div class="ds-physics-canvas">
                            <OrbitalTelemetryCanvas
                                service-state="READY"
                                client-state="idle"
                                :listeners="[
                                    { port: 19100, ready: true },
                                    { port: 19101, ready: true },
                                    { port: 19102, ready: true },
                                    { port: 19104, ready: true },
                                ]"
                            />
                        </div>
                    </div>
                </AgCard>
            </div>

            <!-- TAB 2: INTERACTIVE COMPONENT GALLERY -->
            <div v-else class="ds-section">
                <AgCard index-label="UI // BUTTONS & BADGES" title="按钮语义与非颜色独占状态徽章">
                    <div class="ds-btn-row">
                        <AgButton variant="primary">主操作 Primary</AgButton>
                        <AgButton variant="telemetry">遥测操作 Telemetry</AgButton>
                        <AgButton variant="secondary">次操作 Secondary</AgButton>
                        <AgButton variant="ghost">幽灵 Ghost</AgButton>
                        <AgButton variant="danger">阻断 Danger</AgButton>
                        <AgButton variant="primary" :busy="demoBusy" @click="triggerDemoBusy">
                            {{ demoBusy ? '处理中…' : '点击演示加载态' }}
                        </AgButton>
                        <AgButton variant="secondary" disabled>禁用 Locked</AgButton>
                    </div>

                    <div class="ds-badge-row">
                        <AgBadge tone="neutral">待机 STANDBY</AgBadge>
                        <AgBadge tone="accent" :pulse="true">重点 ACCENT</AgBadge>
                        <AgBadge tone="telemetry" :pulse="true">初始化 PREFLIGHT</AgBadge>
                        <AgBadge tone="success">运行就绪 READY</AgBadge>
                        <AgBadge tone="warning">只读锁定 READONLY</AgBadge>
                        <AgBadge tone="danger">异常 FAULT</AgBadge>
                    </div>
                </AgCard>

                <AgCard index-label="UI // FORMS & VALIDATION" title="受控表单、整数与长路径溢出防御">
                    <div class="ds-form-grid">
                        <AgInput
                            v-model="demoInput"
                            label="实时名称校验（内置全角空格错误示例）"
                            :maxlength="60"
                            :show-count="true"
                            :required="true"
                            :error="demoInputErr"
                        />
                        <AgNumberInput
                            v-model="demoNumber"
                            label="整数严格校验（输入 1.5 不静默取整）"
                            suffix="天"
                            :min="1"
                            :max="365"
                            :required="true"
                            :error="demoNumErr"
                        />
                        <AgSelect
                            v-model="demoCategory"
                            label="选择器 Select"
                            :items="[
                                { value: 'telemetry', label: '遥测通道 / Telemetry' },
                                { value: 'archive', label: '本地存档 / Archive' },
                            ]"
                        />
                    </div>

                    <AgTextarea
                        v-model="demoBody"
                        label="多行文本与双计数器"
                        :maxlength="1000"
                        :max-bytes="4000"
                    />

                    <AgPathPlate
                        label="超长 Windows 路径容器（键盘 Tab 可聚焦选中）"
                        path="D:\Games\AetherGazer\Official_CN_Production_Build\Client_Windows_x64_Release_5.3.1\VeryLongNestedSubfolderName\Data\AssetBundles"
                        status="verified"
                        status-text="wrap: anywhere"
                    />
                </AgCard>

                <AgCard index-label="UI // PROGRESS, NOTICES & MODAL" title="进度轨道、提示条与焦点托管弹窗">
                    <div class="ds-btn-row">
                        <AgButton
                            v-for="mode in ['determinate', 'indeterminate', 'confirming', 'failed', 'complete']"
                            :key="mode"
                            :variant="demoProgressMode === mode ? 'primary' : 'secondary'"
                            size="sm"
                            @click="demoProgressMode = mode"
                        >
                            {{ mode }}
                        </AgButton>
                        <AgButton variant="telemetry" size="sm" @click="demoModalOpen = true">
                            打开焦点恢复弹窗演示
                        </AgButton>
                    </div>

                    <AgProgressTrack v-bind="progressProps" />

                    <div class="ds-two-col">
                        <AgNotice tone="warning" title="只读与人工窗口提示">
                            等待 Windows 系统凭据时，管理器不会自行弹出密码输入框。
                        </AgNotice>
                        <AgEmptyState
                            title="零数据标准空态"
                            description="所有空列表、筛选无结果均带准星图腾与明确引导动作。"
                        />
                    </div>
                </AgCard>
            </div>
        </AgTabs>

        <AgModal v-model:open="demoModalOpen" title="无障碍焦点托管演示弹窗" eyebrow="A11Y // FOCUS TRAP">
            <p>
                打开此弹窗时焦点自动进入对话框并限制 Tab 键在其内部循环；按 <code class="ag-mono">Esc</code>、点击遮罩或关闭按钮均会将键盘焦点准确归还给触发按钮。
            </p>
        </AgModal>
    </div>
</template>

<style scoped>
.ds-shell {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-5);
}

.ds-head {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding-bottom: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.ds-head__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ds-head__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.ds-head__controls {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.ds-section {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.ds-swatches {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
    gap: var(--ag-space-3);
}

.ds-swatch {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
}

.ds-swatch__chip {
    width: 34px;
    height: 34px;
    flex: 0 0 auto;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-xs);
}

.ds-swatch__meta {
    display: grid;
    min-width: 0;
    gap: 2px;
    font-size: var(--ag-text-xs);
}

.ds-swatch__meta code {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-micro);
}

.ds-swatch__meta span {
    color: var(--ag-ink-muted);
}

.ds-two-col {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-4);
}

.ds-type-scale,
.ds-spacing-list {
    display: grid;
    gap: 12px;
}

.ds-type-row {
    display: grid;
    gap: 3px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--ag-border);
}

.ds-type-row__tag {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
}

.ds-type-editorial {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.55rem;
    font-weight: 600;
}

.ds-type-display {
    margin: 0;
    font-family: var(--ag-font-display);
    font-size: 1.25rem;
    font-weight: 700;
}

.ds-type-mono {
    margin: 0;
    font-size: var(--ag-text-xs);
    color: var(--ag-telemetry);
    overflow-wrap: anywhere;
}

.ds-spacing-row {
    display: grid;
    grid-template-columns: 110px minmax(40px, 1fr) 44px;
    align-items: center;
    gap: 10px;
    font-size: var(--ag-text-xs);
}

.ds-spacing-bar {
    height: 8px;
    background: var(--ag-accent);
    border-radius: 1px;
}

.ds-focus-demo {
    display: grid;
    justify-items: start;
    gap: 8px;
    padding-top: 8px;
}

.ds-focus-demo span {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ds-focus-btn {
    padding: 8px 14px;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-xs);
}

.ds-physics-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.2fr) minmax(240px, 1fr);
    gap: var(--ag-space-4);
    align-items: center;
}

.ds-physics-ctrl {
    display: grid;
    gap: var(--ag-space-3);
}

.ds-physics-ctrl__val {
    font-size: 2.2rem;
    font-weight: 700;
    color: var(--ag-telemetry);
}

.ds-physics-ctrl__btns,
.ds-btn-row,
.ds-badge-row {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.ds-physics-canvas {
    min-height: 220px;
}

.ds-form-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--ag-space-3);
}

@media (max-width: 860px) {
    .ds-two-col,
    .ds-physics-grid,
    .ds-form-grid {
        grid-template-columns: minmax(0, 1fr);
    }
}
</style>
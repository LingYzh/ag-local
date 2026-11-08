<script setup>
import { computed, ref } from 'vue';
import { AgBadge, AgButton, AgEmptyState, AgModal, AgNotice } from '../components/ui';
import OrbitalTelemetryCanvas from '../components/visual/OrbitalTelemetryCanvas.vue';
import { useSyntheticEngine } from '../composables/useSyntheticEngine';
import { useSpringValue } from '../composables/usePhysics';

const engine = useSyntheticEngine();
const helpOpen = ref(false);
const canvasComponent = ref(null);
const stageRef = ref(null);

const stateMeta = computed(() => {
    const map = {
        STOPPED: { label: '已停止', code: 'STANDBY', tone: 'neutral', desc: '服务未运行，环境与存档可自由配置。' },
        PREFLIGHT: { label: '正在初始化', code: 'PREFLIGHT', tone: 'telemetry', desc: '正在核验环境清单与本机回环端点。' },
        READY: { label: '运行中', code: 'READY', tone: 'success', desc: '本地回环就绪；点击“启动客户端”进入游戏。' },
        DRAINING: { label: '正在停止', code: 'DRAINING', tone: 'accent', desc: '正在安全排空连接并保存存档终态。' },
        FAILED: { label: '需要处理', code: 'FAULT', tone: 'danger', desc: '启停流程中断，请依据提示处理后重试。' },
        EXTERNAL: { label: '外部托管', code: 'EXTERNAL', tone: 'warning', desc: '服务正由另一窗口托管，当前只读观测。' },
    };
    return map[engine.serviceState.value] ?? map.STOPPED;
});

const clientMeta = computed(() => {
    const map = {
        idle: { label: '待启动', tone: 'neutral', desc: '服务就绪后可手动启动客户端。' },
        checking: { label: '校验条件', tone: 'telemetry', desc: '正在核验客户端目录与绑定。' },
        credentials: { label: '等待系统凭据', tone: 'warning', desc: '请在 Windows 原生弹窗内确认凭据，切勿在此输入密码。' },
        launching: { label: '正在启动', tone: 'telemetry', desc: '正在拉起游戏客户端窗口。' },
        running: { label: '运行中', tone: 'success', desc: '游戏进行中；结束后请先从游戏内正常退出，再停止服务。' },
        closed: { label: '已关闭', tone: 'neutral', desc: '客户端已关闭，可随时再次启动或停止服务。' },
        cancelled: { label: '已取消', tone: 'neutral', desc: '客户端启动已取消。' },
        failed: { label: '启动失败', tone: 'danger', desc: '客户端启动未完成。' },
        unknown: { label: '状态未知', tone: 'warning', desc: '请先检查任务窗口确认游戏是否已关闭。' },
    };
    return map[engine.clientState.value] ?? map.idle;
});

const serviceActionLabel = computed(() => {
    const st = engine.serviceState.value;
    if (st === 'READY') {
        return engine.clientBlocksShutdown.value ? '请先退出游戏客户端' : '停止服务';
    }
    if (st === 'PREFLIGHT') {
        return '正在启动服务…';
    }
    if (st === 'DRAINING') {
        return '正在停止服务…';
    }
    if (st === 'FAILED') {
        return '重试启动服务';
    }
    if (st === 'EXTERNAL') {
        return '外部窗口运行中';
    }
    return '启动服务';
});

const serviceActionDisabled = computed(() => {
    if (engine.serviceState.value === 'READY') {
        return !engine.canStopService.value;
    }
    return !engine.canStartService.value;
});

function handleServicePrimary() {
    if (engine.serviceState.value === 'READY') {
        engine.stopService();
    } else {
        engine.startService();
    }
}

function forwardStagePointer(event) {
    const el = stageRef.value;
    if (!el || !canvasComponent.value) {
        return;
    }
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) {
        return;
    }
    canvasComponent.value.setPointerNormalized(
        (event.clientX - rect.left) / rect.width,
        (event.clientY - rect.top) / rect.height,
        true,
    );
}

function clearStagePointer() {
    canvasComponent.value?.clearPointer();
}

const animatedRevision = useSpringValue(computed(() => engine.saveTelemetry.revision), { stiffness: 130, damping: 20 });
const animatedTx = useSpringValue(computed(() => engine.saveTelemetry.transactionCount), { stiffness: 130, damping: 20 });

const steps = [
    { id: 'check', label: '01 环境校验' },
    { id: 'boot', label: '02 服务就绪' },
    { id: 'bind', label: '03 客户端绑定' },
    { id: 'play', label: '04 手动启游' },
];

function stepState(index) {
    const st = engine.serviceState.value;
    if (st === 'READY') {
        if (index < 3) {
            return 'done';
        }
        return engine.clientState.value === 'running' ? 'done' : 'ready';
    }
    if (st === 'PREFLIGHT') {
        return index === 0 ? 'active' : 'pending';
    }
    if (st === 'DRAINING') {
        return index < 2 ? 'done' : 'pending';
    }
    if (st === 'FAILED') {
        return index === 0 ? 'error' : 'pending';
    }
    return 'pending';
}

const recentEvents = computed(() => engine.events.value.slice(0, 3));
</script>

<template>
    <div class="cmd-page">
        <!-- Open Spatial Canvas Hero Stage (No Enclosing Rectangular Card Box) -->
        <section
            ref="stageRef"
            class="cmd-stage"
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
                    :service-state="engine.serviceState.value"
                    :client-state="engine.clientState.value"
                    :listeners="engine.listeners.value"
                />
            </div>

            <!-- Asymmetric Editorial Foreground Layer -->
            <div class="cmd-stage__foreground">
                <header class="cmd-stage__topbar">
                    <div class="cmd-stage__kicker">
                        <span class="ag-mono cmd-stage__index">01 // COMMAND STAGE</span>
                        <span v-if="engine.serviceInstanceId.value" class="ag-mono cmd-stage__inst">
                            INSTANCE · {{ engine.serviceInstanceId.value }}
                        </span>
                    </div>
                    <div class="cmd-stage__util-actions">
                        <AgButton variant="ghost" size="sm" @click="helpOpen = true">
                            客户端启动步骤
                        </AgButton>
                        <AgButton
                            variant="secondary"
                            size="sm"
                            :busy="engine.serviceBusy.value === 'refresh'"
                            :disabled="Boolean(engine.serviceBusy.value)"
                            @click="engine.refreshService"
                        >
                            刷新状态
                        </AgButton>
                    </div>
                </header>

                <!-- Monumental Split Typographic Readout + Kinetic Control Dock -->
                <div class="cmd-hero-type">
                    <div class="cmd-hero-type__headline">
                        <div class="cmd-hero-type__status-row">
                            <AgBadge :tone="stateMeta.tone" :pulse="engine.serviceReady.value || engine.serviceTransitioning.value">
                                {{ stateMeta.code }}
                            </AgBadge>
                            <span class="cmd-hero-type__uptime ag-mono">{{ engine.uptimeLabel.value }}</span>
                        </div>
                        <h1 class="cmd-hero-type__title">{{ stateMeta.label }}</h1>
                        <p class="cmd-hero-type__desc">{{ stateMeta.desc }}</p>
                    </div>

                    <!-- Separated Notices -->
                    <div v-if="engine.serviceActionError.value || engine.servicePollError.value" class="cmd-notices">
                        <AgNotice
                            v-if="engine.serviceActionError.value"
                            tone="danger"
                            title="服务操作未完成"
                        >
                            {{ engine.serviceActionError.value.detail }}
                        </AgNotice>

                        <AgNotice
                            v-if="engine.servicePollError.value"
                            tone="warning"
                            title="后台状态轮询读取失败"
                        >
                            {{ engine.servicePollError.value.detail }}
                            <template #action>
                                <AgButton variant="ghost" size="sm" @click="engine.triggerPollFault(false)">
                                    重试读取
                                </AgButton>
                            </template>
                        </AgNotice>
                    </div>

                    <!-- Dual Manual Control Instrument Strip (Anchored by Hairlines, No Heavy Box) -->
                    <div class="cmd-dock">
                        <div class="cmd-dock__group">
                            <span class="ag-mono cmd-dock__cap">LOCAL SERVICE // 手动开服</span>
                            <div class="cmd-dock__row">
                                <AgButton
                                    :variant="engine.serviceReady.value ? 'secondary' : 'primary'"
                                    size="lg"
                                    :busy="engine.serviceBusy.value === 'start' || engine.serviceBusy.value === 'stop' || engine.serviceTransitioning.value"
                                    :disabled="serviceActionDisabled"
                                    @click="handleServicePrimary"
                                >
                                    {{ serviceActionLabel }}
                                </AgButton>
                                <span v-if="engine.serviceLockReason.value" class="cmd-dock__reason">
                                    {{ engine.serviceLockReason.value }}
                                </span>
                            </div>
                        </div>

                        <div class="cmd-dock__divider" aria-hidden="true" />

                        <div class="cmd-dock__group">
                            <div class="cmd-dock__head">
                                <span class="ag-mono cmd-dock__cap">GAME CLIENT // 独立启动</span>
                                <AgBadge size="sm" :tone="clientMeta.tone" :pulse="engine.clientState.value === 'running' || engine.clientBusy.value">
                                    {{ clientMeta.label }}
                                </AgBadge>
                            </div>
                            <div class="cmd-dock__row">
                                <AgButton
                                    variant="telemetry"
                                    size="lg"
                                    :busy="engine.clientBusy.value"
                                    :disabled="!engine.canLaunchClient.value"
                                    @click="engine.launchClient"
                                >
                                    启动客户端
                                </AgButton>
                                <span class="cmd-dock__client-note">
                                    {{ engine.clientLockReason.value || clientMeta.desc }}
                                </span>
                            </div>
                        </div>
                    </div>

                    <!-- Client Feedback Notices -->
                    <AgNotice
                        v-if="engine.clientActionError.value"
                        tone="danger"
                        title="客户端启动未完成"
                    >
                        {{ engine.clientActionError.value.detail }}
                    </AgNotice>
                    <AgNotice
                        v-else-if="engine.clientPollError.value"
                        tone="warning"
                        title="客户端状态读取暂时超时"
                    >
                        {{ engine.clientPollError.value.detail }}
                    </AgNotice>
                    <AgNotice
                        v-else-if="engine.clientState.value === 'credentials'"
                        tone="warning"
                        title="Windows 原生系统凭据"
                    >
                        请在 Windows 原生弹窗内确认账户凭据，本界面不采集密码。
                    </AgNotice>
                    <AgNotice
                        v-else-if="engine.clientState.value === 'running'"
                        tone="warning"
                        title="请先在游戏内正常退出"
                    >
                        结束游玩后请从游戏内退出，待状态回归“已关闭”再停止服务。
                    </AgNotice>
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

        <!-- Architectural Hairline Ledger Strip (Open Typography, Hairline Rules Instead of Nested Boxes) -->
        <section class="cmd-ledger" aria-label="运行遥测清单">
            <!-- Column 1: Active Save Metrics -->
            <div class="cmd-ledger__col">
                <header class="cmd-ledger__head">
                    <span class="ag-mono cmd-ledger__eyebrow">02 // ACTIVE ARCHIVE</span>
                    <AgBadge size="sm" :tone="engine.saveTelemetry.verified ? 'success' : 'neutral'">
                        {{ engine.saveTelemetry.verified ? '已校验' : '待校验' }}
                    </AgBadge>
                </header>
                <div class="cmd-ledger__stats">
                    <div>
                        <span class="ag-mono cmd-ledger__k">REVISION</span>
                        <strong class="cmd-ledger__num ag-mono">r{{ Math.round(animatedRevision) }}</strong>
                    </div>
                    <div>
                        <span class="ag-mono cmd-ledger__k">TX COUNT</span>
                        <strong class="cmd-ledger__num ag-mono">{{ Math.round(animatedTx) }}</strong>
                    </div>
                </div>
                <p class="cmd-ledger__meta ag-mono">LAST WRITE · {{ engine.saveTelemetry.updatedAt }}</p>
                <AgButton variant="ghost" size="sm" @click="engine.activeSection.value = 'environment'">
                    管理存档与目录 →
                </AgButton>
            </div>

            <!-- Column 2: Loopback Channels -->
            <div class="cmd-ledger__col">
                <header class="cmd-ledger__head">
                    <span class="ag-mono cmd-ledger__eyebrow">03 // LOOPBACK PORTS</span>
                    <span class="ag-mono cmd-ledger__sub">{{ engine.clientSavedVersion.value }}</span>
                </header>
                <ul class="cmd-ports">
                    <li v-for="ep in engine.listeners.value" :key="ep.capability" class="cmd-ports__row">
                        <span class="cmd-ports__label">{{ ep.label }}</span>
                        <code class="ag-mono cmd-ports__addr">{{ ep.protocol }}://{{ ep.address }}:{{ ep.port }}</code>
                        <span class="ag-mono cmd-ports__state" :class="{ 'cmd-ports__state--on': ep.ready }">
                            {{ ep.ready ? '● READY' : '○ IDLE' }}
                        </span>
                    </li>
                </ul>
            </div>

            <!-- Column 3: Event Ledger -->
            <div class="cmd-ledger__col">
                <header class="cmd-ledger__head">
                    <span class="ag-mono cmd-ledger__eyebrow">04 // EVENT STREAM</span>
                    <AgButton variant="ghost" size="sm" @click="engine.activeSection.value = 'telemetry'; engine.telemetryTab.value = 'events'">
                        全部记录 →
                    </AgButton>
                </header>
                <ul v-if="recentEvents.length" class="cmd-events">
                    <li v-for="evt in recentEvents" :key="evt.id" class="cmd-events__row">
                        <div class="cmd-events__top">
                            <AgBadge size="sm" :tone="evt.level === 'error' ? 'danger' : evt.level === 'warning' ? 'warning' : evt.level === 'success' ? 'success' : 'neutral'">
                                {{ evt.level.toUpperCase() }}
                            </AgBadge>
                            <span class="ag-mono cmd-events__time">{{ evt.at }}</span>
                        </div>
                        <strong class="cmd-events__title">{{ evt.title }}</strong>
                        <p class="cmd-events__detail">{{ evt.detail }}</p>
                    </li>
                </ul>
                <AgEmptyState v-else title="暂无状态事件" description="启动服务后将记录关键阶段。" />
            </div>
        </section>

        <AgModal v-model:open="helpOpen" title="客户端启动与退出守则" eyebrow="OPERATION // PROTOCOL">
            <ol class="cmd-help-list">
                <li>
                    <strong>第一步 · 手动启动服务：</strong>
                    点击主控区“启动服务”，等待本机回环端点全部进入就绪状态。
                </li>
                <li>
                    <strong>第二步 · 手动启动客户端：</strong>
                    点击“启动客户端”；如触发 Windows 凭据确认，请仅在系统原生窗口完成验证。
                </li>
                <li>
                    <strong>第三步 · 安全退出顺序：</strong>
                    结束游玩请先从游戏内退出，待客户端状态回到“已关闭”再停止服务或切换存档。
                </li>
            </ol>
            <AgNotice tone="telemetry" title="安全守则">
                凭据仅在 Windows 原生窗口确认，本控制台不采集或缓存密码。
            </AgNotice>
        </AgModal>
    </div>
</template>

<style scoped>
.cmd-page {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-6);
}

/* Open Kinetic Canvas Stage — zero boxed border wrapper */
.cmd-stage {
    position: relative;
    min-height: clamp(380px, 56vh, 520px);
    padding: var(--ag-space-2) 0 var(--ag-space-4);
    border-bottom: 1px solid var(--ag-border);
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
    pointer-events: none;
}

.cmd-stage__foreground button,
.cmd-stage__foreground a,
.cmd-stage__foreground [role="region"] {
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
    gap: var(--ag-space-2);
}

.cmd-hero-type {
    display: grid;
    max-width: min(100%, 640px);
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

/* Open Architectural Hairline Ledger Grid */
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

.cmd-help-list {
    margin: 0;
    padding-left: 20px;
    display: grid;
    gap: 10px;
    color: var(--ag-ink-secondary);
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

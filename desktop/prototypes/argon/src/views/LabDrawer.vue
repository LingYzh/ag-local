<script setup>
import { onUnmounted, watch } from 'vue';
import { AgBadge, AgButton, AgNotice, AgSelect } from '../components/ui';
import { useSyntheticEngine } from '../composables/useSyntheticEngine';
import { useTheme } from '../composables/useTheme';

const props = defineProps({
    open: {
        type: Boolean,
        required: true,
    },
});

const emit = defineEmits(['update:open']);
const engine = useSyntheticEngine();
const { themeMode, setTheme, reducedMotion, manualReducedMotion, setManualReducedMotion } = useTheme();

function close() {
    emit('update:open', false);
}

function onKeydown(event) {
    if (event.key === 'Escape' && props.open) {
        close();
    }
}

watch(
    () => props.open,
    (open) => {
        if (open) {
            window.addEventListener('keydown', onKeydown);
        } else {
            window.removeEventListener('keydown', onKeydown);
        }
    },
);

onUnmounted(() => {
    window.removeEventListener('keydown', onKeydown);
});

const scenarios = [
    { id: 'console-poll-isolation', label: '操作错 vs 轮询错隔离' },
    { id: 'console-gm-failure', label: 'GM 忙碌报错不锁屏' },
    { id: 'console-env-readonly', label: '运行时环境只读锁定' },
    { id: 'console-env-pending-dir', label: '长路径待保存目录隔离' },
    { id: 'console-diag-incomplete', label: '制品缺 role 降级诊断' },
    { id: 'setup-discovery-fail', label: '首配探测失败重查' },
    { id: 'setup-unknown-client', label: '首配未识别目录阻断' },
    { id: 'setup-pending-resume', label: '首配中断锁定续传' },
    { id: 'setup-indeterminate', label: '首配未知进度条' },
];

function triggerScenario(id) {
    engine.applyLabScenario(id);
    close();
}
</script>

<template>
    <Teleport to="body">
        <Transition name="ag-drawer">
            <div v-if="props.open" class="lab-backdrop" @click.self="close">
                <aside class="lab-drawer" role="dialog" aria-modal="true" aria-label="合成原型场景控制面板">
                    <header class="lab-drawer__head">
                        <div>
                            <p class="ag-mono lab-drawer__eyebrow">SYNTHETIC LAB // PREVIEW ONLY</p>
                            <h2 class="lab-drawer__title">原型场景控制面板</h2>
                        </div>
                        <AgButton variant="ghost" size="sm" aria-label="关闭模拟面板" @click="close">
                            ✕
                        </AgButton>
                    </header>

                    <div class="lab-drawer__body">
                        <AgNotice tone="telemetry" title="仅合成预览声明">
                            本面板仅用于切换合成边界条件以便视觉与交互验收；原型完全隔离运行，不访问 <code class="ag-mono">window.apDesktop</code>、不触碰真实存档或游戏进程。
                        </AgNotice>

                        <section class="lab-group">
                            <h3 class="lab-group__title ag-mono">INTERFACE MODE // 页面形态</h3>
                            <div class="lab-btns">
                                <AgButton
                                    v-for="m in [
                                        { id: 'console', label: '主控制台' },
                                        { id: 'setup', label: '首次配置向导' },
                                        { id: 'design-system', label: 'Tokens 与组件图谱' },
                                    ]"
                                    :key="m.id"
                                    :variant="engine.appMode.value === m.id ? 'primary' : 'secondary'"
                                    size="sm"
                                    @click="engine.appMode.value = m.id; close()"
                                >
                                    {{ m.label }}
                                </AgButton>
                            </div>
                        </section>

                        <section class="lab-group">
                            <h3 class="lab-group__title ag-mono">OPTICS & MOTION // 主题与减弱动效</h3>
                            <div class="lab-btns">
                                <AgButton
                                    :variant="themeMode === 'dark' ? 'primary' : 'secondary'"
                                    size="sm"
                                    @click="setTheme('dark')"
                                >
                                    曜石星穹 Dark
                                </AgButton>
                                <AgButton
                                    :variant="themeMode === 'light' ? 'primary' : 'secondary'"
                                    size="sm"
                                    @click="setTheme('light')"
                                >
                                    钛白星盘 Light
                                </AgButton>
                                <AgButton
                                    :variant="reducedMotion ? 'telemetry' : 'ghost'"
                                    size="sm"
                                    @click="setManualReducedMotion(manualReducedMotion === true ? false : true)"
                                >
                                    {{ reducedMotion ? '减弱动效：已强制开启' : '减弱动效：系统默认' }}
                                </AgButton>
                            </div>
                        </section>

                        <section class="lab-group">
                            <h3 class="lab-group__title ag-mono">SERVICE PRESET // 服务生命周期状态</h3>
                            <div class="lab-btns">
                                <AgButton
                                    v-for="st in ['STOPPED', 'PREFLIGHT', 'READY', 'DRAINING', 'FAILED', 'EXTERNAL']"
                                    :key="st"
                                    :variant="engine.serviceState.value === st ? 'primary' : 'secondary'"
                                    size="sm"
                                    @click="engine.setServicePreset(st)"
                                >
                                    {{ st }}
                                </AgButton>
                            </div>
                        </section>

                        <section class="lab-group">
                            <h3 class="lab-group__title ag-mono">CLIENT PRESET // 客户端启动状态</h3>
                            <div class="lab-btns">
                                <AgButton
                                    v-for="cs in [
                                        { id: 'idle', label: 'idle 待启' },
                                        { id: 'credentials', label: 'credentials 凭据窗' },
                                        { id: 'running', label: 'running 运行中' },
                                        { id: 'closed', label: 'closed 已关闭' },
                                        { id: 'unknown', label: 'unknown 状态未知' },
                                        { id: 'failed', label: 'failed 启动失败' },
                                    ]"
                                    :key="cs.id"
                                    :variant="engine.clientState.value === cs.id ? 'telemetry' : 'secondary'"
                                    size="sm"
                                    @click="engine.setClientPreset(cs.id)"
                                >
                                    {{ cs.label }}
                                </AgButton>
                            </div>
                        </section>

                        <section class="lab-group">
                            <h3 class="lab-group__title ag-mono">GM FAILURE INJECTION // GM 错误模拟</h3>
                            <AgSelect
                                v-model="engine.gmSimulateFailure.value"
                                label="GM 提交或刷新模拟故障"
                                :items="[
                                    { value: 'none', label: '正常响应 (无错误)' },
                                    { value: 'view-busy', label: 'view-busy · 控制器忙' },
                                    { value: 'revision-conflict', label: 'gm-revision-conflict · 存档修订号冲突' },
                                    { value: 'idempotency-conflict', label: 'gm-idempotency-conflict · 幂等冲突' },
                                ]"
                            />
                            <div class="lab-btns">
                                <AgButton
                                    variant="secondary"
                                    size="sm"
                                    @click="engine.triggerPollFault(!engine.servicePollError.value)"
                                >
                                    {{ engine.servicePollError.value ? '清除轮询瞬时报错' : '触发后台轮询读错' }}
                                </AgButton>
                            </div>
                        </section>

                        <section class="lab-group">
                            <h3 class="lab-group__title ag-mono">CONTRACT SCENARIOS // 一键契约边界跳转</h3>
                            <div class="lab-scenarios">
                                <AgButton
                                    v-for="sc in scenarios"
                                    :key="sc.id"
                                    variant="secondary"
                                    size="sm"
                                    @click="triggerScenario(sc.id)"
                                >
                                    {{ sc.label }}
                                </AgButton>
                            </div>
                        </section>
                    </div>
                </aside>
            </div>
        </Transition>
    </Teleport>
</template>

<style scoped>
.lab-backdrop {
    position: fixed;
    inset: 0;
    z-index: var(--ag-z-drawer);
    display: flex;
    justify-content: flex-end;
    background: var(--ag-bg-scrim);
    backdrop-filter: blur(6px);
}

.lab-drawer {
    display: grid;
    width: min(100vw, 440px);
    height: 100dvh;
    grid-template-rows: auto minmax(0, 1fr);
    border-left: 1px solid var(--ag-border-strong);
    background: var(--ag-bg-elevated);
    box-shadow: var(--ag-shadow-lg);
}

.lab-drawer__head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding: var(--ag-space-4) var(--ag-space-5);
    border-bottom: 1px solid var(--ag-border);
}

.lab-drawer__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-telemetry);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.lab-drawer__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.25rem;
    font-weight: 600;
}

.lab-drawer__body {
    overflow-y: auto;
    padding: var(--ag-space-4) var(--ag-space-5);
    display: grid;
    align-content: start;
    gap: var(--ag-space-5);
}

.lab-group {
    display: grid;
    gap: var(--ag-space-2);
}

.lab-group__title {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.1em;
}

.lab-btns,
.lab-scenarios {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
}

.ag-drawer-enter-active,
.ag-drawer-leave-active {
    transition: opacity var(--ag-duration-fast) ease;
}

.ag-drawer-enter-active .lab-drawer,
.ag-drawer-leave-active .lab-drawer {
    transition: transform var(--ag-duration-base) var(--ag-ease-kinetic);
}

.ag-drawer-enter-from,
.ag-drawer-leave-to {
    opacity: 0;
}

.ag-drawer-enter-from .lab-drawer,
.ag-drawer-leave-to .lab-drawer {
    transform: translateX(36px);
}
</style>
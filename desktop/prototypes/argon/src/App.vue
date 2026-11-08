<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { AgBadge, AgButton, AgToast } from './components/ui';
import BrandMark from './components/visual/BrandMark.vue';
import { useSyntheticEngine } from './composables/useSyntheticEngine';
import { useTheme } from './composables/useTheme';
import CommandOverviewView from './views/CommandOverviewView.vue';
import DeploymentSetupView from './views/DeploymentSetupView.vue';
import DesignSystemView from './views/DesignSystemView.vue';
import EnvironmentSavesView from './views/EnvironmentSavesView.vue';
import GmStudioView from './views/GmStudioView.vue';
import LabDrawer from './views/LabDrawer.vue';
import TelemetryDiagView from './views/TelemetryDiagView.vue';

const engine = useSyntheticEngine();
const { themeMode, setTheme, toggleTheme, setManualReducedMotion } = useTheme();
const navRefs = ref({});

const consoleSections = [
    { id: 'overview', code: '01', label: '指挥台', short: '总览' },
    { id: 'environment', code: '02', label: '环境与存档', short: '存档' },
    { id: 'gm', code: '03', label: 'GM 工作台', short: 'GM' },
    { id: 'telemetry', code: '04', label: '观测与诊断', short: '诊断' },
];

const activeSectionComponent = computed(() => {
    const map = {
        overview: CommandOverviewView,
        environment: EnvironmentSavesView,
        gm: GmStudioView,
        telemetry: TelemetryDiagView,
    };
    return map[engine.activeSection.value] ?? CommandOverviewView;
});

const heartbeatTone = computed(() => {
    if (engine.serviceState.value === 'READY') {
        return 'success';
    }
    if (engine.serviceState.value === 'FAILED') {
        return 'danger';
    }
    if (engine.serviceState.value === 'EXTERNAL') {
        return 'warning';
    }
    if (engine.serviceState.value === 'PREFLIGHT' || engine.serviceState.value === 'DRAINING') {
        return 'telemetry';
    }
    return 'neutral';
});

function setNavRef(id, el) {
    if (el) {
        navRefs.value[id] = el;
    }
}

function handleNavKeydown(event, index) {
    if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
        return;
    }
    event.preventDefault();
    const total = consoleSections.length;
    let next = index;
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
        next = (index + 1) % total;
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
        next = (index - 1 + total) % total;
    } else if (event.key === 'Home') {
        next = 0;
    } else if (event.key === 'End') {
        next = total - 1;
    }
    const target = consoleSections[next];
    if (target) {
        engine.activeSection.value = target.id;
        navRefs.value[target.id]?.focus();
    }
}

function applyUrlParams() {
    const params = new URLSearchParams(window.location.search);
    const urlTheme = params.get('theme');
    if (urlTheme === 'light' || urlTheme === 'dark') {
        setTheme(urlTheme);
    }
    if (params.get('motion') === 'reduced') {
        setManualReducedMotion(true);
    }
    const mode = params.get('mode');
    const section = params.get('section');
    const scenario = params.get('scenario');
    if (scenario) {
        engine.applyLabScenario(scenario);
    } else {
        if (mode === 'setup' || mode === 'design-system' || mode === 'console') {
            engine.appMode.value = mode;
        }
        if (section && consoleSections.some((s) => s.id === section)) {
            engine.activeSection.value = section;
        }
    }
}

watch(
    [() => engine.appMode.value, () => engine.activeSection.value],
    ([mode, section]) => {
        const nextHash = mode === 'console' ? `#console/${section}` : `#${mode}`;
        if (window.location.hash !== nextHash) {
            window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}${nextHash}`);
        }
    },
);

onMounted(() => {
    applyUrlParams();
});
</script>

<template>
    <div class="ag-app ag-grid-backdrop">
        <a href="#ag-main-stage" class="ag-skip-link">跳到主要内容</a>

        <header class="ag-horizon">
            <div class="ag-masthead">
                <div class="ag-masthead__brand">
                    <BrandMark :active="engine.serviceReady.value || engine.serviceTransitioning.value" />
                    <div class="ag-masthead__titles">
                        <span class="ag-masthead__wordmark">MASURCA REGULUS</span>
                        <span class="ag-masthead__sub ag-mono">CHRONOMETRIC OBSERVATORY</span>
                    </div>
                </div>

                <div class="ag-masthead__center">
                    <AgBadge size="sm" :tone="heartbeatTone" :pulse="engine.serviceReady.value || engine.serviceTransitioning.value">
                        SVC · {{ engine.serviceState.value }}
                    </AgBadge>
                    <span class="ag-masthead__client ag-mono">
                        CLIENT · {{ engine.clientState.value.toUpperCase() }}
                    </span>
                </div>

                <nav class="ag-masthead__actions" aria-label="原型模式切换">
                    <div class="ag-mode-group">
                        <button
                            type="button"
                            class="ag-mode-btn"
                            :class="{ 'ag-mode-btn--active': engine.appMode.value === 'console' }"
                            @click="engine.appMode.value = 'console'"
                        >
                            控制台
                        </button>
                        <button
                            type="button"
                            class="ag-mode-btn"
                            :class="{ 'ag-mode-btn--active': engine.appMode.value === 'setup' }"
                            @click="engine.appMode.value = 'setup'"
                        >
                            首配向导
                        </button>
                        <button
                            type="button"
                            class="ag-mode-btn"
                            :class="{ 'ag-mode-btn--active': engine.appMode.value === 'design-system' }"
                            @click="engine.appMode.value = 'design-system'"
                        >
                            设计图谱
                        </button>
                    </div>

                    <AgButton
                        variant="secondary"
                        size="sm"
                        :aria-label="themeMode === 'dark' ? '切换为钛白星盘浅色主题' : '切换为曜石星穹深色主题'"
                        @click="toggleTheme"
                    >
                        {{ themeMode === 'dark' ? '☼ 浅色' : '◐ 深色' }}
                    </AgButton>

                    <AgButton
                        variant="telemetry"
                        size="sm"
                        @click="engine.labOpen.value = true"
                    >
                        模拟面板
                    </AgButton>
                </nav>
            </div>

            <!-- Open Horizon Console Ribbon (Zero boxed sidebar) -->
            <nav v-if="engine.appMode.value === 'console'" class="ag-subnav" aria-label="控制台主导航">
                <div class="ag-subnav__inner" role="tablist" aria-label="控制台功能区">
                    <button
                        v-for="(sec, idx) in consoleSections"
                        :key="sec.id"
                        :ref="(el) => setNavRef(sec.id, el)"
                        type="button"
                        role="tab"
                        class="ag-subnav__item"
                        :class="{ 'ag-subnav__item--active': engine.activeSection.value === sec.id }"
                        :aria-selected="engine.activeSection.value === sec.id ? 'true' : 'false'"
                        :tabindex="engine.activeSection.value === sec.id ? 0 : -1"
                        @click="engine.activeSection.value = sec.id"
                        @keydown="handleNavKeydown($event, idx)"
                    >
                        <span class="ag-mono ag-subnav__code">{{ sec.code }}</span>
                        <span class="ag-subnav__label">{{ sec.label }}</span>
                        <span class="ag-subnav__short">{{ sec.short }}</span>
                    </button>
                </div>
            </nav>
        </header>

        <!-- Mode 1: Open Canvas Console Stage -->
        <main v-if="engine.appMode.value === 'console'" id="ag-main-stage" class="ag-stage" tabindex="-1">
            <Transition name="ag-stage-fade" mode="out-in">
                <KeepAlive>
                    <component :is="activeSectionComponent" :key="engine.activeSection.value" />
                </KeepAlive>
            </Transition>
        </main>

        <!-- Mode 2: First-Run Setup Wizard -->
        <main v-else-if="engine.appMode.value === 'setup'" id="ag-main-stage" class="ag-stage ag-stage--narrow" tabindex="-1">
            <DeploymentSetupView />
        </main>

        <!-- Mode 3: Tokens & Component Design System -->
        <main v-else id="ag-main-stage" class="ag-stage ag-stage--narrow" tabindex="-1">
            <DesignSystemView />
        </main>

        <LabDrawer v-model:open="engine.labOpen.value" />
        <AgToast :message="engine.toastMessage.value" :tone="engine.toastTone.value" />
    </div>
</template>

<style scoped>
.ag-app {
    display: grid;
    min-height: 100dvh;
    grid-template-rows: auto minmax(0, 1fr);
    min-width: 0;
}

.ag-skip-link {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
}

.ag-skip-link:focus {
    position: fixed;
    top: 12px;
    left: 12px;
    z-index: 200;
    width: auto;
    height: auto;
    clip-path: none;
    padding: 8px 14px;
    border-radius: var(--ag-radius-sm);
    background: var(--ag-accent);
    color: var(--ag-accent-ink);
    font-size: var(--ag-text-xs);
    font-weight: 700;
    text-decoration: none;
}

.ag-horizon {
    position: sticky;
    top: 0;
    z-index: var(--ag-z-nav);
    background: color-mix(in srgb, var(--ag-bg-canvas) 88%, transparent);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--ag-border);
}

.ag-masthead {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 16px;
    max-width: 1380px;
    margin: 0 auto;
    min-height: 54px;
    padding: 8px var(--ag-space-5);
}

.ag-masthead__brand {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
}

.ag-masthead__titles {
    display: grid;
    line-height: 1.1;
}

.ag-masthead__wordmark {
    font-family: var(--ag-font-editorial);
    font-size: 1.05rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: var(--ag-ink-primary);
}

.ag-masthead__sub {
    color: var(--ag-ink-muted);
    font-size: 0.62rem;
    letter-spacing: 0.16em;
}

.ag-masthead__center {
    display: flex;
    align-items: center;
    gap: 10px;
}

.ag-masthead__client {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
}

.ag-masthead__actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ag-mode-group {
    display: inline-flex;
    padding: 2px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-surface);
}

.ag-mode-btn {
    padding: 5px 10px;
    border: 0;
    border-radius: var(--ag-radius-xs);
    background: transparent;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    font-weight: 600;
    transition: background-color var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease;
}

.ag-mode-btn:hover {
    color: var(--ag-ink-primary);
}

.ag-mode-btn--active {
    background: var(--ag-accent);
    color: var(--ag-accent-ink);
}

.ag-subnav {
    border-top: 1px solid color-mix(in srgb, var(--ag-border) 68%, transparent);
    background: color-mix(in srgb, var(--ag-bg-surface) 58%, transparent);
}

.ag-subnav__inner {
    display: flex;
    flex-wrap: wrap;
    align-items: stretch;
    max-width: 1380px;
    margin: 0 auto;
    padding: 0 var(--ag-space-5);
    gap: 4px;
}

.ag-subnav__item {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 10px 16px;
    border: 0;
    background: transparent;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
    font-weight: 600;
    letter-spacing: 0.02em;
    transition: color var(--ag-duration-fast) ease, background-color var(--ag-duration-fast) ease;
}

.ag-subnav__item:hover {
    color: var(--ag-ink-primary);
    background: var(--ag-bg-hover);
}

.ag-subnav__item--active {
    color: var(--ag-ink-primary);
}

.ag-subnav__item--active::after {
    content: "";
    position: absolute;
    inset-inline: 12px;
    bottom: 0;
    height: 2px;
    background: var(--ag-accent);
}

.ag-subnav__code {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
}

.ag-subnav__short {
    display: none;
}

.ag-stage {
    width: 100%;
    min-width: 0;
    max-width: 1380px;
    margin: 0 auto;
    padding: var(--ag-space-5) var(--ag-space-5) var(--ag-space-7);
}

.ag-stage--narrow {
    padding-top: var(--ag-space-5);
}

.ag-stage-fade-enter-active,
.ag-stage-fade-leave-active {
    transition: opacity var(--ag-duration-fast) ease, transform var(--ag-duration-base) var(--ag-ease-kinetic);
}

.ag-stage-fade-enter-from,
.ag-stage-fade-leave-to {
    opacity: 0;
    transform: translateY(6px);
}

@media (max-width: 920px) {
    .ag-masthead {
        padding: 8px var(--ag-space-4);
    }

    .ag-subnav__inner {
        padding: 0 var(--ag-space-4);
    }

    .ag-stage {
        padding: var(--ag-space-4) var(--ag-space-4) var(--ag-space-6);
    }
}

@media (max-width: 640px) {
    .ag-masthead {
        padding: 8px 12px;
    }

    .ag-masthead__sub,
    .ag-masthead__client {
        display: none;
    }

    .ag-subnav__inner {
        padding: 0 8px;
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
    }

    .ag-subnav__item {
        justify-content: center;
        padding: 9px 4px;
        gap: 4px;
    }

    .ag-subnav__label {
        display: none;
    }

    .ag-subnav__short {
        display: inline;
        font-size: var(--ag-text-xs);
    }

    .ag-stage {
        padding: 14px 12px 48px;
    }
}
</style>
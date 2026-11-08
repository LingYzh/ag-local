<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { UApp } from '@lingyzh/ui';
import { ApButton, ApDiagnostics } from './ui';
import { useArgonTheme } from './design-system/theme';
import { callDesktop } from './api/desktop';
import type { BundleReport, EnvironmentInfo, FoundationFault, RuntimeStatus } from '../shared/contracts';
import type { ClientInventory } from '../shared/client-contracts';

defineEmits<{ components: [] }>();
const props = withDefaults(defineProps<{ embedded?: boolean }>(), { embedded: false });
const { themeMode, toggleTheme } = useArgonTheme();
const isDark = computed(() => themeMode.value === 'dark');
const environment = ref<EnvironmentInfo | null>(null);
const status = ref<RuntimeStatus | null>(null);
const directory = ref('');
const report = ref<BundleReport | null>(null);
const clientDirectory = ref('');
const clientInventory = ref<ClientInventory | null>(null);
const error = ref<FoundationFault | null>(null);
const busy = ref('');
let polling = false;
let timer: ReturnType<typeof setInterval> | undefined;
let disposed = false;

async function refresh(): Promise<void> {
    if (busy.value || polling || disposed) return;
    polling = true;
    try {
        const value = await callDesktop('getStatus');
        if (!disposed) status.value = value;
    } catch (cause) {
        if (!disposed) error.value = cause as FoundationFault;
    } finally {
        polling = false;
    }
}

async function operate(action: 'startService' | 'stopService' | 'chooseBundle' | 'inspectBundle'): Promise<void> {
    if (busy.value) return;
    busy.value = action;
    error.value = null;
    try {
        if (action === 'startService' || action === 'stopService') {
            status.value = await callDesktop(action);
        } else if (action === 'chooseBundle') {
            const selection = await callDesktop(action);
            if (selection) {
                directory.value = selection.directory;
                report.value = null;
            }
        } else {
            report.value = await callDesktop(action);
        }
    } catch (cause) {
        error.value = cause as FoundationFault;
    } finally {
        busy.value = '';
        await refresh();
    }
}

onMounted(async () => {
    try {
        environment.value = await callDesktop('getEnvironment');
    } catch (cause) {
        error.value = cause as FoundationFault;
    }
    await refresh();
    if (!disposed) timer = setInterval(() => { void refresh(); }, 2000);
});
onUnmounted(() => { disposed = true; clearInterval(timer); });

function inspectClient(action: 'chooseClient' | 'inspectClient'): void {
    if (busy.value) return;
    busy.value = action;
    error.value = null;
    const operation = action === 'chooseClient'
        ? callDesktop('chooseClient').then(selection => {
            if (selection) {
                clientDirectory.value = selection.directory;
                clientInventory.value = null;
            }
        })
        : callDesktop('inspectClient').then(inventory => { clientInventory.value = inventory; });
    void operation.catch(cause => { error.value = cause as FoundationFault; })
        .finally(() => { busy.value = ''; });
}
</script>
<template>
    <component
        :is="props.embedded ? 'section' : UApp"
        class="foundation-root ag-grid-backdrop"
        :class="{ 'foundation-root--embedded': props.embedded }"
        v-bind="props.embedded ? {} : { theme: isDark ? 'dark' : 'light' }"
    >
        <header v-if="!props.embedded" class="foundation-horizon">
            <strong class="foundation-brand">MASURCA REGULUS</strong>
            <div class="foundation-actions">
                <ApButton variant="ghost" size="sm" @click="$emit('components')">组件预览</ApButton>
                <ApButton variant="secondary" size="sm" :aria-label="isDark ? '切换到浅色主题' : '切换到深色主题'" @click="toggleTheme">
                    {{ isDark ? '浅色' : '深色' }}
                </ApButton>
            </div>
        </header>
        <main class="foundation-content">
            <header v-if="!props.embedded" class="foundation-heading">
                <p class="ag-mono">READ-ONLY MATERIAL OBSERVATORY</p>
                <h1>客户端兼容接入</h1>
                <p>选择材料，启动独立诊断进程，核对版本与制品摘要。</p>
            </header>
            <ApDiagnostics
                :environment="environment"
                :status="status"
                :directory="directory"
                :report="report"
                :client-directory="clientDirectory"
                :client-inventory="clientInventory"
                :error="error"
                :busy="busy"
                @start="operate('startService')"
                @stop="operate('stopService')"
                @choose-client="inspectClient('chooseClient')"
                @inspect-client="inspectClient('inspectClient')"
                @choose-bundle="operate('chooseBundle')"
                @inspect-bundle="operate('inspectBundle')"
            />
        </main>
    </component>
</template>

<style scoped>
.foundation-root {
    min-width: 0;
    min-height: 100dvh;
    background-color: var(--ag-bg-canvas);
    color: var(--ag-ink-primary);
}

.foundation-root--embedded {
    min-height: 0;
    background: transparent;
}

.foundation-horizon {
    position: sticky;
    top: 0;
    z-index: var(--ag-z-nav);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding: 12px var(--ag-space-5);
    border-bottom: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(14px);
}

.foundation-brand {
    font-family: var(--ag-font-editorial);
    letter-spacing: 0.05em;
}

.foundation-actions {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.foundation-content {
    max-width: var(--ag-content-max);
    min-width: 0;
    margin: 0 auto;
    padding: var(--ag-space-5) var(--ag-space-5) var(--ag-space-7);
}

.foundation-root--embedded .foundation-content {
    padding: 0;
}

.foundation-heading {
    margin-bottom: var(--ag-space-5);
}

.foundation-heading h1 {
    margin: 8px 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
}

.foundation-heading p {
    color: var(--ag-ink-muted);
}

.foundation-heading .ag-mono {
    color: var(--ag-accent);
    font-size: var(--ag-text-xs);
    letter-spacing: 0.1em;
}

@media (max-width: 640px) {
    .foundation-content {
        padding: 16px 12px 48px;
    }
}
</style>

<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref } from 'vue';
import { getDeploymentSetup } from './api/deployment';
import DeploymentSetupDemo from './demo/DeploymentSetupDemo.vue';
import GmWorkspaceDemo from './demo/GmWorkspaceDemo.vue';
import LibraryDocsView from './demo/LibraryDocsView.vue';
import ServiceConsoleDemo from './demo/ServiceConsoleDemo.vue';
import DeploymentSetupView from './DeploymentSetupView.vue';
import FoundationView from './FoundationView.vue';
import ServiceView from './ServiceView.vue';
import { ApButton, ApNotice } from './ui';
import ApCharacterLauncher from './ui/ApCharacterLauncher.vue';

const desktop = !!window.apDesktop;
const ApCharacterViewer = defineAsyncComponent(() => import('./ui/ApCharacterViewer.vue'));
const routeHash = ref(window.location.hash);
const firstSetupRequired = ref(false);
const startupCheckPending = ref(desktop && (routeHash.value === '' || routeHash.value === '#deployment-setup'));
const startupError = ref<string | null>(null);
const gmPreview = computed(() => routeHash.value === '#gm-preview');
const servicePreview = computed(() => routeHash.value === '#service-preview');
const deploymentSetupPreview = computed(() => routeHash.value === '#setup-preview');
const foundation = computed(() => routeHash.value === '#foundation');
const components = computed(() => !desktop || routeHash.value === '#components' || routeHash.value.startsWith('#/'));
let disposed = false;

function updateRoute() {
    if (window.apDesktop && window.location.hash === '#character-preview') {
        window.history.replaceState(null, '', window.location.pathname + window.location.search);
        void window.apDesktop.openCharacterViewer().then(result => {
            if (!result.ok) startupError.value = result.error.detail;
        });
        if (!firstSetupRequired.value) void checkStartup();
    }
    routeHash.value = window.location.hash;
}
onMounted(() => {
    window.addEventListener('hashchange', updateRoute);
    if (desktop && routeHash.value === '#character-preview') { updateRoute(); return; }
    if (!desktop || !startupCheckPending.value) return;

    void checkStartup();
});
async function checkStartup(): Promise<void> {
    startupCheckPending.value = true;
    startupError.value = null;
    try {
        const status = await getDeploymentSetup();
        if (!disposed && (routeHash.value === '' || routeHash.value === '#deployment-setup')) {
            firstSetupRequired.value = status.needsSetup;
            if (!status.needsSetup && routeHash.value === '#deployment-setup') {
                window.location.hash = '';
                updateRoute();
            }
        }
    } catch {
        if (!disposed) startupError.value = '无法读取本机配置，请检查安装与存档目录后重试。';
    } finally {
        if (!disposed) startupCheckPending.value = false;
    }
}
onUnmounted(() => {
    disposed = true;
    window.removeEventListener('hashchange', updateRoute);
});

function showComponentPreview() {
    window.location.hash = '#components';
    updateRoute();
}

function showService() {
    firstSetupRequired.value = false;
    window.location.hash = desktop ? '' : '#service-preview';
    updateRoute();
}

</script>

<template>
    <ApCharacterViewer v-if="routeHash === '#character-window'" standalone />
    <ApCharacterViewer v-else-if="routeHash === '#character-preview'" @close="showService" />
    <GmWorkspaceDemo v-else-if="gmPreview" @back="showComponentPreview" />
    <ServiceConsoleDemo v-else-if="servicePreview" @components="showComponentPreview" />
    <DeploymentSetupDemo v-else-if="deploymentSetupPreview" @components="showComponentPreview" />
    <FoundationView v-else-if="foundation" @components="showComponentPreview" />
    <DeploymentSetupView
        v-else-if="!components && firstSetupRequired"
        @back="showService"
        @complete="showService"
    />
    <div v-else-if="!components && (startupCheckPending || startupError)" class="app-startup">
        <div v-if="startupCheckPending" role="status" aria-live="polite">正在检查本机配置…</div>
        <ApNotice v-else tone="danger" title="本机配置检查未完成">
            {{ startupError }}
            <ApButton variant="secondary" @click="checkStartup">重试配置检查</ApButton>
            <ApCharacterLauncher />
        </ApNotice>
    </div>
    <ServiceView v-else-if="!components" @components="showComponentPreview" @configure="checkStartup" />
    <LibraryDocsView v-else @back="showService" />
</template>

<style scoped>
.app-startup {
    display: grid;
    min-height: 100vh;
    place-items: center;
    padding: 32px;
    background: var(--ap-color-page);
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-display);
}
</style>

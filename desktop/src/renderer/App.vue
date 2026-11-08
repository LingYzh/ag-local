<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { getDeploymentSetup } from './api/deployment';
import DeploymentSetupDemo from './demo/DeploymentSetupDemo.vue';
import GmWorkspaceDemo from './demo/GmWorkspaceDemo.vue';
import LibraryDocsView from './demo/LibraryDocsView.vue';
import ServiceConsoleDemo from './demo/ServiceConsoleDemo.vue';
import DeploymentSetupView from './DeploymentSetupView.vue';
import FoundationView from './FoundationView.vue';
import ServiceView from './ServiceView.vue';

const desktop = !!window.apDesktop;
const routeHash = ref(window.location.hash);
const firstSetupRequired = ref(false);
const startupCheckPending = ref(desktop && (routeHash.value === '' || routeHash.value === '#deployment-setup'));
const gmPreview = computed(() => routeHash.value === '#gm-preview');
const servicePreview = computed(() => routeHash.value === '#service-preview');
const deploymentSetupPreview = computed(() => routeHash.value === '#setup-preview');
const foundation = computed(() => routeHash.value === '#foundation');
const components = computed(() => !desktop || routeHash.value === '#components' || routeHash.value.startsWith('#/'));
let disposed = false;

function updateRoute() {
    routeHash.value = window.location.hash;
}
onMounted(() => {
    window.addEventListener('hashchange', updateRoute);
    if (!desktop || !startupCheckPending.value) return;

    void getDeploymentSetup().then((status) => {
        if (!disposed && (routeHash.value === '' || routeHash.value === '#deployment-setup')) {
            firstSetupRequired.value = status.needsSetup;
            if (!status.needsSetup && routeHash.value === '#deployment-setup') {
                window.location.hash = '';
                updateRoute();
            }
        }
    }).catch(() => {
        // The service page can display its own local status error if startup discovery fails.
    }).finally(() => {
        if (!disposed) startupCheckPending.value = false;
    });
});
onUnmounted(() => {
    disposed = true;
    window.removeEventListener('hashchange', updateRoute);
});

function showComponentPreview() {
    window.location.hash = '#/overview';
    updateRoute();
}

function showService() {
    firstSetupRequired.value = false;
    window.location.hash = desktop ? '' : '#service-preview';
    updateRoute();
}

</script>

<template>
    <GmWorkspaceDemo v-if="gmPreview" @back="showComponentPreview" />
    <ServiceConsoleDemo v-else-if="servicePreview" @components="showComponentPreview" />
    <DeploymentSetupDemo v-else-if="deploymentSetupPreview" @components="showComponentPreview" />
    <FoundationView v-else-if="foundation" @components="showComponentPreview" />
    <DeploymentSetupView
        v-else-if="!components && firstSetupRequired"
        @back="showService"
        @complete="showService"
    />
    <div v-else-if="!components && startupCheckPending" class="app-startup" role="status" aria-live="polite">
        正在检查本机配置…
    </div>
    <ServiceView v-else-if="!components" @components="showComponentPreview" />
    <LibraryDocsView v-else @back="showService" />
</template>

<style scoped>
.app-startup {
    display: grid;
    min-height: 100vh;
    place-items: center;
    background: var(--ap-color-page);
    color: var(--ap-color-muted);
    font-family: var(--ap-console-font-display);
}
</style>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import GmWorkspaceDemo from './demo/GmWorkspaceDemo.vue';
import LibraryDocsView from './demo/LibraryDocsView.vue';
import ServiceConsoleDemo from './demo/ServiceConsoleDemo.vue';
import FoundationView from './FoundationView.vue';
import ServiceView from './ServiceView.vue';

const desktop = !!window.apDesktop;
const routeHash = ref(window.location.hash);
const gmPreview = computed(() => routeHash.value === '#gm-preview');
const servicePreview = computed(() => routeHash.value === '#service-preview');
const foundation = computed(() => routeHash.value === '#foundation');
const components = computed(() => !desktop || routeHash.value === '#components' || routeHash.value.startsWith('#/'));

function updateRoute() {
    routeHash.value = window.location.hash;
}
onMounted(() => window.addEventListener('hashchange', updateRoute));
onUnmounted(() => window.removeEventListener('hashchange', updateRoute));

function showComponentPreview() {
    window.location.hash = '#/overview';
    updateRoute();
}

function showService() {
    window.location.hash = desktop ? '' : '#service-preview';
    updateRoute();
}
</script>

<template>
    <GmWorkspaceDemo v-if="gmPreview" @back="showComponentPreview" />
    <ServiceConsoleDemo v-else-if="servicePreview" @components="showComponentPreview" />
    <FoundationView v-else-if="foundation" @components="showComponentPreview" />
    <ServiceView v-else-if="!components" @components="showComponentPreview" />
    <LibraryDocsView v-else @back="showService" />
</template>

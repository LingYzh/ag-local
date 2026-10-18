<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { UApp, UButton } from '@lingyzh/ui'

const UiPreview = defineAsyncComponent(() => import('@lingyzh/ui/preview'))
defineEmits<{ back: [] }>()
</script>

<template>
    <UApp class="library-docs">
        <header class="library-docs__toolbar">
            <UButton variant="text" color="primary" size="sm" @click="$emit('back')">返回服务总览</UButton>
            <span>Masurca Regulus · 组件参考</span>
        </header>
        <UiPreview />
    </UApp>
</template>

<style scoped>
.library-docs {
    display: flex;
    flex-direction: column;
    height: 100dvh;
    min-height: 0;
    overflow: hidden;
    background: var(--ui-theme-background);
    color: var(--ui-theme-on-surface);
}

.library-docs__toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex: 0 0 40px;
    gap: 16px;
    padding: 0 20px;
    border-bottom: 1px solid var(--ui-theme-border);
    font-size: 12px;
    color: var(--ui-theme-muted);
}

.library-docs :deep(.docs-shell) {
    height: auto;
    flex: 1;
    min-height: 0;
}

@media (max-width: 520px) {
    .library-docs__toolbar > span {
        display: none;
    }
}
</style>

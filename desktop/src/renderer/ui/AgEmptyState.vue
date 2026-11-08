<script setup lang="ts">
interface Props {
    title?: string
    description?: string
}

const props = withDefaults(defineProps<Props>(), {
    title: '暂无记录',
    description: '',
})
</script>

<template>
    <div class="ag-empty">
        <div class="ag-empty__emblem" aria-hidden="true">
            <svg viewBox="0 0 40 40" width="32" height="32" fill="none">
                <circle cx="20" cy="20" r="16" stroke="currentColor" stroke-width="1" stroke-dasharray="3 3" />
                <circle cx="20" cy="20" r="6" stroke="currentColor" stroke-width="1.2" />
                <path d="M20 4V11M20 29V36M4 20H11M29 20H36" stroke="currentColor" stroke-width="1" />
            </svg>
        </div>
        <div class="ag-empty__copy">
            <h4 class="ag-empty__title">{{ props.title }}</h4>
            <p v-if="props.description" class="ag-empty__desc">{{ props.description }}</p>
            <div v-if="$slots.default || $slots.action" class="ag-empty__actions">
                <slot />
                <slot name="action" />
            </div>
        </div>
    </div>
</template>

<style scoped>
.ag-empty {
    display: grid;
    justify-items: center;
    text-align: center;
    gap: var(--ag-space-3);
    padding: var(--ag-space-6) var(--ag-space-4);
    border: 1px dashed var(--ag-border-strong);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
}

.ag-empty__emblem {
    color: var(--ag-ink-muted);
    opacity: 0.72;
}

.ag-empty__copy {
    display: grid;
    justify-items: center;
    gap: 6px;
    max-width: 400px;
}

.ag-empty__title {
    margin: 0;
    font-size: var(--ag-text-sm);
    font-weight: 650;
    color: var(--ag-ink-primary);
}

.ag-empty__desc {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.55;
}

.ag-empty__actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 8px;
    margin-top: 4px;
}
</style>

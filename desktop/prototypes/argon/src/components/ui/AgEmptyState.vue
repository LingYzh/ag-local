<script setup>
const props = defineProps({
    title: {
        type: String,
        required: true,
    },
    description: {
        type: String,
        default: '',
    },
    code: {
        type: String,
        default: 'EMPTY // STANDBY',
    },
});
</script>

<template>
    <div class="ag-empty">
        <div class="ag-empty__reticle" aria-hidden="true">
            <span class="ag-empty__ring" />
            <span class="ag-empty__cross" />
        </div>
        <span class="ag-empty__code ag-mono">{{ props.code }}</span>
        <strong class="ag-empty__title">{{ props.title }}</strong>
        <p v-if="props.description" class="ag-empty__desc">{{ props.description }}</p>
        <div v-if="$slots.action" class="ag-empty__action">
            <slot name="action" />
        </div>
    </div>
</template>

<style scoped>
.ag-empty {
    display: grid;
    justify-items: center;
    text-align: center;
    gap: var(--ag-space-2);
    padding: var(--ag-space-6) var(--ag-space-4);
    border: 1px dashed var(--ag-border-strong);
    border-radius: var(--ag-radius-md);
    background: color-mix(in srgb, var(--ag-bg-recessed) 48%, transparent);
}

.ag-empty__reticle {
    position: relative;
    width: 34px;
    height: 34px;
    display: grid;
    place-items: center;
    margin-bottom: 4px;
}

.ag-empty__ring {
    width: 28px;
    height: 28px;
    border: 1px solid var(--ag-border-strong);
    border-radius: 50%;
}

.ag-empty__cross {
    position: absolute;
    width: 14px;
    height: 14px;
}

.ag-empty__cross::before,
.ag-empty__cross::after {
    content: "";
    position: absolute;
    background: var(--ag-ink-muted);
}

.ag-empty__cross::before {
    top: 6px;
    left: 0;
    width: 14px;
    height: 1px;
}

.ag-empty__cross::after {
    top: 0;
    left: 6px;
    width: 1px;
    height: 14px;
}

.ag-empty__code {
    color: var(--ag-ink-faint);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ag-empty__title {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-body);
    font-weight: 600;
}

.ag-empty__desc {
    max-width: 44ch;
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
    line-height: 1.55;
}

.ag-empty__action {
    margin-top: var(--ag-space-2);
}
</style>

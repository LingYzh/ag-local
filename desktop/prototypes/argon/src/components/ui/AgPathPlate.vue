<script setup>
const props = defineProps({
    path: {
        type: String,
        default: '',
    },
    label: {
        type: String,
        required: true,
    },
    emptyText: {
        type: String,
        default: '尚未选择目录',
    },
    status: {
        type: String,
        default: 'neutral',
        validator: (v) => ['neutral', 'verified', 'pending', 'warning'].includes(v),
    },
    statusText: {
        type: String,
        default: '',
    },
});
</script>

<template>
    <div class="ag-path-wrap">
        <div class="ag-path-head">
            <span class="ag-path-label">{{ props.label }}</span>
            <span v-if="props.statusText" class="ag-path-status ag-mono" :class="`ag-path-status--${props.status}`">
                {{ props.statusText }}
            </span>
        </div>
        <div
            class="ag-path-box ag-mono"
            :class="{
                'ag-path-box--empty': !props.path,
                'ag-path-box--pending': props.status === 'pending',
                'ag-path-box--warning': props.status === 'warning',
            }"
            role="textbox"
            tabindex="0"
            aria-readonly="true"
            :aria-label="props.label"
            :title="props.path || props.emptyText"
        >
            {{ props.path || props.emptyText }}
        </div>
    </div>
</template>

<style scoped>
.ag-path-wrap {
    display: grid;
    min-width: 0;
    gap: 6px;
}

.ag-path-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
}

.ag-path-label {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    font-weight: 600;
}

.ag-path-status {
    font-size: var(--ag-text-micro);
    letter-spacing: 0.04em;
    color: var(--ag-ink-muted);
}

.ag-path-status--verified {
    color: var(--ag-success);
}

.ag-path-status--pending {
    color: var(--ag-telemetry);
}

.ag-path-status--warning {
    color: var(--ag-warning);
}

.ag-path-box {
    min-width: 0;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-recessed);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
    overflow-wrap: anywhere;
    word-break: break-word;
    user-select: text;
    transition: border-color var(--ag-duration-fast) ease;
}

.ag-path-box:focus-visible {
    border-color: var(--ag-focus-color);
}

.ag-path-box--empty {
    color: var(--ag-ink-muted);
    font-family: var(--ag-font-sans);
}

.ag-path-box--pending {
    border-color: color-mix(in srgb, var(--ag-telemetry) 45%, var(--ag-border));
}

.ag-path-box--warning {
    border-color: color-mix(in srgb, var(--ag-warning) 50%, var(--ag-border));
}
</style>

<script setup>
import { computed } from 'vue';
import { useMagneticOffset } from '../../composables/usePhysics';

const props = defineProps({
    variant: {
        type: String,
        default: 'primary',
        validator: (v) => ['primary', 'secondary', 'ghost', 'danger', 'telemetry'].includes(v),
    },
    size: {
        type: String,
        default: 'md',
        validator: (v) => ['sm', 'md', 'lg'].includes(v),
    },
    busy: {
        type: Boolean,
        default: false,
    },
    disabled: {
        type: Boolean,
        default: false,
    },
    type: {
        type: String,
        default: 'button',
    },
    magnetic: {
        type: Boolean,
        default: true,
    },
});

const emit = defineEmits(['click']);
const isInactive = computed(() => props.disabled || props.busy);
const { offsetX, offsetY, onPointerMove, onPointerLeave } = useMagneticOffset({ strength: 4.5 });

const buttonStyle = computed(() => {
    if (!props.magnetic || isInactive.value || (offsetX.value === 0 && offsetY.value === 0)) {
        return undefined;
    }
    return {
        transform: `translate3d(${offsetX.value}px, ${offsetY.value}px, 0)`,
    };
});

function handleClick(event) {
    if (isInactive.value) {
        return;
    }
    emit('click', event);
}
</script>

<template>
    <button
        :type="props.type"
        class="ag-btn"
        :class="[`ag-btn--${props.variant}`, `ag-btn--${props.size}`, { 'ag-btn--busy': props.busy }]"
        :disabled="isInactive"
        :aria-busy="props.busy ? 'true' : undefined"
        :style="buttonStyle"
        @pointermove="onPointerMove"
        @pointerleave="onPointerLeave"
        @click="handleClick"
    >
        <span v-if="props.busy" class="ag-btn__spinner" aria-hidden="true" />
        <span class="ag-btn__inner">
            <slot />
        </span>
    </button>
</template>

<style scoped>
.ag-btn {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    min-height: 38px;
    padding: 8px 16px;
    border: 1px solid transparent;
    border-radius: var(--ag-radius-sm);
    font-family: var(--ag-font-display);
    font-size: var(--ag-text-sm);
    font-weight: 600;
    letter-spacing: 0.03em;
    line-height: 1.2;
    white-space: nowrap;
    transition:
        transform var(--ag-duration-fast) var(--ag-ease-kinetic),
        background-color var(--ag-duration-fast) ease,
        border-color var(--ag-duration-fast) ease,
        color var(--ag-duration-fast) ease,
        box-shadow var(--ag-duration-fast) ease;
}

.ag-btn--sm {
    min-height: 32px;
    padding: 5px 11px;
    font-size: var(--ag-text-xs);
}

.ag-btn--lg {
    min-height: 44px;
    padding: 11px 22px;
    font-size: var(--ag-text-body);
}

.ag-btn--primary {
    border-color: var(--ag-accent);
    background: var(--ag-accent);
    color: var(--ag-accent-ink);
}

.ag-btn--primary:hover:not(:disabled) {
    background: var(--ag-accent-strong);
    border-color: var(--ag-accent-strong);
}

.ag-btn--telemetry {
    border-color: var(--ag-telemetry);
    background: var(--ag-telemetry-soft);
    color: var(--ag-telemetry);
}

.ag-btn--telemetry:hover:not(:disabled) {
    background: var(--ag-telemetry);
    color: var(--ag-bg-canvas);
}

.ag-btn--secondary {
    border-color: var(--ag-border-strong);
    background: var(--ag-bg-surface);
    color: var(--ag-ink-primary);
}

.ag-btn--secondary:hover:not(:disabled) {
    border-color: var(--ag-ink-primary);
    background: var(--ag-bg-hover);
}

.ag-btn--ghost {
    border-color: transparent;
    background: transparent;
    color: var(--ag-ink-secondary);
}

.ag-btn--ghost:hover:not(:disabled) {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.ag-btn--danger {
    border-color: var(--ag-danger);
    background: var(--ag-danger);
    color: #FFFFFF;
}

.ag-btn--danger:hover:not(:disabled) {
    filter: brightness(1.08);
}

.ag-btn:active:not(:disabled) {
    transform: translate3d(0, 1px, 0) scale(0.99);
}

.ag-btn:disabled {
    opacity: 0.44;
    transform: none !important;
}

.ag-btn--busy {
    opacity: 0.78;
}

.ag-btn__inner {
    display: inline-flex;
    align-items: center;
    gap: 7px;
}

.ag-btn__spinner {
    width: 13px;
    height: 13px;
    border: 2px solid currentColor;
    border-top-color: transparent;
    border-radius: 50%;
    animation: ag-spin 0.65s linear infinite;
}

@keyframes ag-spin {
    to {
        transform: rotate(360deg);
    }
}
</style>

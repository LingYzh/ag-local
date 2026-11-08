<script setup>
import { computed } from 'vue';

const props = defineProps({
    tone: {
        type: String,
        default: 'neutral',
        validator: (v) => ['neutral', 'telemetry', 'success', 'warning', 'danger'].includes(v),
    },
    title: {
        type: String,
        required: true,
    },
});

const role = computed(() => (props.tone === 'danger' ? 'alert' : 'status'));
const live = computed(() => (props.tone === 'danger' ? 'assertive' : 'polite'));
const glyph = computed(() => {
    const map = {
        neutral: '◎',
        telemetry: '◈',
        success: '✓',
        warning: '▲',
        danger: '✕',
    };
    return map[props.tone] ?? '◎';
});
const toneLabel = computed(() => {
    const map = {
        neutral: '提示',
        telemetry: '说明',
        success: '完成',
        warning: '注意',
        danger: '错误',
    };
    return map[props.tone] ?? '提示';
});
</script>

<template>
    <div class="ag-notice" :class="`ag-notice--${props.tone}`" :role="role" :aria-live="live">
        <div class="ag-notice__rail" aria-hidden="true">
            <span class="ag-notice__glyph">{{ glyph }}</span>
        </div>
        <div class="ag-notice__content">
            <div class="ag-notice__head">
                <span class="ag-notice__tag ag-mono">{{ toneLabel }}</span>
                <strong class="ag-notice__title">{{ props.title }}</strong>
            </div>
            <div v-if="$slots.default" class="ag-notice__body">
                <slot />
            </div>
        </div>
        <div v-if="$slots.action" class="ag-notice__action">
            <slot name="action" />
        </div>
    </div>
</template>

<style scoped>
.ag-notice {
    display: flex;
    flex-wrap: wrap;
    min-width: 0;
    align-items: flex-start;
    gap: var(--ag-space-3);
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-left-width: 3px;
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-surface);
}

.ag-notice--telemetry {
    border-left-color: var(--ag-telemetry);
    background: color-mix(in srgb, var(--ag-telemetry) 6%, var(--ag-bg-surface));
}

.ag-notice--success {
    border-left-color: var(--ag-success);
    background: color-mix(in srgb, var(--ag-success) 6%, var(--ag-bg-surface));
}

.ag-notice--warning {
    border-left-color: var(--ag-warning);
    background: color-mix(in srgb, var(--ag-warning) 7%, var(--ag-bg-surface));
}

.ag-notice--danger {
    border-left-color: var(--ag-danger);
    border-color: color-mix(in srgb, var(--ag-danger) 42%, var(--ag-border));
    background: color-mix(in srgb, var(--ag-danger) 7%, var(--ag-bg-surface));
}

.ag-notice__rail {
    display: grid;
    width: 22px;
    height: 22px;
    flex: 0 0 auto;
    place-items: center;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-xs);
    font-size: 0.72rem;
    font-weight: 700;
}

.ag-notice--telemetry .ag-notice__rail {
    border-color: var(--ag-telemetry);
    color: var(--ag-telemetry);
}

.ag-notice--success .ag-notice__rail {
    border-color: var(--ag-success);
    color: var(--ag-success);
}

.ag-notice--warning .ag-notice__rail {
    border-color: var(--ag-warning);
    color: var(--ag-warning);
}

.ag-notice--danger .ag-notice__rail {
    border-color: var(--ag-danger);
    color: var(--ag-danger);
}

.ag-notice__content {
    display: grid;
    min-width: 0;
    flex: 1 1 200px;
    gap: 4px;
}

.ag-notice__head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 7px;
}

.ag-notice__tag {
    font-size: var(--ag-text-micro);
    font-weight: 700;
    letter-spacing: 0.08em;
    color: var(--ag-ink-muted);
}

.ag-notice--danger .ag-notice__tag {
    color: var(--ag-danger);
}

.ag-notice--warning .ag-notice__tag {
    color: var(--ag-warning);
}

.ag-notice--success .ag-notice__tag {
    color: var(--ag-success);
}

.ag-notice__title {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    font-weight: 600;
}

.ag-notice__body {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-sm);
    line-height: 1.55;
    overflow-wrap: anywhere;
}

.ag-notice__action {
    display: flex;
    flex: 0 0 auto;
    align-items: center;
    gap: var(--ag-space-2);
}
</style>

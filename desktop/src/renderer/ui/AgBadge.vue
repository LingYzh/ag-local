<script setup lang="ts">
import { computed } from 'vue'

export type AgBadgeTone = 'neutral' | 'success' | 'warning' | 'danger' | 'telemetry' | 'accent'

interface Props {
    tone?: AgBadgeTone
    size?: 'sm' | 'md'
    pulse?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    tone: 'neutral',
    size: 'md',
    pulse: false,
})

const glyphMap: Record<AgBadgeTone, string> = {
    neutral: '○',
    telemetry: '◆',
    accent: '◈',
    success: '✓',
    warning: '▲',
    danger: '✕',
}

const glyph = computed(() => glyphMap[props.tone] ?? '○')
</script>

<template>
    <span class="ag-badge" :class="[`ag-badge--${props.tone}`, `ag-badge--${props.size}`]">
        <span class="ag-badge__glyph" :class="{ 'ag-badge__glyph--pulse': props.pulse }" aria-hidden="true">
            {{ glyph }}
        </span>
        <span class="ag-badge__label">
            <slot />
        </span>
    </span>
</template>

<style scoped>
.ag-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 9px;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-xs);
    background: var(--ag-bg-surface);
    color: var(--ag-ink-secondary);
    font-family: var(--ag-font-mono);
    font-size: var(--ag-text-xs);
    font-weight: 600;
    letter-spacing: 0.04em;
    line-height: 1.3;
    white-space: nowrap;
}

.ag-badge--sm {
    padding: 2px 7px;
    font-size: var(--ag-text-micro);
}

.ag-badge__glyph {
    font-size: 0.72em;
    line-height: 1;
}

.ag-badge__glyph--pulse {
    animation: ag-badge-pulse 1.8s ease-in-out infinite;
}

@keyframes ag-badge-pulse {
    0%,
    100% {
        opacity: 1;
    }
    50% {
        opacity: 0.38;
    }
}

.ag-badge--success {
    border-color: color-mix(in srgb, var(--ag-success) 48%, transparent);
    background: var(--ag-success-soft);
    color: var(--ag-success);
}

.ag-badge--warning {
    border-color: color-mix(in srgb, var(--ag-warning) 48%, transparent);
    background: var(--ag-warning-soft);
    color: var(--ag-warning);
}

.ag-badge--danger {
    border-color: color-mix(in srgb, var(--ag-danger) 48%, transparent);
    background: var(--ag-danger-soft);
    color: var(--ag-danger);
}

.ag-badge--telemetry {
    border-color: color-mix(in srgb, var(--ag-telemetry) 48%, transparent);
    background: var(--ag-telemetry-soft);
    color: var(--ag-telemetry);
}

.ag-badge--accent {
    border-color: var(--ag-border-accent);
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}
</style>

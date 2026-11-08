<script setup lang="ts">
import { computed } from 'vue'

export type AgNoticeTone = 'neutral' | 'info' | 'telemetry' | 'accent' | 'success' | 'warning' | 'danger'

interface Props {
    tone?: AgNoticeTone
    title?: string
}

const props = withDefaults(defineProps<Props>(), {
    tone: 'neutral',
    title: '',
})

const glyph = computed(() => {
    const map: Record<AgNoticeTone, string> = {
        neutral: '○',
        info: '◆',
        telemetry: '◆',
        accent: '◈',
        success: '✓',
        warning: '▲',
        danger: '✕',
    }
    return map[props.tone] ?? '○'
})

const toneLabel = computed(() => {
    const map: Record<AgNoticeTone, string> = {
        neutral: '提示',
        info: '遥测',
        telemetry: '遥测',
        accent: '注意',
        success: '就绪',
        warning: '留意',
        danger: '阻塞',
    }
    return map[props.tone] ?? '提示'
})
</script>

<template>
    <div
        class="ag-notice"
        :class="`ag-notice--${props.tone}`"
        :role="props.tone === 'danger' ? 'alert' : 'status'"
        :aria-live="props.tone === 'danger' ? 'assertive' : 'polite'"
    >
        <div class="ag-notice__rail" aria-hidden="true" />
        <div class="ag-notice__content">
            <div v-if="props.title" class="ag-notice__head">
                <span class="ag-notice__glyph ag-mono" aria-hidden="true">{{ glyph }}</span>
                <strong class="ag-notice__title">{{ props.title }}</strong>
                <span class="ag-notice__tag ag-mono">{{ toneLabel }}</span>
            </div>
            <div class="ag-notice__body">
                <slot />
            </div>
            <div v-if="$slots.action" class="ag-notice__actions">
                <slot name="action" />
            </div>
        </div>
    </div>
</template>

<style scoped>
.ag-notice {
    position: relative;
    display: flex;
    min-width: 0;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-surface);
    overflow: hidden;
}

.ag-notice__rail {
    width: 3px;
    flex: 0 0 3px;
    background: var(--ag-border-strong);
}

.ag-notice--info,
.ag-notice--telemetry {
    border-color: color-mix(in srgb, var(--ag-telemetry) 42%, var(--ag-border));
    background: color-mix(in srgb, var(--ag-telemetry-soft) 65%, var(--ag-bg-surface));
}

.ag-notice--info .ag-notice__rail,
.ag-notice--telemetry .ag-notice__rail {
    background: var(--ag-telemetry);
}

.ag-notice--accent {
    border-color: var(--ag-border-accent);
    background: color-mix(in srgb, var(--ag-accent-soft) 65%, var(--ag-bg-surface));
}

.ag-notice--accent .ag-notice__rail {
    background: var(--ag-accent);
}

.ag-notice--success {
    border-color: color-mix(in srgb, var(--ag-success) 42%, var(--ag-border));
    background: color-mix(in srgb, var(--ag-success-soft) 65%, var(--ag-bg-surface));
}

.ag-notice--success .ag-notice__rail {
    background: var(--ag-success);
}

.ag-notice--warning {
    border-color: color-mix(in srgb, var(--ag-warning) 48%, var(--ag-border));
    background: color-mix(in srgb, var(--ag-warning-soft) 72%, var(--ag-bg-surface));
}

.ag-notice--warning .ag-notice__rail {
    background: var(--ag-warning);
}

.ag-notice--danger {
    border-color: color-mix(in srgb, var(--ag-danger) 50%, var(--ag-border));
    background: color-mix(in srgb, var(--ag-danger-soft) 78%, var(--ag-bg-surface));
}

.ag-notice--danger .ag-notice__rail {
    background: var(--ag-danger);
}

.ag-notice__content {
    display: grid;
    min-width: 0;
    flex: 1;
    gap: 5px;
    padding: 10px 14px;
}

.ag-notice__head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 7px;
}

.ag-notice__glyph {
    font-size: var(--ag-text-xs);
    color: var(--ag-ink-primary);
}

.ag-notice--danger .ag-notice__glyph,
.ag-notice--danger .ag-notice__tag {
    color: var(--ag-danger);
}

.ag-notice--warning .ag-notice__glyph,
.ag-notice--warning .ag-notice__tag {
    color: var(--ag-warning);
}

.ag-notice--success .ag-notice__glyph,
.ag-notice--success .ag-notice__tag {
    color: var(--ag-success);
}

.ag-notice--info .ag-notice__glyph,
.ag-notice--info .ag-notice__tag,
.ag-notice--telemetry .ag-notice__glyph,
.ag-notice--telemetry .ag-notice__tag {
    color: var(--ag-telemetry);
}

.ag-notice--accent .ag-notice__glyph,
.ag-notice--accent .ag-notice__tag {
    color: var(--ag-accent);
}

.ag-notice__title {
    font-size: var(--ag-text-sm);
    font-weight: 650;
    color: var(--ag-ink-primary);
}

.ag-notice__tag {
    margin-left: auto;
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
    opacity: 0.85;
}

.ag-notice__body {
    display: grid;
    gap: 8px;
    justify-items: start;
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    line-height: 1.55;
    overflow-wrap: anywhere;
}

.ag-notice__actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    padding-top: 2px;
}
</style>

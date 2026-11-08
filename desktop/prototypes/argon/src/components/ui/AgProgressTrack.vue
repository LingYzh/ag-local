<script setup>
import { computed, toRef } from 'vue';
import { useSpringValue } from '../../composables/usePhysics';

const props = defineProps({
    percent: {
        type: Number,
        default: null,
    },
    stage: {
        type: String,
        default: '',
    },
    detail: {
        type: String,
        default: '',
    },
    elapsedSeconds: {
        type: Number,
        default: null,
    },
    status: {
        type: String,
        default: 'active',
        validator: (v) => ['active', 'confirming', 'failed', 'complete'].includes(v),
    },
});

const clampedTarget = computed(() => {
    if (props.status === 'complete') {
        return 100;
    }
    if (props.percent === null || props.percent === undefined || !Number.isFinite(props.percent)) {
        return 0;
    }
    return Math.min(100, Math.max(0, props.percent));
});

const animatedPercent = useSpringValue(clampedTarget, { stiffness: 150, damping: 22 });
const isIndeterminate = computed(() => props.status === 'active' && (props.percent === null || props.percent === undefined));

const percentText = computed(() => {
    if (props.status === 'complete') {
        return '100%';
    }
    if (props.percent === null || props.percent === undefined || !Number.isFinite(props.percent)) {
        return props.status === 'failed' ? '进度未知' : '处理中';
    }
    return `${Math.round(clampedTarget.value)}%`;
});

const elapsedText = computed(() => {
    if (props.elapsedSeconds === null || props.elapsedSeconds === undefined || !Number.isFinite(props.elapsedSeconds)) {
        return '已用时 —';
    }
    const total = Math.max(0, Math.floor(props.elapsedSeconds));
    const min = String(Math.floor(total / 60)).padStart(2, '0');
    const sec = String(total % 60).padStart(2, '0');
    return `已用时 ${min}:${sec}`;
});
</script>

<template>
    <div class="ag-progress" :class="`ag-progress--${props.status}`" role="status" aria-live="polite">
        <div class="ag-progress__head">
            <strong class="ag-progress__stage">{{ props.stage || '正在处理' }}</strong>
            <output class="ag-progress__pct ag-mono">{{ percentText }}</output>
        </div>

        <div
            class="ag-progress__track"
            role="progressbar"
            :aria-valuenow="isIndeterminate ? undefined : Math.round(clampedTarget)"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-label="props.stage || '处理进度'"
        >
            <div v-if="isIndeterminate" class="ag-progress__indeterminate" />
            <div v-else class="ag-progress__fill" :style="{ width: `${animatedPercent}%` }" />
        </div>

        <div class="ag-progress__meta">
            <span>{{ props.detail || '详细进度暂不可用。' }}</span>
            <span class="ag-mono">{{ elapsedText }}</span>
        </div>
    </div>
</template>

<style scoped>
.ag-progress {
    display: grid;
    min-width: 0;
    gap: 8px;
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
}

.ag-progress--confirming {
    border-color: color-mix(in srgb, var(--ag-warning) 55%, var(--ag-border));
}

.ag-progress--failed {
    border-color: color-mix(in srgb, var(--ag-danger) 55%, var(--ag-border));
}

.ag-progress--complete {
    border-color: color-mix(in srgb, var(--ag-success) 55%, var(--ag-border));
}

.ag-progress__head,
.ag-progress__meta {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px 12px;
}

.ag-progress__stage {
    font-size: var(--ag-text-sm);
    font-weight: 600;
    color: var(--ag-ink-primary);
}

.ag-progress__pct {
    font-size: var(--ag-text-xs);
    font-weight: 700;
    color: var(--ag-telemetry);
}

.ag-progress--failed .ag-progress__pct {
    color: var(--ag-danger);
}

.ag-progress--complete .ag-progress__pct {
    color: var(--ag-success);
}

.ag-progress--confirming .ag-progress__pct {
    color: var(--ag-warning);
}

.ag-progress__track {
    position: relative;
    height: 6px;
    border-radius: var(--ag-radius-pill);
    background: var(--ag-bg-recessed);
    overflow: hidden;
}

.ag-progress__fill {
    height: 100%;
    border-radius: var(--ag-radius-pill);
    background: var(--ag-telemetry);
}

.ag-progress--failed .ag-progress__fill {
    background: var(--ag-danger);
}

.ag-progress--complete .ag-progress__fill {
    background: var(--ag-success);
}

.ag-progress--confirming .ag-progress__fill {
    background: var(--ag-warning);
}

.ag-progress__indeterminate {
    position: absolute;
    inset: 0;
    width: 38%;
    border-radius: var(--ag-radius-pill);
    background: linear-gradient(90deg, transparent, var(--ag-telemetry), transparent);
    animation: ag-scan 1.3s var(--ag-ease-kinetic) infinite;
}

@keyframes ag-scan {
    from {
        transform: translateX(-110%);
    }
    to {
        transform: translateX(300%);
    }
}

.ag-progress__meta {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
}
</style>

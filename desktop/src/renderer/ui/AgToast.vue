<script setup lang="ts">
import { onUnmounted, watch } from 'vue'

interface Props {
    message?: string | null
    open?: boolean
    duration?: number
    tone?: 'info' | 'telemetry' | 'success' | 'warning' | 'danger'
}

const props = withDefaults(defineProps<Props>(), {
    message: '',
    open: true,
    duration: 3200,
    tone: 'info',
})

const emit = defineEmits<{
    'update:open': [open: boolean]
}>()

let timer: number | null = null

function clearTimer() {
    if (timer !== null) {
        window.clearTimeout(timer)
        timer = null
    }
}

watch(
    () => [props.open, props.message] as const,
    ([isOpen, msg]) => {
        clearTimer()
        if (isOpen && msg && props.duration > 0) {
            timer = window.setTimeout(() => {
                emit('update:open', false)
            }, props.duration)
        }
    },
    { immediate: true },
)

onUnmounted(() => {
    clearTimer()
})
</script>

<template>
    <Transition name="ag-toast">
        <div
            v-if="props.open && props.message"
            class="ag-toast"
            :class="`ag-toast--${props.tone}`"
            role="status"
            aria-live="polite"
        >
            <span class="ag-toast__dot" aria-hidden="true" />
            <span class="ag-toast__text">{{ props.message }}</span>
        </div>
    </Transition>
</template>

<style scoped>
.ag-toast {
    position: fixed;
    left: 50%;
    bottom: 20px;
    transform: translateX(-50%);
    z-index: var(--ag-z-toast);
    display: inline-flex;
    max-width: min(460px, calc(100vw - 32px));
    align-items: center;
    gap: 10px;
    padding: 9px 16px;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    box-shadow: var(--ag-shadow-lg);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
    pointer-events: none;
}

.ag-toast__dot {
    width: 7px;
    height: 7px;
    flex: 0 0 auto;
    border-radius: 50%;
    background: var(--ag-telemetry);
}

.ag-toast--success .ag-toast__dot {
    background: var(--ag-success);
}

.ag-toast--warning .ag-toast__dot {
    background: var(--ag-warning);
}

.ag-toast--danger .ag-toast__dot {
    background: var(--ag-danger);
}

.ag-toast-enter-active,
.ag-toast-leave-active {
    transition:
        opacity var(--ag-duration-fast) ease,
        transform var(--ag-duration-base) var(--ag-ease-kinetic);
}

.ag-toast-enter-from,
.ag-toast-leave-to {
    opacity: 0;
    transform: translate(-50%, 8px);
}
</style>

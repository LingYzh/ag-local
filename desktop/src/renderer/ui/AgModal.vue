<script setup lang="ts">
import { nextTick, onUnmounted, ref, watch } from 'vue'
import AgButton from './AgButton.vue'

interface Props {
    open: boolean
    title: string
    eyebrow?: string
    returnFocusTo?: HTMLElement | null
}

const props = withDefaults(defineProps<Props>(), {
    eyebrow: 'PROTOCOL // GUIDE',
    returnFocusTo: null,
})

const emit = defineEmits<{
    'update:open': [open: boolean]
}>()

const dialogRef = ref<HTMLElement | null>(null)
let previouslyFocused: HTMLElement | null = null

function close() {
    emit('update:open', false)
}

function handleKeydown(event: KeyboardEvent) {
    if (!props.open) {
        return
    }
    if (event.key === 'Escape') {
        event.preventDefault()
        close()
        return
    }
    if (event.key === 'Tab' && dialogRef.value) {
        const focusables = [
            ...dialogRef.value.querySelectorAll<HTMLElement>(
                'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
            ),
        ]
        if (!focusables.length) {
            return
        }
        const first = focusables[0]
        const last = focusables[focusables.length - 1]
        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault()
            last.focus()
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault()
            first.focus()
        }
    }
}

watch(
    () => props.open,
    async (isOpen) => {
        if (isOpen) {
            previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null
            window.addEventListener('keydown', handleKeydown)
            await nextTick()
            const firstBtn = dialogRef.value?.querySelector<HTMLElement>('button:not(:disabled)')
            firstBtn?.focus()
        } else {
            window.removeEventListener('keydown', handleKeydown)
            const target = props.returnFocusTo ?? previouslyFocused
            previouslyFocused = null
            await nextTick()
            if (target && target.isConnected) {
                target.focus()
                requestAnimationFrame(() => {
                    if (target.isConnected && document.activeElement === document.body) {
                        target.focus()
                    }
                })
            }
        }
    },
)

onUnmounted(() => {
    window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
    <Teleport to="body">
        <Transition name="ag-modal-fade">
            <div v-if="props.open" class="ag-modal-backdrop" @click.self="close">
                <section
                    ref="dialogRef"
                    class="ag-modal"
                    role="dialog"
                    aria-modal="true"
                    :aria-label="props.title"
                >
                    <header class="ag-modal__head">
                        <div>
                            <p class="ag-modal__eyebrow ag-mono">{{ props.eyebrow }}</p>
                            <h2 class="ag-modal__title">{{ props.title }}</h2>
                        </div>
                        <AgButton variant="ghost" size="sm" aria-label="关闭弹窗" @click="close">
                            ✕
                        </AgButton>
                    </header>

                    <div class="ag-modal__body">
                        <slot />
                    </div>

                    <footer class="ag-modal__foot">
                        <slot name="footer">
                            <AgButton variant="primary" @click="close">关闭</AgButton>
                        </slot>
                    </footer>
                </section>
            </div>
        </Transition>
    </Teleport>
</template>

<style scoped>
.ag-modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: var(--ag-z-modal);
    display: grid;
    place-items: center;
    padding: var(--ag-space-4);
    background: var(--ag-bg-scrim);
    backdrop-filter: blur(8px);
}

.ag-modal {
    display: grid;
    width: min(100%, 640px);
    max-height: calc(100dvh - 32px);
    grid-template-rows: auto minmax(0, 1fr) auto;
    border: 1px solid var(--ag-border-strong);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    box-shadow: var(--ag-shadow-lg);
    overflow: hidden;
}

.ag-modal__head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding: var(--ag-space-4) var(--ag-space-5);
    border-bottom: 1px solid var(--ag-border);
}

.ag-modal__eyebrow {
    margin: 0 0 4px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.ag-modal__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: 1.35rem;
    font-weight: 600;
}

.ag-modal__body {
    overflow-y: auto;
    padding: var(--ag-space-5);
    display: grid;
    gap: var(--ag-space-4);
}

.ag-modal__foot {
    display: flex;
    justify-content: flex-end;
    gap: var(--ag-space-2);
    padding: var(--ag-space-3) var(--ag-space-5);
    border-top: 1px solid var(--ag-border);
    background: var(--ag-bg-surface);
}

.ag-modal-fade-enter-active,
.ag-modal-fade-leave-active {
    transition: opacity var(--ag-duration-fast) ease;
}

.ag-modal-fade-enter-active .ag-modal,
.ag-modal-fade-leave-active .ag-modal {
    transition: transform var(--ag-duration-base) var(--ag-ease-kinetic);
}

.ag-modal-fade-enter-from,
.ag-modal-fade-leave-to {
    opacity: 0;
}

.ag-modal-fade-enter-from .ag-modal,
.ag-modal-fade-leave-to .ag-modal {
    transform: translateY(10px) scale(0.98);
}
</style>

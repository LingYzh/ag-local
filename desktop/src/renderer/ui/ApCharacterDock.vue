<script setup lang="ts">
import { ref } from 'vue';

defineProps<{ audition?: boolean }>();
const emit = defineEmits<{ close: [] }>();
const panel = ref<'motion' | 'audio'>('motion');
</script>

<template>
    <section class="studio-dock" aria-label="动作与声音面板">
        <header class="dock-header">
            <div class="studio-tabs" role="tablist" aria-label="播放面板">
                <button
                    type="button"
                    :aria-pressed="panel === 'motion' || !audition"
                    @click="panel = 'motion'"
                >
                    动作
                </button>
                <button
                    v-if="audition"
                    type="button"
                    :aria-pressed="panel === 'audio'"
                    @click="panel = 'audio'"
                >
                    声音试听
                </button>
            </div>
            <button type="button" class="dock-close" aria-label="收起动作面板" title="收起面板 (Esc)" @click="emit('close')">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
                    <path d="M18 6 6 18" />
                    <path d="m6 6 12 12" />
                </svg>
            </button>
        </header>
        <div v-show="panel === 'motion' || !audition" class="studio-controls">
            <slot />
        </div>
        <div v-if="audition" v-show="panel === 'audio'" class="studio-controls">
            <slot name="audio" />
        </div>
    </section>
</template>

<style>
.studio,
.studio-dock {
    --studio-panel: var(--ag-bg-glass);
    --studio-line: var(--ag-border);
    --studio-inset: var(--ag-bg-recessed);
    --studio-round: 14px;
}

.studio-dock {
    display: flex;
    flex-direction: column;
    width: min(312px, calc(100vw - 24px));
    max-height: min(560px, calc(100vh - 168px));
    border: 1px solid var(--studio-line);
    border-radius: var(--studio-round);
    color: var(--ag-ink-primary);
    background: var(--studio-panel);
    backdrop-filter: blur(16px);
    box-shadow: var(--ag-shadow-lg);
    overflow: hidden;
    pointer-events: auto;
}

.dock-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 8px 10px;
    border-bottom: 1px solid var(--studio-line);
}

.studio-tabs {
    display: inline-flex;
    align-items: center;
    padding: 3px;
    border-radius: 8px;
    background: var(--studio-inset);
    border: 1px solid var(--studio-line);
}

.studio-tabs button {
    border: 0;
    background: transparent;
    color: var(--ag-ink-muted);
    font: 600 12px var(--ag-font-sans);
    padding: 5px 10px;
    border-radius: 6px;
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease;
}

.studio-tabs button[aria-pressed="true"] {
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    box-shadow: var(--ag-shadow-sm);
}

.dock-close {
    display: inline-grid;
    place-items: center;
    width: 26px;
    height: 26px;
    padding: 0;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--ag-ink-muted);
    cursor: pointer;
}

.dock-close:hover {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.studio-controls {
    display: flex;
    flex-direction: column;
    gap: 9px;
    min-height: 0;
    padding: 10px 12px 12px;
    overflow: hidden;
}

.studio-controls small[role="status"] {
    font-size: 11.5px;
    color: var(--ag-ink-muted);
}
</style>

<script setup lang="ts">
defineProps<{
    title: string;
    collapsed: boolean;
    badge?: string;
}>();

const emit = defineEmits<{ toggle: [] }>();
</script>

<template>
    <div class="studio-top-left">
        <div class="identity-pill">
            <button
                type="button"
                class="studio-roster-toggle"
                :aria-expanded="!collapsed"
                :aria-label="collapsed ? '展开角色库' : '收起角色库'"
                :title="collapsed ? '展开角色库' : '收起角色库'"
                @click="emit('toggle')"
            >
                <svg aria-hidden="true" width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6">
                    <rect x="2" y="3" width="16" height="14" rx="2.5" />
                    <path d="M7.5 3v14" />
                </svg>
            </button>
            <div v-if="title" class="title-block">
                <strong class="caption">{{ title }}</strong>
                <small v-if="badge" class="single-version">{{ badge }}</small>
            </div>
        </div>
        <div v-if="$slots.default" class="studio-appearance">
            <slot />
        </div>
    </div>
</template>

<style scoped>
.studio-top-left {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    pointer-events: none;
    max-width: calc(100vw - 380px);
}

.identity-pill,
.studio-appearance:not(:empty) {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    padding: 4px 10px 4px 4px;
    border-radius: 11px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-glass);
    backdrop-filter: blur(14px);
    box-shadow: var(--ag-shadow-sm);
    color: var(--ag-ink-primary);
    pointer-events: auto;
}

.studio-appearance:not(:empty) {
    padding: 4px 10px;
}

.studio-roster-toggle {
    display: inline-grid;
    place-items: center;
    width: 30px;
    height: 30px;
    padding: 0;
    border: 0;
    border-radius: 7px;
    background: transparent;
    color: var(--ag-ink-primary);
    cursor: pointer;
    transition: background var(--ag-duration-fast) ease, color var(--ag-duration-fast) ease;
}

.studio-roster-toggle:hover {
    background: var(--ag-bg-hover);
    color: var(--ag-accent);
}

.studio-roster-toggle[aria-expanded="true"] {
    background: var(--ag-accent-soft);
    color: var(--ag-accent);
}

.title-block {
    display: inline-flex;
    align-items: baseline;
    gap: 7px;
    padding-right: 4px;
}

.caption {
    font: 600 clamp(1rem, 1.45vw, 1.25rem) var(--ag-font-editorial);
    letter-spacing: 0.01em;
    color: var(--ag-ink-primary);
}

.single-version {
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--ag-warning-soft);
    color: var(--ag-warning);
    font: 600 10.5px var(--ag-font-sans);
}

@media (max-width: 860px) {
    .studio-top-left {
        max-width: calc(100vw - 24px);
    }
}
</style>

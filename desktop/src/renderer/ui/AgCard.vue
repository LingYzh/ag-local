<script setup lang="ts">
interface Props {
    index?: string
    title?: string
    description?: string
    subtitle?: string
    padding?: 'sm' | 'md' | 'lg'
    surface?: 'surface' | 'elevated' | 'recessed'
    reticles?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    index: '',
    title: '',
    description: '',
    subtitle: '',
    padding: 'md',
    surface: 'surface',
    reticles: true,
})

const resolvedSubtitle = () => props.description || props.subtitle
</script>

<template>
    <section
        class="ag-card"
        :class="[
            `ag-card--pad-${props.padding}`,
            `ag-card--${props.surface}`,
            { 'ag-card--reticles': props.reticles },
        ]"
    >
        <span v-if="props.reticles" class="ag-card__tick ag-card__tick--tl" aria-hidden="true" />
        <span v-if="props.reticles" class="ag-card__tick ag-card__tick--tr" aria-hidden="true" />
        <span v-if="props.reticles" class="ag-card__tick ag-card__tick--bl" aria-hidden="true" />
        <span v-if="props.reticles" class="ag-card__tick ag-card__tick--br" aria-hidden="true" />

        <header
            v-if="props.index || props.title || resolvedSubtitle() || $slots.header || $slots.action || $slots['header-actions']"
            class="ag-card__header"
        >
            <slot name="header">
                <div class="ag-card__heading">
                    <span v-if="props.index" class="ag-card__index ag-mono">{{ props.index }}</span>
                    <div class="ag-card__titles">
                        <h3 v-if="props.title" class="ag-card__title">{{ props.title }}</h3>
                        <p v-if="resolvedSubtitle()" class="ag-card__subtitle">{{ resolvedSubtitle() }}</p>
                    </div>
                </div>
            </slot>
            <div v-if="$slots['header-actions'] || $slots.action" class="ag-card__actions">
                <slot name="header-actions" />
                <slot name="action" />
            </div>
        </header>

        <div class="ag-card__body">
            <slot />
        </div>
    </section>
</template>

<style scoped>
.ag-card {
    position: relative;
    display: flex;
    flex-direction: column;
    min-width: 0;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
    color: var(--ag-ink-primary);
    transition: border-color var(--ag-duration-fast) ease;
}

.ag-card--elevated {
    background: var(--ag-bg-elevated);
    box-shadow: var(--ag-shadow-sm);
}

.ag-card--recessed {
    background: var(--ag-bg-recessed);
}

.ag-card--pad-sm {
    padding: var(--ag-space-3);
}

.ag-card--pad-md {
    padding: var(--ag-space-5);
}

.ag-card--pad-lg {
    padding: var(--ag-space-6);
}

.ag-card__tick {
    position: absolute;
    width: 7px;
    height: 7px;
    border-color: var(--ag-border-strong);
    pointer-events: none;
    opacity: 0.72;
}

.ag-card__tick--tl {
    top: -1px;
    left: -1px;
    border-top: 1px solid;
    border-left: 1px solid;
}

.ag-card__tick--tr {
    top: -1px;
    right: -1px;
    border-top: 1px solid;
    border-right: 1px solid;
}

.ag-card__tick--bl {
    bottom: -1px;
    left: -1px;
    border-bottom: 1px solid;
    border-left: 1px solid;
}

.ag-card__tick--br {
    bottom: -1px;
    right: -1px;
    border-bottom: 1px solid;
    border-right: 1px solid;
}

.ag-card__header {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--ag-space-3);
    margin-bottom: var(--ag-space-4);
    padding-bottom: var(--ag-space-3);
    border-bottom: 1px solid var(--ag-border);
}

.ag-card__heading {
    display: flex;
    min-width: 0;
    align-items: flex-start;
    gap: 10px;
}

.ag-card__index {
    padding: 2px 6px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-xs);
    background: var(--ag-bg-recessed);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.08em;
    flex: 0 0 auto;
}

.ag-card__titles {
    min-width: 0;
}

.ag-card__title {
    margin: 0;
    font-family: var(--ag-font-display);
    font-size: var(--ag-text-h3);
    font-weight: 650;
    letter-spacing: 0.01em;
    color: var(--ag-ink-primary);
}

.ag-card__subtitle {
    margin: 4px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
}

.ag-card__actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ag-card__body {
    min-width: 0;
}

@media (max-width: 640px) {
    .ag-card--pad-md {
        padding: var(--ag-space-4);
    }

    .ag-card--pad-lg {
        padding: var(--ag-space-4);
    }
}
</style>

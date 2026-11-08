<script setup>
const props = defineProps({
    indexLabel: {
        type: String,
        default: '',
    },
    title: {
        type: String,
        default: '',
    },
    description: {
        type: String,
        default: '',
    },
    accent: {
        type: Boolean,
        default: false,
    },
    crosshairs: {
        type: Boolean,
        default: true,
    },
    flush: {
        type: Boolean,
        default: false,
    },
});
</script>

<template>
    <section
        class="ag-card"
        :class="{
            'ag-card--accent': props.accent,
            'ag-card--flush': props.flush,
        }"
    >
        <span v-if="props.crosshairs" class="ag-card__tick ag-card__tick--tl" aria-hidden="true" />
        <span v-if="props.crosshairs" class="ag-card__tick ag-card__tick--br" aria-hidden="true" />

        <header v-if="props.title || props.indexLabel || $slots.header || $slots.action" class="ag-card__header">
            <div class="ag-card__title-group">
                <span v-if="props.indexLabel" class="ag-card__index ag-mono">{{ props.indexLabel }}</span>
                <h2 v-if="props.title" class="ag-card__title">{{ props.title }}</h2>
                <p v-if="props.description" class="ag-card__desc">{{ props.description }}</p>
                <slot name="header" />
            </div>
            <div v-if="$slots.action" class="ag-card__action">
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
    min-width: 0;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: color-mix(in srgb, var(--ag-bg-surface) 90%, transparent);
    backdrop-filter: blur(8px);
    padding: var(--ag-space-5);
    transition: border-color var(--ag-duration-fast) ease;
}

.ag-card--accent {
    border-color: var(--ag-border-accent);
}

.ag-card--flush {
    padding: 0;
}

.ag-card__tick {
    position: absolute;
    width: 8px;
    height: 8px;
    pointer-events: none;
}

.ag-card__tick--tl {
    top: -1px;
    left: -1px;
    border-top: 2px solid var(--ag-border-strong);
    border-left: 2px solid var(--ag-border-strong);
}

.ag-card__tick--br {
    right: -1px;
    bottom: -1px;
    border-right: 2px solid var(--ag-border-strong);
    border-bottom: 2px solid var(--ag-border-strong);
}

.ag-card--accent .ag-card__tick--tl,
.ag-card--accent .ag-card__tick--br {
    border-color: var(--ag-accent);
}

.ag-card__header {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: var(--ag-space-3);
    margin-bottom: var(--ag-space-4);
}

.ag-card__title-group {
    display: grid;
    min-width: 0;
    gap: 4px;
}

.ag-card__index {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
}

.ag-card__title {
    margin: 0;
    font-family: var(--ag-font-display);
    font-size: var(--ag-text-h2);
    font-weight: 600;
    letter-spacing: -0.01em;
    color: var(--ag-ink-primary);
}

.ag-card__desc {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
    line-height: 1.5;
}

.ag-card__action {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-2);
}

.ag-card__body {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

@media (max-width: 640px) {
    .ag-card {
        padding: var(--ag-space-4);
    }

    .ag-card--flush {
        padding: 0;
    }
}
</style>

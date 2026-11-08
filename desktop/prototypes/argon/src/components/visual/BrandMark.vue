<script setup>
const props = defineProps({
    active: {
        type: Boolean,
        default: false,
    },
    size: {
        type: Number,
        default: 30,
    },
});
</script>

<template>
    <svg
        class="ag-brand-mark"
        :class="{ 'ag-brand-mark--active': props.active }"
        :width="props.size"
        :height="props.size"
        viewBox="0 0 36 36"
        fill="none"
        aria-hidden="true"
    >
        <circle cx="18" cy="18" r="16" stroke="currentColor" stroke-width="1.2" stroke-opacity="0.35" />
        <circle class="ag-brand-mark__orbit" cx="18" cy="18" r="11.5" stroke="currentColor" stroke-width="1.35" stroke-dasharray="18 6 4 6" />
        <path d="M18 4V9M18 27V32M4 18H9M27 18H32" stroke="currentColor" stroke-width="1.2" stroke-linecap="square" />
        <polygon points="18,11 25,18 18,25 11,18" stroke="var(--ag-accent)" stroke-width="1.5" />
        <circle cx="18" cy="18" r="2.2" fill="var(--ag-accent)" />
    </svg>
</template>

<style scoped>
.ag-brand-mark {
    display: block;
    color: var(--ag-ink-primary);
}

.ag-brand-mark__orbit {
    transform-origin: 18px 18px;
    transition: transform 0.6s var(--ag-ease-kinetic);
}

.ag-brand-mark--active .ag-brand-mark__orbit {
    animation: ag-orbit-spin 18s linear infinite;
}

@keyframes ag-orbit-spin {
    from {
        transform: rotate(0deg);
    }
    to {
        transform: rotate(360deg);
    }
}
</style>

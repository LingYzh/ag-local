<script setup lang="ts">
interface Props {
    active?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    active: false,
})
</script>

<template>
    <svg
        class="ag-brand-mark"
        :class="{ 'ag-brand-mark--active': props.active }"
        viewBox="0 0 36 36"
        width="30"
        height="30"
        fill="none"
        aria-hidden="true"
    >
        <circle cx="18" cy="18" r="15.5" stroke="currentColor" stroke-width="1.2" stroke-opacity="0.35" />
        <circle cx="18" cy="18" r="10.5" stroke="currentColor" stroke-width="1.2" stroke-dasharray="3 3" />
        <path
            d="M18 3.5V9.5M18 26.5V32.5M3.5 18H9.5M26.5 18H32.5"
            stroke="currentColor"
            stroke-width="1.2"
            stroke-opacity="0.55"
        />
        <g class="ag-brand-mark__orbit">
            <circle cx="18" cy="7.5" r="2.1" fill="var(--ag-telemetry)" />
            <circle cx="26.8" cy="23.5" r="1.7" fill="var(--ag-accent)" />
        </g>
        <polygon points="18,12 22.8,18 18,24 13.2,18" stroke="var(--ag-accent)" stroke-width="1.5" />
        <circle cx="18" cy="18" r="2.2" fill="var(--ag-accent)" />
    </svg>
</template>

<style scoped>
.ag-brand-mark {
    display: block;
    flex: 0 0 auto;
    color: var(--ag-ink-primary);
}

.ag-brand-mark--active .ag-brand-mark__orbit {
    transform-origin: 18px 18px;
    animation: ag-brand-spin 16s linear infinite;
}

@keyframes ag-brand-spin {
    to {
        transform: rotate(360deg);
    }
}
</style>

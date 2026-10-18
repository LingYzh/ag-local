<script setup lang="ts">
export type ApIconName =
    | 'brand'
    | 'overview'
    | 'events'
    | 'archive'
    | 'materials'
    | 'moon'
    | 'sun'
    | 'refresh'
    | 'play'
    | 'stop'
    | 'check'
    | 'clock'
    | 'server'
    | 'chevron-right'
    | 'copy'
    | 'close'
    | 'alert'

interface Props {
    name: ApIconName
    size?: number
    label?: string
}

const props = withDefaults(defineProps<Props>(), {
    size: 20,
    label: '',
})
</script>

<template>
    <svg
        class="ap-icon"
        xmlns="http://www.w3.org/2000/svg"
        viewBox="0 0 24 24"
        :width="props.size"
        :height="props.size"
        :role="props.label ? 'img' : undefined"
        :aria-label="props.label || undefined"
        :aria-hidden="props.label ? undefined : 'true'"
        focusable="false"
    >
        <title v-if="props.label">{{ props.label }}</title>
        <g
            v-if="props.name === 'brand'"
            class="ap-icon__brand"
        >
            <path d="M12 2.5 14.8 9.2 21.5 12l-6.7 2.8L12 21.5l-2.8-6.7L2.5 12l6.7-2.8L12 2.5Z" />
            <circle cx="12" cy="12" r="2.1" />
        </g>
        <g v-else-if="props.name === 'overview'">
            <rect x="3.5" y="3.5" width="7" height="7" rx="1.2" />
            <rect x="13.5" y="3.5" width="7" height="7" rx="1.2" />
            <rect x="3.5" y="13.5" width="7" height="7" rx="1.2" />
            <rect x="13.5" y="13.5" width="7" height="7" rx="1.2" />
        </g>
        <g v-else-if="props.name === 'events'">
            <circle cx="5" cy="6" r="1" />
            <circle cx="5" cy="12" r="1" />
            <circle cx="5" cy="18" r="1" />
            <path d="M9 6h10M9 12h10M9 18h10" />
        </g>
        <g v-else-if="props.name === 'archive'">
            <path d="M4 8.5h16v11H4zM3 4.5h18v4H3zM9 12h6" />
        </g>
        <g v-else-if="props.name === 'materials'">
            <path d="M6 3.5h8l4 4v13H6zM14 3.5v5h5M9 14l2 2 4-4" />
        </g>
        <g v-else-if="props.name === 'moon'">
            <path d="M19.7 15.1A8.5 8.5 0 0 1 8.9 4.3 8.7 8.7 0 1 0 19.7 15.1Z" />
        </g>
        <g v-else-if="props.name === 'sun'">
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2.5v2M12 19.5v2M4.5 4.5l1.4 1.4M18.1 18.1l1.4 1.4M2.5 12h2M19.5 12h2M4.5 19.5l1.4-1.4M18.1 5.9l1.4-1.4" />
        </g>
        <g v-else-if="props.name === 'refresh'">
            <path d="M20 7v5h-5M4 17v-5h5" />
            <path d="M5.8 9A7 7 0 0 1 18 6.5L20 12M4 12l2 5.5A7 7 0 0 0 18.2 15" />
        </g>
        <g v-else-if="props.name === 'play'">
            <path d="m8 5.5 10 6.5-10 6.5z" />
        </g>
        <g v-else-if="props.name === 'stop'">
            <rect x="6" y="6" width="12" height="12" rx="1.5" />
        </g>
        <g v-else-if="props.name === 'check'">
            <path d="m4.5 12.5 5 5 10-11" />
        </g>
        <g v-else-if="props.name === 'clock'">
            <circle cx="12" cy="12" r="8.5" />
            <path d="M12 7v5l3.5 2" />
        </g>
        <g v-else-if="props.name === 'server'">
            <rect x="3.5" y="4" width="17" height="6" rx="1.5" />
            <rect x="3.5" y="14" width="17" height="6" rx="1.5" />
            <path d="M7 7h.1M7 17h.1M11 7h5M11 17h5" />
        </g>
        <g v-else-if="props.name === 'chevron-right'">
            <path d="m9 5 7 7-7 7" />
        </g>
        <g v-else-if="props.name === 'copy'">
            <rect x="8" y="8" width="11.5" height="12" rx="1.5" />
            <path d="M16 8V5.5A1.5 1.5 0 0 0 14.5 4h-9A1.5 1.5 0 0 0 4 5.5v10A1.5 1.5 0 0 0 5.5 17H8" />
        </g>
        <g v-else-if="props.name === 'close'">
            <path d="m6 6 12 12M18 6 6 18" />
        </g>
        <g v-else-if="props.name === 'alert'">
            <path d="m12 3 9 17H3z" />
            <path d="M12 9v4.5M12 17h.01" />
        </g>
    </svg>
</template>

<style scoped>
.ap-icon {
    display: inline-block;
    flex: 0 0 auto;
    color: currentColor;
    fill: none;
    stroke: currentColor;
    stroke-linecap: round;
    stroke-linejoin: round;
    stroke-width: 1.7;
    vertical-align: middle;
}

.ap-icon__brand {
    stroke-width: 1.5;
}
</style>

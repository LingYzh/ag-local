<script setup lang="ts">
import AgBadge from './AgBadge.vue'
import type { AgBadgeTone } from './AgBadge.vue'

export type ApBadgeTone = AgBadgeTone

interface Props {
    tone?: ApBadgeTone
    size?: 'sm' | 'md'
    pulse?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    tone: 'neutral',
    size: 'md',
    pulse: false,
})
</script>

<template>
    <AgBadge :tone="props.tone" :size="props.size" :pulse="props.pulse" class="ap-badge">
        <slot />
    </AgBadge>
</template>

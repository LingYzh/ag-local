<script setup lang="ts">
import { computed } from 'vue'
import { UChip } from '@lingyzh/ui'

export type ApBadgeTone = 'neutral' | 'success' | 'warning' | 'danger' | 'accent'

interface Props {
    tone?: ApBadgeTone
}

const props = withDefaults(defineProps<Props>(), {
    tone: 'neutral',
})

const chipTone = computed(() => {
    return props.tone === 'danger' ? 'error' : props.tone
})
</script>

<template>
    <UChip :tone="chipTone" variant="soft" dense>
        <slot />
    </UChip>
</template>

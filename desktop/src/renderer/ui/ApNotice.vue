<script setup lang="ts">
import { computed } from 'vue'
import { UAlert } from '@lingyzh/ui'

export type ApNoticeTone = 'neutral' | 'success' | 'warning' | 'danger' | 'accent'

interface Props {
    tone?: ApNoticeTone
    title: string
}

const props = withDefaults(defineProps<Props>(), {
    tone: 'neutral',
})

const alertTone = computed(() => {
    if (props.tone === 'danger') {
        return 'error'
    }

    return props.tone === 'neutral' || props.tone === 'accent' ? 'info' : props.tone
})

const role = computed(() => {
    return props.tone === 'danger' ? 'alert' : 'status'
})
</script>

<template>
    <UAlert
        :tone="alertTone"
        :title="props.title"
        :role="role"
        :aria-live="props.tone === 'danger' ? 'assertive' : 'polite'"
    >
        <slot />
    </UAlert>
</template>

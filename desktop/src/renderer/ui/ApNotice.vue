<script setup lang="ts">
import AgNotice from './AgNotice.vue'
import type { AgNoticeTone } from './AgNotice.vue'

export type ApNoticeTone = AgNoticeTone

interface Props {
    tone?: ApNoticeTone
    title: string
}

const props = withDefaults(defineProps<Props>(), {
    tone: 'neutral',
})
</script>

<template>
    <AgNotice :tone="props.tone" :title="props.title" class="ap-notice">
        <slot />
        <template v-if="$slots.action" #action>
            <slot name="action" />
        </template>
    </AgNotice>
</template>

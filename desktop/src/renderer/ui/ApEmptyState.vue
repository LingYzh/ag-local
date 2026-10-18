<script setup lang="ts">
import { UEmptyState } from '@lingyzh/ui'

interface Props {
    title: string
    description?: string
}

const props = defineProps<Props>()
</script>

<template>
    <UEmptyState
        class="ap-empty-state"
        :title="props.title"
        :text="props.description"
        aria-live="polite"
    >
        <template v-if="$slots.default" #actions>
            <slot />
        </template>
    </UEmptyState>
</template>

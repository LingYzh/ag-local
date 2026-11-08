<script setup lang="ts">
import AgEmptyState from './AgEmptyState.vue'

interface Props {
    title: string
    description?: string
}

const props = withDefaults(defineProps<Props>(), {
    description: '',
})
</script>

<template>
    <AgEmptyState
        class="ap-empty-state"
        :title="props.title"
        :description="props.description"
        aria-live="polite"
    >
        <slot />
        <template v-if="$slots.action" #action>
            <slot name="action" />
        </template>
    </AgEmptyState>
</template>

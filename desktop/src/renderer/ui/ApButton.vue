<script setup lang="ts">
import AgButton from './AgButton.vue'
import type { AgButtonVariant } from './AgButton.vue'

export type ApButtonVariant = AgButtonVariant

interface Props {
    variant?: ApButtonVariant
    size?: 'sm' | 'md' | 'lg'
    busy?: boolean
    disabled?: boolean
    type?: 'button' | 'submit' | 'reset'
    magnetic?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    variant: 'primary',
    size: 'md',
    busy: false,
    disabled: false,
    type: 'button',
    magnetic: true,
})

const emit = defineEmits<{
    click: [event: MouseEvent]
}>()
</script>

<template>
    <AgButton
        class="ap-button"
        :class="`ap-button--${props.variant}`"
        :variant="props.variant"
        :size="props.size"
        :busy="props.busy"
        :disabled="props.disabled"
        :type="props.type"
        :magnetic="props.magnetic"
        @click="emit('click', $event)"
    >
        <slot />
    </AgButton>
</template>

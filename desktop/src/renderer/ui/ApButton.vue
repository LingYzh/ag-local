<script setup lang="ts">
import { computed } from 'vue'
import { UButton } from '@lingyzh/ui'

export type ApButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'

interface Props {
    variant?: ApButtonVariant
    busy?: boolean
    disabled?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    variant: 'primary',
    busy: false,
    disabled: false,
})

const emit = defineEmits<{
    click: [event: MouseEvent]
}>()

const buttonVariant = computed(() => {
    const variants: Record<ApButtonVariant, 'flat' | 'outlined' | 'text'> = {
        primary: 'flat',
        secondary: 'outlined',
        ghost: 'text',
        danger: 'flat',
    }

    return variants[props.variant]
})

const color = computed(() => {
    return props.variant === 'danger' ? 'danger-action' : props.variant === 'ghost' ? 'primary' : props.variant === 'secondary' ? 'secondary' : 'primary'
})

function handleClick(event: MouseEvent) {
    if (props.busy || props.disabled) {
        return
    }

    emit('click', event)
}
</script>

<template>
    <UButton
        class="ap-button"
        :class="`ap-button--${props.variant}`"
        type="button"
        :variant="buttonVariant"
        :color="color"
        :loading="props.busy"
        :disabled="props.disabled || props.busy"
        :aria-busy="props.busy"
        @click="handleClick"
    >
        <slot />
    </UButton>
</template>

<style scoped>
.ap-button.ap-button--primary,
.ap-button.ap-button--danger {
    color: #FFFFFF;
}

.ap-button.ap-button--primary:disabled:not(.is-loading) {
    background: var(--ap-color-action);
    color: #FFFFFF;
}

.ap-button.ap-button--danger:disabled:not(.is-loading) {
    background: var(--ui-theme-danger-action);
    color: #FFFFFF;
}
</style>

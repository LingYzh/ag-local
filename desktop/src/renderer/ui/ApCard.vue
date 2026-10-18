<script setup lang="ts">
import { computed, useAttrs } from 'vue'
import { UCard } from '@lingyzh/ui'

defineOptions({ inheritAttrs: false })

type CardVariant = 'outlined' | 'elevated' | 'tonal' | 'flat'

interface Props {
    title?: string
    description?: string
}

const props = defineProps<Props>()
const attrs = useAttrs()

const cardAttrs = computed(() => {
    const {
        border,
        class: className,
        rounded,
        variant,
        ...forwardedAttrs
    } = attrs
    const variants: CardVariant[] = ['outlined', 'elevated', 'tonal', 'flat']
    const normalizedVariant = variants.includes(variant as CardVariant)
        ? variant as CardVariant
        : 'outlined'
    const hasBorder = border !== undefined && border !== false && border !== 'false'

    return {
        ...forwardedAttrs,
        variant: normalizedVariant,
        rounded: rounded === false || rounded === 'false' ? false : true,
        class: [className, 'ap-card', { 'ap-card--bordered': hasBorder }],
    }
})
</script>

<template>
    <UCard
        v-bind="cardAttrs"
        :title="props.title"
        :subtitle="props.description"
    >
        <template v-if="props.title || props.description" #header>
            <div class="ap-card__header">
                <h3 v-if="props.title" class="ui-card-title">{{ props.title }}</h3>
                <p v-if="props.description" class="ui-card-subtitle">{{ props.description }}</p>
            </div>
        </template>
        <template v-if="$slots.action" #append>
            <slot name="action" />
        </template>
        <template #default>
            <div class="ap-card__body">
                <slot />
            </div>
        </template>
    </UCard>
</template>

<style scoped>
.ap-card--bordered {
    border: 1px solid var(--ap-color-border);
}
</style>

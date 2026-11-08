<script setup lang="ts">
import { computed, useAttrs } from 'vue'
import AgCard from './AgCard.vue'

defineOptions({ inheritAttrs: false })

interface Props {
    title?: string
    description?: string
    index?: string
    padding?: 'sm' | 'md' | 'lg'
    surface?: 'surface' | 'elevated' | 'recessed'
    reticles?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    title: '',
    description: '',
    index: '',
    padding: 'md',
    surface: 'surface',
    reticles: true,
})

const attrs = useAttrs()

const forwardedAttrs = computed(() => {
    const {
        border: _border,
        rounded: _rounded,
        variant: _variant,
        class: className,
        ...rest
    } = attrs

    return {
        ...rest,
        class: [className, 'ap-card'],
    }
})
</script>

<template>
    <AgCard
        v-bind="forwardedAttrs"
        :index="props.index"
        :title="props.title"
        :description="props.description"
        :padding="props.padding"
        :surface="props.surface"
        :reticles="props.reticles"
    >
        <template v-if="$slots.header" #header>
            <slot name="header" />
        </template>
        <template v-if="$slots.action || $slots['header-actions']" #action>
            <slot name="header-actions" />
            <slot name="action" />
        </template>
        <div class="ap-card__body">
            <slot />
        </div>
    </AgCard>
</template>

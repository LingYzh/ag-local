<script setup lang="ts">
import AgTabs from './AgTabs.vue'
import type { AgTabItem } from './AgTabs.vue'

export interface ApTabItem extends AgTabItem {}

interface Props {
    items: ApTabItem[]
    modelValue: string
    label?: string
}

const props = withDefaults(defineProps<Props>(), {
    label: '内容标签',
})

const emit = defineEmits<{
    'update:modelValue': [value: string]
}>()

defineSlots<{
    default?(props: { activeId: string }): unknown
    [name: string]: ((props: { activeId: string }) => unknown) | undefined
}>()
</script>

<template>
    <AgTabs
        :model-value="props.modelValue"
        :items="props.items"
        :label="props.label"
        @update:model-value="emit('update:modelValue', $event)"
    >
        <template v-for="item in props.items" #[item.id]>
            <slot :name="item.id" :active-id="item.id">
                <slot :active-id="item.id" />
            </slot>
        </template>
    </AgTabs>
</template>

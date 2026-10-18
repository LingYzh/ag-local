<script setup lang="ts">
import { computed, useId } from 'vue'
import { UTabs } from '@lingyzh/ui'

export interface ApTabItem {
    id: string
    label: string
}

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

const selectedId = computed({
    get: () => props.modelValue,
    set: (value: string) => emit('update:modelValue', value),
})

const libraryItems = computed(() => {
    return props.items.map((item) => ({
        value: item.id,
        text: item.label,
    }))
})

const componentId = `ap-tabs-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`

defineSlots<{
    default(props: { activeId: string }): unknown
}>()
</script>

<template>
    <div class="ap-tabs">
        <UTabs
            v-model="selectedId"
            :items="libraryItems"
            :id-prefix="componentId"
            :mandatory="props.items.length ? 'force' : false"
            activation="manual"
            density="comfortable"
            :aria-label="props.label"
        >
            <template #item="{ item }">
                <div v-if="String(item.value) === selectedId" class="ap-tabs__panel">
                    <slot :active-id="String(item.value)" />
                </div>
            </template>
        </UTabs>
    </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import AgInput from './AgInput.vue'

interface Props {
    modelValue: string
    label: string
    placeholder?: string
    error?: string
    hint?: string
    maxlength?: number
    showCount?: boolean
    disabled?: boolean
    required?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    placeholder: '',
    error: '',
    hint: '',
    maxlength: undefined,
    showCount: false,
    disabled: false,
    required: false,
})

const emit = defineEmits<{
    'update:modelValue': [value: string]
    blur: [event: FocusEvent]
}>()

const inner = ref<InstanceType<typeof AgInput> | null>(null)

function focus() {
    inner.value?.focus()
}

defineExpose({ focus })
</script>

<template>
    <AgInput
        ref="inner"
        class="ap-input"
        :model-value="props.modelValue"
        :label="props.label"
        :placeholder="props.placeholder"
        :error="props.error"
        :hint="props.hint"
        :maxlength="props.maxlength"
        :show-count="props.showCount"
        :disabled="props.disabled"
        :required="props.required"
        @update:model-value="emit('update:modelValue', $event)"
        @blur="emit('blur', $event)"
    />
</template>

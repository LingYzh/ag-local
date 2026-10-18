<script setup lang="ts">
import { useId } from 'vue'
import { UTextField } from '@lingyzh/ui'

interface Props {
    modelValue: string
    label: string
    placeholder?: string
    error?: string
    disabled?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    placeholder: '',
    error: '',
    disabled: false,
})

const emit = defineEmits<{
    'update:modelValue': [value: string]
}>()

const fieldId = `ap-input-${useId()}`

function updateValue(value: unknown) {
    emit('update:modelValue', typeof value === 'string' ? value : '')
}
</script>

<template>
    <UTextField
        :id="fieldId"
        :model-value="props.modelValue"
        :label="props.label"
        :placeholder="props.placeholder"
        :error="Boolean(props.error)"
        :error-messages="props.error ? [props.error] : undefined"
        :disabled="props.disabled"
        hide-details="auto"
        variant="outlined"
        density="comfortable"
        color="primary"
        @update:model-value="updateValue"
    />
</template>

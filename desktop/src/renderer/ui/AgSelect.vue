<script setup lang="ts">
import { computed, useId } from 'vue'

export interface AgSelectOption {
    value: string | number
    label: string
    disabled?: boolean
}

interface Props {
    modelValue: string | number
    label: string
    options: AgSelectOption[]
    placeholder?: string
    disabled?: boolean
    required?: boolean
    error?: string
    hideLabel?: boolean
    ariaLabel?: string
}

const props = withDefaults(defineProps<Props>(), {
    placeholder: '',
    disabled: false,
    required: false,
    error: '',
    hideLabel: false,
    ariaLabel: undefined,
})

const emit = defineEmits<{
    'update:modelValue': [value: string | number]
}>()

const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const selectId = `ag-sel-${rawId}`
const errId = `ag-sel-err-${rawId}`
const stringValue = computed(() => String(props.modelValue ?? ''))

function handleChange(event: Event) {
    const target = event.target as HTMLSelectElement
    const raw = target.value
    const matched = props.options.find((opt) => String(opt.value) === raw)
    emit('update:modelValue', matched ? matched.value : raw)
}
</script>

<template>
    <div class="ag-select" :class="{ 'ag-select--error': Boolean(props.error), 'ag-select--disabled': props.disabled }">
        <label v-if="!props.hideLabel" :for="selectId" class="ag-select__label">
            {{ props.label }}
            <span v-if="props.required" class="ag-select__req" aria-hidden="true">*</span>
        </label>

        <div class="ag-select__wrap">
            <select
                :id="selectId"
                class="ag-select__control"
                :value="stringValue"
                :disabled="props.disabled"
                :required="props.required"
                :aria-label="props.hideLabel ? (props.ariaLabel || props.label) : props.ariaLabel"
                :aria-invalid="props.error ? 'true' : undefined"
                :aria-describedby="props.error ? errId : undefined"
                @change="handleChange"
            >
                <option v-if="props.placeholder" value="">{{ props.placeholder }}</option>
                <option
                    v-for="opt in props.options"
                    :key="String(opt.value)"
                    :value="String(opt.value)"
                    :disabled="opt.disabled"
                >
                    {{ opt.label }}
                </option>
            </select>
            <svg class="ag-select__arrow" viewBox="0 0 16 16" width="14" height="14" fill="none" aria-hidden="true">
                <path d="M4 6L8 10L12 6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
        </div>

        <p v-if="props.error" :id="errId" class="ag-select__error" role="alert">
            {{ props.error }}
        </p>
    </div>
</template>

<style scoped>
.ag-select {
    display: grid;
    min-width: 0;
    gap: 6px;
}

.ag-select__label {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    font-weight: 600;
}

.ag-select__req {
    color: var(--ag-accent);
    margin-left: 2px;
}

.ag-select__wrap {
    position: relative;
    min-width: 0;
}

.ag-select__control {
    appearance: none;
    width: 100%;
    min-width: 0;
    min-height: 40px;
    padding: 8px 34px 8px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    transition: border-color var(--ag-duration-fast) ease, box-shadow var(--ag-duration-fast) ease;
}

.ag-select__control:focus {
    outline: none;
    border-color: var(--ag-focus-color);
    box-shadow: var(--ag-focus-ring);
}

.ag-select--error .ag-select__control {
    border-color: var(--ag-danger);
}

.ag-select--disabled .ag-select__control {
    opacity: 0.56;
    background: var(--ag-bg-recessed);
    cursor: not-allowed;
}

.ag-select__arrow {
    position: absolute;
    right: 11px;
    top: 50%;
    transform: translateY(-50%);
    color: var(--ag-ink-muted);
    pointer-events: none;
}

.ag-select__error {
    margin: 0;
    color: var(--ag-danger);
    font-size: var(--ag-text-xs);
}
</style>

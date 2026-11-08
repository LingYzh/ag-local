<script setup lang="ts">
import { computed, ref, useId } from 'vue'

interface Props {
    modelValue: string
    label: string
    type?: string
    placeholder?: string
    error?: string
    hint?: string
    maxlength?: number
    showCount?: boolean
    disabled?: boolean
    required?: boolean
    readonly?: boolean
    hideLabel?: boolean
    ariaLabel?: string
}

const props = withDefaults(defineProps<Props>(), {
    type: 'text',
    placeholder: '',
    error: '',
    hint: '',
    maxlength: undefined,
    showCount: false,
    disabled: false,
    required: false,
    readonly: false,
    hideLabel: false,
    ariaLabel: undefined,
})

const emit = defineEmits<{
    'update:modelValue': [value: string]
    blur: [event: FocusEvent]
    focus: [event: FocusEvent]
}>()

const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const inputId = `ag-in-${rawId}`
const hintId = `ag-hint-${rawId}`
const errorId = `ag-err-${rawId}`
const inputEl = ref<HTMLInputElement | null>(null)

const charCount = computed(() => [...(props.modelValue || '')].length)
const describedBy = computed(() => {
    const ids: string[] = []
    if (props.error) ids.push(errorId)
    if (props.hint) ids.push(hintId)
    return ids.join(' ') || undefined
})

function onInput(event: Event) {
    const target = event.target as HTMLInputElement
    emit('update:modelValue', target.value)
}

function focus() {
    inputEl.value?.focus()
}

defineExpose({ inputEl, focus })
</script>

<template>
    <div class="ag-field" :class="{ 'ag-field--error': Boolean(props.error), 'ag-field--disabled': props.disabled }">
        <div v-if="!props.hideLabel || (props.showCount && props.maxlength)" class="ag-field__head">
            <label v-if="!props.hideLabel" :for="inputId" class="ag-field__label">
                {{ props.label }}
                <span v-if="props.required" class="ag-field__req" aria-hidden="true">*</span>
            </label>
            <span v-if="props.showCount && props.maxlength" class="ag-field__counter ag-mono">
                {{ charCount }}/{{ props.maxlength }}
            </span>
        </div>

        <input
            :id="inputId"
            ref="inputEl"
            :type="props.type"
            class="ag-field__control"
            :value="props.modelValue"
            :placeholder="props.placeholder"
            :maxlength="props.maxlength"
            :disabled="props.disabled"
            :required="props.required"
            :readonly="props.readonly"
            :aria-label="props.hideLabel ? (props.ariaLabel || props.label) : props.ariaLabel"
            :aria-invalid="props.error ? 'true' : undefined"
            :aria-describedby="describedBy"
            @input="onInput"
            @blur="emit('blur', $event)"
            @focus="emit('focus', $event)"
        />

        <p v-if="props.error" :id="errorId" class="ag-field__error" role="alert">
            {{ props.error }}
        </p>
        <p v-else-if="props.hint" :id="hintId" class="ag-field__hint">
            {{ props.hint }}
        </p>
    </div>
</template>

<style scoped>
.ag-field {
    display: grid;
    min-width: 0;
    gap: 6px;
}

.ag-field__head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 8px;
}

.ag-field__label {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    font-weight: 600;
}

.ag-field__req {
    color: var(--ag-accent);
    margin-left: 2px;
}

.ag-field__counter {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ag-field__control {
    width: 100%;
    min-width: 0;
    min-height: 40px;
    padding: 8px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    transition: border-color var(--ag-duration-fast) ease, box-shadow var(--ag-duration-fast) ease;
}

.ag-field__control::placeholder {
    color: var(--ag-ink-faint);
}

.ag-field__control:focus {
    outline: none;
    border-color: var(--ag-focus-color);
    box-shadow: var(--ag-focus-ring);
}

.ag-field--error .ag-field__control {
    border-color: var(--ag-danger);
}

.ag-field--disabled .ag-field__control {
    opacity: 0.56;
    background: var(--ag-bg-recessed);
    cursor: not-allowed;
}

.ag-field__error {
    margin: 0;
    color: var(--ag-danger);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
}

.ag-field__hint {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
}
</style>

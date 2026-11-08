<script setup lang="ts">
import { computed, useId } from 'vue'

interface Props {
    modelValue: string
    label: string
    placeholder?: string
    rows?: number
    maxChars?: number
    maxBytes?: number
    error?: string
    hint?: string
    disabled?: boolean
    required?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    placeholder: '',
    rows: 4,
    maxChars: undefined,
    maxBytes: undefined,
    error: '',
    hint: '',
    disabled: false,
    required: false,
})

const emit = defineEmits<{
    'update:modelValue': [value: string]
    blur: [event: FocusEvent]
}>()

const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const inputId = `ag-ta-${rawId}`
const errId = `ag-ta-err-${rawId}`
const hintId = `ag-ta-hint-${rawId}`
const encoder = typeof TextEncoder !== 'undefined' ? new TextEncoder() : null

const charCount = computed(() => [...(props.modelValue || '')].length)
const byteCount = computed(() => (encoder ? encoder.encode(props.modelValue || '').length : (props.modelValue || '').length))
const overBudget = computed(() => {
    const overChars = props.maxChars !== undefined && charCount.value > props.maxChars
    const overBytes = props.maxBytes !== undefined && byteCount.value > props.maxBytes
    return overChars || overBytes
})

const describedBy = computed(() => {
    const ids: string[] = []
    if (props.error) ids.push(errId)
    if (props.hint) ids.push(hintId)
    return ids.join(' ') || undefined
})

function onInput(event: Event) {
    const target = event.target as HTMLTextAreaElement
    emit('update:modelValue', target.value)
}
</script>

<template>
    <div class="ag-ta" :class="{ 'ag-ta--error': Boolean(props.error) || overBudget, 'ag-ta--disabled': props.disabled }">
        <div class="ag-ta__head">
            <label :for="inputId" class="ag-ta__label">
                {{ props.label }}
                <span v-if="props.required" class="ag-ta__req" aria-hidden="true">*</span>
            </label>
            <span v-if="props.maxChars !== undefined || props.maxBytes !== undefined" class="ag-ta__counter ag-mono">
                {{ charCount }}<template v-if="props.maxChars">/{{ props.maxChars }}</template> 字
                <template v-if="props.maxBytes !== undefined"> · {{ byteCount }}/{{ props.maxBytes }} B</template>
            </span>
        </div>

        <textarea
            :id="inputId"
            class="ag-ta__control"
            :rows="props.rows"
            :value="props.modelValue"
            :placeholder="props.placeholder"
            :disabled="props.disabled"
            :required="props.required"
            :aria-invalid="Boolean(props.error) || overBudget ? 'true' : undefined"
            :aria-describedby="describedBy"
            @input="onInput"
            @blur="emit('blur', $event)"
        />

        <p v-if="props.error" :id="errId" class="ag-ta__error" role="alert">
            {{ props.error }}
        </p>
        <p v-else-if="props.hint" :id="hintId" class="ag-ta__hint">
            {{ props.hint }}
        </p>
    </div>
</template>

<style scoped>
.ag-ta {
    display: grid;
    min-width: 0;
    gap: 6px;
}

.ag-ta__head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 6px 12px;
}

.ag-ta__label {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    font-weight: 600;
}

.ag-ta__req {
    color: var(--ag-accent);
    margin-left: 2px;
}

.ag-ta__counter {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
}

.ag-ta--error .ag-ta__counter {
    color: var(--ag-danger);
    font-weight: 600;
}

.ag-ta__control {
    width: 100%;
    min-width: 0;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    line-height: 1.55;
    resize: vertical;
    transition: border-color var(--ag-duration-fast) ease, box-shadow var(--ag-duration-fast) ease;
}

.ag-ta__control::placeholder {
    color: var(--ag-ink-faint);
}

.ag-ta__control:focus {
    outline: none;
    border-color: var(--ag-focus-color);
    box-shadow: var(--ag-focus-ring);
}

.ag-ta--error .ag-ta__control {
    border-color: var(--ag-danger);
}

.ag-ta--disabled .ag-ta__control {
    opacity: 0.56;
    background: var(--ag-bg-recessed);
    cursor: not-allowed;
}

.ag-ta__error {
    margin: 0;
    color: var(--ag-danger);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
}

.ag-ta__hint {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
}
</style>

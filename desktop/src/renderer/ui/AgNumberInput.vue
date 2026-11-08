<script setup lang="ts">
import { computed, useId } from 'vue'

interface Props {
    modelValue: number | null
    label: string
    min?: number
    max?: number
    step?: number
    suffix?: string
    error?: string
    hint?: string
    disabled?: boolean
    required?: boolean
}

const props = withDefaults(defineProps<Props>(), {
    min: 1,
    max: 1_000_000,
    step: 1,
    suffix: '',
    error: '',
    hint: '',
    disabled: false,
    required: false,
})

const emit = defineEmits<{
    'update:modelValue': [value: number | null]
    blur: [event: FocusEvent]
}>()

const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const inputId = `ag-num-${rawId}`
const errId = `ag-num-err-${rawId}`
const hintId = `ag-num-hint-${rawId}`

const displayValue = computed(() => {
    return props.modelValue === null || props.modelValue === undefined || Number.isNaN(props.modelValue)
        ? ''
        : String(props.modelValue)
})

const describedBy = computed(() => {
    const ids: string[] = []
    if (props.error) ids.push(errId)
    if (props.hint) ids.push(hintId)
    return ids.join(' ') || undefined
})

function handleInput(event: Event) {
    const target = event.target as HTMLInputElement
    const raw = target.value.trim()
    if (raw === '') {
        emit('update:modelValue', null)
        return
    }
    const parsed = Number(raw)
    emit('update:modelValue', Number.isFinite(parsed) ? parsed : Number.NaN)
}

function stepValue(delta: number) {
    if (props.disabled) {
        return
    }
    const base = typeof props.modelValue === 'number' && Number.isFinite(props.modelValue)
        ? Math.round(props.modelValue)
        : props.min
    const next = Math.min(props.max, Math.max(props.min, base + delta))
    emit('update:modelValue', next)
}
</script>

<template>
    <div class="ag-num" :class="{ 'ag-num--error': Boolean(props.error), 'ag-num--disabled': props.disabled }">
        <label :for="inputId" class="ag-num__label">
            {{ props.label }}
            <span v-if="props.required" class="ag-num__req" aria-hidden="true">*</span>
        </label>

        <div class="ag-num__shell">
            <button
                type="button"
                class="ag-num__step"
                :disabled="props.disabled || (typeof props.modelValue === 'number' && !Number.isNaN(props.modelValue) && props.modelValue <= props.min)"
                :aria-label="`减少 ${props.label}`"
                @click="stepValue(-props.step)"
            >
                −
            </button>
            <input
                :id="inputId"
                type="text"
                inputmode="numeric"
                class="ag-num__input ag-mono"
                :value="displayValue"
                :disabled="props.disabled"
                :required="props.required"
                :aria-invalid="props.error ? 'true' : undefined"
                :aria-describedby="describedBy"
                @input="handleInput"
                @blur="emit('blur', $event)"
            />
            <span v-if="props.suffix" class="ag-num__suffix">{{ props.suffix }}</span>
            <button
                type="button"
                class="ag-num__step"
                :disabled="props.disabled || (typeof props.modelValue === 'number' && !Number.isNaN(props.modelValue) && props.modelValue >= props.max)"
                :aria-label="`增加 ${props.label}`"
                @click="stepValue(props.step)"
            >
                ＋
            </button>
        </div>

        <p v-if="props.error" :id="errId" class="ag-num__error" role="alert">
            {{ props.error }}
        </p>
        <p v-else-if="props.hint" :id="hintId" class="ag-num__hint">
            {{ props.hint }}
        </p>
    </div>
</template>

<style scoped>
.ag-num {
    display: grid;
    min-width: 140px;
    gap: 6px;
}

.ag-num__label {
    color: var(--ag-ink-secondary);
    font-size: var(--ag-text-xs);
    font-weight: 600;
}

.ag-num__req {
    color: var(--ag-accent);
    margin-left: 2px;
}

.ag-num__shell {
    display: flex;
    min-width: 0;
    min-height: 40px;
    align-items: stretch;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    overflow: hidden;
    transition: border-color var(--ag-duration-fast) ease, box-shadow var(--ag-duration-fast) ease;
}

.ag-num__shell:focus-within {
    border-color: var(--ag-focus-color);
    box-shadow: var(--ag-focus-ring);
}

.ag-num--error .ag-num__shell {
    border-color: var(--ag-danger);
}

.ag-num__step {
    display: grid;
    width: 34px;
    flex: 0 0 auto;
    place-items: center;
    border: 0;
    background: transparent;
    color: var(--ag-ink-secondary);
    font-size: 0.95rem;
    font-weight: 600;
}

.ag-num__step:hover:not(:disabled) {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.ag-num__step:disabled {
    opacity: 0.35;
}

.ag-num__input {
    width: 100%;
    min-width: 68px;
    flex: 1 1 68px;
    padding: 8px 6px;
    border: 0;
    border-inline: 1px solid var(--ag-border);
    outline: none;
    background: transparent;
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    text-align: center;
}

.ag-num__suffix {
    display: inline-flex;
    align-items: center;
    padding-inline: 9px;
    border-right: 1px solid var(--ag-border);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ag-num--disabled .ag-num__shell {
    opacity: 0.56;
    background: var(--ag-bg-recessed);
}

.ag-num__error {
    margin: 0;
    color: var(--ag-danger);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
}

.ag-num__hint {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.45;
}
</style>

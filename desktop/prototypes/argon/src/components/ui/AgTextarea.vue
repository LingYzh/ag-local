<script setup>
import { computed, useId } from 'vue';

const props = defineProps({
    modelValue: {
        type: String,
        default: '',
    },
    label: {
        type: String,
        required: true,
    },
    placeholder: {
        type: String,
        default: '',
    },
    rows: {
        type: Number,
        default: 5,
    },
    maxlength: {
        type: Number,
        default: 1000,
    },
    maxBytes: {
        type: Number,
        default: 4000,
    },
    error: {
        type: String,
        default: '',
    },
    disabled: {
        type: Boolean,
        default: false,
    },
    required: {
        type: Boolean,
        default: false,
    },
});

const emit = defineEmits(['update:modelValue', 'blur']);
const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, '');
const areaId = `ag-textarea-${rawId}`;
const errId = `ag-textarea-err-${rawId}`;

const charCount = computed(() => [...String(props.modelValue ?? '')].length);
const byteCount = computed(() => new TextEncoder().encode(String(props.modelValue ?? '')).length);
</script>

<template>
    <div class="ag-field" :class="{ 'ag-field--error': Boolean(props.error), 'ag-field--disabled': props.disabled }">
        <div class="ag-field__head">
            <label :for="areaId" class="ag-field__label">
                {{ props.label }}
                <span v-if="props.required" class="ag-field__req" aria-hidden="true">*</span>
            </label>
            <span class="ag-field__count ag-mono">
                {{ charCount }} / {{ props.maxlength }} 字 · {{ byteCount }} / {{ props.maxBytes }} B
            </span>
        </div>

        <textarea
            :id="areaId"
            class="ag-field__area"
            :rows="props.rows"
            :value="props.modelValue"
            :placeholder="props.placeholder"
            :maxlength="props.maxlength"
            :disabled="props.disabled"
            :required="props.required"
            :aria-invalid="props.error ? 'true' : undefined"
            :aria-describedby="props.error ? errId : undefined"
            @input="emit('update:modelValue', $event.target.value)"
            @blur="emit('blur', $event)"
        />

        <p v-if="props.error" :id="errId" class="ag-field__error" role="alert">
            {{ props.error }}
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
    flex-wrap: wrap;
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

.ag-field__count {
    color: var(--ag-ink-faint);
    font-size: var(--ag-text-micro);
}

.ag-field__area {
    width: 100%;
    min-width: 0;
    min-height: 96px;
    padding: 10px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-body);
    line-height: 1.6;
    resize: vertical;
    transition: border-color var(--ag-duration-fast) ease;
}

.ag-field__area::placeholder {
    color: var(--ag-ink-faint);
}

.ag-field__area:hover:not(:disabled) {
    border-color: var(--ag-border-strong);
}

.ag-field__area:focus-visible {
    outline: none;
    border-color: var(--ag-focus-color);
    box-shadow: var(--ag-focus-ring);
}

.ag-field--error .ag-field__area {
    border-color: var(--ag-danger);
}

.ag-field--disabled .ag-field__area {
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
</style>

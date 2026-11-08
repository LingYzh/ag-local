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
    type: {
        type: String,
        default: 'text',
    },
    placeholder: {
        type: String,
        default: '',
    },
    error: {
        type: String,
        default: '',
    },
    hint: {
        type: String,
        default: '',
    },
    maxlength: {
        type: Number,
        default: undefined,
    },
    disabled: {
        type: Boolean,
        default: false,
    },
    required: {
        type: Boolean,
        default: false,
    },
    showCount: {
        type: Boolean,
        default: false,
    },
});

const emit = defineEmits(['update:modelValue', 'blur']);
const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, '');
const inputId = `ag-input-${rawId}`;
const descId = `ag-input-desc-${rawId}`;
const charCount = computed(() => [...String(props.modelValue ?? '')].length);

function handleInput(event) {
    emit('update:modelValue', event.target.value);
}
</script>

<template>
    <div class="ag-field" :class="{ 'ag-field--error': Boolean(props.error), 'ag-field--disabled': props.disabled }">
        <div class="ag-field__head">
            <label :for="inputId" class="ag-field__label">
                {{ props.label }}
                <span v-if="props.required" class="ag-field__req" aria-hidden="true">*</span>
            </label>
            <span v-if="props.showCount && props.maxlength" class="ag-field__count ag-mono">
                {{ charCount }} / {{ props.maxlength }}
            </span>
        </div>

        <input
            :id="inputId"
            :type="props.type"
            class="ag-field__control"
            :value="props.modelValue"
            :placeholder="props.placeholder"
            :maxlength="props.maxlength"
            :disabled="props.disabled"
            :required="props.required"
            :aria-invalid="props.error ? 'true' : undefined"
            :aria-describedby="(props.error || props.hint) ? descId : undefined"
            autocomplete="off"
            spellcheck="false"
            @input="handleInput"
            @blur="emit('blur', $event)"
        />

        <p v-if="props.error" :id="descId" class="ag-field__error" role="alert">
            {{ props.error }}
        </p>
        <p v-else-if="props.hint" :id="descId" class="ag-field__hint">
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
    letter-spacing: 0.02em;
}

.ag-field__req {
    color: var(--ag-accent);
    margin-left: 2px;
}

.ag-field__count {
    color: var(--ag-ink-faint);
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
    font-size: var(--ag-text-body);
    line-height: 1.4;
    transition: border-color var(--ag-duration-fast) ease, background-color var(--ag-duration-fast) ease;
}

.ag-field__control::placeholder {
    color: var(--ag-ink-faint);
}

.ag-field__control:hover:not(:disabled) {
    border-color: var(--ag-border-strong);
}

.ag-field__control:focus-visible {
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

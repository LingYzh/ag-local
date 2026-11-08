<script setup>
import { useId } from 'vue';

const props = defineProps({
    modelValue: {
        type: String,
        default: '',
    },
    label: {
        type: String,
        required: true,
    },
    items: {
        type: Array,
        required: true,
    },
    disabled: {
        type: Boolean,
        default: false,
    },
    required: {
        type: Boolean,
        default: false,
    },
    compact: {
        type: Boolean,
        default: false,
    },
});

const emit = defineEmits(['update:modelValue']);
const rawId = useId().replace(/[^a-zA-Z0-9_-]/g, '');
const selectId = `ag-select-${rawId}`;
</script>

<template>
    <div class="ag-select" :class="{ 'ag-select--compact': props.compact }">
        <label v-if="!props.compact" :for="selectId" class="ag-select__label">
            {{ props.label }}
            <span v-if="props.required" class="ag-select__req" aria-hidden="true">*</span>
        </label>
        <div class="ag-select__wrap">
            <select
                :id="selectId"
                class="ag-select__control"
                :value="props.modelValue"
                :aria-label="props.label"
                :disabled="props.disabled"
                :required="props.required"
                @change="emit('update:modelValue', $event.target.value)"
            >
                <option v-for="item in props.items" :key="item.value" :value="item.value">
                    {{ item.label }}
                </option>
            </select>
            <span class="ag-select__arrow" aria-hidden="true">▾</span>
        </div>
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
    display: flex;
    align-items: center;
}

.ag-select__control {
    width: 100%;
    min-width: 0;
    min-height: 40px;
    padding: 8px 34px 8px 12px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    appearance: none;
    cursor: pointer;
    transition: border-color var(--ag-duration-fast) ease;
}

.ag-select--compact .ag-select__control {
    min-height: 32px;
    padding: 5px 28px 5px 10px;
    font-size: var(--ag-text-xs);
}

.ag-select__control:hover:not(:disabled) {
    border-color: var(--ag-border-strong);
}

.ag-select__control:focus-visible {
    outline: none;
    border-color: var(--ag-focus-color);
    box-shadow: var(--ag-focus-ring);
}

.ag-select__control:disabled {
    opacity: 0.52;
    background: var(--ag-bg-recessed);
    cursor: not-allowed;
}

.ag-select__arrow {
    position: absolute;
    right: 11px;
    color: var(--ag-ink-muted);
    font-size: 0.72rem;
    pointer-events: none;
}
</style>

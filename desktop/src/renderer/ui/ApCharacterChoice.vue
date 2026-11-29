<script setup lang="ts">
import ApStudioSelect from './ApStudioSelect.vue';

defineProps<{
    label: string;
    options: { id: string; label: string; group?: string; disabled?: boolean }[];
    selected: string;
    disabled?: boolean;
    showCount?: boolean;
}>();

const emit = defineEmits<{ select: [id: string] }>();
</script>

<template>
    <div class="character-choice">
        <span class="choice-label">{{ label }}{{ showCount ? '（' + options.length + '）' : '' }}</span>
        <ApStudioSelect
            class="choice-select"
            :label="label"
            :options="options"
            :model-value="selected"
            :disabled="disabled"
            compact
            @update:model-value="emit('select', $event)"
        />
    </div>
</template>

<style scoped>
.character-choice {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
    color: var(--ag-ink-secondary);
    font-size: 12px;
    white-space: nowrap;
}

.choice-label {
    flex-shrink: 0;
}

.choice-select {
    flex: 1;
    min-width: 88px;
    max-width: min(28vw, 240px);
}
</style>

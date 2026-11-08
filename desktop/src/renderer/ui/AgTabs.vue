<script setup lang="ts">
import { ref, useId, watch } from 'vue'

export interface AgTabItem {
    id: string
    label: string
    code?: string
}

interface Props {
    modelValue: string
    items: AgTabItem[]
    label?: string
}

const props = withDefaults(defineProps<Props>(), {
    label: '内容分页',
})

const emit = defineEmits<{
    'update:modelValue': [value: string]
}>()

const safeId = useId().replace(/[^a-zA-Z0-9_-]/g, '')
const visited = ref(new Set<string>([props.modelValue]))

watch(
    () => props.modelValue,
    (id) => {
        if (id) {
            visited.value.add(id)
        }
    },
    { immediate: true },
)

function selectTab(id: string) {
    emit('update:modelValue', id)
}

function handleKeydown(event: KeyboardEvent, index: number) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
        return
    }
    event.preventDefault()
    const count = props.items.length
    if (!count) {
        return
    }
    let nextIndex = index
    if (event.key === 'ArrowRight') {
        nextIndex = (index + 1) % count
    } else if (event.key === 'ArrowLeft') {
        nextIndex = (index - 1 + count) % count
    } else if (event.key === 'Home') {
        nextIndex = 0
    } else if (event.key === 'End') {
        nextIndex = count - 1
    }
    const nextItem = props.items[nextIndex]
    if (nextItem) {
        selectTab(nextItem.id)
        const btn = document.getElementById(`ag-tab-${safeId}-${nextItem.id}`)
        btn?.focus()
    }
}
</script>

<template>
    <div class="ag-tabs ap-tabs">
        <div class="ag-tabs__bar" role="tablist" :aria-label="props.label">
            <button
                v-for="(item, index) in props.items"
                :id="`ag-tab-${safeId}-${item.id}`"
                :key="item.id"
                type="button"
                role="tab"
                class="ag-tabs__tab"
                :class="{ 'ag-tabs__tab--active': props.modelValue === item.id }"
                :aria-label="item.label"
                :aria-selected="props.modelValue === item.id ? 'true' : 'false'"
                :aria-controls="`ag-panel-${safeId}-${item.id}`"
                :tabindex="props.modelValue === item.id ? 0 : -1"
                @click="selectTab(item.id)"
                @keydown="handleKeydown($event, index)"
            >
                <span v-if="item.code" class="ag-tabs__code ag-mono" aria-hidden="true">{{ item.code }}</span>
                <span aria-hidden="true">{{ item.label }}</span>
            </button>
        </div>

        <div class="ag-tabs__panels">
            <div
                v-for="item in props.items"
                v-show="props.modelValue === item.id"
                :id="`ag-panel-${safeId}-${item.id}`"
                :key="item.id"
                role="tabpanel"
                :aria-labelledby="`ag-tab-${safeId}-${item.id}`"
                class="ag-tabs__panel ap-tabs__panel"
            >
                <template v-if="visited.has(item.id)">
                    <slot v-if="$slots[item.id]" :name="item.id" />
                    <slot v-else :active-id="item.id" />
                </template>
            </div>
        </div>
    </div>
</template>

<style scoped>
.ag-tabs {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.ag-tabs__bar {
    display: flex;
    flex-wrap: wrap;
    min-width: 0;
    gap: 6px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--ag-border);
}

.ag-tabs__tab {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: 7px;
    min-height: 36px;
    padding: 6px 14px;
    border: 1px solid transparent;
    border-radius: var(--ag-radius-sm);
    background: transparent;
    color: var(--ag-ink-muted);
    font-family: var(--ag-font-display);
    font-size: var(--ag-text-sm);
    font-weight: 600;
    transition:
        background-color var(--ag-duration-fast) ease,
        color var(--ag-duration-fast) ease,
        border-color var(--ag-duration-fast) ease;
}

.ag-tabs__tab:hover {
    background: var(--ag-bg-hover);
    color: var(--ag-ink-primary);
}

.ag-tabs__tab--active {
    border-color: var(--ag-border-strong);
    background: var(--ag-bg-elevated);
    color: var(--ag-ink-primary);
}

.ag-tabs__tab--active::after {
    content: "";
    position: absolute;
    left: 10px;
    right: 10px;
    bottom: -11px;
    height: 2px;
    background: var(--ag-accent);
}

.ag-tabs__code {
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
}

.ag-tabs__panels,
.ag-tabs__panel {
    min-width: 0;
}
</style>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AgInput from './AgInput.vue'
import AgSelect from './AgSelect.vue'
import ApButton from './ApButton.vue'
import type { GmCatalogItem } from './gm-types'

const props = withDefaults(defineProps<{
    items: GmCatalogItem[]
    selectedIds: string[]
    disabled?: boolean
    query?: string
    category?: string
    page?: number
}>(), {
    disabled: false,
    query: undefined,
    category: undefined,
    page: undefined,
})

const emit = defineEmits<{
    select: [item: GmCatalogItem]
    'update:query': [value: string]
    'update:category': [value: string]
    'update:page': [value: number]
}>()

const internalQuery = ref(props.query ?? '')
const internalCategory = ref(props.category ?? '')
const internalPage = ref(props.page ?? 0)
const pageSize = 20

watch(() => props.query, (val) => {
    if (val !== undefined && val !== internalQuery.value) {
        internalQuery.value = val
    }
})

watch(() => props.category, (val) => {
    if (val !== undefined && val !== internalCategory.value) {
        internalCategory.value = val
    }
})

watch(() => props.page, (val) => {
    if (val !== undefined && val !== internalPage.value) {
        internalPage.value = val
    }
})

const query = computed({
    get: () => props.query ?? internalQuery.value,
    set: (val: string) => {
        internalQuery.value = val
        emit('update:query', val)
        internalPage.value = 0
        emit('update:page', 0)
    },
})

const category = computed({
    get: () => props.category ?? internalCategory.value,
    set: (val: string) => {
        internalCategory.value = val
        emit('update:category', val)
        internalPage.value = 0
        emit('update:page', 0)
    },
})

const page = computed({
    get: () => props.page ?? internalPage.value,
    set: (val: number) => {
        internalPage.value = val
        emit('update:page', val)
    },
})

const categories = computed(() => [
    { value: '', label: '全部分类' },
    ...Array.from(new Map(props.items.map((item) => [item.category ?? 'other', item.categoryName ?? '其他物品'])))
        .map(([value, label]) => ({ value, label })),
])

const matches = computed(() => {
    const needle = query.value.trim().toLocaleLowerCase()
    return props.items.filter(
        (item) => (!category.value || (item.category ?? 'other') === category.value)
            && (!needle || item.name.toLocaleLowerCase().includes(needle) || item.id.includes(needle)),
    )
})

const pageCount = computed(() => Math.max(1, Math.ceil(matches.value.length / pageSize)))
const safePage = computed(() => Math.min(Math.max(0, page.value), pageCount.value - 1))
const candidates = computed(() => matches.value.slice(safePage.value * pageSize, (safePage.value + 1) * pageSize))
const selected = computed(() => new Set(props.selectedIds))

watch(pageCount, (count) => {
    if (page.value >= count) {
        page.value = Math.max(0, count - 1)
    }
})

function clear(): void {
    internalQuery.value = ''
    internalCategory.value = ''
    internalPage.value = 0
    emit('update:query', '')
    emit('update:category', '')
    emit('update:page', 0)
}

function choose(item: GmCatalogItem): void {
    if (!props.disabled && !selected.value.has(item.id) && props.selectedIds.length < 12) {
        emit('select', item)
    }
}
</script>

<template>
    <section class="ap-gm-catalog" aria-label="附件物品目录">
        <div class="ap-gm-catalog__filters">
            <AgInput
                v-model="query"
                label="搜索物品"
                placeholder="输入物品名称或数字 ID"
                :disabled="props.disabled"
            />
            <AgSelect
                v-model="category"
                label="物品分类"
                :options="categories"
                :disabled="props.disabled"
            />
        </div>

        <div class="ap-gm-catalog__summary">
            <span class="ag-mono" role="status">匹配 {{ matches.length }} / {{ props.items.length }} 项 · 已选 {{ props.selectedIds.length }} / 12</span>
            <ApButton
                variant="ghost"
                size="sm"
                :disabled="props.disabled || (!query && !category)"
                @click="clear"
            >
                清空筛选
            </ApButton>
        </div>

        <div class="ap-gm-catalog__candidates" aria-label="匹配物品">
            <button
                v-for="item in candidates"
                :key="item.id"
                type="button"
                class="ap-gm-catalog__candidate"
                :disabled="props.disabled || selected.has(item.id) || props.selectedIds.length >= 12"
                :aria-label="(selected.has(item.id) ? '已添加 ' : '添加 ') + item.name + ' ID ' + item.id"
                @click="choose(item)"
            >
                <span class="ap-gm-catalog__item-name">{{ item.name }}</span>
                <small class="ag-mono">{{ item.categoryName ?? '其他物品' }} · ID {{ item.id }}</small>
                <span class="ap-gm-catalog__action ag-mono">{{ selected.has(item.id) ? '✓ 已添加' : '＋ 添加' }}</span>
            </button>
            <p v-if="!matches.length" class="ap-gm-catalog__empty">没有匹配的物品，请调整关键词或清空筛选。</p>
        </div>

        <div v-if="pageCount > 1" class="ap-gm-catalog__pagination">
            <ApButton variant="secondary" size="sm" :disabled="props.disabled || safePage === 0" @click="page = safePage - 1">
                上一页
            </ApButton>
            <span class="ag-mono">第 {{ safePage + 1 }} / {{ pageCount }} 页</span>
            <ApButton
                variant="secondary"
                size="sm"
                :disabled="props.disabled || safePage + 1 >= pageCount"
                @click="page = safePage + 1"
            >
                下一页
            </ApButton>
        </div>
    </section>
</template>

<style scoped>
.ap-gm-catalog {
    min-width: 0;
    display: grid;
    gap: 12px;
}

.ap-gm-catalog__filters {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr));
    gap: 12px;
}

.ap-gm-catalog__summary,
.ap-gm-catalog__pagination {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-catalog__candidates {
    max-height: 280px;
    overflow-y: auto;
    overscroll-behavior: contain;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
}

.ap-gm-catalog__candidate {
    width: 100%;
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 4px 12px;
    padding: 10px 12px;
    border: 0;
    border-bottom: 1px solid var(--ag-border);
    background: transparent;
    color: var(--ag-ink-primary);
    text-align: left;
    font: inherit;
    cursor: pointer;
    transition: background-color var(--ag-duration-fast) ease;
}

.ap-gm-catalog__candidate:last-child {
    border-bottom: 0;
}

.ap-gm-catalog__candidate:hover:not(:disabled) {
    background: var(--ag-bg-hover);
}

.ap-gm-catalog__candidate:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--ag-focus-color);
}

.ap-gm-catalog__candidate:disabled {
    cursor: not-allowed;
    opacity: 0.5;
}

.ap-gm-catalog__item-name {
    font-size: var(--ag-text-sm);
    font-weight: 550;
    overflow-wrap: anywhere;
}

.ap-gm-catalog__candidate small {
    grid-column: 1;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-micro);
    overflow-wrap: anywhere;
}

.ap-gm-catalog__action {
    grid-column: 2;
    grid-row: 1 / 3;
    align-self: center;
    color: var(--ag-accent);
    font-size: var(--ag-text-xs);
    font-weight: 600;
    white-space: nowrap;
}

.ap-gm-catalog__empty {
    margin: 0;
    padding: 16px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
    line-height: 1.6;
}

@media (max-width: 480px) {
    .ap-gm-catalog__filters {
        grid-template-columns: minmax(0, 1fr);
    }
}
</style>

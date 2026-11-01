<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { USelect, UTextField } from '@lingyzh/ui'
import ApButton from './ApButton.vue'
import type { GmCatalogItem } from './gm-types'

const props = defineProps<{
    items: GmCatalogItem[]
    selectedIds: string[]
    disabled?: boolean
}>()
const emit = defineEmits<{ select: [item: GmCatalogItem] }>()
const query = ref('')
const category = ref('')
const page = ref(0)
const pageSize = 20
const categories = computed(() => [
    { value: '', label: '全部分类' },
    ...Array.from(new Map(props.items.map(item => [item.category ?? 'other', item.categoryName ?? '其他物品'])))
        .map(([value, label]) => ({ value, label })),
])
const matches = computed(() => {
    const needle = query.value.trim().toLocaleLowerCase()
    return props.items.filter(item => (!category.value || (item.category ?? 'other') === category.value)
        && (!needle || item.name.toLocaleLowerCase().includes(needle) || item.id.includes(needle)))
})
const pageCount = computed(() => Math.max(1, Math.ceil(matches.value.length / pageSize)))
const candidates = computed(() => matches.value.slice(page.value * pageSize, (page.value + 1) * pageSize))
const selected = computed(() => new Set(props.selectedIds))
watch([query, category, () => props.items], () => { page.value = 0 })

function clear(): void {
    query.value = ''
    category.value = ''
}

function choose(item: GmCatalogItem): void {
    if (!props.disabled && !selected.value.has(item.id) && props.selectedIds.length < 12) emit('select', item)
}
</script>

<template>
    <section class="ap-gm-catalog" aria-label="附件物品目录">
        <div class="ap-gm-catalog__filters">
            <UTextField v-model="query" label="搜索物品" placeholder="输入物品名称或数字 ID" :disabled="props.disabled" />
            <USelect v-model="category" label="物品分类" :items="categories" :disabled="props.disabled" />
        </div>
        <div class="ap-gm-catalog__summary">
            <span role="status">匹配 {{ matches.length }} / {{ props.items.length }} 项 · 已选 {{ props.selectedIds.length }} / 12</span>
            <ApButton variant="ghost" :disabled="props.disabled || (!query && !category)" @click="clear">清空筛选</ApButton>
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
                <small>{{ item.categoryName ?? '其他物品' }} · ID {{ item.id }}</small>
                <span class="ap-gm-catalog__action">{{ selected.has(item.id) ? '已添加' : '＋ 添加' }}</span>
            </button>
            <p v-if="!matches.length" class="ap-gm-catalog__empty">没有匹配的物品，请调整关键词或清空筛选。</p>
        </div>
        <div v-if="pageCount > 1" class="ap-gm-catalog__pagination">
            <ApButton variant="secondary" :disabled="props.disabled || page === 0" @click="page -= 1">上一页</ApButton>
            <span>第 {{ page + 1 }} / {{ pageCount }} 页</span>
            <ApButton variant="secondary" :disabled="props.disabled || page + 1 >= pageCount" @click="page += 1">下一页</ApButton>
        </div>
    </section>
</template>

<style scoped>
.ap-gm-catalog { min-width: 0; display: grid; gap: 12px; }
.ap-gm-catalog__filters { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr); gap: 12px; }
.ap-gm-catalog__summary, .ap-gm-catalog__pagination { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: var(--ap-color-muted); font-size: 0.72rem; }
.ap-gm-catalog__candidates { max-height: 256px; overflow-y: auto; overscroll-behavior: contain; border: 1px solid var(--ap-color-border); border-radius: 10px; }
.ap-gm-catalog__candidate { width: 100%; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; padding: 12px; border: 0; border-bottom: 1px solid var(--ap-color-border); background: var(--ap-color-surface); color: var(--ap-color-text); text-align: left; font: inherit; cursor: pointer; }
.ap-gm-catalog__candidate:last-child { border-bottom: 0; }
.ap-gm-catalog__candidate:hover:not(:disabled) { background: var(--ap-color-page); }
.ap-gm-catalog__candidate:focus-visible { outline: 2px solid var(--ap-color-action); outline-offset: -3px; }
.ap-gm-catalog__candidate:disabled { cursor: default; opacity: 0.55; }
.ap-gm-catalog__item-name { font-size: 0.8rem; overflow-wrap: anywhere; }
.ap-gm-catalog__candidate small { grid-column: 1; color: var(--ap-color-muted); font-size: 0.65rem; overflow-wrap: anywhere; }
.ap-gm-catalog__action { grid-column: 2; grid-row: 1 / 3; align-self: center; color: var(--ap-color-action); font-size: 0.7rem; white-space: nowrap; }
.ap-gm-catalog__empty { padding: 16px; color: var(--ap-color-muted); font-size: 0.8rem; line-height: 1.6; }
@media (max-width: 480px) {
    .ap-gm-catalog__filters { grid-template-columns: minmax(0, 1fr); }
    .ap-gm-catalog__summary { flex-wrap: wrap; }
}
</style>

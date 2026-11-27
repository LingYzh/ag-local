<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AgBadge from './AgBadge.vue'
import AgButton from './AgButton.vue'
import AgCard from './AgCard.vue'
import AgInput from './AgInput.vue'
import AgNotice from './AgNotice.vue'
import AgTabs from './AgTabs.vue'

export interface AgInventoryItem {
    key: string
    id: number
    name: string
    quantity: number
    category: string
    expiresLabel?: string | null
}

export interface AgInventoryHero {
    id: number
    name: string
    level: number
    rarity: string
    favor: number
    weaponLevel: number
}

interface Props {
    saveId: string | null
    saveName: string | null
    items: AgInventoryItem[]
    heroes: AgInventoryHero[]
    loading?: boolean
    errorText?: string | null
    updatedLabel?: string | null
}

const props = withDefaults(defineProps<Props>(), { loading: false, errorText: null, updatedLabel: null })
const emit = defineEmits<{ refresh: [] }>()
const tab = ref('items')
const query = ref('')
const page = ref(0)
const tabs = [{ id: 'items', label: '现有物资' }, { id: 'heroes', label: '已拥有角色' }]
const filteredItems = computed(() => props.items.filter(row => `${row.name} ${row.id} ${row.category}`.toLowerCase().includes(query.value.trim().toLowerCase())))
const filteredHeroes = computed(() => props.heroes.filter(row => `${row.name} ${row.id}`.toLowerCase().includes(query.value.trim().toLowerCase())))
const total = computed(() => tab.value === 'items' ? filteredItems.value.length : filteredHeroes.value.length)
const pages = computed(() => Math.max(1, Math.ceil(total.value / 20)))
const items = computed(() => filteredItems.value.slice(page.value * 20, (page.value + 1) * 20))
const heroes = computed(() => filteredHeroes.value.slice(page.value * 20, (page.value + 1) * 20))
watch([tab, query, () => props.saveId], () => { page.value = 0 })
watch(pages, value => { if (page.value >= value) page.value = value - 1 })
</script>

<template>
    <AgCard class="ag-inventory" index="ARCHIVE // INVENTORY" title="存档资产" description="查看当前存档实际拥有的物资与角色培养状态。" :aria-busy="loading">
        <template #action>
            <AgButton variant="ghost" :disabled="loading || !saveId" @click="emit('refresh')">刷新资产</AgButton>
        </template>
        <div class="ag-inventory__content">
            <div class="ag-inventory__identity">
                <strong>{{ saveName || '尚未选择存档' }}</strong>
                <span v-if="updatedLabel">{{ updatedLabel }}</span>
                <AgBadge tone="neutral">只读</AgBadge>
            </div>
            <AgNotice v-if="errorText" tone="danger" title="资产读取未完成">{{ errorText }}</AgNotice>
            <p v-if="loading" class="ag-inventory__hint" role="status">正在读取当前存档资产…</p>
            <template v-else>
                <AgInput v-model="query" label="筛选资产" placeholder="输入名称或 ID" />
                <AgTabs v-model="tab" :items="tabs" label="存档资产类别">
                    <template #items>
                        <div class="ag-inventory__list" role="list" aria-label="实际物资">
                            <div v-for="row in items" :key="row.key" class="ag-inventory__row" role="listitem">
                                <div class="ag-inventory__name">
                                    <strong>{{ row.name }}</strong>
                                    <span>{{ row.category }} · {{ row.id }}<template v-if="row.expiresLabel"> · {{ row.expiresLabel }}</template></span>
                                </div>
                                <span class="ag-inventory__quantity ag-mono">{{ row.quantity.toLocaleString('zh-CN') }}</span>
                            </div>
                        </div>
                    </template>
                    <template #heroes>
                        <div class="ag-inventory__list" role="list" aria-label="实际角色">
                            <div v-for="row in heroes" :key="row.id" class="ag-inventory__row" role="listitem">
                                <div class="ag-inventory__name">
                                    <strong>{{ row.name }}</strong>
                                    <span>好感经验 {{ row.favor }} · 武器 Lv.{{ row.weaponLevel }} · {{ row.id }}</span>
                                </div>
                                <span class="ag-inventory__quantity ag-mono">{{ row.rarity }} · Lv.{{ row.level }}</span>
                            </div>
                        </div>
                    </template>
                </AgTabs>
                <p v-if="!total" class="ag-inventory__hint">{{ query ? '没有符合筛选条件的资产。' : '此存档暂无该类资产。' }}</p>
                <div class="ag-inventory__pagination">
                    <span class="ag-inventory__hint">共 {{ total }} 项 · {{ page + 1 }} / {{ pages }}</span>
                    <div class="ag-inventory__actions">
                        <AgButton variant="ghost" size="sm" :disabled="page === 0" @click="page--">上一页</AgButton>
                        <AgButton variant="ghost" size="sm" :disabled="page + 1 >= pages" @click="page++">下一页</AgButton>
                    </div>
                </div>
            </template>
        </div>
    </AgCard>
</template>

<style scoped>
.ag-inventory__content { display: grid; gap: 16px; min-width: 0; }
.ag-inventory__identity { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.ag-inventory__identity strong { overflow-wrap: anywhere; color: var(--ag-ink-primary); }
.ag-inventory__identity > span,
.ag-inventory__hint { margin: 0; color: var(--ag-ink-muted); font-size: var(--ag-text-xs); }
.ag-inventory__list { display: grid; min-width: 0; }
.ag-inventory__row { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; padding: 14px 0; border-bottom: 1px solid var(--ag-border); }
.ag-inventory__name { display: grid; gap: 6px; min-width: 0; }
.ag-inventory__name strong { color: var(--ag-ink-primary); font-size: var(--ag-text-sm); overflow-wrap: anywhere; }
.ag-inventory__name > span { color: var(--ag-ink-muted); font-size: var(--ag-text-xs); overflow-wrap: anywhere; }
.ag-inventory__quantity { color: var(--ag-telemetry); font-size: var(--ag-text-sm); white-space: nowrap; }
.ag-inventory__pagination { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
.ag-inventory__actions { display: flex; gap: 8px; }
</style>

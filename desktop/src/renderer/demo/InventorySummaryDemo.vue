<script setup lang="ts">
import AgInventorySummary from '../ui/AgInventorySummary.vue'
const items = Array.from({ length: 25 }, (_, index) => ({
    key: `sample-${index}`,
    id: 40101 + index,
    name: index === 0 ? '样例物资 · 长名称与大数量排版' : `演示物资 ${index + 1}`,
    quantity: index === 0 ? 123456789 : 120 + index,
    category: '培养素材',
    expiresLabel: index === 1 ? '11/11 05:00 到期' : null,
}))
const heroes = [
    { id: 1084, name: '朝约 · 薇儿丹蒂', level: 80, rarity: 'SSS', favor: 5, weaponLevel: 80 },
    { id: 1039, name: '潮音 · 波塞冬', level: 30, rarity: 'A', favor: 1, weaponLevel: 20 },
]
</script>

<template>
    <AgInventorySummary
        data-testid="inventory-library-demo"
        save-id="component-demo"
        save-name="组件演示存档"
        updated-label="刚刚读取 · 演示数据"
        :items="items"
        :heroes="heroes"
    />
</template>

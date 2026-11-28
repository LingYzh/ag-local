<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { UApp } from '@lingyzh/ui'
import { useArgonTheme } from '../design-system/theme'
import { AgBadge, AgButton, AgSelect, AgTabs, ApGmOrderShop, ApGmWorkspace } from '../ui'
import type { GmHistoryEntry, GmSubmitPayload } from '../ui'
import type { GmOrderCatalog, GmOrderReceipt } from '../../shared/gm-order-contracts'

const emit = defineEmits<{
    back: []
}>()

const { applyThemeFromDark, reducedMotion, manualReducedMotion, setManualReducedMotion } = useArgonTheme()

const dark = ref(false)
const controlsExpanded = ref(false)
const previewState = ref('ready')
const revisionState = ref('184')
const noticeState = ref('none')
const sendResult = ref('success')
const activeSaveId = ref<'archive-osiris' | 'archive-weekend'>('archive-osiris')
const busy = ref(false)
const disposed = ref(false)
const previewSection = ref<'workbench' | 'orders'>('workbench')
const previewSections = [
    { id: 'workbench', label: 'GM 工作台', code: 'GM' },
    { id: 'orders', label: '离线商城', code: 'ORDER' },
]
const orderBusy = ref(false)
const orderClickCount = ref(0)
const orderError = ref<string | null>(null)
const orderSuccess = ref<string | null>(null)
const orderLastReceipt = ref<GmOrderReceipt | null>(null)
const orderCatalog = ref<GmOrderCatalog>({
    revision: 184,
    products: [
        {
            productId: 101,
            name: '恒定观测',
            listedPriceFen: 3000,
            currency: 'CNY',
            kind: 'month',
            grants: [{ id: 32, num: 300 }],
            couponDiscountFen: 0,
            limit: 0,
            purchased: 2,
            remaining: null,
        },
        {
            productId: 201,
            name: '进阶合约',
            listedPriceFen: 6800,
            currency: 'CNY',
            kind: 'passport',
            grants: [],
            couponDiscountFen: 0,
            limit: 0,
            purchased: 0,
            remaining: null,
        },
        {
            productId: 4171002,
            name: '誓约之戒折扣价',
            listedPriceFen: 2900,
            currency: 'CNY',
            kind: 'ring',
            grants: [{ id: 41710, num: 1 }],
            couponDiscountFen: 2000,
            limit: 0,
            purchased: 0,
            remaining: null,
        },
    ],
    coupon: { available: true, itemId: 41721, expiresAt: 1_796_331_600, count: 1 },
})

watch(
    dark,
    (isDark) => {
        applyThemeFromDark(isDark)
    },
    { immediate: true },
)

const saveProfiles: Record<'archive-osiris' | 'archive-weekend', { label: string; defaultRev: number }> = {
    'archive-osiris': { label: '本地继承存档', defaultRev: 184 },
    'archive-weekend': { label: '周末挑战', defaultRev: 92 },
}

const historyBySave = ref<Record<string, GmHistoryEntry[]>>({
    'archive-osiris': [
        {
            id: 'demo-history-1',
            kind: 'mail',
            title: '春日补给 · 2 项附件',
            createdAt: Date.now() - 18 * 60 * 1000,
            delivery: 'saved',
        },
        {
            id: 'demo-history-2',
            kind: 'message',
            title: '修正者消息 · 薇儿丹蒂',
            createdAt: Date.now() - 29 * 60 * 1000,
            delivery: 'saved',
        },
        {
            id: 'demo-history-3',
            kind: 'mail',
            title: '新手航行指南',
            createdAt: Date.now() - 62 * 60 * 1000,
            delivery: 'saved',
        },
    ],
    'archive-weekend': [
        {
            id: 'weekend-history-1',
            kind: 'message',
            title: '修正者消息 · 霍德尔',
            createdAt: Date.now() - 45 * 60 * 1000,
            delivery: 'saved',
        },
    ],
})

const stateOptions = [
    { value: 'ready', label: '存档就绪' },
    { value: 'offline', label: '离线编辑' },
    { value: 'busy', label: '操作处理中' },
]
const revisionOptions = [
    { value: '184', label: 'Revision 184' },
    { value: 'unknown', label: '修订未知' },
]
const noticeOptions = [
    { value: 'none', label: '无提示' },
    { value: 'success', label: '成功提示' },
    { value: 'error', label: '错误提示' },
]
const resultOptions = [
    { value: 'success', label: '演示成功结果' },
    { value: 'failure', label: '演示失败结果' },
]
const saveScopeOptions = [
    { value: 'archive-osiris', label: '目标存档：本地继承存档' },
    { value: 'archive-weekend', label: '目标存档：周末挑战' },
]

const demoCategories = [
    { category: 'currency', categoryName: '货币' },
    { category: 'material', categoryName: '养成材料' },
    { category: 'gift', categoryName: '礼物' },
]

// Deliberately exceeds the IPC catalog limit to exercise bounded UI rendering.
const items = Array.from({ length: 4096 }, (_, index) => ({
    id: String(20001 + index),
    name: index === 0 ? '相位稳定剂' : index === 1 ? '冷却剂' : '演示物品 ' + (index + 1),
    ...demoCategories[index % demoCategories.length],
}))

const characters = [
    { id: 'char-ver', name: '薇儿丹蒂' },
    { id: 'char-hodur', name: '霍德尔' },
    { id: 'char-skuld', name: '斯库尔德' },
]

const ready = computed(() => previewState.value === 'ready')
const revision = computed(() => {
    if (revisionState.value === 'unknown') {
        return null
    }
    if (activeSaveId.value === 'archive-weekend') {
        return saveProfiles['archive-weekend'].defaultRev
    }
    return Number(revisionState.value)
})
const currentHistory = computed(() => historyBySave.value[activeSaveId.value] ?? [])
const targetSaveName = computed(() => saveProfiles[activeSaveId.value].label)
const error = computed(() => {
    return noticeState.value === 'error' ? '示例错误：本次提交未完成。' : null
})
const success = computed(() => {
    return noticeState.value === 'success' ? '示例操作已完成；当前预览没有写入任何存档。' : null
})

let nextHistoryId = 4

function submitPreview(payload: GmSubmitPayload): void {
    if (busy.value || !ready.value) return

    busy.value = true
    const selectedResult = sendResult.value
    const targetKey = activeSaveId.value

    window.setTimeout(() => {
        if (disposed.value) return

        let title: string
        if (payload.kind === 'mail') {
            const attachmentCount = payload.attachments.length
            title = payload.title + (attachmentCount ? ' · ' + attachmentCount + ' 项附件' : '')
        } else {
            const character = characters.find((option) => option.id === payload.characterId)
            title = '修正者消息 · ' + (character?.name ?? '修正者')
        }

        noticeState.value = selectedResult === 'success' ? 'success' : 'error'
        if (selectedResult === 'success') {
            const list = historyBySave.value[targetKey] ?? []
            historyBySave.value[targetKey] = [
                {
                    id: 'demo-history-' + nextHistoryId,
                    kind: payload.kind,
                    title,
                    createdAt: Date.now(),
                    delivery: 'saved',
                },
                ...list,
            ]
            nextHistoryId += 1
        }
        busy.value = false
    }, 320)
}

function refreshPreview(): void {
    if (busy.value) return
    noticeState.value = 'success'
}

function purchaseOrderPreview(productId: number): void {
    if (orderBusy.value || previewState.value !== 'ready') return
    const product = orderCatalog.value.products.find((entry) => entry.productId === productId)
    if (!product) return

    orderBusy.value = true
    orderError.value = null
    orderSuccess.value = null
    orderClickCount.value += 1
    const previewOrderSuffix = String(orderClickCount.value).padStart(12, '0')
    const receipt: GmOrderReceipt = {
        orderId: `00000000-0000-4000-8000-${previewOrderSuffix}`,
        status: 'fulfilled',
        duplicate: false,
        productId: product.productId,
        listedPriceFen: product.listedPriceFen,
        currency: product.currency,
        discountFen: product.couponDiscountFen ?? 0,
        finalPriceFen: product.listedPriceFen,
        chargedFen: 0,
        actualRecharge: false,
        couponItemId: product.couponDiscountFen ? orderCatalog.value.coupon.itemId : null,
        grants: product.grants.map((grant) => ({ ...grant })),
        revision: orderCatalog.value.revision + 1,
        delivery: 'next-login',
    }
    orderLastReceipt.value = receipt
    orderSuccess.value = `预览订单 ${receipt.orderId} 已完成；此次按钮点击触发 ${orderClickCount.value} 次，无真实扣款。`
    orderCatalog.value = {
        ...orderCatalog.value,
        revision: receipt.revision,
        products: orderCatalog.value.products.map((entry) => entry.productId === productId
            ? { ...entry, purchased: (entry.purchased ?? 0) + 1 }
            : entry),
        coupon: receipt.couponItemId === null
            ? orderCatalog.value.coupon
            : { ...orderCatalog.value.coupon, count: Math.max(0, orderCatalog.value.coupon.count - 1),
                available: orderCatalog.value.coupon.count > 1 },
    }
    orderBusy.value = false
}

onUnmounted(() => {
    disposed.value = true
})
</script>

<template>
    <UApp class="gm-workspace-demo" :theme="dark ? 'dark' : 'light'">
        <header class="gm-workspace-demo__toolbar" aria-label="GM 工作台交互预览控制">
            <div class="gm-workspace-demo__bar">
                <div class="gm-workspace-demo__notice">
                    <AgBadge tone="telemetry" size="sm">组件预览</AgBadge>
                    <span class="gm-workspace-demo__notice-text">合成目录与按存档隔离 · 不连接本地磁盘</span>
                </div>
                <div class="gm-workspace-demo__controls">
                    <AgSelect
                        v-model="previewState"
                        class="gm-workspace-demo__state"
                        label="预览状态"
                        hide-label
                        :options="stateOptions"
                        aria-label="切换预览状态"
                        :disabled="busy"
                    />
                    <AgSelect
                        v-model="activeSaveId"
                        class="gm-workspace-demo__save-scope"
                        label="目标存档"
                        hide-label
                        :options="saveScopeOptions"
                        aria-label="切换模拟存档作用域"
                    />
                    <AgButton
                        class="gm-workspace-demo__theme"
                        :aria-label="dark ? '切换到浅色主题' : '切换到深色主题'"
                        variant="secondary"
                        size="sm"
                        :aria-pressed="dark"
                        @click="dark = !dark"
                    >
                        {{ dark ? '浅色' : '深色' }}
                    </AgButton>
                    <AgButton
                        variant="ghost"
                        size="sm"
                        :aria-expanded="controlsExpanded"
                        aria-controls="gm-demo-more-controls"
                        @click="controlsExpanded = !controlsExpanded"
                    >
                        {{ controlsExpanded ? '收起选项' : '模拟选项' }}
                    </AgButton>
                    <AgButton
                        class="gm-workspace-demo__back"
                        variant="ghost"
                        size="sm"
                        @click="emit('back')"
                    >
                        返回组件参考
                    </AgButton>
                </div>
            </div>

            <div v-if="controlsExpanded" id="gm-demo-more-controls" class="gm-workspace-demo__drawer">
                <AgSelect
                    v-model="revisionState"
                    class="gm-workspace-demo__revision"
                    label="存档修订"
                    hide-label
                    :options="revisionOptions"
                    aria-label="切换存档修订预览"
                />
                <AgSelect
                    v-model="noticeState"
                    class="gm-workspace-demo__feedback"
                    label="反馈提示"
                    hide-label
                    :options="noticeOptions"
                    aria-label="切换反馈提示"
                />
                <AgSelect
                    v-model="sendResult"
                    class="gm-workspace-demo__result"
                    label="发送结果"
                    hide-label
                    :options="resultOptions"
                    aria-label="切换发送结果预览"
                    :disabled="busy"
                />
                <AgButton
                    :variant="reducedMotion ? 'telemetry' : 'ghost'"
                    size="sm"
                    :aria-pressed="reducedMotion"
                    @click="setManualReducedMotion(manualReducedMotion === true ? false : true)"
                >
                    {{ reducedMotion ? '减弱动效：开' : '减弱动效：关' }}
                </AgButton>
            </div>
        </header>

        <AgTabs v-model="previewSection" class="gm-workspace-demo__preview-tabs" :items="previewSections" label="组件预览内容">
            <template #workbench>
                <ApGmWorkspace
                    :ready="ready"
                    :busy="busy || previewState === 'busy'"
                    :revision="revision"
                    :items="items"
                    :characters="characters"
                    :history="currentHistory"
                    :save-key="activeSaveId"
                    :target-save-name="targetSaveName"
                    :error="error"
                    :success="success"
                    @submit="submitPreview"
                    @refresh="refreshPreview"
                />
            </template>
            <template #orders>
                <div class="gm-workspace-demo__order-preview">
                    <p class="gm-workspace-demo__order-count" role="status">预览购买请求：{{ orderClickCount }}</p>
                    <ApGmOrderShop
                        :ready="ready"
                        :can-purchase="ready"
                        :busy="orderBusy || previewState === 'busy'"
                        :can-refresh="ready"
                        :active-save-name="targetSaveName"
                        :catalog="orderCatalog"
                        :pending-operations="[]"
                        :last-receipt="orderLastReceipt"
                        :error="orderError"
                        :success="orderSuccess"
                        @refresh="orderError = null"
                        @purchase="purchaseOrderPreview"
                    />
                </div>
            </template>
        </AgTabs>
    </UApp>
</template>

<style scoped>
.gm-workspace-demo {
    display: flex;
    height: auto;
    min-height: 100dvh;
    flex-direction: column;
    overflow: visible;
    background: var(--ag-bg-canvas);
    color: var(--ag-ink-primary);
}

.gm-workspace-demo__toolbar {
    display: grid;
    min-width: 0;
    gap: 8px;
    padding: 5px 20px;
    border-bottom: 1px dashed var(--ag-border-strong);
    background: var(--ag-bg-recessed);
}

.gm-workspace-demo__bar {
    display: flex;
    flex-wrap: wrap;
    min-width: 0;
    align-items: center;
    justify-content: space-between;
    gap: 6px 12px;
}

.gm-workspace-demo__notice,
.gm-workspace-demo__controls,
.gm-workspace-demo__drawer {
    display: flex;
    min-width: 0;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 8px;
}

.gm-workspace-demo__drawer {
    padding-top: 6px;
    border-top: 1px solid color-mix(in srgb, var(--ag-border) 65%, transparent);
}

.gm-workspace-demo__notice {
    color: var(--ag-ink-muted);
    font-size: 0.74rem;
}

.gm-workspace-demo__state,
.gm-workspace-demo__revision,
.gm-workspace-demo__feedback,
.gm-workspace-demo__result {
    width: 124px;
    min-width: 108px;
}

.gm-workspace-demo__save-scope {
    width: 168px;
    min-width: 140px;
}

.gm-workspace-demo :deep(.ap-gm-workspace) {
    flex: 1 1 auto;
}

.gm-workspace-demo__preview-tabs {
    flex: 1 1 auto;
    min-width: 0;
}

.gm-workspace-demo__order-preview {
    display: grid;
    gap: var(--ag-space-3);
    min-width: 0;
    padding: var(--ag-space-4);
}

.gm-workspace-demo__order-count {
    margin: 0;
    color: var(--ag-ink-muted);
    font-family: var(--ag-font-mono);
    font-size: var(--ag-text-xs);
}

@media (max-width: 960px) {
    .gm-workspace-demo__toolbar {
        padding: 5px 14px;
    }

    .gm-workspace-demo__notice-text {
        display: none;
    }
}

@media (max-width: 640px) {
    .gm-workspace-demo__state,
    .gm-workspace-demo__revision,
    .gm-workspace-demo__feedback,
    .gm-workspace-demo__result,
    .gm-workspace-demo__save-scope {
        flex: 1 1 130px;
    }
}

@media (max-width: 480px) {
    .gm-workspace-demo__toolbar {
        padding: 6px 12px;
    }

    .gm-workspace-demo__state,
    .gm-workspace-demo__revision,
    .gm-workspace-demo__feedback,
    .gm-workspace-demo__result,
    .gm-workspace-demo__save-scope {
        min-width: calc(50% - 4px);
    }
}
</style>

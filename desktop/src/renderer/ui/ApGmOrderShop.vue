<script setup lang="ts">
import { computed, ref } from 'vue'
import type { GmOrderCatalog, GmOrderProduct, GmOrderReceipt } from '../../shared/gm-order-contracts'
import type { GmOrderPendingOperation } from '../api/gm-order-operation'
import ApBadge from './ApBadge.vue'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import AgInput from './AgInput.vue'
import ApNotice from './ApNotice.vue'

interface Props {
    ready: boolean
    canPurchase: boolean
    busy: boolean
    canRefresh: boolean
    activeSaveName: string | null
    catalog: GmOrderCatalog | null
    pendingOperations: GmOrderPendingOperation[]
    lastReceipt: GmOrderReceipt | null
    error?: string | null
    success?: string | null
}

const props = withDefaults(defineProps<Props>(), {
    error: null,
    success: null,
})

const emit = defineEmits<{
    refresh: []
    purchase: [productId: number]
}>()

const search = ref('')
const products = computed(() => {
    const needle = search.value.trim().toLocaleLowerCase()
    return (props.catalog?.products ?? []).filter(product => !needle
        || product.name.toLocaleLowerCase().includes(needle)
        || String(product.productId).includes(needle)
        || product.kind.toLocaleLowerCase().includes(needle))
})
const couponAvailable = computed(() => !!props.catalog?.coupon.available && props.catalog.coupon.count > 0)
const pendingOrderIds = computed(() => Object.fromEntries(props.pendingOperations.map(entry => [String(entry.productId), entry.orderId])))

function formatFen(value: number): string {
    return new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' }).format(value / 100)
}

function formatExpiry(value: number | null): string {
    return value === null ? '无固定到期时间' : new Date(value * 1000).toLocaleString('zh-CN', { hour12: false })
}

function discountFor(product: GmOrderProduct): number {
    return product.couponDiscountFen ?? 0
}

function originalPriceFor(product: GmOrderProduct): number {
    return product.listedPriceFen + discountFor(product)
}

function grantsLabel(grants: GmOrderProduct['grants']): string {
    return grants.length ? grants.map(grant => `ID ${grant.id} × ${grant.num}`).join(' · ') : '目录未列出发放物品'
}

function purchaseLabel(product: GmOrderProduct): string {
    if (pendingOrderIds.value[String(product.productId)]) return props.busy ? '处理中…' : '重试 / 核对订单'
    if (product.remaining === 0) return '已达限购'
    if (discountFor(product) > 0 && !couponAvailable.value) return '需要优惠券'
    return props.busy ? '处理中…' : '立即购买'
}

function productLimitLabel(product: GmOrderProduct): string | null {
    if (product.limit === 0 || product.remaining === null) return '不限购'
    if (product.remaining !== undefined) {
        const purchased = product.purchased ?? 0
        const limit = product.limit ?? purchased + product.remaining
        return `已购 ${purchased} · 剩余 ${product.remaining} / ${limit}`
    }
    if (product.limit !== undefined) return `累计限购 ${product.limit} 件`
    return null
}

function receiptDelivery(receipt: GmOrderReceipt): string {
    return receipt.delivery === 'online' ? '已在线发放' : '已入账，下次登录可见'
}

function purchase(productId: number): void {
    if (!props.canPurchase || props.busy || !props.catalog) return
    const product = props.catalog.products.find(entry => entry.productId === productId)
    const hasPending = !!pendingOrderIds.value[String(productId)]
    if (!hasPending && (!product || product.remaining === 0
        || (discountFor(product) > 0 && !couponAvailable.value))) return
    emit('purchase', productId)
}
</script>

<template>
    <div class="ap-gm-orders" aria-label="离线商品商城">
        <ApCard index="ORDER" title="离线商品" description="购买会立即写入当前存档，不会进行真实充值或扣款。" surface="elevated">
            <template #header-actions>
                <ApButton
                    variant="secondary"
                    size="sm"
                    :disabled="!props.canRefresh || props.busy"
                    :busy="props.busy"
                    @click="emit('refresh')"
                >
                    刷新目录
                </ApButton>
            </template>

            <div class="ap-gm-orders__content">
                <ApNotice v-if="props.error" tone="warning" title="购买未完成">
                    {{ props.error }}
                </ApNotice>
                <ApNotice v-if="props.success" tone="success" title="订单结果">
                    {{ props.success }}
                </ApNotice>

                <p class="ap-gm-orders__save-name">当前存档：<strong>{{ props.activeSaveName ?? '尚未选择' }}</strong></p>

                <aside v-if="props.catalog" class="ap-gm-orders__coupon" aria-label="优惠券状态">
                    <div>
                        <span class="ag-mono">券 ID {{ props.catalog.coupon.itemId }}</span>
                        <strong>{{ couponAvailable ? `可用 × ${props.catalog.coupon.count}` : '当前不可用' }}</strong>
                    </div>
                    <p>到期：{{ formatExpiry(props.catalog.coupon.expiresAt) }} · 商品优惠由服务端自动核算</p>
                </aside>

                <ApCard v-if="props.lastReceipt" class="ap-gm-orders__receipt" index="LAST" title="最近订单" padding="sm" surface="recessed" :reticles="false">
                    <dl class="ap-gm-orders__receipt-grid">
                        <div><dt>订单号</dt><dd class="ag-mono">{{ props.lastReceipt.orderId }}</dd></div>
                        <div><dt>商品</dt><dd>ID {{ props.lastReceipt.productId }}</dd></div>
                        <div><dt>参考原价</dt><dd>{{ formatFen(props.lastReceipt.listedPriceFen + props.lastReceipt.discountFen) }}</dd></div>
                        <div><dt>当前目录价</dt><dd>{{ formatFen(props.lastReceipt.listedPriceFen) }}</dd></div>
                        <div><dt>优惠差额</dt><dd>{{ formatFen(props.lastReceipt.discountFen) }}<span v-if="props.lastReceipt.discountFen"> · 已计入目录价</span></dd></div>
                        <div><dt>实际扣款</dt><dd>{{ formatFen(props.lastReceipt.chargedFen) }}</dd></div>
                        <div><dt>发放状态</dt><dd>{{ receiptDelivery(props.lastReceipt) }}<span v-if="props.lastReceipt.duplicate"> · 幂等重试已确认</span></dd></div>
                        <div class="ap-gm-orders__receipt-grants"><dt>发放物品</dt><dd>{{ grantsLabel(props.lastReceipt.grants) }}</dd></div>
                    </dl>
                </ApCard>

                <ApCard v-if="props.pendingOperations.length" index="RETRY" title="待确认订单" padding="sm" surface="recessed" :reticles="false">
                    <div class="ap-gm-orders__pending-list">
                        <div v-for="pending in props.pendingOperations" :key="pending.orderId" class="ap-gm-orders__pending-row">
                            <div>
                                <strong>商品 ID {{ pending.productId }}</strong>
                                <span class="ag-mono">操作 ID {{ pending.orderId }}</span>
                                <small>重试会沿用原操作编号和商品 ID。</small>
                            </div>
                            <ApButton
                                variant="secondary"
                                size="sm"
                                :disabled="!props.canPurchase || props.busy"
                                :busy="props.busy"
                                @click="purchase(pending.productId)"
                            >
                                重试 / 核对
                            </ApButton>
                        </div>
                    </div>
                </ApCard>

                <section v-if="!props.ready" class="ap-gm-orders__empty" role="status">
                    <strong>本地存档尚未就绪</strong>
                    <span>服务就绪后刷新商品目录即可购买。</span>
                </section>
                <section v-else-if="!props.catalog" class="ap-gm-orders__empty" role="status">
                    <strong>尚未加载商品目录</strong>
                    <span>目录由当前本地服务提供；刷新后可查看商品和价格。</span>
                </section>
                <section v-else-if="!props.catalog.products.length" class="ap-gm-orders__empty" role="status">
                    <strong>当前没有可购买商品</strong>
                    <span>商品目录版本 {{ props.catalog.revision }}</span>
                </section>
                <div v-else class="ap-gm-orders__listing">
                    <div class="ap-gm-orders__toolbar">
                        <AgInput v-model="search" label="搜索商品" placeholder="输入名称、商品 ID 或分类" />
                        <span class="ag-mono">匹配 {{ products.length }} / {{ props.catalog.products.length }} 项</span>
                    </div>
                    <p v-if="!products.length" class="ap-gm-orders__no-matches" role="status">没有匹配商品，请修改搜索词。</p>
                    <div v-else class="ap-gm-orders__products" aria-label="可购买商品">
                    <article v-for="product in products" :key="product.productId" class="ap-gm-orders__product">
                        <div class="ap-gm-orders__product-info">
                            <div class="ap-gm-orders__product-title">
                                <h3>{{ product.name }}</h3>
                                <ApBadge>{{ product.kind }}</ApBadge>
                            </div>
                            <p class="ag-mono">商品 ID {{ product.productId }} · 发放：{{ grantsLabel(product.grants) }}</p>
                            <p v-if="productLimitLabel(product)" class="ap-gm-orders__limit">
                                {{ productLimitLabel(product) }}
                            </p>
                        </div>
                        <div class="ap-gm-orders__purchase">
                            <span class="ap-gm-orders__price-label">{{ discountFor(product) ? '参考原价' : '目录价' }}</span>
                            <del v-if="discountFor(product)" class="ap-gm-orders__reference-price">{{ formatFen(originalPriceFor(product)) }}</del>
                            <strong>{{ formatFen(product.listedPriceFen) }}</strong>
                            <span v-if="discountFor(product)" class="ap-gm-orders__discount">
                                优惠差额 {{ formatFen(discountFor(product)) }} · 已计入目录价
                            </span>
                            <span v-if="discountFor(product) && !couponAvailable" class="ap-gm-orders__discount ap-gm-orders__discount--warning">
                                需要持有可用优惠券才能购买
                            </span>
                            <span v-else-if="!discountFor(product)" class="ap-gm-orders__discount">当前无商品优惠</span>
                            <ApButton
                                :disabled="!props.canPurchase || props.busy || product.remaining === 0
                                    || (discountFor(product) > 0 && !couponAvailable && !pendingOrderIds[String(product.productId)])"
                                :busy="props.busy && !!pendingOrderIds[String(product.productId)]"
                                @click="purchase(product.productId)"
                            >
                                {{ purchaseLabel(product) }}
                            </ApButton>
                        </div>
                    </article>
                    </div>
                </div>
            </div>
        </ApCard>
    </div>
</template>

<style scoped>
.ap-gm-orders {
    min-width: 0;
}

.ap-gm-orders__content {
    display: grid;
    gap: var(--ag-space-4);
}

.ap-gm-orders__save-name {
    margin: 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-orders__save-name strong {
    color: var(--ag-ink-primary);
}

.ap-gm-orders__coupon {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-orders__coupon div {
    display: grid;
    gap: 4px;
}

.ap-gm-orders__coupon strong {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
}

.ap-gm-orders__coupon p {
    margin: 0;
    text-align: right;
}

.ap-gm-orders__receipt-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr));
    gap: 10px 16px;
    margin: 0;
}

.ap-gm-orders__receipt-grid div {
    min-width: 0;
}

.ap-gm-orders__receipt-grid dt {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-orders__receipt-grid dd {
    margin: 3px 0 0;
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
    overflow-wrap: anywhere;
}

.ap-gm-orders__receipt-grants {
    grid-column: 1 / -1;
}

.ap-gm-orders__products {
    display: grid;
    gap: 10px;
}

.ap-gm-orders__listing {
    display: grid;
    gap: 12px;
}

.ap-gm-orders__toolbar {
    display: grid;
    grid-template-columns: minmax(220px, 1fr) auto;
    align-items: end;
    gap: 12px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-orders__product {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 18px;
    padding: 14px 16px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
}

.ap-gm-orders__product-info {
    min-width: 0;
}

.ap-gm-orders__product-title {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.ap-gm-orders__product-title h3 {
    margin: 0;
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-h3);
    overflow-wrap: anywhere;
}

.ap-gm-orders__product-info p {
    margin: 6px 0 0;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    line-height: 1.5;
    overflow-wrap: anywhere;
}

.ap-gm-orders__pending-list {
    display: grid;
    gap: 8px;
}

.ap-gm-orders__pending-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 12px;
    border-radius: var(--ag-radius-sm);
    background: var(--ag-bg-surface);
}

.ap-gm-orders__pending-row div {
    display: grid;
    gap: 3px;
    min-width: 0;
}

.ap-gm-orders__pending-row strong {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
}

.ap-gm-orders__pending-row span,
.ap-gm-orders__pending-row small {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    overflow-wrap: anywhere;
}

.ap-gm-orders__purchase {
    display: grid;
    justify-items: end;
    gap: 4px;
}

.ap-gm-orders__price-label,
.ap-gm-orders__discount {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-orders__purchase strong {
    color: var(--ag-ink-primary);
    font-family: var(--ag-font-display);
    font-size: var(--ag-text-h2);
}

.ap-gm-orders__reference-price {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

.ap-gm-orders__discount--warning {
    color: var(--ag-warning);
}

.ap-gm-orders__no-matches {
    margin: 0;
    padding: 16px;
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-sm);
}

.ap-gm-orders__purchase :deep(.ap-button) {
    margin-top: 6px;
}

.ap-gm-orders__empty {
    display: grid;
    justify-items: center;
    gap: 6px;
    padding: 28px 16px;
    border: 1px dashed var(--ag-border-strong);
    border-radius: var(--ag-radius-md);
    color: var(--ag-ink-muted);
    text-align: center;
}

.ap-gm-orders__empty strong {
    color: var(--ag-ink-primary);
    font-size: var(--ag-text-sm);
}

.ap-gm-orders__empty span {
    font-size: var(--ag-text-xs);
}

@media (max-width: 680px) {
    .ap-gm-orders__coupon {
        align-items: flex-start;
        flex-direction: column;
    }

    .ap-gm-orders__coupon p {
        text-align: left;
    }

    .ap-gm-orders__product {
        grid-template-columns: minmax(0, 1fr);
        align-items: stretch;
    }

    .ap-gm-orders__toolbar {
        grid-template-columns: minmax(0, 1fr);
    }

    .ap-gm-orders__purchase {
        justify-items: start;
    }
}
</style>

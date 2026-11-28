export interface GmOrderGrant {
    id: number;
    num: number;
}

export interface GmOrderProduct {
    productId: number;
    name: string;
    listedPriceFen: number;
    currency: 'CNY';
    kind: string;
    grants: GmOrderGrant[];
    couponDiscountFen?: number;
    limit?: number;
    purchased?: number;
    remaining?: number | null;
}

export interface GmOrderCoupon {
    available: boolean;
    itemId: number;
    expiresAt: number | null;
    count: number;
}

export interface GmOrderCatalog {
    revision: number;
    products: GmOrderProduct[];
    coupon: GmOrderCoupon;
}

export interface GmOrderCatalogRequest {
    operation: 'catalog';
}

export interface GmOrderPurchaseRequest {
    operation: 'purchase';
    orderId: string;
    productId: number;
    expectedRevision?: number;
}

export type GmOrderRequest = GmOrderCatalogRequest | GmOrderPurchaseRequest;

export type GmOrderControlPayload = { action: 'order' } & GmOrderRequest;

export interface GmOrderReceipt {
    orderId: string;
    status: 'fulfilled';
    duplicate: boolean;
    productId: number;
    listedPriceFen: number;
    currency: 'CNY';
    discountFen: number;
    finalPriceFen: number;
    chargedFen: 0;
    actualRecharge: false;
    couponItemId: number | null;
    grants: GmOrderGrant[];
    revision: number;
    delivery: 'online' | 'next-login';
}

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const CONTROL_CHARACTERS = /[\u0000-\u001f\u007f-\u009f]/u;
const ORDER_ERROR_CODE = /^order-[a-z0-9-]{1,58}$/;
const MAX_PRODUCTS = 4096;
const MAX_GRANTS = 64;

function exact(value: Record<string, unknown>, keys: string[]): boolean {
    const actual = Object.keys(value);
    return actual.length === keys.length && actual.every(key => keys.includes(key));
}

function isNonNegativeSafeInteger(value: unknown): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

function isPositiveSafeInteger(value: unknown): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

function isBoundedText(value: unknown, maximum: number): value is string {
    return typeof value === 'string' && value.trim().length > 0
        && [...value].length <= maximum && !CONTROL_CHARACTERS.test(value);
}

function isOrderId(value: unknown): value is string {
    return typeof value === 'string' && UUID_V4.test(value);
}

function isGrant(value: unknown): value is GmOrderGrant {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const grant = value as Record<string, unknown>;
    return exact(grant, ['id', 'num']) && isPositiveSafeInteger(grant.id)
        && isPositiveSafeInteger(grant.num);
}

function isGrantList(value: unknown): value is GmOrderGrant[] {
    return Array.isArray(value) && value.length <= MAX_GRANTS && value.every(isGrant);
}

function isProduct(value: unknown): value is GmOrderProduct {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const product = value as Record<string, unknown>;
    const required = ['productId', 'name', 'listedPriceFen', 'currency', 'kind', 'grants'];
    const optional = ['couponDiscountFen', 'limit', 'purchased', 'remaining'];
    if (!required.every(key => Object.hasOwn(product, key))
        || Object.keys(product).some(key => !required.includes(key) && !optional.includes(key))
        || !isPositiveSafeInteger(product.productId) || !isBoundedText(product.name, 200)
        || !isPositiveSafeInteger(product.listedPriceFen) || product.currency !== 'CNY'
        || !isBoundedText(product.kind, 80) || !isGrantList(product.grants)) {
        return false;
    }
    if (Object.hasOwn(product, 'couponDiscountFen')
        && (!isNonNegativeSafeInteger(product.couponDiscountFen)
            || product.couponDiscountFen > product.listedPriceFen)) {
        return false;
    }
    if (Object.hasOwn(product, 'limit') && !isNonNegativeSafeInteger(product.limit)) return false;
    if (Object.hasOwn(product, 'purchased') && !isNonNegativeSafeInteger(product.purchased)) return false;
    if (Object.hasOwn(product, 'remaining') && product.remaining !== null
        && !isNonNegativeSafeInteger(product.remaining)) return false;
    return true;
}

export function isGmOrderRequest(value: unknown): value is GmOrderRequest {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const request = value as Record<string, unknown>;
    if (request.operation === 'catalog') return exact(request, ['operation']);
    if (request.operation !== 'purchase') return false;
    const keys = Object.keys(request);
    return (keys.length === 3 || keys.length === 4)
        && keys.every(key => ['operation', 'orderId', 'productId', 'expectedRevision'].includes(key))
        && isOrderId(request.orderId) && isPositiveSafeInteger(request.productId)
        && (!Object.hasOwn(request, 'expectedRevision') || isNonNegativeSafeInteger(request.expectedRevision));
}

export function normalizeGmOrderRequest(value: unknown): GmOrderRequest {
    if (!isGmOrderRequest(value)) {
        throw { code: 'order-invalid-request', detail: '离线订单内容格式无效，请刷新商城后重试。' };
    }
    if (value.operation === 'catalog') return { operation: 'catalog' };
    return Object.hasOwn(value, 'expectedRevision')
        ? { operation: 'purchase', orderId: value.orderId, productId: value.productId, expectedRevision: value.expectedRevision }
        : { operation: 'purchase', orderId: value.orderId, productId: value.productId };
}

export function isGmOrderControlPayload(value: unknown): value is GmOrderControlPayload {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const payload = value as Record<string, unknown>;
    if (payload.action !== 'order') return false;
    const { action: _action, ...request } = payload;
    return isGmOrderRequest(request);
}

export function isGmOrderCatalog(value: unknown): value is GmOrderCatalog {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const catalog = value as Record<string, unknown>;
    if (!exact(catalog, ['revision', 'products', 'coupon'])
        || !isNonNegativeSafeInteger(catalog.revision)
        || !Array.isArray(catalog.products) || catalog.products.length > MAX_PRODUCTS
        || !catalog.products.every(isProduct)) {
        return false;
    }
    const products = catalog.products as GmOrderProduct[];
    if (new Set(products.map(product => product.productId)).size !== products.length) return false;
    const coupon = catalog.coupon;
    if (!coupon || typeof coupon !== 'object' || Array.isArray(coupon)) return false;
    const couponRecord = coupon as Record<string, unknown>;
    return exact(couponRecord, ['available', 'itemId', 'expiresAt', 'count'])
        && typeof couponRecord.available === 'boolean'
        && isPositiveSafeInteger(couponRecord.itemId)
        && (couponRecord.expiresAt === null || isNonNegativeSafeInteger(couponRecord.expiresAt))
        && isNonNegativeSafeInteger(couponRecord.count);
}

export function isGmOrderReceipt(
    value: unknown,
    expectedOrderId?: string,
    expectedProductId?: number,
): value is GmOrderReceipt {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const receipt = value as Record<string, unknown>;
    return exact(receipt, [
        'orderId', 'status', 'duplicate', 'productId', 'listedPriceFen', 'currency', 'discountFen',
        'finalPriceFen', 'chargedFen', 'actualRecharge', 'couponItemId', 'grants', 'revision', 'delivery',
    ]) && isOrderId(receipt.orderId)
        && (expectedOrderId === undefined || receipt.orderId === expectedOrderId)
        && receipt.status === 'fulfilled' && typeof receipt.duplicate === 'boolean'
        && isPositiveSafeInteger(receipt.productId)
        && (expectedProductId === undefined || receipt.productId === expectedProductId)
        && isPositiveSafeInteger(receipt.listedPriceFen) && receipt.currency === 'CNY'
        && isNonNegativeSafeInteger(receipt.discountFen)
        // Discounted SKUs already carry their reduced listed price; discountFen is the reference-price delta.
        && receipt.finalPriceFen === receipt.listedPriceFen
        && receipt.chargedFen === 0 && receipt.actualRecharge === false
        && (receipt.couponItemId === null || receipt.couponItemId === 41721 || receipt.couponItemId === 41720)
        && (receipt.discountFen === 0 ? receipt.couponItemId === null : receipt.couponItemId !== null)
        && isGrantList(receipt.grants) && isNonNegativeSafeInteger(receipt.revision)
        && (receipt.delivery === 'online' || receipt.delivery === 'next-login');
}

export function cloneGmOrderCatalog(value: GmOrderCatalog): GmOrderCatalog {
    return {
        revision: value.revision,
        products: value.products.map(product => ({ ...product, grants: product.grants.map(grant => ({ ...grant })) })),
        coupon: { ...value.coupon },
    };
}

export function cloneGmOrderReceipt(value: GmOrderReceipt): GmOrderReceipt {
    return { ...value, grants: value.grants.map(grant => ({ ...grant })) };
}

export function isGmOrderErrorCode(value: unknown): value is string {
    return typeof value === 'string' && ORDER_ERROR_CODE.test(value);
}

export function gmOrderErrorDetail(code: string): string {
    const messages: Record<string, string> = {
        'order-invalid-request': '离线订单内容格式无效，请刷新商城后重试。',
        'order-idempotency-conflict': '订单编号已关联其他内容，订单结果需要重新核对。',
        'order-revision-conflict': '商品目录或存档内容已更新，请刷新后再次购买。',
        'order-product-unsupported': '该商品当前不可购买，请刷新商品目录。',
        'order-coupon-unavailable': '优惠券状态已变化，请刷新目录后再次购买。',
        'order-limit-reached': '该商品已达到当前存档的累计购买上限。',
        'order-not-ready': '本地存档尚未就绪，请稍后重试。',
        'order-projection-invalid': '商品或存档数据暂不可用，请刷新目录后重试。',
        'order-commit-failed': '订单结果尚未确认，操作编号已保留；请稍后重试。',
        'order-catalog-required': '请先刷新商品目录，再提交订单。',
        'order-storage-unavailable': '无法安全保存订单编号，本次购买未提交。',
    };
    return messages[code] ?? '离线购买暂不可用，请刷新商品目录后重试。';
}

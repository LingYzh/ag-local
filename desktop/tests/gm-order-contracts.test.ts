import { describe, expect, it } from 'vitest';
import {
    gmOrderErrorDetail,
    isGmOrderCatalog,
    isGmOrderControlPayload,
    isGmOrderErrorCode,
    isGmOrderReceipt,
    isGmOrderRequest,
    normalizeGmOrderRequest,
    type GmOrderCatalog,
    type GmOrderReceipt,
} from '../src/shared/gm-order-contracts';

const orderId = 'f3a3b775-6878-44be-b4a9-1324a0bcb752';

function validCatalog(): GmOrderCatalog {
    return {
        revision: 92,
        products: [{
            productId: 4171002,
            name: '誓约之戒',
            listedPriceFen: 2900,
            currency: 'CNY',
            kind: 'item',
            grants: [{ id: 41710, num: 1 }],
            couponDiscountFen: 2000,
            limit: 1,
            purchased: 0,
            remaining: 1,
        }],
        coupon: { available: true, itemId: 41721, expiresAt: 1_796_331_600, count: 1 },
    };
}

function validReceipt(): GmOrderReceipt {
    return {
        orderId,
        status: 'fulfilled',
        duplicate: false,
        productId: 4171002,
        listedPriceFen: 2900,
        currency: 'CNY',
        discountFen: 2000,
        finalPriceFen: 2900,
        chargedFen: 0,
        actualRecharge: false,
        couponItemId: 41721,
        grants: [{ id: 41710, num: 1 }],
        revision: 93,
        delivery: 'online',
    };
}

describe('GM offline order contracts', () => {
    it('normalizes only the catalog and one-item purchase actions', () => {
        expect(isGmOrderRequest({ operation: 'catalog' })).toBe(true);
        expect(() => normalizeGmOrderRequest({ operation: 'catalog', unexpected: true })).toThrow();
        const request = { operation: 'purchase', orderId, productId: 4171002, expectedRevision: 92 };
        expect(isGmOrderRequest(request)).toBe(true);
        expect(normalizeGmOrderRequest(request)).toEqual(request);
        expect(isGmOrderControlPayload({ action: 'order', ...request })).toBe(true);
        expect(isGmOrderControlPayload({ action: 'send', ...request })).toBe(false);
        expect(isGmOrderRequest({ ...request, quantity: 2 })).toBe(false);
        expect(isGmOrderRequest({ ...request, orderId: 'not-a-uuid' })).toBe(false);
        expect(isGmOrderRequest({ ...request, expectedRevision: -1 })).toBe(false);
    });

    it('accepts bounded CNY catalog products, coupon state and purchase limits', () => {
        const catalog = validCatalog();
        expect(isGmOrderCatalog(catalog)).toBe(true);
        expect(isGmOrderCatalog({ ...catalog, products: [{ ...catalog.products[0], extra: true }] })).toBe(false);
        expect(isGmOrderCatalog({ ...catalog, products: [{ ...catalog.products[0], currency: 'USD' }] })).toBe(false);
        expect(isGmOrderCatalog({ ...catalog, products: [{ ...catalog.products[0], remaining: -1 }] })).toBe(false);
        expect(isGmOrderCatalog({ ...catalog, products: [{ ...catalog.products[0], remaining: null, limit: 0 }] })).toBe(true);
        expect(isGmOrderCatalog({ ...catalog, products: [catalog.products[0], catalog.products[0]] })).toBe(false);
        expect(isGmOrderCatalog({ ...catalog, coupon: { ...catalog.coupon, itemId: 0 } })).toBe(false);
    });

    it('checks receipt identity, final price and offline settlement fields', () => {
        const receipt = validReceipt();
        expect(isGmOrderReceipt(receipt, orderId, 4171002)).toBe(true);
        expect(isGmOrderReceipt(receipt, orderId, 4171001)).toBe(false);
        expect(isGmOrderReceipt({ ...receipt, chargedFen: 1 })).toBe(false);
        expect(isGmOrderReceipt({ ...receipt, finalPriceFen: 0 })).toBe(false);
        expect(isGmOrderReceipt({ ...receipt, unexpected: true })).toBe(false);
    });

    it('accepts order business codes and maps known failures to fixed localized text', () => {
        expect(isGmOrderErrorCode('order-limit-reached')).toBe(true);
        expect(isGmOrderErrorCode('order-unknown-internal')).toBe(true);
        expect(isGmOrderErrorCode('order-' + 'x'.repeat(59))).toBe(false);
        expect(gmOrderErrorDetail('order-limit-reached')).toContain('累计购买上限');
        expect(gmOrderErrorDetail('order-secret')).toBe('离线购买暂不可用，请刷新商品目录后重试。');
    });
});

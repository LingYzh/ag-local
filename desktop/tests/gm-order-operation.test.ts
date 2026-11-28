import { describe, expect, it } from 'vitest';
import { GmOrderOperationStore } from '../src/renderer/api/gm-order-operation';
import type { GmOrderReceipt } from '../src/shared/gm-order-contracts';

const ids = [
    'f3a3b775-6878-44be-b4a9-1324a0bcb752',
    'a25b794d-2a45-4291-9dc1-72d4f8240f31',
];

class MemoryStorage {
    readonly values = new Map<string, string>();
    failWrites = false;

    getItem(key: string): string | null {
        return this.values.get(key) ?? null;
    }

    setItem(key: string, value: string): void {
        if (this.failWrites) throw new Error('storage write failed');
        this.values.set(key, value);
    }
}

function receipt(orderId: string, productId = 4171002): GmOrderReceipt {
    return {
        orderId,
        status: 'fulfilled',
        duplicate: false,
        productId,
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

describe('GM offline order operation storage', () => {
    it('persists the exact retry payload per save and keeps the same operation ID after reload', () => {
        const storage = new MemoryStorage();
        const store = new GmOrderOperationStore('save-A', storage, () => ids[0]!);
        const first = store.prepare(4171002, 92);
        expect(first).toEqual({ orderId: ids[0], productId: 4171002, expectedRevision: 92 });

        const restarted = new GmOrderOperationStore('save-A', storage, () => ids[1]!);
        expect(restarted.prepare(4171002, 99)).toEqual(first);
        const otherSave = new GmOrderOperationStore('save-B', storage, () => ids[1]!);
        expect(otherSave.prepare(4171002, 99)).toEqual({ orderId: ids[1], productId: 4171002, expectedRevision: 99 });
    });

    it('persists the receipt, retires the pending ID, and creates a new ID for a deliberate later purchase', () => {
        const storage = new MemoryStorage();
        const store = new GmOrderOperationStore('save-A', storage, () => ids[0]!);
        const pending = store.prepare(4171002, 92);
        expect(store.confirm(receipt(pending.orderId))).toBe(true);

        const restarted = new GmOrderOperationStore('save-A', storage, () => ids[1]!);
        expect(restarted.snapshot().pending).toEqual([]);
        expect(restarted.snapshot().lastReceipt).toMatchObject({ orderId: ids[0], finalPriceFen: 2900 });
        expect(restarted.prepare(4171002, 93).orderId).toBe(ids[1]);
    });

    it('keeps the pending ID if persisting a received result fails, so a retry cannot mint a new order', () => {
        const storage = new MemoryStorage();
        const store = new GmOrderOperationStore('save-A', storage, () => ids[0]!);
        const pending = store.prepare(4171002, 92);
        storage.failWrites = true;

        expect(store.confirm(receipt(pending.orderId))).toBe(false);
        expect(store.pendingFor(4171002)).toEqual(pending);
        expect(store.prepare(4171002, 93)).toEqual(pending);
    });

    it('refuses to issue an order when saved operation state is corrupt', () => {
        const storage = new MemoryStorage();
        storage.setItem('ap.gm.orders.v1:save-A', '{invalid');
        const store = new GmOrderOperationStore('save-A', storage, () => ids[0]!);

        expect(store.isUsable).toBe(false);
        expect(() => store.prepare(4171002, 92)).toThrow();
    });
});

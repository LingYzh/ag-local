import {
    isGmOrderReceipt,
    type GmOrderReceipt,
} from '../../shared/gm-order-contracts';

export interface GmOrderPendingOperation {
    orderId: string;
    productId: number;
    expectedRevision: number;
}

export interface GmOrderStoredState {
    version: 1;
    saveKey: string;
    pending: GmOrderPendingOperation[];
    lastReceipt: GmOrderReceipt | null;
}

type OrderStorage = Pick<Storage, 'getItem' | 'setItem'>;

const STORE_PREFIX = 'ap.gm.orders.v1:';
const ORDER_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const MAX_PENDING = 64;

function exact(value: Record<string, unknown>, keys: string[]): boolean {
    const actual = Object.keys(value);
    return actual.length === keys.length && actual.every(key => keys.includes(key));
}

function isRevision(value: unknown): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

function isPendingOperation(value: unknown): value is GmOrderPendingOperation {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const pending = value as Record<string, unknown>;
    return exact(pending, ['orderId', 'productId', 'expectedRevision'])
        && typeof pending.orderId === 'string' && ORDER_ID.test(pending.orderId)
        && typeof pending.productId === 'number' && Number.isSafeInteger(pending.productId) && pending.productId > 0
        && isRevision(pending.expectedRevision);
}

function isStoredState(value: unknown, saveKey: string): value is GmOrderStoredState {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const state = value as Record<string, unknown>;
    if (!exact(state, ['version', 'saveKey', 'pending', 'lastReceipt'])
        || state.version !== 1 || state.saveKey !== saveKey
        || !Array.isArray(state.pending) || state.pending.length > MAX_PENDING
        || !state.pending.every(isPendingOperation)
        || (state.lastReceipt !== null && !isGmOrderReceipt(state.lastReceipt))) {
        return false;
    }
    const pending = state.pending as GmOrderPendingOperation[];
    return new Set(pending.map(entry => entry.productId)).size === pending.length
        && new Set(pending.map(entry => entry.orderId)).size === pending.length;
}

function cloneReceipt(value: GmOrderReceipt | null): GmOrderReceipt | null {
    return value ? { ...value, grants: value.grants.map(grant => ({ ...grant })) } : null;
}

function cloneState(value: GmOrderStoredState): GmOrderStoredState {
    return {
        version: 1,
        saveKey: value.saveKey,
        pending: value.pending.map(entry => ({ ...entry })),
        lastReceipt: cloneReceipt(value.lastReceipt),
    };
}

export class GmOrderOperationStore {
    private state: GmOrderStoredState;
    private valid = true;

    constructor(
        private readonly saveKey: string,
        private readonly storage: OrderStorage,
        private readonly createOrderId: () => string,
    ) {
        this.state = { version: 1, saveKey, pending: [], lastReceipt: null };
        try {
            const raw = this.storage.getItem(this.storageKey());
            if (raw === null) return;
            const parsed: unknown = JSON.parse(raw);
            if (!isStoredState(parsed, saveKey)) {
                this.valid = false;
                return;
            }
            this.state = cloneState(parsed);
        } catch {
            this.valid = false;
        }
    }

    get isUsable(): boolean {
        return this.valid;
    }

    snapshot(): GmOrderStoredState {
        return cloneState(this.state);
    }

    pendingFor(productId: number): GmOrderPendingOperation | null {
        const pending = this.state.pending.find(entry => entry.productId === productId);
        return pending ? { ...pending } : null;
    }

    prepare(productId: number, expectedRevision: number): GmOrderPendingOperation {
        if (!this.valid || !Number.isSafeInteger(productId) || productId <= 0 || !isRevision(expectedRevision)) {
            throw { code: 'order-storage-unavailable' };
        }
        const existing = this.pendingFor(productId);
        if (existing) return existing;
        if (this.state.pending.length >= MAX_PENDING) throw { code: 'order-storage-unavailable' };
        const orderId = this.createOrderId();
        if (!ORDER_ID.test(orderId)) throw { code: 'order-storage-unavailable' };
        const pending = { orderId, productId, expectedRevision };
        const next = {
            ...this.state,
            pending: [...this.state.pending, pending],
        };
        this.persistBeforeRequest(next);
        return { ...pending };
    }

    confirm(receipt: GmOrderReceipt): boolean {
        if (!isGmOrderReceipt(receipt)) return false;
        const pending = this.state.pending.find(entry => entry.orderId === receipt.orderId
            && entry.productId === receipt.productId);
        if (!pending) return false;
        const next = {
            ...this.state,
            pending: this.state.pending.filter(entry => entry.orderId !== receipt.orderId),
            lastReceipt: cloneReceipt(receipt),
        };
        if (!this.persist(next)) return false;
        this.state = next;
        return true;
    }

    discardKnownFailure(orderId: string): boolean {
        const pending = this.state.pending.find(entry => entry.orderId === orderId);
        if (!pending) return false;
        const next = {
            ...this.state,
            pending: this.state.pending.filter(entry => entry.orderId !== orderId),
        };
        if (!this.persist(next)) return false;
        this.state = next;
        return true;
    }

    private storageKey(): string {
        return `${STORE_PREFIX}${encodeURIComponent(this.saveKey)}`;
    }

    private persistBeforeRequest(next: GmOrderStoredState): void {
        try {
            this.storage.setItem(this.storageKey(), JSON.stringify(next));
            this.state = next;
        } catch {
            throw { code: 'order-storage-unavailable' };
        }
    }

    private persist(next: GmOrderStoredState): boolean {
        try {
            this.storage.setItem(this.storageKey(), JSON.stringify(next));
            return true;
        } catch {
            return false;
        }
    }
}

import type { GmOrderControlPayload } from './gm-order-contracts';

export type GmKind = 'mail' | 'message';

export interface GmItem {
    id: number;
    name: string;
    category: string;
    category_name: string;
}

export interface GmCharacter {
    id: number;
    name: string;
}

export interface GmHistoryRecord {
    id: number;
    kind: GmKind;
    title: string;
    createdAt: number;
    delivery: 'saved';
}

export interface GmView {
    revision: number;
    items: GmItem[];
    characters: GmCharacter[];
    history: GmHistoryRecord[];
}

export interface GmMailAttachment {
    id: number;
    num: number;
}

export interface GmMailPayload {
    kind: 'mail';
    title: string;
    sender: string;
    body: string;
    expiryDays: number;
    attachments: GmMailAttachment[];
}

export interface GmMessagePayload {
    kind: 'message';
    characterId: number;
    body: string;
}

export type GmSendPayload = GmMailPayload | GmMessagePayload;

export interface GmSendRequest {
    expectedRevision: number;
    operationId: string;
    payload: GmSendPayload;
}

export interface GmReceipt {
    operationId: string;
    id: number;
    kind: GmKind;
    revision: number;
    duplicate: boolean;
    delivery: 'online' | 'next-login';
}

export type GmControlPayload =
    | { action: 'view' }
    | ({ action: 'send' } & GmSendRequest)
    | GmOrderControlPayload;

const GM_UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const GM_ERROR_CODE = /^gm-[a-z0-9-]{1,60}$/;
const CONTROL_CHARACTERS = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F-\u009F]/u;
export const GM_VIEW_MAX_BYTES = 480 * 1024;

export function isPositiveSafeInteger(value: unknown): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function isRevision(value: unknown): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

export function isGmOperationId(value: unknown): value is string {
    return typeof value === 'string' && GM_UUID_V4.test(value);
}

function exact(value: Record<string, unknown>, keys: string[]): boolean {
    return Object.keys(value).length === keys.length && Object.keys(value).every(key => keys.includes(key));
}

function isText(value: unknown, maxCharacters: number, requireContent = true, maxBytes = Number.MAX_SAFE_INTEGER): value is string {
    if (typeof value !== 'string' || [...value].length > maxCharacters || new TextEncoder().encode(value).length > maxBytes
        || CONTROL_CHARACTERS.test(value) || /\r(?!\n)/u.test(value)) {
        return false;
    }
    return !requireContent || value.trim().length > 0;
}

function normalizedText(value: string): string {
    return value.replace(/\r\n?/gu, '\n');
}

export function isGmSendPayload(value: unknown): value is GmSendPayload {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const payload = value as Record<string, unknown>;
    if (payload.kind === 'mail') {
        if (!exact(payload, ['kind', 'title', 'sender', 'body', 'expiryDays', 'attachments'])
            || !isText(payload.title, 80) || !isText(payload.sender, 40)
            || !isText(payload.body, 1000, true, 4000)
            || !Number.isInteger(payload.expiryDays) || Number(payload.expiryDays) < 1 || Number(payload.expiryDays) > 365
            || !Array.isArray(payload.attachments) || payload.attachments.length > 12) {
            return false;
        }
        const ids = new Set<number>();
        return payload.attachments.every(attachment => {
            if (!attachment || typeof attachment !== 'object' || Array.isArray(attachment)) return false;
            const row = attachment as Record<string, unknown>;
            if (!exact(row, ['id', 'num']) || !isPositiveSafeInteger(row.id)
                || !Number.isInteger(row.num) || Number(row.num) < 1 || Number(row.num) > 1_000_000
                || ids.has(row.id)) {
                return false;
            }
            ids.add(row.id);
            return true;
        });
    }
    return payload.kind === 'message'
        && exact(payload, ['kind', 'characterId', 'body'])
        && isPositiveSafeInteger(payload.characterId)
        && isText(payload.body, 1000, true, 4000);
}

export function isGmSendRequest(value: unknown): value is GmSendRequest {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const request = value as Record<string, unknown>;
    return exact(request, ['expectedRevision', 'operationId', 'payload'])
        && isRevision(request.expectedRevision)
        && isGmOperationId(request.operationId)
        && isGmSendPayload(request.payload);
}

export function normalizeGmSendRequest(value: unknown): GmSendRequest {
    if (!isGmSendRequest(value)) {
        throw { code: 'GM_INVALID_REQUEST', detail: 'GM提交内容格式无效，请检查后重试。' };
    }
    if (value.payload.kind === 'mail') {
        return {
            ...value,
            payload: { ...value.payload, body: normalizedText(value.payload.body) },
        };
    }
    return { ...value, payload: { ...value.payload, body: normalizedText(value.payload.body) } };
}

function validCatalogName(value: unknown): value is string {
    return isText(value, 200, true, 800);
}

export function isGmView(value: unknown): value is GmView {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const view = value as Record<string, unknown>;
    if (!exact(view, ['revision', 'items', 'characters', 'history']) || !isRevision(view.revision)
        || !Array.isArray(view.items) || view.items.length > 2048
        || !Array.isArray(view.characters) || view.characters.length > 51
        || !Array.isArray(view.history) || view.history.length > 20) {
        return false;
    }

    const validEntries = (rows: unknown[], kind: 'items' | 'characters') => {
        const ids = new Set<number>();
        return rows.every(row => {
            if (!row || typeof row !== 'object' || Array.isArray(row)) return false;
            const entry = row as Record<string, unknown>;
            const keys = kind === 'items' ? ['id', 'name', 'category', 'category_name'] : ['id', 'name'];
            if (!exact(entry, keys) || !isPositiveSafeInteger(entry.id)
                || !validCatalogName(entry.name) || ids.has(entry.id)
                || (kind === 'items' && (typeof entry.category !== 'string'
                    || !/^[a-z][a-z0-9_]{0,63}$/.test(entry.category)
                    || !isText(entry.category_name, 40, true, 160)))) {
                return false;
            }
            ids.add(entry.id);
            return true;
        }) && (kind === 'items' || rows.length <= 51);
    };

    if (!validEntries(view.items, 'items') || !validEntries(view.characters, 'characters')) return false;
    const historyIds = new Set<number>();
    const validHistory = view.history.every(row => {
        if (!row || typeof row !== 'object' || Array.isArray(row)) return false;
        const entry = row as Record<string, unknown>;
        if (!exact(entry, ['id', 'kind', 'title', 'createdAt', 'delivery'])
            || !isPositiveSafeInteger(entry.id) || historyIds.has(entry.id)
            || (entry.kind !== 'mail' && entry.kind !== 'message')
            || !isText(entry.title, 200, true, 800)
            || !Number.isSafeInteger(entry.createdAt) || Number(entry.createdAt) < 0 || Number(entry.createdAt) > 8_640_000_000_000
            || entry.delivery !== 'saved') {
            return false;
        }
        historyIds.add(entry.id);
        return true;
    });
    return validHistory && new TextEncoder().encode(JSON.stringify(view)).length <= GM_VIEW_MAX_BYTES;
}

export function isGmReceipt(value: unknown, expectedOperationId?: string, expectedKind?: GmKind): value is GmReceipt {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const receipt = value as Record<string, unknown>;
    return exact(receipt, ['operationId', 'id', 'kind', 'revision', 'duplicate', 'delivery'])
        && isGmOperationId(receipt.operationId)
        && (expectedOperationId === undefined || receipt.operationId === expectedOperationId)
        && isPositiveSafeInteger(receipt.id)
        && (receipt.kind === 'mail' || receipt.kind === 'message')
        && (expectedKind === undefined || receipt.kind === expectedKind)
        && isRevision(receipt.revision)
        && typeof receipt.duplicate === 'boolean'
        && (receipt.delivery === 'online' || receipt.delivery === 'next-login');
}

export function isGmErrorCode(value: unknown): value is string {
    return typeof value === 'string' && GM_ERROR_CODE.test(value);
}

export function gmErrorDetail(code: string): string {
    const messages: Record<string, string> = {
        'gm-revision-conflict': '存档内容已变化，已刷新目录。请再次检查后重试。',
        'gm-not-ready': '本地存档尚未就绪，请稍后重试。',
        'gm-item-unsupported': '附件物品已不在当前目录，请刷新后重新选择。',
        'gm-character-unsupported': '发信修正者已不在当前目录，请刷新后重新选择。',
        'gm-operation-invalid': 'GM操作未完成，请检查内容后重试。',
        'gm-idempotency-conflict': '此操作编号已用于不同内容，请修改内容后重新提交。',
        'gm-ledger-limit': '本地发送记录已达到容量上限，无法保存这次操作。',
        'gm-storage-limit': '本地存档空间不足，无法保存这次操作。',
        'gm-notification-invalid': '消息内容或附件未通过校验，请检查后重试。',
        'gm-invalid-request': '提交内容格式无效，请检查后重试。',
        'gm-view-required': '请先刷新 GM 目录，再提交操作。',
    };
    return messages[code] ?? 'GM操作未完成，请刷新后重试。';
}

export function isGmViewResponse(value: unknown): value is { ok: true; value: GmView } {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const result = value as Record<string, unknown>;
    return exact(result, ['ok', 'value']) && result.ok === true && isGmView(result.value);
}

export function isGmReceiptResponse(
    value: unknown,
    expectedOperationId: string,
    expectedKind: GmKind,
): value is { ok: true; value: GmReceipt } {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
    const result = value as Record<string, unknown>;
    return exact(result, ['ok', 'value']) && result.ok === true
        && isGmReceipt(result.value, expectedOperationId, expectedKind);
}

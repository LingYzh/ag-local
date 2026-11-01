import { describe, expect, it } from 'vitest';
import {
    gmErrorDetail,
    GM_VIEW_MAX_BYTES,
    isGmOperationId,
    isGmReceipt,
    isGmSendPayload,
    isGmSendRequest,
    isGmView,
    normalizeGmSendRequest,
    type GmSendPayload,
    type GmView
} from '../src/shared/gm-contracts';
import { GmOperationIdTracker } from '../src/renderer/api/gm-operation';

const operationId = 'f3a3b775-6878-44be-b4a9-1324a0bcb752';

function validView(): GmView {
    return {
        revision: 18,
        items: [{ id: 20002, name: '冷却剂', category: 'material', category_name: '养成材料' }],
        characters: [{ id: 90001, name: '薇儿丹蒂' }],
        history: [{ id: 3, kind: 'mail', title: '航行补给', createdAt: 1_797_777_600, delivery: 'saved' }],
    };
}

describe('GM desktop contract', () => {
    it('accepts bounded mail, an empty attachment list and a version-four operation id', () => {
        const payload: GmSendPayload = {
            kind: 'mail',
            title: '星海补给',
            sender: 'Masurca Regulus',
            body: '请收下这份补给。\n祝旅途顺利。',
            expiryDays: 30,
            attachments: [],
        };
        expect(isGmOperationId(operationId)).toBe(true);
        expect(isGmSendPayload(payload)).toBe(true);
        expect(isGmSendRequest({ expectedRevision: 18, operationId, payload })).toBe(true);
        expect(normalizeGmSendRequest({ expectedRevision: 18, operationId, payload }).payload).toEqual(payload);
    });

    it('rejects extra fields, duplicate attachment IDs, unsafe IDs and excessive limits', () => {
        const base = {
            kind: 'mail', title: '补给', sender: 'MR', body: '正文', expiryDays: 30,
            attachments: [{ id: 2, num: 1 }],
        } as const;
        expect(isGmSendPayload({ ...base, unknown: true })).toBe(false);
        expect(isGmSendPayload({ ...base, attachments: [{ id: 2, num: 1 }, { id: 2, num: 2 }] })).toBe(false);
        expect(isGmSendPayload({ ...base, attachments: [{ id: Number.MAX_SAFE_INTEGER + 1, num: 1 }] })).toBe(false);
        expect(isGmSendPayload({ ...base, attachments: Array.from({ length: 13 }, (_, id) => ({ id: id + 1, num: 1 })) })).toBe(false);
        expect(isGmSendPayload({ ...base, attachments: [{ id: 2, num: 1_000_001 }] })).toBe(false);
        expect(isGmSendPayload({ ...base, expiryDays: 366 })).toBe(false);
        expect(isGmSendPayload({ ...base, title: '标题'.repeat(41) })).toBe(false);
    });

    it('limits message body to 1000 characters and 4000 UTF-8 bytes and rejects control characters', () => {
        expect(isGmSendPayload({ kind: 'message', characterId: 90001, body: '字'.repeat(1000) })).toBe(true);
        expect(isGmSendPayload({ kind: 'message', characterId: 90001, body: '字'.repeat(1001) })).toBe(false);
        expect(isGmSendPayload({ kind: 'message', characterId: 90001, body: 'é'.repeat(1000) })).toBe(true);
        expect(isGmSendPayload({ kind: 'message', characterId: 90001, body: 'a\u0000b' })).toBe(false);
        expect(isGmSendPayload({ kind: 'message', characterId: Number.MAX_SAFE_INTEGER + 1, body: 'text' })).toBe(false);
        expect(normalizeGmSendRequest({
            expectedRevision: 18,
            operationId,
            payload: { kind: 'message', characterId: 90001, body: 'line one\r\nline two' },
        }).payload).toMatchObject({ body: 'line one\nline two' });
    });

    it('validates catalog bounds, exact history records and receipt identity', () => {
        const view = validView();
        expect(isGmView(view)).toBe(true);
        expect(isGmView({ ...view, extra: true })).toBe(false);
        expect(isGmView({ ...view, items: Array.from({ length: 2049 }, (_, id) => ({ id: id + 1, name: 'x', category: 'material', category_name: '材料' })) })).toBe(false);
        expect(isGmView({ ...view, history: [{ ...view.history[0], delivery: 'online' }] })).toBe(false);
        expect(isGmReceipt({
            operationId,
            id: 9,
            kind: 'mail',
            revision: 19,
            duplicate: false,
            delivery: 'online',
        }, operationId, 'mail')).toBe(true);
        expect(isGmReceipt({
            operationId,
            id: 9,
            kind: 'message',
            revision: 19,
            duplicate: false,
            delivery: 'online',
        }, operationId, 'mail')).toBe(false);
    });

    it('maps backend GM codes to fixed localized text without exposing response content', () => {
        expect(gmErrorDetail('gm-revision-conflict')).toContain('存档内容已变化');
        expect(gmErrorDetail('gm-ledger-limit')).toContain('发送记录已达到容量上限');
        expect(gmErrorDetail('gm-storage-limit')).toContain('存档空间不足');
        expect(gmErrorDetail('gm-notification-invalid')).toContain('消息内容或附件');
        expect(gmErrorDetail('gm-invalid-request')).toContain('提交内容格式无效');
        expect(gmErrorDetail('gm-unknown-secret')).toBe('GM操作未完成，请刷新后重试。');
    });

    it('accepts a 2048-item classified catalog and rejects malformed classification, IDs and unexpected fields', () => {
        const view = validView();
        const item = view.items[0]!;
        const catalog = Array.from({ length: 2048 }, (_, index) => ({ ...item, id: index + 1 }));
        expect(isGmView({ ...view, items: catalog })).toBe(true);
        const oversizedView = { ...view, items: catalog.map(item => ({ ...item, name: '字'.repeat(200) })) };
        expect(new TextEncoder().encode(JSON.stringify(oversizedView)).length).toBeGreaterThan(GM_VIEW_MAX_BYTES);
        expect(isGmView(oversizedView)).toBe(false);
        expect(isGmView({ ...view, items: [...catalog, { ...item, id: 2049 }] })).toBe(false);
        for (const invalid of [
            { id: item.id, name: item.name },
            { ...item, category: '' },
            { ...item, category: '材料' },
            { ...item, category: 'item-type' },
            { ...item, category: 'x'.repeat(65) },
            { ...item, category_name: ' ' },
            { ...item, category_name: '材'.repeat(41) },
            { ...item, category_name: 'a\u0000b' },
            { ...item, name: 'x'.repeat(201) },
            { ...item, arbitrary: true },
            { ...item, id: Number.MAX_SAFE_INTEGER + 1 },
        ]) {
            expect(isGmView({ ...view, items: [invalid] })).toBe(false);
        }
        expect(isGmView({ ...view, items: [item, item] })).toBe(false);
        expect(isGmView({ ...view, characters: [{ ...view.characters[0], category: 'character' }] })).toBe(false);
    });

    it('reuses an operation id for an uncertain retry and allocates a new one after confirmed success', () => {
        const ids = ['operation-1', 'operation-2'];
        let nextId = 0;
        const tracker = new GmOperationIdTracker(() => ids[nextId++]!);
        const payload: GmSendPayload = {
            kind: 'mail',
            title: '星海补给',
            sender: 'Masurca Regulus',
            body: '请收下这份补给。',
            expiryDays: 30,
            attachments: [{ id: 20002, num: 1 }],
        };

        const firstAttempt = tracker.forPayload(payload);
        const samePayloadRetry = tracker.forPayload(payload);
        expect(samePayloadRetry).toBe(firstAttempt);

        tracker.confirmSuccess(firstAttempt);
        const deliberateSecondSend = tracker.forPayload(payload);
        expect(deliberateSecondSend).toBe('operation-2');
        tracker.confirmSuccess(firstAttempt);
        expect(tracker.forPayload(payload)).toBe(deliberateSecondSend);
    });
});

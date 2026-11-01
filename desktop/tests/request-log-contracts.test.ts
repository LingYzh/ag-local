import { describe, expect, it } from 'vitest';
import { isRequestLogEntry, isRequestLogPage, normalizeRequestLogQuery } from '../src/shared/request-log-contracts';

const entry = {
    id: 12,
    at: '2026-10-25T10:00:00Z',
    transport: 'game',
    command: 4102,
    name: 'station_updated',
    status: 'rejected',
    durationMs: 1240,
    resultCode: 409,
    error: 'revision-conflict',
};

describe('request log IPC contracts', () => {
    it('accepts only bounded, exact incremental queries', () => {
        expect(normalizeRequestLogQuery({ after: 11, limit: 100 })).toEqual({ after: 11, limit: 100 });
        expect(() => normalizeRequestLogQuery({ after: -1, limit: 100 })).toThrow();
        expect(() => normalizeRequestLogQuery({ after: 0, limit: 101 })).toThrow();
        expect(() => normalizeRequestLogQuery({ after: 0, limit: 10, token: 'secret' })).toThrow();
    });

    it('accepts approved metadata fields while rejecting payload-like or unsafe values', () => {
        expect(isRequestLogEntry(entry)).toBe(true);
        expect(isRequestLogEntry({ ...entry, payload: { account: 'private' } })).toBe(false);
        expect(isRequestLogEntry({ ...entry, error: 'revision_conflict' })).toBe(false);
    });

    it('enforces strict id-after pagination and exact response shape', () => {
        const query = { after: 10, limit: 2 };
        expect(isRequestLogPage({ entries: [entry], nextCursor: 12, dropped: 1 }, query)).toBe(true);
        expect(isRequestLogPage({ entries: [], nextCursor: 10, dropped: 0 }, query)).toBe(true);
        expect(isRequestLogPage({ entries: [{ ...entry, id: 10 }], nextCursor: 10, dropped: 0 }, query)).toBe(false);
        expect(isRequestLogPage({ entries: [entry], nextCursor: 11, dropped: 0 }, query)).toBe(false);
        expect(isRequestLogPage({ entries: [entry], nextCursor: 12, dropped: 0, account: 'private' }, query)).toBe(false);
    });
});

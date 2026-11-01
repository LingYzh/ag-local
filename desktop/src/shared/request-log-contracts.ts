export const REQUEST_LOG_PAGE_LIMIT = 100;
export const REQUEST_LOG_CACHE_LIMIT = 2_000;
export const REQUEST_LOG_SLOW_MS = 1_000;

export type RequestTransport = 'game' | 'http' | 'battle';
export type RequestStatus = 'ok' | 'rejected' | 'error';

export interface RequestLogEntry {
    id: number;
    at: string;
    transport: RequestTransport;
    command: number | null;
    name: string;
    status: RequestStatus;
    durationMs: number;
    resultCode: number | null;
    error: string | null;
}

export interface RequestLogQuery {
    after: number;
    limit: number;
}

export interface RequestLogPage {
    entries: RequestLogEntry[];
    nextCursor: number;
    dropped: number;
}

const REQUEST_NAME_PATTERN = /^[A-Za-z][A-Za-z0-9._-]{0,79}$/;
const REQUEST_ERROR_PATTERN = /^[a-z][a-z0-9-]{0,63}$/;
const REQUEST_TIME_PATTERN = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$/;

function exact(value: Record<string, unknown>, keys: string[]): boolean {
    return Object.keys(value).length === keys.length && Object.keys(value).every((key) => keys.includes(key))
}

function isSafeIntegerAtLeast(value: unknown, minimum: number): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= minimum
}

export function normalizeRequestLogQuery(value: unknown): RequestLogQuery {
    if (!value || typeof value !== 'object' || Array.isArray(value)
        || !exact(value as Record<string, unknown>, ['after', 'limit'])) {
        throw { code: 'LOCAL_REQUEST_QUERY_INVALID', detail: '请求流水查询条件无效。' }
    }
    const query = value as Record<string, unknown>
    if (!isSafeIntegerAtLeast(query.after, 0)
        || !isSafeIntegerAtLeast(query.limit, 1)
        || query.limit > REQUEST_LOG_PAGE_LIMIT) {
        throw { code: 'LOCAL_REQUEST_QUERY_INVALID', detail: '请求流水游标或分页大小无效。' }
    }
    return { after: query.after, limit: query.limit }
}

export function isRequestLogEntry(value: unknown): value is RequestLogEntry {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false
    const entry = value as Record<string, unknown>
    return exact(entry, ['id', 'at', 'transport', 'command', 'name', 'status', 'durationMs', 'resultCode', 'error'])
        && isSafeIntegerAtLeast(entry.id, 1)
        && typeof entry.at === 'string'
        && REQUEST_TIME_PATTERN.test(entry.at)
        && Number.isFinite(Date.parse(entry.at))
        && (entry.transport === 'game' || entry.transport === 'http' || entry.transport === 'battle')
        && (entry.command === null || isSafeIntegerAtLeast(entry.command, 0))
        && typeof entry.name === 'string'
        && REQUEST_NAME_PATTERN.test(entry.name)
        && (entry.status === 'ok' || entry.status === 'rejected' || entry.status === 'error')
        && typeof entry.durationMs === 'number'
        && Number.isFinite(entry.durationMs)
        && entry.durationMs >= 0
        && (entry.resultCode === null || (typeof entry.resultCode === 'number' && Number.isSafeInteger(entry.resultCode)))
        && (entry.error === null || (typeof entry.error === 'string' && REQUEST_ERROR_PATTERN.test(entry.error)))
}

export function isRequestLogPage(value: unknown, query: RequestLogQuery): value is RequestLogPage {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return false
    const page = value as Record<string, unknown>
    if (!exact(page, ['entries', 'nextCursor', 'dropped'])
        || !Array.isArray(page.entries)
        || page.entries.length > query.limit
        || !isSafeIntegerAtLeast(page.nextCursor, query.after)
        || !isSafeIntegerAtLeast(page.dropped, 0)) {
        return false
    }
    let previousId = query.after
    for (const entry of page.entries) {
        if (!isRequestLogEntry(entry) || entry.id <= previousId) return false
        previousId = entry.id
    }
    return page.entries.length === 0 || page.nextCursor === previousId
}

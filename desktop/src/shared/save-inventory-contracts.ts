export interface SaveInventoryItem {
    key: string;
    id: number;
    name: string;
    quantity: number;
    category: string;
    expiresLabel: string | null;
}
export interface SaveInventoryHero {
    id: number;
    name: string;
    level: number;
    rarity: string;
    favor: number;
    weaponLevel: number;
}
export interface SaveInventory {
    saveId: string;
    revision: number;
    commitId: string;
    items: SaveInventoryItem[];
    heroes: SaveInventoryHero[];
    pendingDrawRecovery: boolean;
    pendingDrawPool: number | null;
    pendingDrawCount: number | null;
    readAt: string;
}
const record = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const uint = (value: unknown): value is number => Number.isSafeInteger(value) && (value as number) >= 0;
const text = (value: unknown, max = 512): value is string => typeof value === 'string' && value.length <= max;
export function isSaveInventory(value: unknown): value is SaveInventory {
    if (!record(value) || typeof value.saveId !== 'string' || !/^[0-9a-f-]{36}$/.test(value.saveId)
        || !uint(value.revision) || !text(value.commitId, 80) || !Array.isArray(value.items) || !Array.isArray(value.heroes)
        || typeof value.pendingDrawRecovery !== 'boolean' || !text(value.readAt, 64) || !Number.isFinite(Date.parse(value.readAt))
        || !(value.pendingDrawPool === null || uint(value.pendingDrawPool))
        || !(value.pendingDrawCount === null || value.pendingDrawCount === 1 || value.pendingDrawCount === 10)) return false;
    if (!value.items.every(row => record(row) && text(row.key) && uint(row.id) && row.id > 0 && text(row.name)
        && uint(row.quantity) && text(row.category) && (row.expiresLabel === null || text(row.expiresLabel, 64)))
        || !value.heroes.every(row => record(row) && uint(row.id) && row.id > 0 && text(row.name) && uint(row.level)
            && text(row.rarity, 32) && uint(row.favor) && uint(row.weaponLevel))) return false;
    return new Set(value.items.map(row => row.key)).size === value.items.length
        && new Set(value.heroes.map(row => row.id)).size === value.heroes.length;
}

import { describe, expect, it } from 'vitest';
import { mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { withCatalogWriteLock } from '../src/main/catalog-write-lock';

describe('catalog write lock', () => {
    it('excludes another writer and releases after success and failure', async () => {
        const root = await mkdtemp(path.join(tmpdir(), 'catalog-lock-'));
        const catalog = path.join(root, 'catalog.json');
        try {
            await withCatalogWriteLock(catalog, async () => {
                const owner = JSON.parse(await readFile(`${catalog}.write-lock/owner.json`, 'utf8'));
                expect(owner.kind).toBe('desktop-catalog-write');
                await expect(withCatalogWriteLock(catalog, async () => {})).rejects.toThrow();
            });
            await expect(stat(`${catalog}.write-lock`)).rejects.toThrow();
            await expect(withCatalogWriteLock(catalog, async () => { throw new Error('failure'); })).rejects.toThrow('failure');
            await expect(stat(`${catalog}.write-lock`)).rejects.toThrow();
        } finally { await rm(root, { recursive: true, force: true }); }
    });
});

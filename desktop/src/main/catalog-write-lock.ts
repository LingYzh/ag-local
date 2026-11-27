import { randomUUID } from 'node:crypto';
import { mkdir, readFile, rmdir, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';

/** Cooperative lock; an orphan is deliberately left for explicit recovery. */
export async function withCatalogWriteLock<T>(catalog: string, work: () => Promise<T>): Promise<T> {
    const directory = `${catalog}.write-lock`;
    const ownerPath = path.join(directory, 'owner.json');
    const owner = JSON.stringify({ version: 1, kind: 'desktop-catalog-write', owner: randomUUID() });
    await mkdir(directory);
    let installed = false;
    try {
        await writeFile(ownerPath, owner, { flag: 'wx' });
        installed = true;
        return await work();
    } finally {
        if (installed) {
            if (await readFile(ownerPath, 'utf8') !== owner) throw new Error('catalog-lock-owner-changed');
            await unlink(ownerPath);
        }
        await rmdir(directory);
    }
}

import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import { exportCharacterPreview } from '../src/main/character-export';
import { characterModelKey } from '../src/shared/character-models';

let directory: string;
beforeEach(async () => {
    directory = await mkdtemp(join(tmpdir(), 'mr-character-export-'));
});
afterEach(async () => { await rm(directory, { recursive: true, force: true }); });

function model(): Uint8Array {
    const bytes = new Uint8Array(20); const view = new DataView(bytes.buffer);
    view.setUint32(0, 0x46546c67, true); view.setUint32(4, 2, true); view.setUint32(8, bytes.length, true);
    return bytes;
}

it('recognizes both readable exported names and legacy numeric names on import', () => {
    expect(characterModelKey('黯曜·薇儿丹蒂 [1284].glb')).toBe('1284');
    expect(characterModelKey('海滩漫步 · 和谐版 [102201-naive].glb')).toBe('102201-naive');
    expect(characterModelKey('1084.glb')).toBe('1084');
});

it('reads only after a destination is selected and atomically replaces the selected GLB', async () => {
    const target = join(directory, 'custom.glb'); const bytes = model();
    await writeFile(target, 'old');
    const read = vi.fn(async () => bytes);
    await expect(exportCharacterPreview(directory, '102201-naive', 'custom.glb', false, undefined, read))
        .resolves.toEqual({ path: target, exists: true });
    expect(read).not.toHaveBeenCalled();
    expect(await readFile(target, 'utf8')).toBe('old');
    await expect(exportCharacterPreview(directory, '102201-naive', 'custom.glb', true, undefined, read))
        .resolves.toEqual({ path: target, exists: false });
    expect(read).toHaveBeenCalledExactlyOnceWith('102201-naive');
    expect(await readFile(target)).toEqual(Buffer.from(bytes));
});

it('exports validated manually imported bytes without reading cache and rejects invalid selections', async () => {
    const target = join(directory, 'manual.glb');
    const read = vi.fn();
    await expect(exportCharacterPreview(directory, '1084', 'manual.glb', false, model(), read))
        .resolves.toEqual({ path: target, exists: false });
    expect(read).not.toHaveBeenCalled();
    for (const name of ['wrong.bin', '../escape.glb', 'CON.glb']) {
        await expect(exportCharacterPreview(directory, '1084', name, false, model(), read)).rejects.toThrow('.glb');
    }
    await expect(exportCharacterPreview(directory, '../1084', 'safe.glb', false, model(), read)).rejects.toThrow('编号无效');
});

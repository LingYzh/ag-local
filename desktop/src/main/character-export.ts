import { randomUUID } from 'node:crypto';
import { access, copyFile, link, mkdir, open, rename, unlink } from 'node:fs/promises';
import { constants } from 'node:fs';
import { dirname, join } from 'node:path';
import type { CharacterExportResult } from '../shared/character-models';

const MODEL_KEY = /^[1-9][0-9]{3,5}(?:-naive)?$/;
const GLB_MAGIC = 0x46546c67;

function canonicalKey(key: unknown): string {
    if (typeof key !== 'string' || !MODEL_KEY.test(key)) throw new Error('角色外观编号无效。');
    return key;
}

function glb(bytes: Uint8Array): Uint8Array {
    if (!(bytes instanceof Uint8Array) || bytes.byteLength < 20) throw new Error('模型文件不是有效的 GLB 文件。');
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (view.getUint32(0, true) !== GLB_MAGIC || view.getUint32(4, true) !== 2
        || view.getUint32(8, true) !== bytes.byteLength) throw new Error('模型文件不是有效的 GLB 文件。');
    return bytes;
}

async function saveModel(destination: string, bytes: Uint8Array, overwrite: boolean): Promise<CharacterExportResult> {
    await mkdir(dirname(destination), { recursive: true });
    const temporary = join(dirname(destination), `.${randomUUID()}.glb.tmp`);
    let handle: Awaited<ReturnType<typeof open>> | undefined;
    try {
        handle = await open(temporary, 'wx');
        await handle.writeFile(bytes);
        await handle.sync();
        await handle.close(); handle = undefined;
        if (overwrite) await rename(temporary, destination);
        else {
            try {
                try { await link(temporary, destination); }
                catch (error) {
                    const code = (error as NodeJS.ErrnoException).code ?? '';
                    if (!['ENOTSUP', 'EOPNOTSUPP', 'ENOSYS', 'EPERM', 'EINVAL'].includes(code)) throw error;
                    await copyFile(temporary, destination, constants.COPYFILE_EXCL);
                }
            }
            catch (error) {
                if ((error as NodeJS.ErrnoException).code === 'EEXIST') return { path: destination, exists: true };
                throw error;
            }
        }
        return { path: destination, exists: false };
    } finally {
        await handle?.close().catch(() => {});
        await unlink(temporary).catch(() => {});
    }
}

export async function exportCharacterPreview(directory: string, key: unknown, filename: unknown, overwrite: unknown,
    bytes: unknown, read: (key: string) => Promise<Uint8Array>): Promise<CharacterExportResult> {
    const model = canonicalKey(key);
    if (typeof filename !== 'string' || !/^.+\.glb$/i.test(filename) || /[<>:"/\\|?*\x00-\x1f]/.test(filename)
        || /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])\s*\./i.test(filename) || filename.length > 255
        || typeof overwrite !== 'boolean') throw new Error('请输入有效的 .glb 文件名。');
    const path = join(directory, filename);
    if (!overwrite) {
        try { await access(path); return { path, exists: true }; }
        catch (error) { if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error; }
    }
    const data = glb(bytes === undefined ? await read(model) : bytes as Uint8Array);
    return saveModel(path, data, overwrite);
}

import { EventEmitter } from 'node:events';
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { PassThrough, Writable } from 'node:stream';
import { afterEach, beforeEach, expect, it } from 'vitest';
import { ClientCharacterLibrary, characterCachePaths, findClient, reusableCabCacheDirectory } from '../src/main/character-library';
import { CharacterPrecache } from '../src/main/character-precache';

function validGlb(extra = 0): Buffer {
    const json = Buffer.from(JSON.stringify({
        asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [] }], marker: 'x'.repeat(extra),
    }), 'utf8');
    const chunkLength = (json.length + 3) & ~3;
    const buffer = Buffer.alloc(20 + chunkLength, 0x20);
    buffer.write('glTF', 0, 'ascii');
    buffer.writeUInt32LE(2, 4);
    buffer.writeUInt32LE(buffer.length, 8);
    buffer.writeUInt32LE(chunkLength, 12);
    buffer.writeUInt32LE(0x4e4f534a, 16);
    json.copy(buffer, 20);
    return buffer;
}

class FakeWorker extends EventEmitter {
    readonly stdout = new PassThrough();
    readonly stderr = new PassThrough();
    readonly stdin: Writable;
    private closed = false;

    constructor(private readonly output: string) {
        super();
        this.stdin = new Writable({
            write: (chunk, _encoding, callback) => {
                const key = String(chunk).trim();
                if (!key) {
                    callback();
                    return;
                }
                void Promise.all([
                    writeFile(join(this.output, key + '.glb'), validGlb()),
                    writeFile(join(this.output, key + '.cache.json'), JSON.stringify({ forms: [] })),
                ]).then(() => {
                    this.stdout.write(JSON.stringify({ key, ok: true }) + '\n');
                    callback();
                }, error => callback(error as Error));
            },
            final: callback => {
                callback();
                queueMicrotask(() => this.close(0, null));
            },
        });
    }

    kill(): boolean {
        this.close(null, 'SIGTERM');
        return true;
    }

    private close(code: number | null, signal: NodeJS.Signals | null): void {
        if (this.closed) return;
        this.closed = true;
        this.stdout.end();
        this.stderr.end();
        queueMicrotask(() => this.emit('close', code, signal));
    }
}

function fakeSpawner(calls: string[][]): typeof spawn {
    return ((_: string, args: string[]) => {
        calls.push(args);
        const output = args[args.indexOf('--output') + 1];
        return new FakeWorker(output) as unknown as ChildProcessWithoutNullStreams;
    }) as typeof spawn;
}

async function eventually(predicate: () => boolean, timeout = 2000): Promise<void> {
    const deadline = Date.now() + timeout;
    while (!predicate()) {
        if (Date.now() >= deadline) throw new Error('timed out waiting for cache state');
        await new Promise(resolve => setTimeout(resolve, 5));
    }
}

let folder: string, client: string, index: string, config: string, contents: string;
let library: ClientCharacterLibrary;
beforeEach(async () => {
    folder = await realpath(await mkdtemp(join(tmpdir(), 'mr-looks-')));
    client = join(folder, 'AetherGazer');
    const assets = join(client, 'AetherGazer_Data', 'StreamingAssets', 'Windows');
    await mkdir(assets, { recursive: true });
    index = join(assets, 'AssetHash_Info.bytes');
    const sources = ['1022ui_display', '1022ui_tpose', '102201ui_tpose', '102201ui_tpose$naive', 'other'];
    contents = JSON.stringify({ buildCode: 321, assetHashList: sources.map(name => 'comchar/char/' + name + '.ys|' + 'a'.repeat(32) + '|1024') });
    await writeFile(index, contents);
    config = join(folder, 'sys_config.ini');
    library = new ClientCharacterLibrary(folder, config, join(folder, 'missing-runtime'));
});
afterEach(async () => { await library.dispose(); await rm(folder, { recursive: true, force: true }); });

it('discovers a client and remembers a chosen parent directory before any models are converted', async () => {
    expect(await findClient(client)).toBe(client);
    expect(await findClient(folder)).toBe(client);
    expect(await library.locate(client)).toBe(client);
    for (const flag of [true, false]) {
        await writeFile(config, JSON.stringify({ isLocalization: flag }));
        expect(await library.choose(folder)).toEqual({
            models: ['1022', '102201', '102201-naive'], isLocalization: flag, clientDirectory: client,
        });
    }
    expect(await library.locate(null)).toBe(client);
    await expect(library.choose(join(folder, 'missing'))).rejects.toThrow('没有找到游戏资源索引');
    await expect(library.read('../1022')).rejects.toThrow('没有这个角色外观');
    await expect(library.read('1022')).rejects.toThrow('缺少模型读取组件');
});

it('uses only the matching client and index cache, and tolerates missing or malformed preferences', async () => {
    const digest = createHash('sha256').update(contents).digest('hex');
    const paths = characterCachePaths(client, folder, digest, 321);
    const oldCache = join(folder, 'character-previews', 'v1', 'old-scope');
    await mkdir(oldCache, { recursive: true });
    await writeFile(join(oldCache, '1022.glb'), 'old cache must not be reused');
    const gameCache = paths.gameDirectory;
    await mkdir(gameCache, { recursive: true });
    const gameModel = validGlb(4);
    await writeFile(join(gameCache, '1022.glb'), gameModel);
    await library.open(client);
    expect(Buffer.from(await library.read('1022')).equals(gameModel)).toBe(true);
    await writeFile(join(gameCache, '1022.glb'), Buffer.from('truncated'));
    const onDemandModel = validGlb(8);
    await mkdir(paths.onDemandDirectory, { recursive: true });
    await writeFile(join(paths.onDemandDirectory, '1022.glb'), onDemandModel);
    expect(Buffer.from(await library.read('1022')).equals(onDemandModel)).toBe(true);
    await rm(join(paths.onDemandDirectory, '1022.glb'));
    await expect(library.read('1022')).rejects.toThrow('缺少模型读取组件');
    await writeFile(index, contents + '\n');
    await library.open(client);
    await expect(library.read('1022')).rejects.toThrow('缺少模型读取组件');
    for (const data of [undefined, 'bad', '{"isLocalization":"false"}']) {
        if (data !== undefined) await writeFile(config, data);
        expect(await library.open(null)).toEqual({ models: [], isLocalization: null, clientDirectory: null });
    }
});

it('scans one inventory, rejects truncated GLBs, and streams the remaining models', async () => {
    const target = join(folder, 'target');
    const legacy = join(folder, 'legacy');
    await mkdir(target, { recursive: true });
    await writeFile(join(target, 'ready.glb'), validGlb());
    await writeFile(join(target, 'ready.cache.json'), JSON.stringify({ forms: [] }));
    const truncated = Buffer.alloc(12);
    truncated.write('glTF', 0, 'ascii');
    truncated.writeUInt32LE(2, 4);
    truncated.writeUInt32LE(64, 8);
    await writeFile(join(target, 'truncated.glb'), truncated);
    const calls: string[][] = [];
    const cache = new CharacterPrecache({
        client, directory: target, legacyDirectory: legacy, models: ['ready', 'truncated', 'missing'],
        runtime: folder, spawnWorker: fakeSpawner(calls),
    });

    expect(await cache.initialize()).toMatchObject({ phase: 'idle', ready: 1, total: 3, failed: 0 });
    expect(await cache.start()).toMatchObject({ phase: 'running', ready: 1, total: 3 });
    await eventually(() => cache.status().phase === 'complete');
    expect(cache.status()).toMatchObject({ phase: 'complete', ready: 3, failed: 0, currentKey: null });
    expect(calls).toHaveLength(1);
    expect(calls[0]).toEqual(expect.arrayContaining([
        '-I', '-B', '--model-stream', '--output', target, '--cab-cache', join(target, 'cab-index.json'),
        '--reuse-directory', legacy,
    ]));
    await cache.dispose();
});

it('does not spawn a worker for a complete target and pauses startup before it can spawn', async () => {
    const target = join(folder, 'target');
    const legacy = join(folder, 'legacy');
    await mkdir(target, { recursive: true });
    await writeFile(join(target, 'ready.glb'), validGlb());
    await writeFile(join(target, 'ready.cache.json'), JSON.stringify({ forms: [] }));
    const completeCalls: string[][] = [];
    const complete = new CharacterPrecache({
        client, directory: target, legacyDirectory: legacy, models: ['ready'], runtime: folder,
        spawnWorker: fakeSpawner(completeCalls),
    });
    await complete.initialize();
    expect(await complete.start()).toMatchObject({ phase: 'complete', ready: 1, total: 1 });
    expect(completeCalls).toHaveLength(0);
    await complete.dispose();

    const pendingTarget = join(folder, 'pending-target');
    await mkdir(pendingTarget, { recursive: true });
    const calls: string[][] = [];
    const pending = new CharacterPrecache({
        client, directory: pendingTarget, legacyDirectory: legacy, models: ['pending'], runtime: folder,
        spawnWorker: fakeSpawner(calls),
    });
    await pending.initialize();
    let release!: () => void;
    const gate = new Promise<void>(resolve => { release = resolve; });
    expect(await pending.start(gate)).toMatchObject({ phase: 'running', currentKey: null });
    const paused = pending.pause();
    expect(pending.status().phase).toBe('pausing');
    release();
    expect(await paused).toMatchObject({ phase: 'paused', currentKey: null });
    expect(calls).toHaveLength(0);
    await pending.start();
    await eventually(() => pending.status().phase === 'complete');
    expect(calls).toHaveLength(1);
    await pending.dispose();
});

it('uses readable R13 paths, detects external deletion, and clears only current model files', async () => {
    const digest = createHash('sha256').update(contents).digest('hex');
    const paths = characterCachePaths(client, folder, digest, 321);
    const other = characterCachePaths(join(folder, 'other-client'), folder, digest, 321);
    const packagePaths = characterCachePaths(client, folder, digest, undefined);
    expect(paths.gameDirectory).toBe(join(client, '角色模型缓存', `资源321-${digest.slice(0, 8)}-R13`));
    expect(paths.onDemandDirectory).toContain(join(folder, '角色预览', `资源321-${digest.slice(0, 8)}-R13`));
    expect(other.onDemandDirectory).not.toBe(paths.onDemandDirectory);
    expect(packagePaths.gameDirectory).toBe(join(client, '角色模型缓存', `资源包-${digest.slice(0, 8)}-R13`));
    expect(packagePaths.onDemandDirectory).toContain(join(folder, '角色预览', `资源包-${digest.slice(0, 8)}-R13`));

    const priorCache = paths.gameDirectory.replace(/R13$/, 'R12');
    await mkdir(priorCache, { recursive: true });
    await writeFile(join(priorCache, '1022.glb'), validGlb());
    await library.open(client);
    expect((await library.cacheStatus()).ready).toBe(0);
    await mkdir(paths.gameDirectory, { recursive: true });
    const model = join(paths.gameDirectory, '1022.glb');
    const cab = join(paths.gameDirectory, 'cab-index.json');
    const keep = join(paths.gameDirectory, 'keep.txt');
    const foreign = join(paths.gameDirectory, 'foreign.glb');
    await writeFile(model, validGlb());
    await writeFile(join(paths.gameDirectory, '1022.cache.json'), JSON.stringify({ forms: ['equipped'] }));
    await writeFile(join(paths.gameDirectory, '1022-equipped.glb'), validGlb(8));
    await writeFile(cab, '{}');
    await writeFile(keep, 'keep this user file');
    await writeFile(foreign, 'not a current model key');
    expect((await library.cacheStatus()).ready).toBe(1);

    expect(await library.readMotion('1022', '', 'equipped')).toEqual(validGlb(8));
    await rm(join(paths.gameDirectory, '1022-equipped.glb'));
    expect((await library.cacheStatus()).phase).toBe('idle');
    expect((await library.cacheStatus()).ready).toBe(0);

    await rm(paths.gameDirectory, { recursive: true, force: true });
    expect(await library.cacheStatus()).toMatchObject({ phase: 'idle', ready: 0 });
    await mkdir(paths.gameDirectory, { recursive: true });
    await writeFile(model, validGlb());
    await writeFile(join(paths.gameDirectory, '1022.cache.json'), JSON.stringify({ forms: ['equipped'] }));
    await writeFile(join(paths.gameDirectory, '1022-equipped.glb'), validGlb(8));
    await writeFile(cab, '{}');
    await writeFile(keep, 'keep this user file');
    await writeFile(foreign, 'not a current model key');
    const cleared = await library.clearCache();
    expect(cleared).toMatchObject({ phase: 'idle', ready: 0, failed: 0, currentKey: null });
    await expect(readFile(model)).rejects.toMatchObject({ code: 'ENOENT' });
    await expect(readFile(join(paths.gameDirectory, '1022-equipped.glb'))).rejects.toMatchObject({ code: 'ENOENT' });
    await expect(readFile(join(paths.gameDirectory, '1022.cache.json'))).rejects.toMatchObject({ code: 'ENOENT' });
    await expect(readFile(cab)).rejects.toMatchObject({ code: 'ENOENT' });
    expect(await readFile(keep, 'utf8')).toBe('keep this user file');
    expect(await readFile(foreign, 'utf8')).toBe('not a current model key');
});

it('reuses only the newest same-index CAB map from an earlier cache format', async () => {
    const digest = createHash('sha256').update(contents).digest('hex');
    const paths = characterCachePaths(client, folder, digest, 321);
    const previous = paths.gameDirectory.replace(/-R\d+$/, '-R7');
    const newer = paths.gameDirectory.replace(/-R\d+$/, '-R8');
    await mkdir(previous, { recursive: true });
    await mkdir(newer, { recursive: true });
    await writeFile(join(previous, 'cab-index.json'), '{"paths_by_cab":{}}');
    await writeFile(join(newer, 'cab-index.json'), '{"paths_by_cab":{}}');
    await writeFile(join(previous, '1022.glb'), validGlb());
    expect(await reusableCabCacheDirectory(paths.gameDirectory)).toBe(newer);
});

it('refuses clear while a cache worker is active', async () => {
    const target = join(client, '角色模型缓存', '资源321-active-R13');
    const calls: string[][] = [];
    const cache = new CharacterPrecache({
        client, directory: target, legacyDirectory: join(folder, '角色预览', 'reuse'), models: ['1022'],
        runtime: folder, spawnWorker: fakeSpawner(calls),
    });
    await cache.initialize();
    let release!: () => void;
    const gate = new Promise<void>(resolve => { release = resolve; });
    await cache.start(gate);
    await expect(cache.clear()).rejects.toMatchObject({ code: 'CHARACTER_CACHE_RUNNING' });
    const paused = cache.pause();
    release();
    await paused;
    await cache.dispose();
});

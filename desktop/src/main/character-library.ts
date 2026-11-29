import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { access, mkdir, mkdtemp, readFile, readdir, realpath, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { basename, dirname, isAbsolute, join } from 'node:path';
import { createInterface } from 'node:readline';
import { promisify } from 'node:util';
import { cacheFormIds, CharacterPrecache, validGlb, validModelSet } from './character-precache';
import names from '../../../tools/research/character_names.json';
import outfits from '../../../tools/research/character_outfits.json';
import variants from '../../../tools/research/character_variant_catalog.json';
import type { CharacterCacheStatus, CharacterLibrary, CharacterMedia } from '../shared/character-models';
import { characterSequences } from '../shared/character-sequences';

const execute = promisify(execFile);
const knownLooks = new Set([...Object.keys(names), ...Object.keys(outfits)]);
const knownHeroes = new Set(Object.keys(names));
const confirmedVariants: Record<string, string[]> = variants;
const assetIndex = 'AetherGazer_Data/StreamingAssets/Windows/AssetHash_Info.bytes';

export async function findClient(directory?: string | null): Promise<string | null> {
    if (!directory || !isAbsolute(directory)) return null;
    for (const root of [directory, join(directory, 'AetherGazer')]) {
        try {
            await access(join(root, assetIndex));
            return await realpath(root);
        } catch { /* Try the game subdirectory of an official launcher installation. */ }
    }
    return null;
}

export async function registeredClient(): Promise<string | null> {
    if (process.platform !== 'win32') return null;
    const uninstallKey = 'Software/Microsoft/Windows/CurrentVersion/Uninstall/{27714CE5-BE00-430A-AD35-770B059B60AC}_is1';
    const keys = [`HKLM:/${uninstallKey.replace('Software/', 'Software/WOW6432Node/')}`,
        `HKLM:/${uninstallKey}`, `HKCU:/${uninstallKey}`];
    const command = "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)\n"
        + `Get-ItemPropertyValue -LiteralPath ${keys.map(key => "'" + key + "'").join(',')} -Name InstallLocation -ErrorAction SilentlyContinue\nexit 0`;
    try {
        const result = await execute(join(process.env.SystemRoot ?? 'C:/Windows', 'System32/WindowsPowerShell/v1.0/powershell.exe'),
            ['-NoProfile', '-NonInteractive', '-Command', command], { windowsHide: true, timeout: 5000 });
        for (const location of result.stdout.trim().split(/\r?\n/)) {
            const client = await findClient(location.trim());
            if (client) return client;
        }
        return null;
    } catch { return null; }
}

async function gamePreference(config: string): Promise<boolean | null> {
    try {
        const contents = JSON.parse((await readFile(config, 'utf8')).replace(/^\uFEFF/, ''));
        return typeof contents?.isLocalization === 'boolean' ? contents.isLocalization : null;
    } catch { return null; }
}

interface IndexSelection {
    models: Set<string>;
    buildCode: number | null;
}

function indexLooks(bytes: Buffer, signature: string): IndexSelection {
    const parsed: unknown = JSON.parse(bytes.toString('utf8').replace(/^\uFEFF/, ''));
    if (!parsed || typeof parsed !== 'object') throw new Error('客户端资源索引格式无法识别。');
    const document = parsed as Record<string, unknown>;
    const rows: unknown = document.assetHashList;
    if (!Array.isArray(rows)) throw new Error('客户端资源索引格式无法识别。');
    const verified = confirmedVariants[signature];
    const result = new Set<string>();
    for (const row of rows) {
        if (typeof row !== 'string') continue;
        const entry = /^comchar\/char\/(\d+)ui_(?:tpose|display)(\$naive)?\.ys\|[a-f0-9]{32}\|\d+$/i.exec(row);
        if (!entry || !knownLooks.has(entry[1])) continue;
        if (!entry[2]) result.add(entry[1]);
        else if (!verified || verified.includes(entry[1])) result.add(entry[1] + '-naive');
    }
    const candidate = document.buildCode;
    const buildCode = typeof candidate === 'number' && Number.isSafeInteger(candidate) && candidate >= 0
        ? candidate : null;
    return { models: result, buildCode };
}

export interface CharacterCachePaths {
    gameDirectory: string;
    onDemandDirectory: string;
    label: string;
}

export function characterCachePaths(
    client: string, userData: string, indexDigest: string, buildCode: number | null | undefined,
): CharacterCachePaths {
    const readableBuild = typeof buildCode === 'number' && Number.isSafeInteger(buildCode) && buildCode >= 0
        ? String(buildCode) : '包';
    const label = `资源${readableBuild}-${indexDigest.slice(0, 8).toLowerCase()}-R13`;
    const clientPathHash = createHash('sha256').update(client).digest('hex').slice(0, 8);
    return {
        gameDirectory: join(client, '角色模型缓存', label),
        onDemandDirectory: join(userData, '角色预览', label, `客户端${clientPathHash}`),
        label,
    };
}

/** Reuse only the CAB name map from an earlier cache format for this exact asset index. */
export async function reusableCabCacheDirectory(directory: string): Promise<string | null> {
    const current = basename(directory);
    const match = /^(.*-R)(\d+)$/.exec(current);
    if (!match) return null;
    const parent = dirname(directory);
    let entries;
    try { entries = await readdir(parent, { withFileTypes: true }); }
    catch (error) {
        if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) return null;
        throw error;
    }
    const prefix = match[1];
    const currentVersion = Number(match[2]);
    const candidates = entries
        .filter(entry => entry.isDirectory() && entry.name !== current && entry.name.startsWith(prefix))
        .map(entry => ({ directory: join(parent, entry.name), version: Number(entry.name.slice(prefix.length)) }))
        .filter(entry => Number.isSafeInteger(entry.version) && entry.version >= 0 && entry.version < currentVersion)
        .sort((left, right) => right.version - left.version);
    for (const candidate of candidates) {
        try {
            await access(join(candidate.directory, 'cab-index.json'));
            return candidate.directory;
        } catch (error) {
            if (!['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) throw error;
        }
    }
    return null;
}

interface Source {
    mediaLists: Map<string, Promise<CharacterMedia>>;
    portraitQueue: Promise<unknown>;
    sceneQueue: Promise<unknown>;
    client: string;
    directory: string;
    cacheDirectory: string;
    cabReuseDirectory: string | null;
    models: Set<string>;
    precache: CharacterPrecache;
}

function portraitDataUrl(bytes: Buffer): string | null {
    if (bytes.length < 24 || !bytes.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))
        || bytes.readUInt32BE(16) === 0 || bytes.readUInt32BE(16) > 140
        || bytes.readUInt32BE(16) !== bytes.readUInt32BE(20)) return null;
    return 'data:image/png;base64,' + bytes.toString('base64');
}

async function cachedPortrait(path: string): Promise<string | null> {
    try { return portraitDataUrl(await readFile(path)); }
    catch { return null; }
}

export class ClientCharacterLibrary {
    private source: Source | null = null;
    private queue: Promise<unknown> = Promise.resolve();
    private newest = 0;
    private newestMotion = 0;
    private readonly selectionFile: string;

    constructor(private readonly userData: string, private readonly config: string, private readonly runtime: string) {
        this.selectionFile = join(userData, 'character-client.json');
    }

    async locate(configured: string | null): Promise<string | null> {
        let saved: string | null = null;
        try { saved = JSON.parse(await readFile(this.selectionFile, 'utf8')); } catch { /* First use. */ }
        return await findClient(typeof saved === 'string' ? saved : null)
            ?? await findClient(configured) ?? await registeredClient();
    }

    async choose(directory: string): Promise<CharacterLibrary> {
        if (this.source?.precache.isRunning()) {
            throw { code: 'CHARACTER_CACHE_RUNNING', detail: '请先暂停预缓存，再切换客户端。' };
        }
        const client = await findClient(directory);
        if (!client) throw new Error('这个目录里没有找到游戏资源索引。请选择 AetherGazer 游戏目录或它的启动器目录。');
        const result = await this.open(client);
        await writeFile(this.selectionFile, JSON.stringify(client));
        return result;
    }

    async open(client: string | null): Promise<CharacterLibrary> {
        const isLocalization = await gamePreference(this.config);
        if (!client) {
            if (this.source?.precache.isRunning()) {
                throw { code: 'CHARACTER_CACHE_RUNNING', detail: '请先暂停预缓存，再切换客户端。' };
            }
            await this.source?.precache.dispose();
            this.source = null;
            return { models: [], isLocalization, clientDirectory: null };
        }
        if (this.source?.client === client && this.source.precache.isRunning()) {
            return { models: [...this.source.models].sort(), isLocalization, clientDirectory: client };
        }
        if (this.source?.precache.isRunning()) {
            throw { code: 'CHARACTER_CACHE_RUNNING', detail: '请先暂停预缓存，再切换客户端。' };
        }
        const bytes = await readFile(join(client, assetIndex));
        const digest = createHash('sha256').update(bytes).digest('hex');
        const selection = indexLooks(bytes, digest);
        const paths = characterCachePaths(client, this.userData, digest, selection.buildCode);
        const directory = paths.onDemandDirectory;
        if (this.source?.directory === directory) {
            return { models: [...this.source.models].sort(), isLocalization, clientDirectory: client };
        }
        await this.source?.precache.dispose();
        const models = selection.models;
        const cacheDirectory = paths.gameDirectory;
        const cabReuseDirectory = await reusableCabCacheDirectory(cacheDirectory);
        const precache = new CharacterPrecache({
            client, directory: cacheDirectory, legacyDirectory: directory, cabReuseDirectory, models, runtime: this.runtime,
        });
        await precache.initialize();
        this.source = { client, models, directory, cacheDirectory, cabReuseDirectory, precache, mediaLists: new Map(),
            portraitQueue: Promise.resolve(), sceneQueue: Promise.resolve() };
        return { models: [...this.source.models].sort(), isLocalization, clientDirectory: client };
    }

    async cacheStatus(): Promise<CharacterCacheStatus> {
        const source = this.source;
        if (!source) return {
            phase: 'idle', directory: null, ready: 0, total: 0, failed: 0, currentKey: null, detail: null,
        };
        const status = await source.precache.refreshStatus();
        return this.source === source ? status : this.cacheStatus();
    }

    clientForModel(key: unknown): string {
        if (typeof key !== 'string' || !this.source?.models.has(key)) throw new Error('当前客户端没有这个角色外观。');
        if (this.source.precache.isRunning()) throw new Error('请先暂停预缓存，再播放角色资源。');
        return this.source.client;
    }

    async readScene(id: 'display' | 'training'): Promise<Uint8Array> {
        const source = this.source;
        if (!source || source.precache.isRunning()) throw new Error('当前无法载入客户端场景。');
        const sceneRoot = join(source.directory, '场景');
        const directory = join(sceneRoot, id === 'training' ? '训练场 D02' : '游戏大厅 X202');
        const file = join(directory, id + '.glb');
        const task = source.sceneQueue.then(async () => {
            if (source !== this.source || source.precache.isRunning()) throw new Error('已切换资源。');
            if (!(await validGlb(file))) {
                await mkdir(directory, { recursive: true });
                await execute(join(this.runtime, 'python.exe'), ['-I', '-B', join(this.runtime, 'character_scene.py'),
                    source.client, '--scene', id, '--output', directory, '--cab-cache', join(sceneRoot, 'cab-index.json')],
                { windowsHide: true, timeout: 180000, maxBuffer: 1024 * 1024 });
            }
            return readFile(file);
        });
        source.sceneQueue = task.catch(() => {});
        return task;
    }

    async listMedia(key: string, form = ''): Promise<CharacterMedia> {
        const client = this.clientForModel(key);
        const source = this.source!;
        if (form && !/^[a-z0-9_-]+$/i.test(form)) throw new Error('形态编号无效。');
        const mediaKey = form ? key + '/' + form : key;
        const previous = source.mediaLists.get(mediaKey);
        if (previous) return previous;
        const operation = this.queue.then(async () => {
            if (this.source !== source) throw new Error('已切换客户端。');
            this.clientForModel(key);
            try {
                await mkdir(source.directory, { recursive: true });
                const { stdout } = await execute(join(this.runtime, 'python.exe'), ['-I', '-B', join(this.runtime, 'export_character_models.py'),
                    client, '--model-key', key, '--list-media', ...(form ? ['--form', form] : []),
                    '--cab-cache', join(source.directory, 'cab-index.json')],
                { windowsHide: true, timeout: 120000, maxBuffer: 1024 * 1024 });
                const list = JSON.parse(stdout) as CharacterMedia;
                if (Array.isArray(list.motions) && list.motions.every(name => typeof name === 'string') &&
                    Array.isArray(list.forms) && list.forms.every(form => typeof form.label === 'string' && /^[a-z0-9_-]+$/i.test(form.id))) return list;
            } catch { /* Report a readable error if the local clip bundle cannot be read. */ }
            throw new Error('无法读取该外观的战斗动作列表，请检查客户端资源后重试。');
        });
        source.mediaLists.set(mediaKey, operation);
        this.queue = operation.catch(() => { source.mediaLists.delete(mediaKey); });
        return operation;
    }

    async listCharacterPortraits(heroIds: number[]): Promise<Record<string, string>> {
        const source = this.source;
        if (!source) throw new Error('请先选择游戏客户端。');
        const heroes = [...new Set(heroIds)]
            .filter(hero => Number.isSafeInteger(hero) && knownHeroes.has(String(hero)))
            .map(String);
        if (!heroes.length) return {};
        const directory = join(source.directory, 'portraits');
        await mkdir(directory, { recursive: true });
        const missing: string[] = [];
        for (const hero of heroes) {
            if (!(await cachedPortrait(join(directory, hero + '.png')))) missing.push(hero);
        }
        if (missing.length) {
            const task = source.portraitQueue.then(async () => {
                if (source.precache.isRunning()) return;
                if (this.source !== source) throw new Error('已切换客户端。');
                const pending: string[] = [];
                for (const hero of missing) {
                    if (!(await cachedPortrait(join(directory, hero + '.png')))) pending.push(hero);
                }
                if (!pending.length) return;
                const { stdout } = await execute(join(this.runtime, 'python.exe'), [
                    '-I', '-B', join(this.runtime, 'export_character_models.py'), source.client,
                    '--portrait-ids', ...pending, '--portrait-output', directory,
                ], { windowsHide: true, timeout: 120000, maxBuffer: 1024 * 1024 });
                const report: unknown = JSON.parse(stdout);
                if (!report || typeof report !== 'object' || !Array.isArray((report as { portraits?: unknown }).portraits)) {
                    throw new Error('头像资源工具返回格式无效。');
                }
            });
            source.portraitQueue = task.catch(() => {});
            await task;
        }
        const portraits: Record<string, string> = {};
        for (const hero of heroes) {
            const data = await cachedPortrait(join(directory, hero + '.png'));
            if (data) portraits[hero] = data;
        }
        return portraits;
    }

    async readMotion(key: string, name: string, form = ''): Promise<Uint8Array> {
        const client = this.clientForModel(key);
        const source = this.source!;
        // Let rapid action selections replace work that is still waiting in the
        // serialized Unity reader queue.  Do not cancel a form-only read.
        const request = name ? ++this.newestMotion : 0;
        if (!name && cacheFormIds(key).includes(form)) {
            for (const root of [source.cacheDirectory, source.directory]) {
                const file = join(root, key + '-' + form + '.glb');
                try {
                    if (await validGlb(file)) return await readFile(file);
                } catch { /* Try the other cache or regenerate the requested form. */ }
            }
        }
        const media = await this.listMedia(key, name ? form : '');
        if (request && request !== this.newestMotion) throw new Error('已切换动作。');
        const sequence = name.startsWith('sequence/')
            ? characterSequences(media?.motions ?? []).find(item => item.id === name.slice('sequence/'.length))
            : undefined;
        if (!media || (!name && !form) || (name && !sequence && !media.motions.includes(name)) ||
            (form && !media.forms.some(item => item.id === form))) throw new Error('请从当前角色的动作或形态中选择。');
        const task = this.queue.then(async () => {
            if (this.source !== source) throw new Error('已切换客户端。');
            if (request && request !== this.newestMotion) throw new Error('已切换动作。');
            this.clientForModel(key);
            const temporary = !!name;
            const directory = temporary ? await mkdtemp(join(tmpdir(), 'mr-character-motion-')) : source.directory;
            try {
                const file = join(directory, (form ? key + '-' + form : key) + '.glb');
                if (!temporary && await validGlb(file)) return await readFile(file);
                await execute(join(this.runtime, 'python.exe'), ['-I', '-B', join(this.runtime, 'export_character_models.py'),
                    client, '--model-key', key,
                    ...(sequence ? ['--motions', ...sequence.clips] : name ? ['--motion', name] : []),
                    ...(form ? ['--form', form] : []),
                    '--output', directory, '--cab-cache', join(source.directory, 'cab-index.json')],
                { windowsHide: true, timeout: 180000, maxBuffer: 1024 * 1024 });
                return await readFile(file);
            } catch { throw new Error('无法读取当前外观的动作或形态。'); }
            finally { if (temporary) await rm(directory, { recursive: true, force: true }); }
        });
        this.queue = task.catch(() => {});
        return task;
    }

    async startCache(): Promise<CharacterCacheStatus> {
        const source = this.source;
        if (!source) return this.cacheStatus();
        // Let an existing on-demand conversion finish before opening the streaming worker.
        return source.precache.start(Promise.all([this.queue, source.portraitQueue, source.sceneQueue]));
    }

    async pauseCache(): Promise<CharacterCacheStatus> {
        return this.source?.precache.pause() ?? this.cacheStatus();
    }

    async clearCache(): Promise<CharacterCacheStatus> {
        const source = this.source;
        if (!source) return this.cacheStatus();
        const status = await source.precache.clear();
        return this.source === source ? status : this.cacheStatus();
    }

    async dispose(): Promise<void> {
        this.newest++;
        await this.source?.precache.dispose();
        this.source = null;
    }

    async read(id: unknown): Promise<Uint8Array> {
        const key = String(id), source = this.source;
        if (!source?.models.has(key)) throw new Error('当前客户端资源索引中没有这个角色外观。');
        if (source.precache.isRunning()) {
            throw { code: 'CHARACTER_CACHE_RUNNING', detail: '请先暂停预缓存，再查看模型。' };
        }
        const file = join(source.directory, key + '.glb');
        const cachedFile = join(source.cacheDirectory, key + '.glb');
        const sequence = ++this.newest;
        for (const directory of [source.cacheDirectory, source.directory]) {
            try {
                // Opening the viewer only needs its base GLB.  Do not make a warm
                // cache wait for every optional form receipt/header; the precache
                // inventory still owns full-family completeness and repair.
                const candidate = join(directory, key + '.glb');
                if (await validGlb(candidate)) return await readFile(candidate);
            } catch { /* A game cache can be unavailable on a removable drive. */ }
        }

        // Show the base as soon as it is published. Keep the decoder in the existing
        // conversion queue until all attachments are saved and the receipt is committed.
        let showBase!: (file: string) => void;
        let failBase!: (error: unknown) => void;
        const available = new Promise<string>((resolve, reject) => { showBase = resolve; failBase = reject; });
        const task = this.queue.then(async () => {
            if (sequence !== this.newest || this.source !== source) throw new Error('已切换角色。');
            this.clientForModel(key);
            if (await validModelSet(source.directory, key)) { showBase(file); return; }
            if (await validGlb(file)) showBase(file);
            else if (await validGlb(cachedFile).catch(() => false)) showBase(cachedFile);
            await mkdir(source.directory, { recursive: true });
            const conversion = execute(join(this.runtime, 'python.exe'), ['-I', '-B', join(this.runtime, 'export_character_models.py'),
                source.client, '--model-key', key, '--cache-forms', '--output', source.directory,
                '--reuse-directory', source.cacheDirectory, '--cab-cache', join(source.directory, 'cab-index.json'),
                ...(source.cabReuseDirectory ? ['--reuse-cab-cache', source.cabReuseDirectory] : [])],
            { windowsHide: true, timeout: 180000, maxBuffer: 1024 * 1024 });
            const progress = createInterface({ input: conversion.child.stdout! });
            progress.on('line', line => {
                try { if (JSON.parse(line).baseReady === key) showBase(file); }
                catch { /* Other exporter output is diagnostic. */ }
            });
            try {
                await conversion;
                showBase(file);
            } catch (error) {
                if ((error as NodeJS.ErrnoException).code === 'ENOENT') throw new Error('启动器缺少模型读取组件，请使用完整的便携包。');
                throw new Error('无法解析该外观。请检查客户端模型和贴图是否已下载完整，再重试。');
            } finally { progress.close(); }
        });
        this.queue = task.catch(failBase);
        const ready = await available;
        if (sequence !== this.newest || this.source !== source) throw new Error('已切换角色。');
        return readFile(ready);
    }
}

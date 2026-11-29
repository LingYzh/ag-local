import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { createInterface } from 'node:readline';
import { mkdir, open, readdir, readFile, realpath, stat, unlink } from 'node:fs/promises';
import { isAbsolute, join, relative, sep } from 'node:path';
import type { CharacterCacheStatus } from '../shared/character-models';

import formCatalog from '../../../tools/research/character_forms.json';

const formsByModel: Record<string, object> = formCatalog;
export function cacheFormIds(key: string): string[] {
    return ['equipped', ...Object.keys(formsByModel[key.split('-')[0]] ?? {})];
}

const STOP_TIMEOUT_MS = 5000;
const MODEL_TIMEOUT_MS = 180000;
const INVENTORY_VALIDATION_CONCURRENCY = 8;

interface WorkerResult {
    key: string;
    ok: boolean;
    error?: string;
}

interface WorkerExit {
    code: number | null;
    signal: NodeJS.Signals | null;
    error: Error | null;
}

export interface CharacterPrecacheOptions {
    client: string;
    directory: string;
    legacyDirectory: string;
    cabReuseDirectory?: string | null;
    models: Iterable<string>;
    runtime: string;
    spawnWorker?: typeof spawn;
}

function errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : String(error);
}

function statusCopy(status: CharacterCacheStatus): CharacterCacheStatus {
    return { ...status };
}

function pathWithin(parent: string, child: string): boolean {
    const relation = relative(parent, child);
    return relation === '' || (relation !== '..' && !relation.startsWith(`..${sep}`) && !isAbsolute(relation));
}

function samePath(left: string, right: string): boolean {
    return process.platform === 'win32' ? left.toLowerCase() === right.toLowerCase() : left === right;
}

async function canonicalTarget(options: CharacterPrecacheOptions): Promise<string | null> {
    let client: string;
    try { client = await realpath(options.client); }
    catch (error) {
        if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) return null;
        throw error;
    }
    const root = join(client, '角色模型缓存');
    let canonicalRoot: string;
    try { canonicalRoot = await realpath(root); }
    catch (error) {
        if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) return null;
        throw error;
    }
    if (!samePath(canonicalRoot, root) || !pathWithin(client, canonicalRoot)) {
        throw new Error('角色模型缓存目录链接越过了当前客户端边界。');
    }
    const expectedRelative = relative(root, options.directory);
    if (!expectedRelative || expectedRelative === '.' || expectedRelative.includes(sep)) {
        throw new Error('角色模型缓存目标不在当前版本目录内。');
    }
    const expectedTarget = join(root, expectedRelative);
    if (!pathWithin(root, expectedTarget)) throw new Error('角色模型缓存目标不在当前版本目录内。');
    let target: string;
    try { target = await realpath(options.directory); }
    catch (error) {
        if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) return null;
        throw error;
    }
    if (!samePath(target, expectedTarget) || !pathWithin(canonicalRoot, target)) {
        throw new Error('角色模型缓存版本目录链接越过了当前目标。');
    }
    const information = await stat(target);
    if (!information.isDirectory()) throw new Error('角色模型缓存目标不是目录。');
    return target;
}

export async function validGlb(path: string): Promise<boolean> {
    let file;
    try {
        file = await open(path, 'r');
        const information = await file.stat();
        if (information.size < 20) return false;
        const header = Buffer.alloc(12);
        const result = await file.read(header, 0, header.length, 0);
        return result.bytesRead === 12 && header.toString('ascii', 0, 4) === 'glTF'
            && header.readUInt32LE(4) === 2 && header.readUInt32LE(8) === information.size;
    } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') return false;
        throw error;
    } finally {
        await file?.close().catch(() => {});
    }
}

export async function validModelSet(directory: string, key: string): Promise<boolean> {
    let forms: unknown;
    try {
        forms = JSON.parse(await readFile(join(directory, key + '.cache.json'), 'utf8'))?.forms;
    } catch (error) {
        if (error instanceof SyntaxError || (error as NodeJS.ErrnoException).code === 'ENOENT') return false;
        throw error;
    }
    const permitted = cacheFormIds(key);
    if (!Array.isArray(forms) || !forms.every(form => permitted.includes(form))) return false;
    if (!await validGlb(join(directory, key + '.glb'))) return false;
    return (await Promise.all(forms.map(form => validGlb(join(directory, key + '-' + form + '.glb')))))
        .every(Boolean);
}

function parseResult(line: string): WorkerResult | null {
    try {
        const value: unknown = JSON.parse(line);
        if (!value || typeof value !== 'object') return null;
        const row = value as Record<string, unknown>;
        if (typeof row.key !== 'string' || typeof row.ok !== 'boolean') return null;
        return {
            key: row.key,
            ok: row.ok,
            ...(typeof row.error === 'string' ? { error: row.error } : {}),
        };
    } catch {
        return null;
    }
}

function writeWorkerLine(worker: ChildProcessWithoutNullStreams, key: string): Promise<void> {
    return new Promise((resolve, reject) => {
        worker.stdin.write(key + '\n', error => error ? reject(error) : resolve());
    });
}

export class CharacterPrecache {
    private readonly models: string[];
    private readonly spawnWorker: typeof spawn;
    private readonly statusState: CharacterCacheStatus;
    private pending: string[] = [];
    private worker: ChildProcessWithoutNullStreams | null = null;
    private workerDone: Promise<void> | null = null;
    private resolveWorkerDone: (() => void) | null = null;
    private startPromise: Promise<CharacterCacheStatus> | null = null;
    private clearPromise: Promise<CharacterCacheStatus> | null = null;
    private inventoryReady = false;
    private inventoryStamp: string | null = null;
    private inventoryPromise: Promise<void> | null = null;
    private clearing = false;
    private pauseRequested = false;
    private disposed = false;

    constructor(private readonly options: CharacterPrecacheOptions) {
        this.models = [...new Set(options.models)].sort((left, right) => {
            const leftBase = Number(left.split('-')[0]), rightBase = Number(right.split('-')[0]);
            return leftBase - rightBase || left.localeCompare(right);
        });
        this.spawnWorker = options.spawnWorker ?? spawn;
        this.statusState = {
            phase: 'idle', directory: options.directory, ready: 0, total: this.models.length,
            failed: 0, currentKey: null, detail: null,
        };
    }

    status(): CharacterCacheStatus {
        return statusCopy(this.statusState);
    }

    isRunning(): boolean {
        return this.statusState.phase === 'running' || this.statusState.phase === 'pausing';
    }

    private async directoryStamp(): Promise<string> {
        try {
            const information = await stat(this.options.directory);
            return information.isDirectory()
                ? `directory:${information.dev}:${information.ino}:${information.size}:${information.mtimeMs}:${information.ctimeMs}`
                : `file:${information.dev}:${information.ino}:${information.size}:${information.mtimeMs}:${information.ctimeMs}`;
        } catch (error) {
            if (['ENOENT', 'ENOTDIR'].includes((error as NodeJS.ErrnoException).code ?? '')) return 'missing';
            throw error;
        }
    }

    async initialize(): Promise<CharacterCacheStatus> {
        if (this.disposed || this.inventoryReady) return this.status();
        try {
            await this.scanInventory();
            if (!this.pending.length) this.statusState.phase = 'complete';
        } catch (error) {
            this.statusState.phase = 'error';
            this.statusState.detail = errorMessage(error);
        }
        return this.status();
    }

    async refreshStatus(): Promise<CharacterCacheStatus> {
        if (this.disposed) return this.status();
        if (this.clearPromise) await this.clearPromise.catch(() => {});
        if (this.isRunning()) return this.status();
        try {
            const stamp = await this.directoryStamp();
            if (stamp !== this.inventoryStamp) {
                await this.scanInventory();
                if (this.statusState.phase === 'complete' && this.pending.length) this.statusState.phase = 'idle';
                else if (this.statusState.phase === 'idle' && !this.pending.length) this.statusState.phase = 'complete';
            }
        } catch (error) {
            this.statusState.phase = 'error';
            this.statusState.detail = errorMessage(error);
        }
        return this.status();
    }

    async start(waitFor: Promise<unknown> = Promise.resolve()): Promise<CharacterCacheStatus> {
        if (this.disposed) return this.status();
        if (this.clearPromise) return this.clearPromise.then(() => this.start(waitFor));
        if (this.isRunning()) return this.status();
        if (this.statusState.phase === 'complete') {
            await this.refreshStatus();
            if (this.statusState.phase === 'complete' || this.isRunning() || this.disposed) return this.status();
            if (this.clearing) return this.start(waitFor);
        }
        this.startPromise = this.begin(waitFor).finally(() => { this.startPromise = null; });
        return this.status();
    }

    async pause(): Promise<CharacterCacheStatus> {
        if (this.disposed || !this.isRunning()) return this.status();
        this.pauseRequested = true;
        this.statusState.phase = 'pausing';
        await this.startPromise;
        try { this.worker?.stdin.end(); } catch { /* close handler settles the state */ }
        const workerDone = this.workerDone;
        if (workerDone) {
            const timer = setTimeout(() => this.worker?.kill(), STOP_TIMEOUT_MS);
            await workerDone;
            clearTimeout(timer);
        }
        else if (this.statusState.phase === 'pausing') this.statusState.phase = 'paused';
        return this.status();
    }

    async clear(): Promise<CharacterCacheStatus> {
        if (this.disposed) return this.status();
        if (this.isRunning()) {
            throw { code: 'CHARACTER_CACHE_RUNNING', detail: '请先暂停预缓存，再清除当前游戏缓存。' };
        }
        if (this.clearPromise) return this.clearPromise;
        this.clearing = true;
        this.clearPromise = this.clearNow().finally(() => { this.clearPromise = null; this.clearing = false; });
        return this.clearPromise;
    }

    private async clearNow(): Promise<CharacterCacheStatus> {
        try {
            if (this.inventoryPromise) await this.inventoryPromise.catch(() => {});
            const target = await canonicalTarget(this.options);
            if (target) {
                const owned = new Set(['cab-index.json']);
                for (const key of this.models) {
                    if (!/^\d{4,6}(?:-naive)?$/i.test(key)) continue;
                    owned.add(key + '.glb');
                    owned.add(key + '.cache.json');
                    for (const form of cacheFormIds(key)) owned.add(key + '-' + form + '.glb');
                }
                for (const entry of await readdir(target, { withFileTypes: true })) {
                    if (!entry.isFile() || !owned.has(entry.name)) continue;
                    try { await unlink(join(target, entry.name)); }
                    catch (error) {
                        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
                    }
                }
            }
            this.pending = [...this.models];
            this.statusState.ready = 0;
            this.statusState.failed = 0;
            this.statusState.currentKey = null;
            this.statusState.detail = null;
            this.statusState.phase = 'idle';
            this.inventoryReady = true;
            this.inventoryStamp = await this.directoryStamp();
            return this.status();
        } catch (error) {
            this.statusState.phase = 'error';
            this.statusState.detail = errorMessage(error);
            throw error;
        }
    }

    async dispose(): Promise<void> {
        if (this.disposed) return;
        this.disposed = true;
        this.pauseRequested = true;
        try { this.worker?.stdin.end(); } catch { /* close handler settles the state */ }
        this.worker?.kill();
        if (this.workerDone) await this.workerDone;
        if (this.clearPromise) await this.clearPromise.catch(() => {});
        if (this.inventoryPromise) await this.inventoryPromise.catch(() => {});
        this.statusState.phase = 'idle';
        this.statusState.directory = null;
        this.statusState.currentKey = null;
        this.worker = null;
    }

    private async begin(waitFor: Promise<unknown>): Promise<CharacterCacheStatus> {
        const previousPhase = this.statusState.phase;
        this.pauseRequested = false;
        this.statusState.phase = 'running';
        this.statusState.failed = 0;
        this.statusState.detail = null;
        this.statusState.currentKey = null;
        try {
            if (!this.inventoryReady || previousPhase === 'error' || previousPhase === 'paused'
                || previousPhase === 'idle' || previousPhase === 'complete') {
                await this.scanInventory();
            }
            if (this.disposed) return this.status();
            await waitFor.catch(() => {});
            if (this.disposed) return this.status();
            await mkdir(this.options.directory, { recursive: true });
            await canonicalTarget(this.options);
            if (this.pauseRequested) {
                this.statusState.phase = 'paused';
                return this.status();
            }
            if (!this.pending.length) {
                this.statusState.phase = 'complete';
                return this.status();
            }
            const worker = this.spawnWorker(join(this.options.runtime, 'python.exe'), [
                '-I', '-B', join(this.options.runtime, 'export_character_models.py'), this.options.client,
                '--model-stream', '--output', this.options.directory,
                '--cab-cache', join(this.options.directory, 'cab-index.json'),
                '--reuse-directory', this.options.legacyDirectory,
                ...(this.options.cabReuseDirectory ? ['--reuse-cab-cache', this.options.cabReuseDirectory] : []),
            ], {
                windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'], shell: false,
            }) as ChildProcessWithoutNullStreams;
            this.worker = worker;
            this.workerDone = new Promise(resolve => { this.resolveWorkerDone = resolve; });
            void this.runWorker(worker);
        } catch (error) {
            this.statusState.phase = 'error';
            this.statusState.detail = errorMessage(error);
            this.statusState.currentKey = null;
        }
        return this.status();
    }

    private async scanInventory(): Promise<void> {
        if (this.clearing) {
            await this.clearPromise?.catch(() => {});
            if (this.disposed) return;
        }
        if (this.inventoryPromise) return this.inventoryPromise;
        const operation = this.scanInventoryNow();
        this.inventoryPromise = operation;
        try { await operation; }
        finally {
            if (this.inventoryPromise === operation) this.inventoryPromise = null;
        }
    }

    private async scanInventoryNow(): Promise<void> {
        const stamp = await this.directoryStamp();
        const existing = new Set<string>();
        try {
            for (const entry of await readdir(this.options.directory, { withFileTypes: true })) {
                if (entry.isFile() && entry.name.toLowerCase().endsWith('.glb')) existing.add(entry.name.slice(0, -4));
            }
        } catch (error) {
            if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
        }
        // A complete cache has one small receipt plus at least one GLB per model.
        // Validate a small batch at a time: serial checks make a warm full-cache
        // startup needlessly slow, while unbounded reads can compete with the OS cache.
        const complete = new Set<string>();
        const candidates = this.models.filter(key => existing.has(key));
        for (let offset = 0; offset < candidates.length; offset += INVENTORY_VALIDATION_CONCURRENCY) {
            const batch = candidates.slice(offset, offset + INVENTORY_VALIDATION_CONCURRENCY);
            const results = await Promise.all(batch.map(async key => ({ key,
                complete: await validModelSet(this.options.directory, key) })));
            for (const result of results) if (result.complete) complete.add(result.key);
        }
        const ready = complete.size;
        const pending = this.models.filter(key => !complete.has(key));
        this.statusState.ready = ready;
        this.statusState.total = this.models.length;
        this.pending = pending;
        this.inventoryReady = true;
        this.inventoryStamp = stamp;
    }

    private async runWorker(worker: ChildProcessWithoutNullStreams): Promise<void> {
        const reader = createInterface({ input: worker.stdout });
        let stderr = '';
        worker.stderr.on('data', chunk => { stderr = (stderr + String(chunk)).slice(-2000); });
        let workerError: Error | null = null;
        const onStreamError = (error: unknown) => {
            workerError ??= error instanceof Error ? error : new Error(String(error));
            worker.kill();
        };
        worker.stdin.on('error', onStreamError);
        worker.stdout.on('error', onStreamError);
        worker.stderr.on('error', onStreamError);
        const closePromise = new Promise<WorkerExit>(resolve => {
            worker.once('error', error => { workerError = error instanceof Error ? error : new Error(String(error)); });
            worker.once('close', (code, signal) => resolve({ code, signal, error: workerError }));
        });
        let fatal: Error | null = null;
        try {
            const lines = reader[Symbol.asyncIterator]();
            while (this.pending.length && !this.pauseRequested && !this.disposed) {
                const key = this.pending.shift()!;
                this.statusState.currentKey = key;
                await writeWorkerLine(worker, key);
                const result = await this.nextResultWithTimeout(lines);
                if (!result) throw new Error(stderr.trim() || '模型读取组件已提前退出。');
                if (result.key !== key) throw new Error(`角色解码 worker 返回了错误的 key：${result.key}`);
                if (result.ok && await validModelSet(this.options.directory, key)) {
                    this.statusState.ready++;
                } else {
                    this.statusState.failed++;
                    this.statusState.detail = `${key}: ${result.error ?? '模型或配套形态缓存不完整。'}`;
                }
                this.statusState.currentKey = null;
            }
            try { worker.stdin.end(); } catch { /* close/error below still settles the batch */ }
            const exit = await this.stopAfterTimeout(worker, closePromise);
            if (this.disposed) return;
            if (this.pauseRequested) {
                this.statusState.phase = 'paused';
            } else if (exit.error || exit.code !== 0) {
                throw exit.error ?? new Error(stderr.trim() || `角色解码 worker 退出码 ${exit.code ?? 'unknown'}。`);
            } else if (this.pending.length || this.statusState.failed) {
                this.statusState.phase = 'error';
                this.statusState.detail ??= stderr.trim() || '部分角色预缓存失败。';
            } else {
                this.statusState.phase = 'complete';
                this.statusState.detail = null;
            }
        } catch (error) {
            fatal = error instanceof Error ? error : new Error(String(error));
            worker.kill();
            await this.stopAfterTimeout(worker, closePromise).catch(() => {});
            this.statusState.phase = this.disposed ? 'idle' : this.pauseRequested ? 'paused' : 'error';
            this.statusState.detail = fatal.message;
        } finally {
            reader.close();
            this.inventoryStamp = null;
            this.statusState.currentKey = null;
            this.worker = null;
            this.resolveWorkerDone?.();
            this.resolveWorkerDone = null;
            this.workerDone = null;
        }
    }

    private async nextResult(lines: AsyncIterator<string>): Promise<WorkerResult | null> {
        while (true) {
            const next = await lines.next();
            if (next.done) return null;
            const result = parseResult(next.value);
            if (result) return result;
        }
    }

    private async nextResultWithTimeout(lines: AsyncIterator<string>): Promise<WorkerResult | null> {
        let timer: NodeJS.Timeout | undefined;
        const timeout = new Promise<null>((_, reject) => {
            timer = setTimeout(() => reject(new Error('角色解码 worker 单项超时。')), MODEL_TIMEOUT_MS);
        });
        try { return await Promise.race([this.nextResult(lines), timeout]); }
        finally { if (timer) clearTimeout(timer); }
    }

    private async stopAfterTimeout(worker: ChildProcessWithoutNullStreams, closePromise: Promise<WorkerExit>): Promise<WorkerExit> {
        let timer: NodeJS.Timeout | undefined;
        const timeout = new Promise<WorkerExit>(resolve => {
            timer = setTimeout(() => {
                worker.kill();
                resolve({ code: null, signal: 'SIGTERM', error: new Error('角色解码 worker 停止超时。') });
            }, STOP_TIMEOUT_MS);
        });
        try { return await Promise.race([closePromise, timeout]); }
        finally { if (timer) clearTimeout(timer); }
    }
}

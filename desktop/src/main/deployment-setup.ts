import { createHash, randomUUID } from 'node:crypto';
import { execFile, spawn } from 'node:child_process';
import { promisify } from 'node:util';
import { progressParser } from './deployment-progress';
import type { HelperProgress } from './deployment-progress';
import { lstat, realpath, readFile, writeFile, rename, unlink, open, readdir, mkdir } from 'node:fs/promises';
import path from 'node:path';
import { parseJsonBytes } from '../service/compatibility/json';
import { readLocalGameConfiguration } from './local-game-config';
import type { LocalGameConfigurationInput } from './local-game-config';
import { inventoryClient } from '../service/import/client-inventory';
import { normalizeDeploymentRequest } from '../shared/deployment-contracts';
import { withCatalogWriteLock } from './catalog-write-lock';
import type { DeploymentRequest, DeploymentSetupStatus } from '../shared/deployment-contracts';
import type { SaveBackupInspection, SaveBackupResult } from '../shared/save-backup-contracts';
import { isSaveInventory, type SaveInventory } from '../shared/save-inventory-contracts';

const SHA = /^[0-9a-f]{64}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const SID = /^S-1-(?:0|[1-9][0-9]*)(?:-(?:0|[1-9][0-9]*)){1,15}$/;
const LIMIT = 128 * 1024;
const execFileAsync = promisify(execFile);
type Obj = Record<string, unknown>;
type Entry = { id: string; name: string; runtimePath: string; runtimeSha256: string };
type Prepared = { entry: Entry; skipPrologue: boolean; client: string; data: string | null; sid: string; libraryId: string; libraryRoot: string; certificateDirectory: string; certificates: Obj[] };
type Bundle = { root: string; sha: string; python: string; pythonSha256: string; factory: string; trust: string; metadata: string };
export interface DeploymentSetupOptions {
    descriptorPath: string | null; catalogPath: string; legacyConfigured?: boolean;
    chooseDirectory(title: string): Promise<string | null>;
    chooseBackupFile?: () => Promise<string | null>;
    chooseBackupDestination?: (name: string) => Promise<string | null>;
    assertSwitchAllowed(): Promise<void>;
    activate(runtimePath: string, commit: () => Promise<void>, onStage?: (stage: 'validate-config') => void): Promise<void>;
    currentSid?: () => Promise<string>;
    identifyClient?: (client: string) => Promise<string>;
    readConfiguration?: typeof readLocalGameConfiguration;
    replaceCatalog?: (filename: string, bytes: string) => Promise<void>;
    run?: (exe: string, args: string[], env?: NodeJS.ProcessEnv, onProgress?: (progress: HelperProgress) => void, maxOutput?: number) => Promise<Obj>;
}
function object(value: unknown): value is Obj { return !!value && typeof value === 'object' && !Array.isArray(value); }
function exact(v: Obj, keys: string[]): boolean { return Object.keys(v).sort().join('\0') === [...keys].sort().join('\0'); }
function fail(code: string): never { throw { code, detail: '部署校验失败，请检查选择的目录和运行记录后重试。' }; }
function parse(raw: Buffer, limit = LIMIT): Obj {
    if (raw.length > limit) fail('DEPLOYMENT_JSON_SIZE');
    const value = parseJsonBytes(raw, 'DEPLOYMENT_JSON_INVALID', 'deployment');
    if (!object(value)) fail('DEPLOYMENT_JSON_INVALID');
    return value;
}
async function plain(input: string, directory: boolean): Promise<string> {
    if (!path.isAbsolute(input) || path.normalize(input) !== input || input.split(/[\\/]/).includes('..')
        || input.includes('\0') || (process.platform === 'win32' && input.startsWith('\\\\'))) fail('DEPLOYMENT_PATH_INVALID');
    let cursor = path.parse(input).root;
    for (const part of input.slice(cursor.length).split(path.sep).filter(Boolean)) {
        cursor = path.join(cursor, part);
        const st = await lstat(cursor);
        if (st.isSymbolicLink() || (((st as typeof st & { attributes?: number }).attributes ?? 0) & 0x400)) fail('DEPLOYMENT_PATH_INVALID');
        const resolved = await realpath(cursor);
        if (resolved.toLowerCase() !== cursor.toLowerCase()) fail('DEPLOYMENT_PATH_INVALID');
    }
    const st = await lstat(input);
    if (directory ? !st.isDirectory() : !st.isFile()) fail('DEPLOYMENT_PATH_INVALID');
    return input;
}
async function readPlain(input: string, max = LIMIT): Promise<Buffer> {
    await plain(input, false);
    const before = await lstat(input);
    if (before.size > max) fail('DEPLOYMENT_FILE_SIZE');
    const raw = await readFile(input); const after = await lstat(input);
    if (before.size !== raw.length || before.size !== after.size || before.mtimeMs !== after.mtimeMs || before.ino !== after.ino) fail('DEPLOYMENT_FILE_CHANGED');
    return raw;
}
async function hashPlainFile(filename: string, expectedSize: number): Promise<string> {
    await plain(filename, false);
    const before = await lstat(filename);
    if (before.size !== expectedSize) fail('DEPLOYMENT_RUNTIME_INVALID');
    const handle = await open(filename, 'r');
    try {
        const identity = (st: typeof before) => `${st.dev}:${st.ino}:${st.size}:${st.mtimeMs}:${st.mode}`;
        if (identity(await handle.stat()) !== identity(before)) fail('DEPLOYMENT_RUNTIME_INVALID');
        const digest = createHash('sha256'); const buffer = Buffer.allocUnsafe(1024 * 1024); let offset = 0;
        while (offset < before.size) {
            const { bytesRead } = await handle.read(buffer, 0, Math.min(buffer.length, before.size - offset), offset);
            if (!bytesRead) fail('DEPLOYMENT_RUNTIME_INVALID');
            digest.update(buffer.subarray(0, bytesRead)); offset += bytesRead;
        }
        if (identity(await handle.stat()) !== identity(before) || identity(await lstat(filename)) !== identity(before))
            fail('DEPLOYMENT_RUNTIME_INVALID');
        return digest.digest('hex');
    } finally { await handle.close(); }
}
function hash(raw: Buffer): string { return createHash('sha256').update(raw).digest('hex'); }
function boundedString(value: unknown, max: number): value is string { return typeof value === 'string' && value.length > 0 && value.length <= max; }
function validName(value: unknown): value is string {
    return typeof value === 'string' && [...value].length >= 1 && [...value].length <= 60
        && /^[\p{L}\p{M}\p{N}\p{P}\p{S} ]+$/u.test(value) && value.trim() === value;
}
export async function runChild(exe: string, args: string[], env?: NodeJS.ProcessEnv, onProgress?: (progress: HelperProgress) => void, maxOutput = LIMIT): Promise<Obj> {
    if (!Number.isSafeInteger(maxOutput) || maxOutput < LIMIT || maxOutput > 8 * 1024 * 1024) fail('DEPLOYMENT_OUTPUT_LIMIT_INVALID');
    return new Promise((resolve, reject) => {
        const child = spawn(exe, args, { windowsHide: true, shell: false, stdio: ['ignore', 'pipe', 'pipe'], env });
        let output = Buffer.alloc(0); let overflow = false;
        child.stdout.on('data', (part: Buffer) => { if (output.length + part.length > maxOutput) overflow = true; else output = Buffer.concat([output, part]); });
        const parser = progressParser(onProgress ?? (() => {}));
        child.stderr.on('data', (part: Buffer) => parser.write(part));
        child.on('error', reject);
        child.on('close', code => {
            try {
                parser.end();
                if (code !== 0 || overflow) fail('DEPLOYMENT_HELPER_FAILED');
                const lines = output.toString('utf8').trim().split(/\r?\n/);
                resolve(parse(Buffer.from(lines.at(-1) ?? '', 'utf8'), maxOutput));
            } catch (error) { reject(error); }
        });
    });
}
function systemPowerShell(): string {
    const root = process.env.SystemRoot;
    if (process.platform !== 'win32' || !root || !path.isAbsolute(root)) fail('DEPLOYMENT_WINDOWS_REQUIRED');
    return path.join(root, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
}
function cleanEnvironment(): NodeJS.ProcessEnv {
    return Object.fromEntries(Object.entries(process.env).filter(([key]) => key.toUpperCase() !== 'PSMODULEPATH'));
}
async function tokenSid(): Promise<string> {
    const result = await runChild(systemPowerShell(), ['-NoProfile', '-EP', 'Bypass', '-Command',
        "$s=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value; @{sid=$s}|ConvertTo-Json -Compress"], cleanEnvironment());
    if (typeof result.sid !== 'string' || !SID.test(result.sid)) fail('DEPLOYMENT_SID_INVALID');
    return result.sid;
}
export class DeploymentSetup {
    private entries: Entry[] = []; private active: string | null = null; private loaded = false;
    private client: string | null = null; private data: string | null = null; private pending: Prepared | null = null;
    private pendingClient: string | null = null; private pendingExisting: Entry | null = null;
    private pendingRestoreSha: string | null = null;
    private setupComplete = false;
    private clientVersion: string | null = null; private pendingClientVersion: string | null = null;
    private metadata = new Map<string, { nickname: string | null; level: number | null; updatedAt: string | null; lastUsedLabel: string; metadataError: boolean; origin: 'inherited' | 'new' | null }>();
    private state: DeploymentSetupStatus['state'] = 'idle'; private stage: string | null = null; private errorText: string | null = null;
    private supported = false; private busy = false;
    private progress: { percent: number; detail: string | null } | null = null;
    private startedAt: number | null = null; private endedAt: number | null = null; private generation = 0;
    private updateProgress(percent: number, stage: string, detail: string | null = null): void {
        if (this.progress && percent < this.progress.percent) return;
        this.progress = { percent, detail }; this.stage = stage;
    }
    private committedAttempt: { name: string; skipPrologue: boolean } | null = null;
    private backupCandidate: { archive: string; sha: string; active: string | null; inspection: SaveBackupInspection } | null = null;
    constructor(private readonly options: DeploymentSetupOptions) {}
    async sqliteActivationInputs(): Promise<{ python: string; helper: string; bundleRoot: string; bundleSha256: string }> {
        const bundle = await this.bundle(true);
        const raw = await readPlain(path.join(bundle.root, 'bundle-manifest.json'), 16 * 1024 * 1024);
        if (hash(raw) !== bundle.sha) fail('DEPLOYMENT_BUNDLE_HASH');
        const document = parseJsonBytes(raw, 'DEPLOYMENT_MANIFEST_INVALID', 'bundle') as Obj;
        const rows = document.files as Obj[];
        const helperName = 'application/tools/deploy/activate_sqlite_instance.py';
        if (!rows.some(row => row.path === helperName && row.role === 'deploy_helper')) fail('DEPLOYMENT_ACTIVATOR_MISSING');
        // The activator imports storage and validation modules from application.
        // Verify the complete code closure, in addition to the runtime/helpers.
        for (const row of rows) {
            const relative = row.path as string;
            if (relative.toLowerCase().startsWith('application/')) {
                if (await hashPlainFile(path.join(bundle.root, ...relative.split('/')), row.size as number) !== row.sha256)
                    fail('DEPLOYMENT_ACTIVATOR_PIN');
            }
        }
        return { python: bundle.python, helper: path.join(bundle.root, ...helperName.split('/')),
            bundleRoot: bundle.root, bundleSha256: bundle.sha };
    }
    private async bundle(verifyRuntime = false, onRuntime?: (completed: number, total: number) => void): Promise<Bundle> {
        const descriptor = this.options.descriptorPath;
        if (!descriptor) fail('DEPLOYMENT_BUNDLE_UNAVAILABLE');
        const d = parse(await readPlain(descriptor));
        if (!exact(d, ['version', 'bundle']) || d.version !== 2 || !object(d.bundle)
            || !exact(d.bundle, ['directory', 'manifestSha256']) || d.bundle.directory !== 'first-run-bundle'
            || typeof d.bundle.manifestSha256 !== 'string' || !SHA.test(d.bundle.manifestSha256)) fail('DEPLOYMENT_DESCRIPTOR_INVALID');
        const root = await plain(path.join(path.dirname(descriptor), 'first-run-bundle'), true);
        const raw = await readPlain(path.join(root, 'bundle-manifest.json'), 16 * 1024 * 1024);
        if (hash(raw) !== d.bundle.manifestSha256) fail('DEPLOYMENT_BUNDLE_HASH');
        const m = parseJsonBytes(raw, 'DEPLOYMENT_MANIFEST_INVALID', 'bundle');
        if (!object(m) || m.format_version !== 1 || !Array.isArray(m.files) || !object(m.runtime)
            || !object(m.runtime.executable) || typeof m.runtime.executable.path !== 'string'
            || typeof m.runtime.executable.sha256 !== 'string' || !SHA.test(m.runtime.executable.sha256)) fail('DEPLOYMENT_MANIFEST_INVALID');
        const rows = new Map<string, Obj>(); const foldedPaths = new Set<string>();
        for (const row of m.files) {
            if (!object(row) || !exact(row, ['path', 'sha256', 'size', 'role']) || typeof row.path !== 'string'
                || !/^[A-Za-z0-9_.+\-/]+$/.test(row.path) || row.path.startsWith('/') || row.path.split('/').some(p => !p || p === '.' || p === '..')
                || typeof row.sha256 !== 'string' || !SHA.test(row.sha256) || !Number.isSafeInteger(row.size)
                || (row.size as number) < 0 || typeof row.role !== 'string' || rows.has(row.path)
                || foldedPaths.has(row.path.toLowerCase())) fail('DEPLOYMENT_MANIFEST_INVALID');
            rows.set(row.path, row); foldedPaths.add(row.path.toLowerCase());
        }
        const check = async (relative: string, expected?: string) => {
            const row = rows.get(relative); if (!row || (expected && row.sha256 !== expected)) fail('DEPLOYMENT_MANIFEST_REFERENCE');
            const full = path.join(root, ...relative.split('/'));
            const bytes = await readPlain(full, 512 * 1024 * 1024);
            if (bytes.length !== row.size || hash(bytes) !== row.sha256) fail('DEPLOYMENT_HELPER_HASH');
            return full;
        };
        if (m.runtime.executable.path !== 'runtime/python.exe' || rows.get('runtime/python.exe')?.role !== 'runtime') fail('DEPLOYMENT_MANIFEST_REFERENCE');
        if (verifyRuntime) {
            if (m.runtime.root !== 'runtime' || !Array.isArray(m.runtime.files) || !m.runtime.files.length)
                fail('DEPLOYMENT_RUNTIME_INVALID');
            const expected = new Map<string, Obj>();
            for (const item of m.runtime.files) {
                if (!object(item) || !exact(item, ['path', 'sha256', 'size']) || typeof item.path !== 'string'
                    || !item.path.startsWith('runtime/') || expected.has(item.path)) fail('DEPLOYMENT_RUNTIME_INVALID');
                const row = rows.get(item.path);
                if (!row || row.role !== 'runtime' || row.sha256 !== item.sha256 || row.size !== item.size)
                    fail('DEPLOYMENT_RUNTIME_INVALID');
                expected.set(item.path, item);
            }
            const runtimeRows = [...rows.entries()].filter(([name, row]) => row.role === 'runtime' || name.startsWith('runtime/'));
            if (runtimeRows.length !== expected.size || runtimeRows.some(([name, row]) => row.role !== 'runtime' || !expected.has(name)))
                fail('DEPLOYMENT_RUNTIME_INVALID');
            const actual = new Set<string>();
            const walk = async (directory: string): Promise<void> => {
                await plain(directory, true);
                for (const child of await readdir(directory, { withFileTypes: true })) {
                    const full = path.join(directory, child.name);
                    if (child.isDirectory()) await walk(full);
                    else {
                        await plain(full, false);
                        const name = path.relative(root, full).split(path.sep).join('/');
                        if (!expected.has(name) || actual.has(name)) fail('DEPLOYMENT_RUNTIME_INVALID');
                        actual.add(name);
                    }
                }
            };
            await walk(path.join(root, 'runtime'));
            if (actual.size !== expected.size) fail('DEPLOYMENT_RUNTIME_INVALID');
            let completed = 0; onRuntime?.(0, expected.size);
            for (const [relative, row] of expected) {
                if (await hashPlainFile(path.join(root, ...relative.split('/')), row.size as number) !== row.sha256)
                    fail('DEPLOYMENT_RUNTIME_INVALID');
                onRuntime?.(++completed, expected.size);
            }
        }
        const python = await check(m.runtime.executable.path, m.runtime.executable.sha256);
        const factory = await check('application/tools/deploy/first_run.py');
        const trust = await check('application/tools/deploy/device-library.ps1');
        await check('application/tools/deploy/device-certificates.ps1');
        for (const [relative, row] of rows) {
            if (row.role === 'deploy_helper' || relative.startsWith('application/tools/deploy/')) await check(relative);
        }
        const metadata = await check('application/tools/deploy/settings_metadata.py');
        return { root, sha: d.bundle.manifestSha256, python, pythonSha256: m.runtime.executable.sha256, factory, trust, metadata };
    }
    private async verifyEntry(entry: Entry, sid: string): Promise<LocalGameConfigurationInput> {
        if (!UUID.test(entry.id) || !validName(entry.name) || !SHA.test(entry.runtimeSha256)) fail('DEPLOYMENT_ENTRY_INVALID');
        const raw = await readPlain(entry.runtimePath);
        if (hash(raw) !== entry.runtimeSha256) fail('DEPLOYMENT_RUNTIME_HASH');
        const config = await (this.options.readConfiguration ?? readLocalGameConfiguration)(entry.runtimePath);
        const expectedProfile = path.join(path.dirname(entry.runtimePath), 'profile.json');
        if (config.profilePath !== expectedProfile) fail('DEPLOYMENT_IDENTITY_INVALID');
        const profile = parse(await readPlain(config.profilePath));
        if (!object(profile.deployment_instance) || typeof profile.deployment_instance.path !== 'string') fail('DEPLOYMENT_IDENTITY_INVALID');
        const deployment = parse(await readPlain(profile.deployment_instance.path));
        if (deployment.installation_id !== entry.id || deployment.current_user_sid !== sid) fail('DEPLOYMENT_IDENTITY_INVALID');
        return config;
    }
    private async load(): Promise<void> {
        if (this.loaded) return;
        this.supported = await this.bundle().then(() => true, () => false);
        let raw: Buffer; try { raw = await readPlain(this.options.catalogPath); } catch (e) {
            if ((e as NodeJS.ErrnoException)?.code !== 'ENOENT') throw e;
            this.loaded = true; return;
        }
        const catalog = parse(raw);
        if (!((catalog.format_version === 1 && exact(catalog, ['format_version', 'active_id', 'entries']))
            || (catalog.format_version === 2 && exact(catalog, ['format_version', 'active_id', 'entries', 'setup_complete', 'client_directory', 'data_parent'])
                && typeof catalog.setup_complete === 'boolean'
                && (catalog.client_directory === null || typeof catalog.client_directory === 'string')
                && (catalog.data_parent === null || typeof catalog.data_parent === 'string')))
            || !Array.isArray(catalog.entries) || catalog.entries.length > 100
            || !(catalog.active_id === null || typeof catalog.active_id === 'string')) fail('DEPLOYMENT_CATALOG_INVALID');
        const entries: Entry[] = [];
        for (const item of catalog.entries) {
            if (!object(item) || !exact(item, ['id', 'name', 'runtimePath', 'runtimeSha256'])
                || typeof item.id !== 'string' || typeof item.name !== 'string' || typeof item.runtimePath !== 'string'
                || typeof item.runtimeSha256 !== 'string' || entries.some(e => e.id === item.id)) fail('DEPLOYMENT_CATALOG_INVALID');
            const entry = item as Entry;
            if (!UUID.test(entry.id) || !validName(entry.name) || !SHA.test(entry.runtimeSha256) || !path.isAbsolute(entry.runtimePath)) fail('DEPLOYMENT_CATALOG_INVALID');
            entries.push(entry);
        }
        if (catalog.active_id !== null && !entries.some(e => e.id === catalog.active_id)) fail('DEPLOYMENT_CATALOG_INVALID');
        this.entries = entries; this.active = catalog.active_id as string | null;
        this.setupComplete = catalog.format_version === 2 ? catalog.setup_complete as boolean : this.active !== null;
        if (catalog.format_version === 2) {
            this.client = catalog.client_directory as string | null; this.data = catalog.data_parent as string | null;
        } else if (this.active) {
            try { this.client = await this.entryClient(entries.find(e => e.id === this.active)!); } catch { /* individual entry may be damaged */ }
        }
        this.loaded = true;
    }
    private async save(entries: Entry[], active: string | null, client = this.client, data = this.data, setupComplete = this.setupComplete): Promise<void> {
        const file = this.options.catalogPath; const temporary = `${file}.${randomUUID()}.tmp`;
        const contents = JSON.stringify({ format_version: 2, active_id: active, entries, setup_complete: setupComplete, client_directory: client, data_parent: data });
        await withCatalogWriteLock(file, async () => {
        if (this.options.replaceCatalog) await this.options.replaceCatalog(file, contents);
        else {
            let created = false;
            try {
                await writeFile(temporary, contents, { flag: 'wx' });
                created = true;
                await rename(temporary, file);
            } catch (error) {
                // Do not unlink a colliding file this operation did not create.
                if (created) await unlink(temporary).catch(() => {});
                throw error;
            }
        }
        });
        this.entries = entries; this.active = active; this.client = client; this.data = data; this.setupComplete = setupComplete;
    }
    async status(): Promise<DeploymentSetupStatus> {
        await this.load(); return { supported: this.supported, needsSetup: !this.setupComplete && !this.options.legacyConfigured, busy: this.busy,
            state: this.state, stage: this.stage, errorText: this.errorText,
            progress: this.progress && this.startedAt !== null ? { ...this.progress, elapsedSeconds: Math.max(0, Math.floor(((this.endedAt ?? Date.now()) - this.startedAt) / 1000)) } : null, clientDirectory: this.client,
            clientLabel: this.client ? path.basename(this.client) : null, dataDirectory: this.data,
            pendingClientDirectory: this.pendingClient, clientVersion: this.clientVersion, pendingClientVersion: this.pendingClientVersion,
            saves: [...this.entries, ...(this.pendingExisting ? [this.pendingExisting] : [])].map(e => ({ id: e.id, name: e.name, ...(this.metadata.get(e.id) ?? { nickname: null, level: null, lastUsedLabel: '', updatedAt: null, metadataError: true, origin: null }) })), activeSaveId: this.active,
            pendingPreparation: this.pending ? { name: this.pending.entry.name, skipPrologue: this.pending.skipPrologue } : null };
    }
    async activeRuntime(): Promise<string | null> {
        await this.load();
        const entry = this.entries.find(e => e.id === this.active);
        if (!entry) return null;
        await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)());
        return entry.runtimePath;
    }
    isBusy(): boolean { return this.busy; }
    private assertIdle(): void { if (this.busy) fail('DEPLOYMENT_BUSY'); }
    private assertNoPreparedSave(): void { if (this.pending) fail('DEPLOYMENT_PENDING_MISMATCH'); }
    async chooseClient(): Promise<DeploymentSetupStatus> {
        await this.load(); this.assertIdle(); this.assertNoPreparedSave(); this.busy = true;
        try { const selected = await this.options.chooseDirectory('选择游戏客户端目录'); if (selected) { this.pendingClient = await plain(selected, true); this.pendingClientVersion = null; try { this.pendingClientVersion = await this.identifyClient(this.pendingClient); } catch { /* unrecognized selection stays unknown */ } } }
        finally { this.busy = false; }
        return this.status();
    }
    private async entryClient(entry: Entry): Promise<string> {
        const config = await (this.options.readConfiguration ?? readLocalGameConfiguration)(entry.runtimePath);
        const profile = parse(await readPlain(config.profilePath));
        if (!object(profile.deployment_instance) || typeof profile.deployment_instance.path !== 'string') fail('DEPLOYMENT_IDENTITY_INVALID');
        const deployment = parse(await readPlain(profile.deployment_instance.path));
        if (typeof deployment.client_root !== 'string') fail('DEPLOYMENT_IDENTITY_INVALID');
        return deployment.client_root;
    }
    async cancelClient(): Promise<DeploymentSetupStatus> { await this.load(); this.assertIdle(); this.assertNoPreparedSave(); this.pendingClient = null; this.pendingClientVersion = null; return this.status(); }
    private async helper(mode: string, args: string[], verified?: LocalGameConfigurationInput): Promise<Obj> {
        let bundle = await this.bundle();
        let configuration = verified;
        if (!configuration && this.entries.length) {
            const candidates = [...this.entries].sort((a, b) => Number(b.id === this.active) - Number(a.id === this.active));
            for (const entry of candidates) {
                try { configuration = await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)()); break; }
                catch { /* A damaged save is not a trusted interpreter source. */ }
            }
        }
        let python: string | null = null;
        if (configuration && configuration.pythonSha256 === bundle.pythonSha256 && typeof configuration.pythonPath === 'string') {
            try {
                const size = (await lstat(configuration.pythonPath)).size;
                if (await hashPlainFile(configuration.pythonPath, size) === configuration.pythonSha256) python = configuration.pythonPath;
            } catch { /* Fall back to the fully verified bundled runtime. */ }
        }
        if (!python) { bundle = await this.bundle(true); python = bundle.python; }
        return (this.options.run ?? runChild)(python, ['-B', '-I', '-X', 'utf8', bundle.metadata, mode,
            '--bundle', bundle.root, '--bundle-sha', bundle.sha, ...(python !== bundle.python ? ['--external-runtime'] : []), ...args]);
    }
    private async identifyClient(client: string): Promise<string> {
        if (this.options.identifyClient) return this.options.identifyClient(client);
        const inventory = await inventoryClient(client);
        const identity = inventory.identity;
        if (identity.versionName !== 'v5.3.1' || identity.appVersion !== 307 || identity.buildCode !== 321) fail('DEPLOYMENT_CLIENT_UNSUPPORTED');
        const result = await this.helper('identify', ['--client', client]);
        const version = result.client_build === 'native-hotfix-20261020-307-321' ? 308 : result.client_build === 'baseline-307-321' ? 307 : null;
        if (result.valid !== true || version === null) fail('DEPLOYMENT_CLIENT_UNSUPPORTED');
        return `${identity.versionName} · 客户端${version} / 资源${identity.buildCode}`;
    }
    private async rebind(entry: Entry, client: string): Promise<Entry> {
        const config = await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)());
        if (await this.entryClient(entry) === client) return entry;
        const result = await this.helper('rebind', ['--runtime', entry.runtimePath, '--runtime-sha', entry.runtimeSha256, '--client', client], config);
        if (result.valid !== true || typeof result.runtime_path !== 'string' || typeof result.runtime_sha256 !== 'string'
            || !SHA.test(result.runtime_sha256)) fail('DEPLOYMENT_REBIND_INVALID');
        const rebound = { ...entry, runtimePath: result.runtime_path, runtimeSha256: result.runtime_sha256 };
        await this.verifyEntry(rebound, await (this.options.currentSid ?? tokenSid)());
        if (await this.entryClient(rebound) !== client) fail('DEPLOYMENT_REBIND_INVALID');
        return rebound;
    }
    async saveClient(): Promise<DeploymentSetupStatus> {
        await this.load(); this.assertIdle(); this.assertNoPreparedSave(); this.busy = true;
        try {
            if (!this.pendingClient || !this.pendingClientVersion) fail('DEPLOYMENT_CLIENT_REQUIRED');
            await this.options.assertSwitchAllowed();
            const client = this.pendingClient; const version = this.pendingClientVersion;
            const active = this.entries.find(e => e.id === this.active);
            if (active && this.client === client && await this.entryClient(active) === client) {
                // Same binding is already durable; no new files or commit are needed.
            } else if (active) {
                const rebound = await this.rebind(active, client);
                await this.options.assertSwitchAllowed();
                let committed = false;
                await this.options.activate(rebound.runtimePath, async () => {
                    if (committed) fail('DEPLOYMENT_COMMIT_DUPLICATE');
                    await this.save(this.entries.map(e => e.id === rebound.id ? rebound : e), this.active, client);
                    committed = true;
                });
                if (!committed) fail('DEPLOYMENT_COMMIT_MISSING');
            } else if (this.client !== client) await this.save(this.entries, this.active, client);
            this.clientVersion = version; this.pendingClient = null; this.pendingClientVersion = null;
        } finally { this.busy = false; }
        return this.status();
    }
    private async readMetadata(entry: Entry): Promise<void> {
        try {
            const config = await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)());
            const profileRaw = await readPlain(config.profilePath);
            const profile = parse(profileRaw);
            let result: Obj;
            if (profile.format_version === 4) {
                if (hash(profileRaw) !== config.profileSha256) fail('DEPLOYMENT_PROFILE_HASH');
                if (!object(profile.launch_files) || typeof profile.launch_files['tools/deploy/save_storage.py'] !== 'string')
                    fail('DEPLOYMENT_METADATA_INVALID');
                const helper = path.join(config.repositoryRoot, 'tools', 'deploy', 'save_storage.py');
                if (hash(await readPlain(helper, 1024 * 1024)) !== profile.launch_files['tools/deploy/save_storage.py'])
                    fail('DEPLOYMENT_METADATA_INVALID');
                const size = (await lstat(config.pythonPath)).size;
                if (await hashPlainFile(config.pythonPath, size) !== config.pythonSha256) fail('DEPLOYMENT_METADATA_INVALID');
                const args = ['-I', '-S', '-B', '-X', 'utf8', helper, '--profile', config.profilePath,
                    '--profile-sha', config.profileSha256, '--display-metadata'];
                if (this.options.run) result = await this.options.run(config.pythonPath, args);
                else {
                    const { stdout } = await execFileAsync(config.pythonPath, args,
                        { windowsHide: true, timeout: 10000, maxBuffer: 16384, encoding: 'utf8' });
                    result = parse(Buffer.from(stdout, 'utf8'));
                }
                if (!exact(result, ['verified', 'revision', 'transactionCount', 'updatedAt', 'valid', 'nickname', 'level', 'origin', 'updated_at_ms'])
                    || result.verified !== true) fail('DEPLOYMENT_METADATA_INVALID');
            } else {
                result = await this.helper('metadata', ['--runtime', entry.runtimePath, '--runtime-sha', entry.runtimeSha256], config);
            }
            if (result.valid !== true || typeof result.nickname !== 'string' || !Number.isSafeInteger(result.level)
                || typeof result.updated_at_ms !== 'number' || !Number.isFinite(result.updated_at_ms)
                || !(result.origin === null || result.origin === 'new' || result.origin === 'inherited')) fail('DEPLOYMENT_METADATA_INVALID');
            const updatedAt = new Date(result.updated_at_ms).toISOString();
            this.metadata.set(entry.id, { nickname: result.nickname, level: result.level as number, updatedAt,
                lastUsedLabel: `文件更新 ${new Date(result.updated_at_ms).toLocaleString()}`, metadataError: false, origin: result.origin });
        } catch { this.metadata.delete(entry.id); }
    }
    async refreshMetadata(): Promise<DeploymentSetupStatus> {
        await this.load(); this.assertIdle(); this.busy = true;
        try {
            this.clientVersion = null;
            if (this.client) try { this.clientVersion = await this.identifyClient(this.client); } catch { /* unknown */ }
            for (const entry of [...this.entries, ...(this.pendingExisting ? [this.pendingExisting] : [])]) await this.readMetadata(entry);
        } finally { this.busy = false; }
        return this.status();
    }
    async chooseData(): Promise<DeploymentSetupStatus> {
        await this.load(); this.assertIdle(); this.assertNoPreparedSave(); this.busy = true;
        try { const selected = await this.options.chooseDirectory('选择存档所在父目录'); if (selected) { const data = await plain(selected, true); if (this.setupComplete) await this.save(this.entries, this.active, this.client, data); else this.data = data; } }
        finally { this.busy = false; }
        return this.status();
    }
    async addExisting(): Promise<DeploymentSetupStatus> {
        await this.load(); this.assertIdle(); this.assertNoPreparedSave(); this.busy = true;
        try {
            const selected = await this.options.chooseDirectory('选择已有存档实例目录');
            if (selected) {
                const root = await plain(selected, true); const runtimePath = path.join(root, 'control', 'desktop-runtime.json');
                const runtimeSha256 = hash(await readPlain(runtimePath)); const config = await (this.options.readConfiguration ?? readLocalGameConfiguration)(runtimePath);
                const profile = parse(await readPlain(config.profilePath)); if (!object(profile.deployment_instance) || typeof profile.deployment_instance.path !== 'string') fail('DEPLOYMENT_IDENTITY_INVALID');
                const deployment = parse(await readPlain(profile.deployment_instance.path));
                if (typeof deployment.installation_id !== 'string' || !UUID.test(deployment.installation_id)) fail('DEPLOYMENT_IDENTITY_INVALID');
                let name = path.basename(root); const savePath = path.join(root, 'control', 'save.json');
                try { const save = parse(await readPlain(savePath)); if (!exact(save, ['format_version', 'id', 'name', 'skip_prologue', 'created_utc', 'runtime']) || save.format_version !== 1 || typeof save.skip_prologue !== 'boolean' || !boundedString(save.created_utc, 40) || save.id !== deployment.installation_id || !validName(save.name)
                    || !object(save.runtime) || !exact(save.runtime, ['path', 'sha256']) || save.runtime.path !== runtimePath || save.runtime.sha256 !== runtimeSha256) fail('DEPLOYMENT_SAVE_INVALID'); name = save.name; }
                catch (error) { if ((error as NodeJS.ErrnoException)?.code !== 'ENOENT') throw error; }
                const entry = { id: deployment.installation_id, name, runtimePath, runtimeSha256 };
                await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)());
                if (this.entries.some(e => e.id === entry.id)) fail('DEPLOYMENT_SAVE_DUPLICATE');
                if (!this.setupComplete && !this.options.legacyConfigured) this.pendingExisting = entry;
                else await this.save([...this.entries, entry], this.active);
                await this.readMetadata(entry);
            }
        } finally { this.busy = false; }
        return this.status();
    }
    private async trust(bundle: Bundle, prepared: Prepared): Promise<void> {
        const run = this.options.run ?? runChild; const parent = path.dirname(prepared.libraryRoot);
        const args = (mode: string) => ['-NoProfile', '-EP', 'Bypass', '-File', bundle.trust, '-Mode', mode,
            '-ParentDirectory', parent, '-ExpectedSid', prepared.sid, '-CertificateDirectory', prepared.certificateDirectory];
        const verify = (result: Obj): boolean => {
            if (result.valid !== true || result.sid !== prepared.sid || result.library_root !== prepared.libraryRoot || !Array.isArray(result.trust)
                || result.library_id !== prepared.libraryId || result.trust.length !== 2 || prepared.certificates.length !== 2
                || new Set(prepared.certificates.map(c => c.dns)).size !== 2
                || new Set(prepared.certificates.map(c => c.thumbprint)).size !== 2) fail('DEPLOYMENT_TRUST_INVALID');
            for (const cert of prepared.certificates) {
                if (!boundedString(cert.dns, 253) || typeof cert.thumbprint !== 'string' || !/^[0-9A-F]{40}$/.test(cert.thumbprint)
                    || typeof cert.public_der_sha256 !== 'string' || !SHA.test(cert.public_der_sha256)) fail('DEPLOYMENT_TRUST_INVALID');
                const rows = result.trust.filter((row: unknown) => object(row) && row.host === cert.dns && row.thumbprint === cert.thumbprint && row.public_der_sha256 === cert.public_der_sha256);
                if (rows.length !== 1 || typeof rows[0].installed !== 'boolean') fail('DEPLOYMENT_TRUST_INVALID');
            }
            return result.trust.every((row: Obj) => row.installed === true);
        };
        if (!verify(await run(systemPowerShell(), args('TrustPreview'), cleanEnvironment()))) {
            this.state = 'confirming'; this.stage = '等待系统确认本地证书';
            if (!verify(await run(systemPowerShell(), args('TrustInstall'), cleanEnvironment()))) fail('DEPLOYMENT_TRUST_INVALID');
        }
    }
    async prepare(input: DeploymentRequest): Promise<DeploymentSetupStatus> {
        return this.prepareInternal(input, null);
    }
    private backupResult(): SaveBackupResult {
        return { inspection: this.backupCandidate ? { ...this.backupCandidate.inspection } : null,
            exportedFileLabel: null, restoredSaveId: null };
    }
    private async backupHelper(filename: 'save_archive.py' | 'save_inventory.py' = 'save_archive.py'): Promise<{ python: string; helper: string; work: string }> {
        const trusted = await this.sqliteActivationInputs();
        const raw = await readPlain(path.join(trusted.bundleRoot, 'bundle-manifest.json'), 16 * 1024 * 1024);
        if (hash(raw) !== trusted.bundleSha256) fail('DEPLOYMENT_BUNDLE_HASH');
        const manifest = parseJsonBytes(raw, 'DEPLOYMENT_MANIFEST_INVALID', 'bundle') as Obj;
        const relative = `application/tools/deploy/${filename}`;
        if (!(manifest.files as Obj[]).some(row => row.path === relative && row.role === 'deploy_helper'))
            fail('DEPLOYMENT_BACKUP_HELPER_MISSING');
        const work = path.join(path.dirname(this.options.catalogPath), 'save-backup-work');
        await plain(path.dirname(this.options.catalogPath), true);
        try { await mkdir(work); } catch (error) { if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error; }
        await plain(work, true);
        return { python: trusted.python, helper: path.join(trusted.bundleRoot, ...relative.split('/')), work };
    }
    async readInventory(): Promise<SaveInventory> {
        await this.load(); this.assertIdle(); this.busy = true;
        try {
            const entry = this.entries.find(row => row.id === this.active);
            if (!entry) fail('DEPLOYMENT_SAVE_UNKNOWN');
            const config = await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)());
            const trusted = await this.backupHelper('save_inventory.py');
            const result = await (this.options.run ?? runChild)(trusted.python,
                ['-B', '-I', '-X', 'utf8', trusted.helper, '--profile', config.profilePath, '--profile-sha', config.profileSha256],
                undefined, undefined, 4 * 1024 * 1024);
            if (!isSaveInventory(result) || result.saveId !== entry.id) fail('DEPLOYMENT_INVENTORY_RESULT_INVALID');
            return result;
        } finally { this.busy = false; }
    }
    async exportBackup(): Promise<SaveBackupResult> {
        await this.load(); this.assertIdle(); this.assertNoPreparedSave(); this.busy = true;
        try {
            await this.options.assertSwitchAllowed();
            const entry = this.entries.find(row => row.id === this.active);
            if (!entry) fail('DEPLOYMENT_SAVE_UNKNOWN');
            const config = await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)());
            const destination = await this.options.chooseBackupDestination?.(entry.name);
            if (!destination) return this.backupResult();
            const trusted = await this.backupHelper();
            const result = await (this.options.run ?? runChild)(trusted.python,
                ['-B', '-I', '-X', 'utf8', trusted.helper, 'export', '--profile', config.profilePath,
                    '--profile-sha', config.profileSha256, '--work-root', trusted.work, '--destination', destination, '--name', entry.name]);
            if (result.verified !== true || result.path !== destination || typeof result.sha256 !== 'string'
                || !SHA.test(result.sha256)) fail('DEPLOYMENT_BACKUP_RESULT_INVALID');
            return { ...this.backupResult(), exportedFileLabel: path.basename(destination) };
        } finally { this.busy = false; }
    }
    async chooseBackup(): Promise<SaveBackupResult> {
        await this.load(); this.assertIdle(); this.assertNoPreparedSave(); this.busy = true;
        // Clear the old candidate before any async work: failed validation must
        // never leave an earlier file enabled for an accidental restore.
        this.backupCandidate = null;
        try {
            const archive = await this.options.chooseBackupFile?.();
            if (!archive) return this.backupResult();
            const trusted = await this.backupHelper();
            const value = await (this.options.run ?? runChild)(trusted.python,
                ['-B', '-I', '-X', 'utf8', trusted.helper, 'inspect', '--archive', archive, '--work-root', trusted.work, '--check-runtime']);
            if (value.verified !== true || typeof value.archive_sha256 !== 'string' || !SHA.test(value.archive_sha256)
                || typeof value.name !== 'string' || !value.name || value.name.length > 120 || !object(value.metadata)
                || typeof value.metadata.nickname !== 'string' || value.metadata.nickname.length > 512
                || !Number.isSafeInteger(value.metadata.level) || (value.metadata.level as number) < 0
                || typeof value.created_utc !== 'string' || !Number.isFinite(Date.parse(value.created_utc)))
                fail('DEPLOYMENT_BACKUP_RESULT_INVALID');
            const inspection: SaveBackupInspection = { name: value.name, nickname: value.metadata.nickname,
                level: value.metadata.level as number, createdLabel: new Date(value.created_utc).toLocaleString('zh-CN'),
                fileLabel: path.basename(archive), verified: value.runtime_compatible === true };
            this.backupCandidate = { archive, sha: value.archive_sha256, active: this.active, inspection };
            return this.backupResult();
        } finally { this.busy = false; }
    }
    async clearBackup(): Promise<SaveBackupResult> {
        await this.load(); this.assertIdle(); this.assertNoPreparedSave();
        this.backupCandidate = null; return this.backupResult();
    }
    async restoreBackup(): Promise<SaveBackupResult> {
        const candidate = this.backupCandidate;
        if (!candidate || !candidate.inspection.verified || candidate.active !== this.active) fail('DEPLOYMENT_BACKUP_SELECTION_CHANGED');
        const base = [...candidate.inspection.name].slice(0, 48).join('');
        const name = validName(base) ? `${base}（恢复）` : '恢复的本地存档';
        await this.prepareInternal({ mode: 'new', name, skipPrologue: false }, candidate);
        this.backupCandidate = null;
        return { ...this.backupResult(), restoredSaveId: this.active };
    }
    private async prepareInternal(input: DeploymentRequest, restore: { archive: string; sha: string } | null): Promise<DeploymentSetupStatus> {
        await this.load(); this.assertIdle(); const request = normalizeDeploymentRequest(input); this.busy = true;
        this.state = 'preparing'; this.errorText = null; this.startedAt = Date.now(); this.endedAt = null;
        this.progress = null; const generation = ++this.generation;
        this.updateProgress(0, '正在检查运行环境');
        const update = (percent: number, stage: string, detail: string | null = null) => {
            if (this.generation === generation && this.busy && this.state === 'preparing') this.updateProgress(percent, stage, detail);
        };
        let helperActive = true;
        const onProgress = (item: HelperProgress) => {
            if (!helperActive || item.version !== 1) return;
            const ranges = {
                bundle: [10, 25, '正在校验准备文件'], engine: [25, 60, '正在准备运行文件'],
                'inspect-client': [60, 68, '正在检查客户端'], 'generate-save': [68, 78, '正在生成存档'],
                'prepare-binding': [78, 82, '正在准备配置'], 'prepare-client': [82, 86, '正在准备客户端'],
            } as const;
            const range = ranges[item.stage];
            if (!range || !Number.isSafeInteger(item.completed) || !Number.isSafeInteger(item.total)
                || item.total < 1 || item.total > 100000 || item.completed < 0 || item.completed > item.total) return;
            const detail = item.stage === 'bundle' || item.stage === 'engine' ? `已处理 ${item.completed}/${item.total} 个运行文件` : null;
            update(range[0] + (range[1] - range[0]) * item.completed / item.total, range[2], detail);
        };
        let committed = false;
        const initialConfiguration = !this.setupComplete;
        const selectedClient = initialConfiguration ? this.pendingClient ?? this.client : this.client;
        try {
            await this.options.assertSwitchAllowed();
            if (restore) {
                const metadata = await lstat(await plain(restore.archive, false));
                if (await hashPlainFile(restore.archive, metadata.size) !== restore.sha) fail('DEPLOYMENT_BACKUP_FILE_CHANGED');
            }
            if (this.pending && (request.mode !== 'new' || request.name !== this.pending.entry.name
                || request.skipPrologue !== this.pending.skipPrologue || this.pendingRestoreSha !== (restore?.sha ?? null))) fail('DEPLOYMENT_PENDING_MISMATCH');
            if ((request.mode === 'existing' && request.saveId === this.active) ||
                (request.mode === 'new' && this.committedAttempt?.name === request.name &&
                 this.committedAttempt.skipPrologue === request.skipPrologue)) {
                throw { code: 'DEPLOYMENT_ALREADY_CONFIGURED', detail: '存档已配置，请在服务页面继续启动。' };
            }
            let entry: Entry;
            if (request.mode === 'existing') {
                const found = this.entries.find(e => e.id === request.saveId) ?? (this.pendingExisting?.id === request.saveId ? this.pendingExisting : undefined); if (!found) fail('DEPLOYMENT_SAVE_UNKNOWN');
                update(90, '正在检查已有存档');
                entry = found; await this.verifyEntry(entry, await (this.options.currentSid ?? tokenSid)());
                const chosenClient = selectedClient;
                if (chosenClient) {
                    if (initialConfiguration && this.pendingClient && !this.pendingClientVersion) fail('DEPLOYMENT_CLIENT_UNSUPPORTED');
                    entry = await this.rebind(entry, chosenClient);
                } else if (!this.setupComplete && !this.options.legacyConfigured) fail('DEPLOYMENT_CLIENT_REQUIRED');
            } else {
                const bundle = await this.bundle(this.pending === null, (done, total) => update(10 * done / total, '正在检查运行环境', `已处理 ${done}/${total} 个运行文件`));
                update(10, '正在校验准备文件');
                if (!this.pending) {
                    if (!selectedClient || (initialConfiguration && this.pendingClient && !this.pendingClientVersion)) fail('DEPLOYMENT_CLIENT_REQUIRED');
                    const args = ['-B', '-I', '-X', 'utf8', bundle.factory, '--bundle', bundle.root, '--bundle-sha256', bundle.sha,
                        '--client', selectedClient, `--name=${request.name}`, ...(this.data ? ['--parent', this.data] : []), ...(request.skipPrologue ? ['--skip-prologue'] : []),
                        ...(restore ? ['--restore-archive', restore.archive, '--restore-sha256', restore.sha] : []), '--progress'];
                    let result: Obj;
                    try { result = await (this.options.run ?? runChild)(bundle.python, args, undefined, onProgress); }
                    finally { helperActive = false; }
                    if (result.valid !== true || result.name !== request.name || result.skip_prologue !== request.skipPrologue
                        || result.bundle_sha256 !== bundle.sha || typeof result.id !== 'string' || !UUID.test(result.id)
                        || typeof result.runtime_path !== 'string' || typeof result.runtime_sha256 !== 'string' || !SHA.test(result.runtime_sha256)
                        || typeof result.sid !== 'string' || !SID.test(result.sid) || typeof result.library_root !== 'string'
                        || typeof result.certificate_directory !== 'string' || !Array.isArray(result.certificates)
                        || typeof result.library_id !== 'string' || !UUID.test(result.library_id)
                        || result.client_root !== selectedClient || typeof result.instance_directory !== 'string'
                        || result.runtime_path !== path.join(result.instance_directory, 'control', 'desktop-runtime.json')
                        || (this.data !== null && path.dirname(result.library_root) !== this.data)
                        || typeof result.profile_sha256 !== 'string' || !SHA.test(result.profile_sha256)) fail('DEPLOYMENT_FACTORY_RESULT_INVALID');
                    const actualConfig = await (this.options.readConfiguration ?? readLocalGameConfiguration)(result.runtime_path);
                    if (actualConfig.profileSha256 !== result.profile_sha256) fail('DEPLOYMENT_FACTORY_RESULT_INVALID');
                    this.pending = { client: selectedClient, data: this.data, skipPrologue: request.skipPrologue, entry: { id: result.id, name: request.name, runtimePath: result.runtime_path, runtimeSha256: result.runtime_sha256 },
                        sid: result.sid, libraryId: result.library_id, libraryRoot: result.library_root, certificateDirectory: result.certificate_directory, certificates: result.certificates as Obj[] };
                    this.pendingRestoreSha = restore?.sha ?? null;
                } else if (this.pending.entry.name !== request.name || this.pending.skipPrologue !== request.skipPrologue
                    || this.pending.client !== selectedClient || this.pending.data !== this.data) fail('DEPLOYMENT_PENDING_MISMATCH');
                const current = await (this.options.currentSid ?? tokenSid)();
                if (this.pending.sid !== current) fail('DEPLOYMENT_IDENTITY_INVALID');
                await this.verifyEntry(this.pending.entry, current);
                const trustBundle = await this.bundle();
                if (trustBundle.sha !== bundle.sha) fail('DEPLOYMENT_BUNDLE_HASH');
                update(86, '正在检查本地证书');
                await this.trust(trustBundle, this.pending); this.state = 'preparing'; entry = this.pending.entry;
            }
            await this.options.assertSwitchAllowed();
            const entries = this.entries.some(e => e.id === entry.id) ? this.entries.map(e => e.id === entry.id ? entry : e) : [...this.entries, entry];
            update(90, '正在检查配置');
            let commitCalled = false;
            await this.options.activate(entry.runtimePath, async () => {
                if (commitCalled) fail('DEPLOYMENT_COMMIT_DUPLICATE');
                commitCalled = true;
                await this.save(entries, entry.id, selectedClient, this.data, true);
                if (initialConfiguration) {
                    this.clientVersion = this.pendingClientVersion ?? this.clientVersion;
                    this.pendingClient = null; this.pendingClientVersion = null;
                }
                this.pendingExisting = null;
                committed = true;
                this.pending = null;
                this.pendingRestoreSha = null;
                this.committedAttempt = request.mode === 'new'
                    ? { name: request.name, skipPrologue: request.skipPrologue } : null;
            }, stage => {
                if (stage === 'validate-config') update(90, '正在检查配置');
            });
            if (!committed) fail('DEPLOYMENT_COMMIT_MISSING');
            await this.readMetadata(entry);
            this.updateProgress(100, '本地配置已完成'); this.state = 'complete';
        } catch (error) {
            this.state = 'failed';
            this.errorText = committed ? '配置已保存，请在服务页面检查。' : '配置未完成，请检查所选目录并重试。';
            if (committed) throw { code: 'DEPLOYMENT_COMMIT_FAILED', detail: this.errorText };
            throw error;
        }
        finally { this.endedAt = Date.now(); this.busy = false; }
        return this.status();
    }
}

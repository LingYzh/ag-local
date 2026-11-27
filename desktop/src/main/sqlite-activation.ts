import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { spawn } from 'node:child_process';
import { lstat, realpath, readFile, open } from 'node:fs/promises';
import path from 'node:path';
import { parseJsonBytes } from '../service/compatibility/json';
import { DeploymentSetup } from './deployment-setup';

type Obj = Record<string, unknown>;
type Operation = 'activate' | 'recover';
type Trust = { python: string; helper: string; bundleRoot: string; bundleSha256: string };
type Capability = { format_version: 1; kind: 'electron-sqlite-activation-guard'; attempt_id: string;
    stage_sha256: string; operation: Operation; user_data: string; nonce: string };
const SHA = /^[0-9a-f]{64}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const STAGE_KEYS = ['valid', 'qa_only', 'installation_id', 'profile', 'deployment', 'desktop_runtime',
    'store_revision', 'store_commit_id', 'database', 'desktop_user_data', 'output', 'source_profile',
    'baseline_sha256', 'source_database', 'old_runtime', 'catalog', 'staged_data', 'lineage', 'old_binding_hashes'];
const DATA_BINDING_KEYS = ['sdk-initialization-login.json', 'sdk-initialization-login-phase-manifest.json',
    'sdk-initialization-login-config.json', 'h07-settings-store-config-v7.json'];

function fail(code: string): never { throw new Error(code); }
function record(value: unknown): value is Obj { return !!value && typeof value === 'object' && !Array.isArray(value); }
function exact(value: Obj, keys: string[]): boolean { return Object.keys(value).sort().join('\0') === [...keys].sort().join('\0'); }
function hash(raw: Buffer): string { return createHash('sha256').update(raw).digest('hex'); }
function spec(value: unknown): value is { path: string; sha256: string } {
    return record(value) && exact(value, ['path', 'sha256']) && typeof value.path === 'string'
        && typeof value.sha256 === 'string' && SHA.test(value.sha256);
}
async function plain(input: string, directory: boolean): Promise<string> {
    if (!path.isAbsolute(input) || path.normalize(input) !== input || input.includes('\0')
        || input.split(/[\\/]/).includes('..') || (process.platform === 'win32' && input.startsWith('\\\\')))
        fail('ACTIVATION_PATH_INVALID');
    let cursor = path.parse(input).root;
    for (const part of input.slice(cursor.length).split(path.sep).filter(Boolean)) {
        cursor = path.join(cursor, part);
        const value = await lstat(cursor);
        if (value.isSymbolicLink() || (await realpath(cursor)).toLowerCase() !== cursor.toLowerCase())
            fail('ACTIVATION_PATH_INVALID');
    }
    const value = await lstat(input);
    if (directory ? !value.isDirectory() : !value.isFile()) fail('ACTIVATION_PATH_INVALID');
    return input;
}
async function readPlain(input: string, max = 128 * 1024): Promise<Buffer> {
    await plain(input, false);
    const before = await lstat(input);
    if (before.size > max) fail('ACTIVATION_INPUT_TOO_LARGE');
    const raw = await readFile(input);
    const after = await lstat(input);
    if (raw.length !== before.size || before.size !== after.size || before.ino !== after.ino || before.mtimeMs !== after.mtimeMs)
        fail('ACTIVATION_INPUT_CHANGED');
    return raw;
}
function parse(raw: Buffer): Obj {
    const value = parseJsonBytes(raw, 'ACTIVATION_JSON_INVALID', 'activation');
    if (!record(value)) fail('ACTIVATION_JSON_INVALID');
    return value;
}
async function writeEvidence(filename: string, value: unknown): Promise<void> {
    const handle = await open(filename, 'wx');
    try { await handle.writeFile(JSON.stringify(value)); await handle.sync(); } finally { await handle.close(); }
}
async function runOwned(exe: string, args: string[], capability: Capability): Promise<{ code: number | null; stderrBytes: number }> {
    return new Promise((resolve, reject) => {
        const child = spawn(exe, args, { windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
        let stderrBytes = 0;
        let stdoutBytes = 0;
        child.stdout.on('data', (data: Buffer) => { stdoutBytes += data.length; });
        child.stderr.on('data', (data: Buffer) => { stderrBytes += data.length; });
        child.stdin.on('error', () => {});
        child.once('error', reject);
        child.once('close', code => {
            child.stdin.end();
            resolve({ code, stderrBytes: stderrBytes + (stdoutBytes > 1024 * 1024 ? 1 : 0) });
        });
        // Keep this private pipe alive while the singleton owner is alive.
        child.stdin.write(JSON.stringify(capability) + '\n');
    });
}

export interface SQLiteActivationOptions {
    stagePath: string;
    stageSha256: string;
    userData: string;
    descriptorPath: string;
    operation: Operation;
    inspectOnly?: boolean;
    resolveTrust?: () => Promise<Trust>;
    run?: typeof runOwned;
}

/** Called only by the packaged main process while it owns the default-userData singleton. */
export async function runSQLiteActivationGuard(options: SQLiteActivationOptions): Promise<Obj> {
    if (!SHA.test(options.stageSha256) || !['activate', 'recover'].includes(options.operation)) fail('ACTIVATION_ARGUMENTS_INVALID');
    const userData = await plain(options.userData, true);
    const raw = await readPlain(options.stagePath);
    if (hash(raw) !== options.stageSha256) fail('ACTIVATION_STAGE_PIN');
    const stage = parse(raw);
    if (!exact(stage, STAGE_KEYS) || stage.valid !== true || stage.qa_only !== false || stage.desktop_user_data !== null
        || typeof stage.installation_id !== 'string' || !UUID.test(stage.installation_id)
        || typeof stage.output !== 'string' || !spec(stage.catalog) || !spec(stage.desktop_runtime)
        || !record(stage.old_binding_hashes) || !exact(stage.old_binding_hashes, DATA_BINDING_KEYS)
        || Object.values(stage.old_binding_hashes).some(value => typeof value !== 'string' || !SHA.test(value))) fail('ACTIVATION_STAGE_INVALID');
    const output = await plain(stage.output, true);
    const control = await plain(path.join(output, 'control'), true);
    if (path.dirname(options.stagePath) !== control || stage.catalog.path !== path.join(userData, 'deployment-catalog-v1.json'))
        fail('ACTIVATION_CATALOG_SCOPE');
    await plain(stage.catalog.path, false);
    const trust = options.resolveTrust ? await options.resolveTrust() : await new DeploymentSetup({
        descriptorPath: options.descriptorPath, catalogPath: stage.catalog.path,
        chooseDirectory: async () => null, assertSwitchAllowed: async () => fail('ACTIVATION_UI_DISABLED'),
        activate: async () => fail('ACTIVATION_UI_DISABLED'),
    }).sqliteActivationInputs();
    const attempt = randomUUID();
    if (options.inspectOnly) {
        const result = { format_version: 1, valid: true, operation: 'inspect', attempt_id: attempt,
            stage_sha256: options.stageSha256, user_data: userData, catalog_path: stage.catalog.path,
            installation_id: stage.installation_id, bundle_sha256: trust.bundleSha256 };
        await writeEvidence(path.join(control, `activation-inspection-${attempt}.json`), result);
        return result;
    }
    const capability: Capability = { format_version: 1, kind: 'electron-sqlite-activation-guard',
        attempt_id: attempt, stage_sha256: options.stageSha256, operation: options.operation,
        user_data: userData, nonce: randomBytes(32).toString('hex') };
    const resultPath = path.join(control, `activation-result-${attempt}.json`);
    const execution = await (options.run ?? runOwned)(trust.python, ['-I', '-S', '-B', '-X', 'utf8', trust.helper,
        '--bundle', trust.bundleRoot, '--bundle-sha', trust.bundleSha256,
        '--stage', options.stagePath, '--stage-sha', options.stageSha256,
        '--operation', options.operation, '--attempt-id', attempt], capability);
    if (execution.code !== 0 || execution.stderrBytes !== 0) fail('ACTIVATION_HELPER_FAILED');
    const result = parse(await readPlain(resultPath));
    if (!exact(result, ['format_version', 'valid', 'operation', 'attempt_id', 'stage_sha256', 'status', 'catalog_sha256', 'installation_id'])
        || result.format_version !== 1 || result.valid !== true || result.operation !== options.operation
        || result.attempt_id !== attempt || result.stage_sha256 !== options.stageSha256
        || result.installation_id !== stage.installation_id
        || result.status !== (options.operation === 'activate' ? 'activated' : 'recovered')
        || typeof result.catalog_sha256 !== 'string' || !SHA.test(result.catalog_sha256)) fail('ACTIVATION_RESULT_INVALID');
    const catalogRaw = await readPlain(stage.catalog.path);
    if (hash(catalogRaw) !== result.catalog_sha256) fail('ACTIVATION_RESULT_CATALOG');
    if (options.operation === 'recover') {
        if (hash(catalogRaw) !== stage.catalog.sha256) fail('ACTIVATION_RECOVERY_CATALOG');
    } else {
        const catalog = parse(catalogRaw);
        if (!Array.isArray(catalog.entries) || catalog.active_id !== stage.installation_id) fail('ACTIVATION_RESULT_CATALOG');
        const entries = catalog.entries.filter(item => record(item) && item.id === stage.installation_id);
        if (entries.length !== 1 || !record(entries[0]) || entries[0].runtimePath !== stage.desktop_runtime.path
            || entries[0].runtimeSha256 !== stage.desktop_runtime.sha256) fail('ACTIVATION_RESULT_CATALOG');
    }
    return result;
}

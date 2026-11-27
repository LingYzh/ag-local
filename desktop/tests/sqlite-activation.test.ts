import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createHash } from 'node:crypto';
import { mkdtemp, mkdir, writeFile, readFile, rm, readdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { runSQLiteActivationGuard } from '../src/main/sqlite-activation';

const id = 'f8b92d94-d246-405b-888e-92f2a8e42eb7';
const sha = (raw: Buffer | string) => createHash('sha256').update(raw).digest('hex');
let root: string;
let userData: string;
let control: string;
let stagePath: string;
let catalogPath: string;
let stage: Record<string, any>;
let oldCatalog: string;
const trusted = async () => ({ python: 'pinned-python', helper: 'pinned-activator', bundleRoot: 'pinned-bundle', bundleSha256: 'a'.repeat(64) });

beforeEach(async () => {
    root = await mkdtemp(path.join(tmpdir(), 'sqlite-activation-'));
    userData = path.join(root, 'user-data');
    control = path.join(root, 'stage', 'control');
    await mkdir(userData);
    await mkdir(control, { recursive: true });
    catalogPath = path.join(userData, 'deployment-catalog-v1.json');
    oldCatalog = JSON.stringify({ format_version: 1, active_id: id, entries: [{ id, name: 'Formal', runtimePath: 'old', runtimeSha256: '0'.repeat(64) }] });
    await writeFile(catalogPath, oldCatalog);
    const spec = (name: string) => ({ path: path.join(control, name), sha256: '1'.repeat(64) });
    stage = { valid: true, qa_only: false, installation_id: id, profile: spec('profile.json'), deployment: spec('deployment.json'),
        desktop_runtime: spec('desktop-runtime.json'), store_revision: 670, store_commit_id: 'import-fixture', database: 'fixture.sqlite3',
        desktop_user_data: null, output: path.dirname(control), source_profile: spec('old-profile.json'), baseline_sha256: 'b'.repeat(64),
        source_database: 'source.sqlite3', old_runtime: spec('old-runtime.json'), catalog: { path: catalogPath, sha256: sha(oldCatalog) },
        staged_data: path.join(root, 'stage', 'staged-data'), lineage: {},
        old_binding_hashes: Object.fromEntries(['sdk-initialization-login.json', 'sdk-initialization-login-phase-manifest.json',
            'sdk-initialization-login-config.json', 'h07-settings-store-config-v7.json'].map(name => [name, 'c'.repeat(64)])) };
    stagePath = path.join(control, 'formal-stage.json');
    await writeFile(stagePath, JSON.stringify(stage));
});
afterEach(async () => {
    if (path.dirname(root) !== tmpdir() || !path.basename(root).startsWith('sqlite-activation-'))
        throw new Error('Refusing cleanup outside the fixture directory');
    await rm(root, { recursive: true, force: true });
});

async function options() {
    return { stagePath, stageSha256: sha(await readFile(stagePath)), userData, descriptorPath: 'resource-v2-descriptor',
        operation: 'activate' as const, resolveTrust: trusted };
}
function successRunner(alter?: (result: Record<string, unknown>) => void) {
    return async (exe: string, args: string[], capability: Record<string, any>) => {
        expect(exe).toBe('pinned-python');
        expect(args[5]).toBe('pinned-activator');
        expect(args).toContain('--bundle-sha');
        expect(capability.kind).toBe('electron-sqlite-activation-guard');
        expect(capability.nonce).toMatch(/^[0-9a-f]{64}$/);
        expect(capability.user_data).toBe(userData);
        const catalog = capability.operation === 'recover' ? oldCatalog : JSON.stringify({ format_version: 1, active_id: id,
            entries: [{ id, name: 'Formal', runtimePath: stage.desktop_runtime.path, runtimeSha256: stage.desktop_runtime.sha256 }] });
        await writeFile(catalogPath, catalog);
        const result: Record<string, unknown> = { format_version: 1, valid: true, operation: capability.operation,
            attempt_id: capability.attempt_id, stage_sha256: capability.stage_sha256,
            status: capability.operation === 'activate' ? 'activated' : 'recovered', catalog_sha256: sha(catalog), installation_id: id };
        alter?.(result);
        await writeFile(path.join(control, `activation-result-${capability.attempt_id}.json`), JSON.stringify(result), { flag: 'wx' });
        return { code: 0, stderrBytes: 0 };
    };
}

describe('packaged SQLite activation guard boundary', () => {
    it('inspects the stage and trusted bundle without invoking a writer', async () => {
        const run = vi.fn();
        const result = await runSQLiteActivationGuard({ ...await options(), inspectOnly: true, run });
        expect(run).not.toHaveBeenCalled();
        expect(result.operation).toBe('inspect');
        expect(await readFile(catalogPath, 'utf8')).toBe(oldCatalog);
        expect((await readdir(control)).filter(name => name.startsWith('activation-inspection-'))).toHaveLength(1);
    });
    it('sends a private one-use capability only to the trusted fixed helper', async () => {
        const result = await runSQLiteActivationGuard({ ...await options(), run: successRunner() });
        expect(result.status).toBe('activated');
    });
    it('refuses another userData/catalog before resolving any executable', async () => {
        const resolveTrust = vi.fn(trusted);
        stage.catalog.path = path.join(root, 'another-catalog.json');
        await writeFile(stagePath, JSON.stringify(stage));
        await expect(runSQLiteActivationGuard({ ...await options(), resolveTrust })).rejects.toThrow('ACTIVATION_CATALOG_SCOPE');
        expect(resolveTrust).not.toHaveBeenCalled();
    });
    it('refuses a changed stage and unknown stage fields without invoking a writer', async () => {
        const input = await options();
        await writeFile(stagePath, JSON.stringify({ ...stage, arbitrary_script: 'forbidden' }));
        await expect(runSQLiteActivationGuard(input)).rejects.toThrow('ACTIVATION_STAGE_PIN');
        await expect(runSQLiteActivationGuard(await options())).rejects.toThrow('ACTIVATION_STAGE_INVALID');
    });
    it('rejects stale or mismatched success receipts', async () => {
        await expect(runSQLiteActivationGuard({ ...await options(),
            run: successRunner(result => { result.attempt_id = '11111111-1111-4111-8111-111111111111'; }) })).rejects.toThrow('ACTIVATION_RESULT_INVALID');
    });
    it('checks actual catalog bytes even after a successful helper exit', async () => {
        await expect(runSQLiteActivationGuard({ ...await options(),
            run: successRunner(result => { result.catalog_sha256 = 'e'.repeat(64); }) })).rejects.toThrow('ACTIVATION_RESULT_CATALOG');
    });
    it('keeps recovery constrained to the recorded old catalog', async () => {
        const result = await runSQLiteActivationGuard({ ...await options(), operation: 'recover', run: successRunner() });
        expect(result.status).toBe('recovered');
        expect(await readFile(catalogPath, 'utf8')).toBe(oldCatalog);
    });
    it('does not accept a failed child merely because no diagnostic text exists', async () => {
        await expect(runSQLiteActivationGuard({ ...await options(), run: async () => ({ code: 1, stderrBytes: 0 }) }))
            .rejects.toThrow('ACTIVATION_HELPER_FAILED');
        expect(await readFile(catalogPath, 'utf8')).toBe(oldCatalog);
    });
});

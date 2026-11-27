import { afterEach, describe, expect, it, vi } from 'vitest';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { DeploymentSetup } from '../src/main/deployment-setup';
import type { LocalGameConfigurationInput } from '../src/main/local-game-config';
import { normalizeDeploymentRequest } from '../src/shared/deployment-contracts';

const hash = (b: Buffer) => createHash('sha256').update(b).digest('hex');
const id = '2b346119-1734-4f16-9ad9-3e5d060f0001'; const sid = 'S-1-5-21-10-20-30-1001';
const roots: string[] = [];
afterEach(async () => { for (const root of roots.splice(0)) await rm(root, { recursive: true, force: true }); });
async function fixture() {
    const root = await mkdtemp(path.join(tmpdir(), 'deploy-test-')); roots.push(root);
    const bundle = path.join(root, 'first-run-bundle'); const files = [];
    for (const relative of ['runtime/python.exe', 'runtime/python314.dll', 'runtime/Lib/os.py', 'application/tools/deploy/first_run.py',
        'application/tools/deploy/device-library.ps1', 'application/tools/deploy/device-certificates.ps1', 'application/tools/deploy/settings_metadata.py',
        'application/tools/deploy/activate_sqlite_instance.py', 'application/tools/deploy/save_archive.py',
        'application/tools/deploy/save_inventory.py']) {
        const file = path.join(bundle, ...relative.split('/')); await mkdir(path.dirname(file), { recursive: true });
        const content = Buffer.from(relative); await writeFile(file, content);
        files.push({ path: relative, sha256: hash(content), size: content.length, role: relative.startsWith('runtime/') ? 'runtime' : 'deploy_helper' });
    }
    const manifest = Buffer.from(JSON.stringify({ format_version: 1, files, runtime: { root: 'runtime', files: files.filter(r => r.role === 'runtime').map(r => ({ path: r.path, sha256: r.sha256, size: r.size })), executable: { path: files[0].path, sha256: files[0].sha256 } } }));
    await writeFile(path.join(bundle, 'bundle-manifest.json'), manifest);
    const descriptor = path.join(root, 'runtime.setup.json');
    await writeFile(descriptor, JSON.stringify({ version: 2, bundle: { directory: 'first-run-bundle', manifestSha256: hash(manifest) } }));
    const instance = path.join(root, 'instance'); const control = path.join(instance, 'control'); await mkdir(control, { recursive: true });
    const deployment = path.join(control, 'deployment.json'); await writeFile(deployment, JSON.stringify({ installation_id: id, current_user_sid: sid, client_root: path.join(root, 'client') }));
    const profile = path.join(control, 'profile.json'); await writeFile(profile, JSON.stringify({ deployment_instance: { path: deployment } }));
    const runtimePath = path.join(control, 'desktop-runtime.json'); const runtime = Buffer.from('{}'); await writeFile(runtimePath, runtime);
    const runtimeSha256 = hash(runtime); await writeFile(path.join(control, 'save.json'), JSON.stringify({ format_version: 1, id, name: 'Player', skip_prologue: false,
        created_utc: '2026-01-01T00:00:00Z', runtime: { path: runtimePath, sha256: runtimeSha256 } }));
    const client = path.join(root, 'client'); await mkdir(client); const library = path.join(root, 'MasurcaRegulus'); await mkdir(library);
    const certificate = path.join(library, 'certificates'); await mkdir(certificate);
    const certs = [{ dns: 'a', thumbprint: 'A'.repeat(40), public_der_sha256: 'a'.repeat(64) }, { dns: 'b', thumbprint: 'B'.repeat(40), public_der_sha256: 'b'.repeat(64) }];
    const result = { valid: true, id, name: 'Player', skip_prologue: false, bundle_sha256: hash(manifest), runtime_path: runtimePath,
        runtime_sha256: runtimeSha256, profile_sha256: hash(Buffer.from('profile')), client_root: client, instance_directory: instance, sid, library_id: id, library_root: library, certificate_directory: certificate, certificates: certs };
    const readConfiguration = vi.fn(async () => ({ profilePath: profile, profileSha256: hash(Buffer.from('profile')) }) as LocalGameConfigurationInput);
    const activate = vi.fn(async (_runtimePath: string, commit: () => Promise<void>) => { await commit(); }); const assertSwitchAllowed = vi.fn(async () => {});
    return { root, descriptor, instance, client, runtimePath, result, certs, readConfiguration, activate, assertSwitchAllowed };
}
function trust(certs: Array<Record<string, string>>, library: string, installed: boolean) {
    return { valid: true, sid, library_id: id, library_root: library, trust: certs.map(c => ({ host: c.dns, thumbprint: c.thumbprint, public_der_sha256: c.public_der_sha256, installed })) };
}
describe('first deployment controller', () => {
    it('restores through the trusted factory and keeps the original catalog entry', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const oldId = '2b346119-1734-4f16-9ad9-3e5d060f0002';
        const oldEntry = { id: oldId, name: 'Original', runtimePath: f.runtimePath, runtimeSha256: hash(await readFile(f.runtimePath)) };
        await writeFile(catalog, JSON.stringify({ format_version: 2, active_id: oldId, entries: [oldEntry],
            setup_complete: true, client_directory: f.client, data_parent: null }));
        const archive = path.join(f.root, 'checked.agbackup'); await writeFile(archive, 'checked backup');
        const archiveSha = hash(Buffer.from('checked backup'));
        const run = vi.fn(async (_exe: string, args: string[]) => {
            if (args.includes('inspect')) return { verified: true, runtime_compatible: true, name: 'Player', archive_sha256: archiveSha,
                metadata: { nickname: 'Fixture', level: 1 }, created_utc: '2026-11-10T00:00:00Z' };
            if (args.includes('--restore-archive')) return { ...f.result, name: 'Player（恢复）' };
            if (args.includes('metadata')) return { valid: true, nickname: 'Fixture', level: 1, origin: 'inherited', updated_at_ms: 1000 };
            return trust(f.certs, f.result.library_root, true);
        });
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => null, chooseBackupFile: async () => archive,
            readConfiguration: f.readConfiguration, activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        await c.chooseBackup();
        expect((await c.restoreBackup()).restoredSaveId).toBe(id);
        const saved = JSON.parse(await readFile(catalog, 'utf8'));
        expect(saved.active_id).toBe(id); expect(saved.entries).toHaveLength(2);
        expect(saved.entries.find((row: { id: string }) => row.id === oldId)).toEqual(oldEntry);
        expect(run).toHaveBeenCalledWith(expect.any(String), expect.arrayContaining([
            '--restore-archive', archive, '--restore-sha256', archiveSha]), undefined, expect.any(Function));
        expect(f.activate).toHaveBeenCalledOnce();
    });
    it('pins a checked backup and rejects changed bytes before starting a restore factory', async () => {
        const f = await fixture(); const archive = path.join(f.root, 'checked.agbackup');
        await writeFile(archive, 'checked backup');
        const run = vi.fn(async (_exe: string, args: string[]) => args.includes('inspect') ? {
            verified: true, runtime_compatible: true, name: 'Player', archive_sha256: hash(Buffer.from('checked backup')),
            metadata: { nickname: 'Fixture', level: 1 }, created_utc: '2026-11-10T00:00:00Z',
        } : { valid: true });
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
            currentSid: async () => sid, chooseDirectory: async () => null, chooseBackupFile: async () => archive,
            readConfiguration: f.readConfiguration, activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        expect((await c.chooseBackup()).inspection).toMatchObject({ name: 'Player', verified: true, level: 1 });
        await writeFile(archive, 'changed backup');
        await expect(c.restoreBackup()).rejects.toMatchObject({ code: 'DEPLOYMENT_BACKUP_FILE_CHANGED' });
        expect(run).toHaveBeenCalledTimes(1); expect(f.activate).not.toHaveBeenCalled();
        expect(c.isBusy()).toBe(false);
        expect((await c.clearBackup()).inspection).toBeNull();
        await expect(c.restoreBackup()).rejects.toMatchObject({ code: 'DEPLOYMENT_BACKUP_SELECTION_CHANGED' });
    });
    it('clears a previous verified file when replacement inspection fails', async () => {
        const f = await fixture(); const archive = path.join(f.root, 'checked.agbackup');
        await writeFile(archive, 'checked backup');
        const run = vi.fn().mockResolvedValueOnce({ verified: true, runtime_compatible: true, name: 'Player', archive_sha256: 'a'.repeat(64),
            metadata: { nickname: 'Fixture', level: 1 }, created_utc: '2026-11-10T00:00:00Z' }).mockResolvedValueOnce({ verified: false });
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
            currentSid: async () => sid, chooseDirectory: async () => null, chooseBackupFile: async () => archive,
            readConfiguration: f.readConfiguration, activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        expect((await c.chooseBackup()).inspection?.verified).toBe(true);
        await expect(c.chooseBackup()).rejects.toMatchObject({ code: 'DEPLOYMENT_BACKUP_RESULT_INVALID' });
        await expect(c.restoreBackup()).rejects.toMatchObject({ code: 'DEPLOYMENT_BACKUP_SELECTION_CHANGED' });
        expect(f.activate).not.toHaveBeenCalled();
    });
    it('shows an intact but incompatible archive without enabling restore', async () => {
        const f = await fixture(); const archive = path.join(f.root, 'future.agbackup'); await writeFile(archive, 'future');
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
            currentSid: async () => sid, chooseDirectory: async () => null, chooseBackupFile: async () => archive,
            readConfiguration: f.readConfiguration, activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed,
            run: async () => ({ verified: true, runtime_compatible: false, name: 'Future', archive_sha256: hash(Buffer.from('future')),
                metadata: { nickname: 'Fixture', level: 1 }, created_utc: '2026-11-10T00:00:00Z' }) });
        expect((await c.chooseBackup()).inspection).toMatchObject({ name: 'Future', verified: false });
        await expect(c.restoreBackup()).rejects.toMatchObject({ code: 'DEPLOYMENT_BACKUP_SELECTION_CHANGED' });
        expect(f.activate).not.toHaveBeenCalled();
    });
    it('reads pinned SQLite metadata without a first-run bundle and rejects helper drift', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const helper = path.join(f.instance, 'tools', 'deploy', 'save_storage.py');
        await mkdir(path.dirname(helper), { recursive: true }); await writeFile(helper, 'helper');
        const python = path.join(f.root, 'python.exe'); await writeFile(python, 'python');
        const profile = path.join(f.instance, 'control', 'profile.json');
        await writeFile(profile, JSON.stringify({ format_version: 4, deployment_instance: { path: path.join(f.instance, 'control', 'deployment.json') },
            launch_files: { 'tools/deploy/save_storage.py': hash(await readFile(helper)) } }));
        const config = { profilePath: profile, profileSha256: hash(await readFile(profile)), repositoryRoot: f.instance,
            pythonPath: python, pythonSha256: hash(await readFile(python)) } as LocalGameConfigurationInput;
        await writeFile(catalog, JSON.stringify({ format_version: 1, active_id: id, entries: [{ id, name: 'Player', runtimePath: f.runtimePath, runtimeSha256: hash(await readFile(f.runtimePath)) }] }));
        const run = vi.fn(async () => ({ verified: true, revision: 670, transactionCount: 545, updatedAt: '2026-01-01T00:00:00Z',
            valid: true, nickname: 'Player', level: 11, updated_at_ms: 1000, origin: 'inherited' }));
        const c = new DeploymentSetup({ descriptorPath: null, catalogPath: catalog, currentSid: async () => sid,
            chooseDirectory: async () => null, readConfiguration: async () => config,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        expect((await c.refreshMetadata()).saves[0]).toMatchObject({ level: 11, nickname: 'Player', metadataError: false });
        expect(run).toHaveBeenCalledWith(python, expect.arrayContaining(['--display-metadata', '--profile-sha', config.profileSha256]));
        await writeFile(helper, 'changed');
        expect((await c.refreshMetadata()).saves[0].metadataError).toBe(true);
        expect(run).toHaveBeenCalledTimes(1);
    });
    it('checks the active catalog runtime pin while retaining unreadable inactive entries', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const other = '2b346119-1734-4f16-9ad9-3e5d060f0002';
        const current = { id, name: 'Player', runtimePath: f.runtimePath, runtimeSha256: hash(await readFile(f.runtimePath)) };
        const damaged = { id: other, name: 'Other', runtimePath: path.join(f.root, 'missing.json'), runtimeSha256: 'a'.repeat(64) };
        await writeFile(catalog, JSON.stringify({ format_version: 1, active_id: id, entries: [current, damaged] }));
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => null, readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed });
        expect((await c.status()).saves).toHaveLength(2);
        expect(await c.activeRuntime()).toBe(f.runtimePath);
        await writeFile(f.runtimePath, '{} ');
        await expect(c.activeRuntime()).rejects.toMatchObject({ code: 'DEPLOYMENT_RUNTIME_HASH' });
        expect((await c.status()).saves).toHaveLength(2);
    });

    it('uses an already verified compatible interpreter without walking the bundled runtime tree', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const bundled = path.join(f.root, 'first-run-bundle', 'runtime', 'python.exe');
        const python = path.join(f.root, 'verified-python.exe'); await writeFile(python, await readFile(bundled));
        const config = { ...(await f.readConfiguration()), pythonPath: python, pythonSha256: hash(await readFile(python)) } as LocalGameConfigurationInput;
        await writeFile(catalog, JSON.stringify({ format_version: 1, active_id: id, entries: [{ id, name: 'Player', runtimePath: f.runtimePath, runtimeSha256: hash(await readFile(f.runtimePath)) }] }));
        await writeFile(path.join(f.root, 'first-run-bundle', 'runtime', 'extra.pyd'), 'unlisted');
        const run = vi.fn(async () => ({ valid: true, nickname: 'Player', level: 11, updated_at_ms: 1000, origin: 'new' }));
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog, currentSid: async () => sid,
            chooseDirectory: async () => null, identifyClient: async () => 'fixture', readConfiguration: async () => config,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        expect((await c.refreshMetadata()).saves[0].level).toBe(11);
        expect(run).toHaveBeenCalledWith(python, expect.arrayContaining(['--external-runtime']));
    });
    it('falls back to a fully checked bundle when the verified interpreter changes', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const bundled = path.join(f.root, 'first-run-bundle', 'runtime', 'python.exe');
        const external = path.join(f.root, 'verified-python.exe');
        const original = await readFile(bundled); await writeFile(external, original);
        const config = { ...(await f.readConfiguration()), pythonPath: external, pythonSha256: hash(original) } as LocalGameConfigurationInput;
        await writeFile(catalog, JSON.stringify({ format_version: 1, active_id: id, entries: [{ id, name: 'Player', runtimePath: f.runtimePath, runtimeSha256: hash(await readFile(f.runtimePath)) }] }));
        await writeFile(external, 'damaged');
        const run = vi.fn(async () => ({ valid: true, nickname: 'Player', level: 11, updated_at_ms: 1000, origin: 'new' }));
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog, currentSid: async () => sid,
            chooseDirectory: async () => null, identifyClient: async () => 'fixture', readConfiguration: async () => config,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        expect((await c.refreshMetadata()).saves[0].level).toBe(11);
        expect(run).toHaveBeenCalledWith(bundled, expect.not.arrayContaining(['--external-runtime']));
    });
    it('requires the full bundle runtime check without a usable verified interpreter', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const run = vi.fn(async () => ({ valid: true, nickname: 'Player', level: 11, updated_at_ms: 1000, origin: 'new' }));
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog, currentSid: async () => sid,
            chooseDirectory: async () => f.instance, readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        await writeFile(path.join(f.root, 'first-run-bundle', 'runtime', 'extra.pyd'), 'unlisted');
        expect((await c.addExisting()).saves[0].metadataError).toBe(true);
        expect(run).not.toHaveBeenCalled();
    });

    it('stages exactly one initial import and publishes only on successful configuration', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        let calls = 0;
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog,
            identifyClient: async () => 'fixture', currentSid: async () => sid,
            chooseDirectory: async () => calls++ === 0 ? f.instance : f.client,
            readConfiguration: f.readConfiguration, activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed });
        expect((await c.addExisting()).saves).toHaveLength(1);
        await expect(readFile(catalog)).rejects.toThrow();
        await c.chooseClient();
        expect((await c.prepare({ mode: 'existing', saveId: id })).needsSetup).toBe(false);
        const saved = JSON.parse(await readFile(catalog, 'utf8'));
        expect(saved).toMatchObject({ format_version: 2, setup_complete: true, active_id: id, client_directory: f.client });
        expect(saved.entries).toHaveLength(1);
        expect(f.activate).toHaveBeenCalledOnce();
    });
    it('migrates v1 without changing the existing runtime reference', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const runtimeSha256 = hash(await readFile(f.runtimePath));
        const entry = { id, name: 'Player', runtimePath: f.runtimePath, runtimeSha256 };
        await writeFile(catalog, JSON.stringify({ format_version: 1, active_id: id, entries: [entry] }));
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => f.client,
            identifyClient: async () => 'fixture', readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed });
        expect((await c.status()).needsSetup).toBe(false);
        await c.chooseData();
        const saved = JSON.parse(await readFile(catalog, 'utf8'));
        expect(saved).toMatchObject({ format_version: 2, setup_complete: true, active_id: id, entries: [entry] });
    });

    it('switches saves using the saved client and retains an unrelated uncommitted client choice', async () => {
        const f = await fixture();
        const catalog = path.join(f.root, 'catalog.json');
        const otherClient = path.join(f.root, 'other-client');
        await mkdir(otherClient);
        const entry = { id, name: 'Player', runtimePath: f.runtimePath, runtimeSha256: hash(await readFile(f.runtimePath)) };
        await writeFile(catalog, JSON.stringify({ format_version: 2, active_id: null, entries: [entry],
            setup_complete: true, client_directory: f.client, data_parent: null }));
        const run = vi.fn(async (_exe: string, _args: string[]) => ({ valid: true, nickname: 'Player', level: 11, updated_at_ms: 1000, origin: 'new' }));
        const c = new DeploymentSetup({ descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => otherClient,
            identifyClient: async () => 'fixture', readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        await c.chooseClient();
        const result = await c.prepare({ mode: 'existing', saveId: id });
        expect(result.clientDirectory).toBe(f.client);
        expect(result.pendingClientDirectory).toBe(otherClient);
        expect(result.pendingClientVersion).toBe('fixture');
        expect(JSON.parse(await readFile(catalog, 'utf8')).client_directory).toBe(f.client);
        expect(run.mock.calls.some(([, args]) => (args as string[] | undefined)?.includes('rebind'))).toBe(false);
    });

    it('retains real progress on failure and ignores an old callback on retry', async () => {
        const f = await fixture(); let old!: (item: any) => void; let release!: () => void;
        const gate = new Promise<void>(resolve => { release = resolve; }); let calls = 0;
        const run = vi.fn(async (_exe: string, args: string[], _env?: NodeJS.ProcessEnv, callback?: (item: any) => void) => {
            if (args.includes('--name=Player')) {
                calls++;
                if (calls === 1) {
                    old = callback!; callback!({ version: 1, stage: 'engine', completed: 1, total: 2 });
                    callback!({ version: 1, stage: 'bundle', completed: 0, total: 1 });
                    callback!({ version: 1, stage: 'complete', completed: 1, total: 1 });
                    await gate; throw new Error('fixture failure');
                }
                old({ version: 1, stage: 'prepare-client', completed: 1, total: 1 });
                callback!({ version: 1, stage: 'bundle', completed: 1, total: 2 });
                return f.result;
            }
            return trust(f.certs, f.result.library_root, true);
        });
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
            currentSid: async () => sid, chooseDirectory: async () => f.client, readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        await c.chooseClient();
        const clock = vi.spyOn(Date, 'now').mockReturnValue(10_000);
        const first = c.prepare({ mode: 'new', name: 'Player', skipPrologue: false });
        await vi.waitFor(async () => expect((await c.status()).progress?.percent).toBe(42.5));
        clock.mockReturnValue(5_000);
        expect((await c.status()).progress?.elapsedSeconds).toBe(0);
        clock.mockRestore();
        release(); await expect(first).rejects.toThrow('fixture failure');
        expect((await c.status()).progress?.percent).toBe(42.5);
        expect((await c.prepare({ mode: 'new', name: 'Player', skipPrologue: false })).progress?.percent).toBe(100);
        old({ version: 1, stage: 'engine', completed: 0, total: 1 });
        expect((await c.status()).progress?.percent).toBe(100);
    });
    it('rejects untrusted input shapes', () => {
        for (const request of [{ mode: 'new', name: 'x', skipPrologue: 1 }, { mode: 'new', name: 'x', skipPrologue: false, path: 'x' },
            { mode: 'existing', saveId: '../x' }, { mode: 'new', name: '\u0000', skipPrologue: false },
            { mode: 'new', name: '测试\u3000存档', skipPrologue: false }])
            expect(() => normalizeDeploymentRequest(request)).toThrow();
        expect(normalizeDeploymentRequest({ mode: 'new', name: '测试 存档🌟', skipPrologue: false }))
            .toEqual({ mode: 'new', name: '测试 存档🌟', skipPrologue: false });
    });
    it('registers only a selected valid instance then activates it', async () => {
        const f = await fixture();
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
            currentSid: async () => sid, chooseDirectory: async () => f.instance, readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed });
        expect((await c.addExisting()).saves[0].id).toBe(id);
        expect((await c.prepare({ mode: 'existing', saveId: id })).activeSaveId).toBe(id);
        expect(f.activate).toHaveBeenCalledWith(f.runtimePath, expect.any(Function), expect.any(Function));
        expect(JSON.parse(await readFile(path.join(f.root, 'catalog.json'), 'utf8')).active_id).toBe(id);
    });
    it('retains a prepared instance after trust failure and retries without creating another', async () => {
        const f = await fixture(); let failures = 0; let calls = 0;
        const run = vi.fn(async (_exe: string, args: string[]) => {
            if (args.includes('--name=Player')) { calls++; return f.result; }
            if (args.includes('TrustPreview')) return trust(f.certs, f.result.library_root, false);
            if (failures++ === 0) throw new Error('cancelled');
            return trust(f.certs, f.result.library_root, true);
        });
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
            currentSid: async () => sid, chooseDirectory: async () => f.client, readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
        await c.chooseClient();
        await expect(c.prepare({ mode: 'new', name: 'Player', skipPrologue: false })).rejects.toThrow();
        expect((await c.status()).state).toBe('failed');
        expect((await c.status()).pendingPreparation).toEqual({ name: 'Player', skipPrologue: false });
        await expect(c.chooseClient()).rejects.toMatchObject({ code: 'DEPLOYMENT_PENDING_MISMATCH' });
        await expect(c.chooseData()).rejects.toMatchObject({ code: 'DEPLOYMENT_PENDING_MISMATCH' });
        await expect(c.prepare({ mode: 'new', name: 'Other', skipPrologue: true })).rejects.toMatchObject({ code: 'DEPLOYMENT_PENDING_MISMATCH' });
        expect((await c.prepare({ mode: 'new', name: 'Player', skipPrologue: false })).state).toBe('complete');
        expect(calls).toBe(1); expect(f.activate).toHaveBeenCalledOnce();
    });
    it('blocks concurrent preparation and leaves the catalog untouched when switching is blocked', async () => {
        const f = await fixture(); let release!: () => void;
        const gate = new Promise<void>(resolve => { release = resolve; });
        const assertSwitchAllowed = vi.fn(async () => { await gate; throw new Error('running'); });
        const catalog = path.join(f.root, 'catalog.json');
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => f.instance, readConfiguration: f.readConfiguration,
            activate: f.activate, assertSwitchAllowed });
        await c.addExisting(); const before = await readFile(catalog);
        const pending = c.prepare({ mode: 'existing', saveId: id });
        await vi.waitFor(async () => expect((await c.status()).busy).toBe(true));
        await expect(c.prepare({ mode: 'existing', saveId: id })).rejects.toMatchObject({ code: 'DEPLOYMENT_BUSY' });
        release(); await expect(pending).rejects.toThrow('running');
        expect(await readFile(catalog)).toEqual(before); expect(f.activate).not.toHaveBeenCalled();
    });
    it('rejects mismatched current-user SID when importing existing saves', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json');
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => 'S-1-5-21-999', chooseDirectory: async () => f.instance,
            readConfiguration: f.readConfiguration, activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed });
        await expect(c.addExisting()).rejects.toMatchObject({ code: 'DEPLOYMENT_IDENTITY_INVALID' });
        await expect(readFile(catalog)).rejects.toThrow();
    });
    it('retains catalog and old service selection when initialization rejects', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json'); let selected = 'old';
        const activate = vi.fn(async (_runtime: string, _commit: () => Promise<void>) => { throw new Error('initialization failed'); });
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => f.instance, readConfiguration: f.readConfiguration,
            activate, assertSwitchAllowed: f.assertSwitchAllowed });
        await c.addExisting(); const before = await readFile(catalog);
        await expect(c.prepare({ mode: 'existing', saveId: id })).rejects.toThrow('initialization failed');
        expect(await readFile(catalog)).toEqual(before); expect((await c.status()).activeSaveId).toBeNull();
        expect(selected).toBe('old'); selected = 'old';
    });
    it('does not replace service references when catalog commit fails', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json'); let selected = 'old'; let rejectSave = false;
        const activate = vi.fn(async (runtime: string, commit: () => Promise<void>) => { await commit(); selected = runtime; });
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => f.instance, readConfiguration: f.readConfiguration,
            activate, assertSwitchAllowed: f.assertSwitchAllowed,
            replaceCatalog: async (file, data) => { if (rejectSave) throw new Error('disk full'); await writeFile(file, data); } });
        await c.addExisting(); const before = await readFile(catalog); rejectSave = true;
        await expect(c.prepare({ mode: 'existing', saveId: id })).rejects.toThrow('disk full');
        expect(await readFile(catalog)).toEqual(before); expect(selected).toBe('old');
        expect((await c.status()).activeSaveId).toBeNull();
    });
    it('keeps committed selection on launch failure and never rebuilds it on retry', async () => {
        const f = await fixture(); const catalog = path.join(f.root, 'catalog.json'); let selected = 'old'; let locked = false;
        const activate = vi.fn(async (runtime: string, commit: () => Promise<void>) => {
            await commit(); selected = runtime; locked = true; throw new Error('launch failed');
        });
        const assertSwitchAllowed = vi.fn(async () => { if (locked) throw new Error('client locked'); });
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: catalog,
            currentSid: async () => sid, chooseDirectory: async () => f.instance, readConfiguration: f.readConfiguration,
            activate, assertSwitchAllowed });
        await c.addExisting();
        await expect(c.prepare({ mode: 'existing', saveId: id })).rejects.toMatchObject({ code: 'DEPLOYMENT_COMMIT_FAILED' });
        expect(selected).toBe(f.runtimePath); expect((await c.status()).activeSaveId).toBe(id);
        expect((await c.status()).errorText).toContain('配置已保存');
        await expect(c.prepare({ mode: 'existing', saveId: id })).rejects.toThrow('client locked');
        expect(activate).toHaveBeenCalledOnce();
        locked = false;
        await expect(c.prepare({ mode: 'existing', saveId: id })).rejects.toMatchObject({ code: 'DEPLOYMENT_ALREADY_CONFIGURED' });
        expect(activate).toHaveBeenCalledOnce();
    });
    it.each(['runtime/python314.dll', 'runtime/Lib/os.py', 'runtime/Lib/unlisted.pyd'])(
        'rejects a damaged or extra runtime file %s before running Python', async relative => {
            const f = await fixture(); const run = vi.fn(async () => f.result);
            const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
                currentSid: async () => sid, chooseDirectory: async () => f.client, readConfiguration: f.readConfiguration,
                activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed, run });
            await c.chooseClient();
            expect((await c.status()).supported).toBe(true);
            await writeFile(path.join(f.root, 'first-run-bundle', ...relative.split('/')), 'tampered');
            await expect(c.prepare({ mode: 'new', name: 'Player', skipPrologue: false }))
                .rejects.toMatchObject({ code: 'DEPLOYMENT_RUNTIME_INVALID' });
            expect(run).not.toHaveBeenCalled();
        },
    );
    it('disables support when helper bytes differ from pinned manifest', async () => {
        const f = await fixture(); await writeFile(path.join(f.root, 'first-run-bundle', 'application', 'tools', 'deploy', 'first_run.py'), 'changed');
        const c = new DeploymentSetup({ legacyConfigured: true, identifyClient: async () => 'fixture', descriptorPath: f.descriptor, catalogPath: path.join(f.root, 'catalog.json'),
            chooseDirectory: async () => null, activate: f.activate, assertSwitchAllowed: f.assertSwitchAllowed });
        expect((await c.status()).supported).toBe(false);
    });
});

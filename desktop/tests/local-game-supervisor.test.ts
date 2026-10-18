import { afterEach, describe, expect, it } from 'vitest';
import { createHash, randomUUID } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import type { spawn } from 'node:child_process';
import path from 'node:path';
import os from 'node:os';
import { LocalGameSupervisor } from '../src/main/local-game-supervisor';
import { readLocalClientConfiguration } from '../src/main/local-game-config';

const createdDirectories = new Set<string>();

async function bindClientLauncher(data: Fixture): Promise<string> {
    const launcher = path.join(data.root, 'tools', 'lab', 'start-client-initialization-login.ps1');
    await writeFile(launcher, '# synthetic pinned launcher\n');
    const profile = JSON.parse(await readFile(data.profilePath, 'utf8'));
    profile.launch_files['tools/lab/start-client-initialization-login.ps1'] = sha(await readFile(launcher));
    const profileBytes = await writeJson(data.profilePath, profile);
    const config = JSON.parse(await readFile(data.configurationPath, 'utf8'));
    config.profileSha256 = sha(profileBytes);
    await writeJson(data.configurationPath, config);
    return launcher;
}

afterEach(async () => {
    const temporaryRoot = path.resolve(os.tmpdir());
    for (const directory of [...createdDirectories]) {
        const absolute = path.resolve(directory);
        const relative = path.relative(temporaryRoot, absolute);
        if (!createdDirectories.has(absolute) || relative === '' || relative.startsWith('..') || path.isAbsolute(relative)) {
            throw new Error('Refusing to remove a path outside this test fixture list and os.tmpdir().');
        }
        await rm(absolute, { recursive: true, force: true });
        createdDirectories.delete(absolute);
    }
});

function sha(bytes: Uint8Array | string): string {
    return createHash('sha256').update(bytes).digest('hex');
}

describe('pinned client launch configuration', () => {
    it.skipIf(process.platform !== 'win32')('loads only the fixed script from the service profile', async () => {
        const data = await fixture();
        const launcher = await bindClientLauncher(data);
        const configuration = await readLocalClientConfiguration(data.configurationPath);
        expect(configuration.launcherPath).toBe(launcher);
        expect(configuration.repositoryRoot).toBe(data.root);
        expect(configuration.powershellPath).toMatch(/System32\\WindowsPowerShell\\v1.0\\powershell.exe$/);
    });

    it('rejects a launch script altered after profile binding', async () => {
        const data = await fixture();
        const launcher = await bindClientLauncher(data);
        await writeFile(launcher, '# modified after binding\n');
        await expect(readLocalClientConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'CLIENT_LAUNCHER_HASH_MISMATCH' });
    });

    it('rejects a script absent from the approved profile', async () => {
        const data = await fixture();
        await expect(readLocalClientConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'CLIENT_LAUNCHER_INVALID' });
    });
});

async function writeJson(filename: string, value: unknown): Promise<Buffer> {
    const bytes = Buffer.from(JSON.stringify(value), 'utf8');
    await writeFile(filename, bytes);
    return bytes;
}

async function waitFor(condition: () => boolean, message: string): Promise<void> {
    for (let attempt = 0; attempt < 100; attempt += 1) {
        if (condition()) return;
        await new Promise(resolve => setTimeout(resolve, 5));
    }
    throw new Error(message);
}

interface Fixture {
    root: string;
    configurationPath: string;
    profilePath: string;
    entryPoint: string;
    profileSha256: string;
    pythonSha256: string;
}

async function fixture(): Promise<Fixture> {
    const root = path.resolve(await mkdtemp(path.join(os.tmpdir(), 'ap-local-game-')));
    createdDirectories.add(root);
    const entryPoint = path.join(root, 'tools', 'lab', 'run_local_service.py');
    const privateRoot = path.join(root, 'private');
    await mkdir(path.dirname(entryPoint), { recursive: true });
    await mkdir(privateRoot, { recursive: true });
    const entryBytes = Buffer.from('synthetic local game entry\n');
    await writeFile(entryPoint, entryBytes);

    const storePath = path.join(privateRoot, 'save-v7.json');
    const bindings = {
        session_config_sha256: sha('session-config'),
        seed_sha256: sha('seed'),
        content_config_sha256: sha('content-config')
    };
    await writeJson(storePath, {
        format_version: 7,
        revision: 92,
        binding: bindings,
        role_transactions: [{ kind: 'synthetic' }, { kind: 'synthetic' }]
    });

    const sessionPath = path.join(privateRoot, 'session.json');
    const seedPath = path.join(privateRoot, 'seed.json');
    const contentPath = path.join(privateRoot, 'content.json');
    await writeFile(sessionPath, 'session-config');
    await writeFile(seedPath, 'seed');
    await writeFile(contentPath, 'content-config');
    const settingsPath = path.join(privateRoot, 'settings-config.json');
    const settingsConfig = {
        format_version: 7,
        path: storePath,
        binding: bindings,
        archive_text_policy: {},
        navigation_catalog_sha256: sha('navigation'),
        progression_catalog_sha256: sha('progression'),
        daily_sign_asset_sha256: sha('daily-sign'),
        seven_day_activity_asset_sha256: sha('seven-day'),
        reward_capture_sha256: sha('reward-capture'),
        role_gift_rules_sha256: sha('role-gift-rules')
    };
    const settingsBytes = await writeJson(settingsPath, settingsConfig);
    const sessionHash = sha(await readFile(sessionPath));
    const seedHash = sha(await readFile(seedPath));
    const contentHash = sha(await readFile(contentPath));
    const settingsHash = sha(settingsBytes);
    const approvedPath = path.join(privateRoot, 'approved-manifest.json');
    const approved = {
        format_version: 2,
        phase: 'initialization',
        entry: 'v5_server.business.h07_local_initialization',
        listeners: [
            { capability: 'sdk', address: '127.0.0.1', port: 18443 },
            { capability: 'gateway', address: '127.0.0.1', port: 18080 },
            { capability: 'authentication', address: '127.0.0.1', port: 18444 }
        ],
        artifacts: {
            settings_store_config: { path: settingsPath, sha256: settingsHash },
            local_session_config: { path: sessionPath, sha256: sessionHash },
            seed: { path: seedPath, sha256: seedHash },
            content_config: { path: contentPath, sha256: contentHash }
        }
    };
    const approvedBytes = await writeJson(approvedPath, approved);
    const pythonPath = path.join(privateRoot, 'synthetic-python.exe');
    await writeFile(pythonPath, 'synthetic interpreter bytes');
    const pythonSha256 = sha(await readFile(pythonPath));
    const profilePath = path.join(privateRoot, 'profile-v1.json');
    const profile = {
        format_version: 1,
        python: { path: pythonPath, sha256: pythonSha256 },
        approved_manifest: { path: approvedPath, sha256: sha(approvedBytes) },
        client_plan_template: { path: path.join(privateRoot, 'client-plan.json'), sha256: sha('client-plan') },
        launch_files: { 'tools/lab/run_local_service.py': sha(entryBytes) },
        guard_hashes: {},
        data_root: root,
        store_path: storePath,
        ttl_seconds: 60
    };
    const profileBytes = await writeJson(profilePath, profile);
    const configurationPath = path.join(privateRoot, 'runtime.local.json');
    await writeJson(configurationPath, {
        version: 1,
        profilePath,
        profileSha256: sha(profileBytes),
        entryPoint
    });
    return { root, configurationPath, profilePath, entryPoint, profileSha256: sha(profileBytes), pythonSha256 };
}

type FakeRequest = { version: number; ownerId: string; requestId: string; command: 'status' | 'shutdown' };
type FakeChild = EventEmitter & {
    stdin: PassThrough;
    stdout: PassThrough;
    stderr: PassThrough;
    ownerId: string;
    instanceId: string;
    requests: FakeRequest[];
    readySnapshot: Record<string, unknown> | null;
    args: string[];
    options: { cwd?: string; shell?: boolean; windowsHide?: boolean; stdio?: string[] };
    closed: boolean;
    expire: () => void;
};

type FakeMode = 'normal' | 'hold-initial-status' | 'no-first-exit' | 'invalid-owner' | 'ready-extra'
    | 'bad-utf8' | 'duplicate-key' | 'oversized' | 'manifest-drift' | 'profile-drift' | 'instance-drift'
    | 'stderr-secret' | 'eof-after-invalid-status' | 'eof-after-invalid-status-wrong-identity'
    | 'eof-before-ready' | 'prestart-checking' | 'prestart-preparing' | 'prestart-starting'
    | 'prestart-no-progress' | 'prestart-exit-zero' | 'prestart-late-starting'
    | 'prestart-stderr' | 'prestart-invalid-failure';

function fakePython(fixtureData: Fixture, mode: FakeMode = 'normal') {
    const children: FakeChild[] = [];
    const commands: string[] = [];
    const spawnFake = ((_exe: string, args: string[], options: FakeChild['options']) => {
        const ownerId = args[args.indexOf('--desktop-control') + 1];
        const child = Object.assign(new EventEmitter(), {
            stdin: new PassThrough(),
            stdout: new PassThrough(),
            stderr: new PassThrough(),
            ownerId,
            instanceId: randomUUID(),
            requests: [] as FakeRequest[],
            readySnapshot: null,
            args: [...args],
            options: { ...options },
            closed: false,
            expire: () => undefined
        }) as FakeChild;
        const index = children.push(child) - 1;
        const startTime = new Date(Date.now() - 1000).toISOString();
        const endTime = new Date(Date.now() + 60_000).toISOString();
        const manifestSha256 = sha(`manifest-${index}`);
        let readySnapshot: Record<string, unknown> | null = null;
        const makeSnapshot = (state: 'READY' | 'STOPPED', adjustments: Record<string, unknown> = {}) => {
            const snapshot = {
                state,
                scope: 'local-game',
                serviceReady: state === 'READY',
                businessReady: false,
                hallPassed: false,
                instanceId: child.instanceId,
                manifestSha256,
                profileSha256: fixtureData.profileSha256,
                startedAt: startTime,
                expiresAt: endTime,
                outputDirectory: path.join(fixtureData.root, 'qa', 'h05', 'local-token-login-20261014-a',
                    `initialization-login-manual-${child.instanceId}`),
                listeners: [
                    { capability: 'sdk', address: '127.0.0.1', port: 18443, ready: state === 'READY' },
                    { capability: 'gateway', address: '127.0.0.1', port: 18080, ready: state === 'READY' },
                    { capability: 'authentication', address: '127.0.0.1', port: 18444, ready: state === 'READY' }
                ],
                save: { verified: true, revision: 92, transactionCount: 2, updatedAt: new Date().toISOString() },
                ...adjustments
            };
            return snapshot;
        };
        const send = (value: unknown) => child.stdout.write(`${JSON.stringify(value)}\n`);
        const sendProgress = (stage: string) => send({ kind: 'progress', version: 1, ownerId, stage, at: new Date().toISOString() });
        const close = (code: number | null) => {
            if (child.closed) return;
            child.closed = true;
            child.emit('close', code);
        };
        const sendReady = () => {
            sendProgress('checking');
            sendProgress('preparing');
            sendProgress('starting');
            sendProgress('binding');
            readySnapshot = makeSnapshot('READY');
            child.readySnapshot = readySnapshot;
            const ready = { kind: 'ready', version: 1,
                ownerId: mode === 'invalid-owner' ? randomUUID() : ownerId,
                snapshot: readySnapshot };
            if (mode === 'ready-extra') Object.assign(ready, { unexpected: true });
            send(ready);
        };
        const sendStopped = (reason: 'command' | 'ttl' | 'eof', snapshot = makeSnapshot('STOPPED')) => {
            send({ kind: 'stopped', version: 1, ownerId, snapshot, reason });
        };
        child.expire = () => {
            sendProgress('stopping');
            sendStopped('ttl');
            setImmediate(() => close(0));
        };
        const sendResponse = (request: FakeRequest, requestIndex: number) => {
            if (request.command === 'shutdown') {
                sendProgress('stopping');
                sendStopped('command');
                send({ kind: 'response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: makeSnapshot('STOPPED') } });
                if (!(mode === 'no-first-exit' && index === 0)) setImmediate(() => close(0));
                return;
            }
            if (mode === 'manifest-drift') {
                send({ kind: 'response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: makeSnapshot('READY', { manifestSha256: sha('changed-manifest') }) } });
                return;
            }
            if (mode === 'profile-drift') {
                send({ kind: 'response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: makeSnapshot('READY', { profileSha256: sha('changed-profile') }) } });
                return;
            }
            if (mode === 'instance-drift') {
                send({ kind: 'response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: makeSnapshot('READY', { instanceId: randomUUID() }) } });
                return;
            }
            if ((mode === 'eof-after-invalid-status' || mode === 'eof-after-invalid-status-wrong-identity')
                && requestIndex === 0) {
                send({ kind: 'response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: makeSnapshot('READY', { unexpected: 'invalid' }) } });
                return;
            }
            send({ kind: 'response', version: 1, ownerId, requestId: request.requestId,
                result: { ok: true, value: readySnapshot } });
        };

        child.stdin.on('data', chunk => {
            const requests = chunk.toString('utf8').split('\n').filter(Boolean);
            for (const line of requests) {
                const request = JSON.parse(line) as FakeRequest;
                commands.push(request.command);
                const requestIndex = child.requests.push(request) - 1;
                if (mode === 'hold-initial-status' && request.command === 'status' && requestIndex === 0) continue;
                sendResponse(request, requestIndex);
            }
        });
        child.stdin.on('finish', () => {
            if ((mode === 'stderr-secret' || mode === 'eof-before-ready' || mode === 'eof-after-invalid-status'
                || mode === 'eof-after-invalid-status-wrong-identity') && !child.closed) {
                if (mode === 'eof-after-invalid-status-wrong-identity') {
                    const instanceId = randomUUID();
                    const outputDirectory = path.join(fixtureData.root, 'qa', 'h05', 'local-token-login-20261014-a',
                        `initialization-login-manual-${instanceId}`);
                    sendStopped('eof', makeSnapshot('STOPPED', { instanceId, outputDirectory }));
                } else {
                    sendStopped('eof');
                }
                setImmediate(() => close(0));
            }
        });
        const prestartStages: Partial<Record<FakeMode, string[]>> = {
            'prestart-checking': ['checking'],
            'prestart-preparing': ['checking', 'preparing'],
            'prestart-starting': ['checking', 'preparing', 'starting'],
            'prestart-no-progress': [],
            'prestart-exit-zero': ['checking'],
            'prestart-late-starting': ['checking'],
            'prestart-stderr': ['checking'],
            'prestart-invalid-failure': ['checking']
        };
        if (prestartStages[mode] !== undefined) {
            for (const stage of prestartStages[mode]!) sendProgress(stage);
            send({ kind: 'failure', version: 1, ownerId,
                code: mode === 'prestart-invalid-failure' ? 'Service-Port-In-Use' : 'service-port-in-use' });
            setImmediate(() => {
                if (mode === 'prestart-late-starting') sendProgress('starting');
                if (mode === 'prestart-stderr') child.stderr.write('private-startup-detail-must-not-leak\n');
                setImmediate(() => close(mode === 'prestart-exit-zero' ? 0 : 1));
            });
        } else if (mode === 'bad-utf8') {
            child.stdout.write(Buffer.from([0xff, 0x0a]));
        } else if (mode === 'duplicate-key') {
            child.stdout.write(Buffer.from('{"kind":"progress","kind":"progress"}\n'));
        } else if (mode === 'oversized') {
            child.stdout.write(Buffer.concat([Buffer.alloc(16 * 1024 + 1, 0x20), Buffer.from('\n')]));
        } else if (mode === 'eof-before-ready') {
            send({ kind: 'failure', version: 1, ownerId, code: 'startup-failed' });
        } else {
            sendReady();
        }
        return child;
    }) as unknown as typeof spawn;

    return {
        spawn: spawnFake,
        children,
        commands,
        reply(childIndex: number, requestIndex: number) {
            const child = children[childIndex];
            const request = child?.requests[requestIndex];
            if (!child || !request) throw new Error('Synthetic request is unavailable.');
            const snapshot = child.readySnapshot;
            if (!snapshot) throw new Error('Synthetic READY snapshot is unavailable.');
            child.stdout.write(`${JSON.stringify({ kind: 'response', version: 1, ownerId: child.ownerId,
                requestId: request.requestId, result: { ok: true, value: snapshot } })}\n`);
        },
        expire(childIndex: number) {
            const child = children[childIndex];
            if (!child) throw new Error('Synthetic child is unavailable.');
            child.expire();
        }
    };
}

function supervisor(data: Fixture, fake: ReturnType<typeof fakePython>, timeouts = {}) {
    return new LocalGameSupervisor({ configurationPath: data.configurationPath, spawn: fake.spawn,
        startupTimeoutMs: 300, requestTimeoutMs: 300, exitTimeoutMs: 300, ...timeouts });
}

describe('private local game supervisor', () => {
    it('loads bound save metadata, verifies READY independently, stops normally, and uses fresh identities on restart', async () => {
        const data = await fixture();
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        expect(await service.initialize()).toMatchObject({ configured: true, save: { verified: true, revision: 92, transactionCount: 2 } });
        expect(fake.children).toHaveLength(0);

        const ready = await service.start();
        expect(ready).toMatchObject({ state: 'READY', scope: 'local-game', serviceReady: true,
            businessReady: false, hallPassed: false, canStop: true,
            snapshot: { state: 'READY', businessReady: false, hallPassed: false, profileSha256: data.profileSha256 } });
        expect(fake.children[0]?.args.slice(0, 4)).toEqual(['-I', '-u', '-B', data.entryPoint]);
        expect(fake.children[0]?.args.slice(4, 7)).toEqual(['--profile', data.profilePath, '--desktop-control']);
        expect(fake.children[0]?.options).toMatchObject({ cwd: path.dirname(data.entryPoint), shell: false, windowsHide: true,
            stdio: ['pipe', 'pipe', 'pipe'] });
        expect(fake.commands).toEqual(['status']);
        expect(service.getOwnedLogDirectory()).toBe(path.join(data.root, 'qa', 'h05', 'local-token-login-20261014-a',
            `initialization-login-manual-${ready.snapshot?.instanceId}`));

        const mutated = service.getStatus();
        if (mutated.snapshot) mutated.snapshot.listeners[0]!.port = 7;
        expect(service.getStatus().snapshot?.listeners[0]?.port).toBe(18443);

        await service.start();
        expect(fake.commands).toEqual(['status', 'status']);
        const stopped = await service.stop();
        expect(stopped).toMatchObject({ state: 'STOPPED', serviceReady: false, snapshot: { state: 'STOPPED' } });
        expect(fake.commands).toEqual(['status', 'status', 'status', 'shutdown']);

        const next = await service.start();
        expect(fake.children).toHaveLength(2);
        expect(next.ownerId).not.toBe(ready.ownerId);
        expect(next.snapshot?.instanceId).not.toBe(ready.snapshot?.instanceId);
        await service.stop();
    });

    it('treats a verified TTL stopped event and normal exit as STOPPED', async () => {
        const data = await fixture();
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        const ready = await service.start();
        fake.expire(0);
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic TTL close did not arrive.');
        expect(service.getStatus()).toMatchObject({ state: 'STOPPED', serviceReady: false,
            snapshot: { state: 'STOPPED' }, lastError: null });
        expect(service.getOwnedLogDirectory()).toBe(ready.snapshot?.outputDirectory);
    });

    it.each([
        ['owner identity', 'invalid-owner'],
        ['phase UUID drift', 'instance-drift'],
        ['unknown field', 'ready-extra'],
        ['invalid UTF-8', 'bad-utf8'],
        ['duplicate JSON key', 'duplicate-key'],
        ['overlong line', 'oversized'],
        ['manifest hash drift', 'manifest-drift'],
        ['profile hash drift', 'profile-drift']
    ] as const)('rejects %s without accepting readiness', async (_name, mode) => {
        const data = await fixture();
        const fake = fakePython(data, mode);
        const service = supervisor(data, fake, { startupTimeoutMs: 120, requestTimeoutMs: 120 });
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONTROL_INVALID' });
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false, businessReady: false, hallPassed: false });
        expect(fake.children).toHaveLength(1);
        expect(fake.commands).toEqual(mode === 'manifest-drift' || mode === 'profile-drift' || mode === 'instance-drift'
            ? ['status'] : []);
    });

    it('treats nonempty stderr as a fixed failure, withholds its content, and accepts later verified EOF cleanup', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'stderr-secret');
        const service = supervisor(data, fake);
        await service.start();
        fake.children[0]!.stderr.write('private-secret-must-not-leak\n');
        await waitFor(() => service.getStatus().state === 'FAILED', 'Nonempty stderr did not fail the owner.');
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic stderr-triggered EOF shutdown did not close.');

        const visible = JSON.stringify(service.getStatus());
        expect(visible).not.toContain('private-secret-must-not-leak');
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false,
            lastError: { code: 'LOCAL_GAME_STDERR_UNEXPECTED' } });
        expect(service.getStatus().lastError?.detail).toBe('本地服务输出了未预期的诊断信息，请检查配置后重试。');
        await expect(service.shutdownForQuit()).resolves.toBeUndefined();
        expect(service.getStatus()).toMatchObject({ state: 'FAILED',
            lastError: { code: 'LOCAL_GAME_STDERR_UNEXPECTED' } });
    });

    it.each(['entry', 'profile', 'runtime'] as const)('rejects changed %s binding before spawn', async target => {
        const data = await fixture();
        if (target === 'entry') await writeFile(data.entryPoint, 'changed synthetic entry');
        else if (target === 'profile') await writeFile(data.profilePath, '{"format_version":1}');
        else await writeFile(path.join(data.root, 'private', 'synthetic-python.exe'), 'changed interpreter bytes');
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        const expectedCode = target === 'entry' ? 'LOCAL_GAME_ENTRY_HASH_MISMATCH'
            : target === 'profile' ? 'LOCAL_GAME_PROFILE_HASH_MISMATCH' : 'LOCAL_GAME_RUNTIME_HASH_MISMATCH';
        await expect(service.start()).rejects.toMatchObject({ code: expectedCode });
        expect(fake.children).toHaveLength(0);
    });

    it('rejects a missing external configuration without spawning', async () => {
        const data = await fixture();
        const fake = fakePython(data);
        const service = new LocalGameSupervisor({ configurationPath: path.join(data.root, 'private', 'missing.json'), spawn: fake.spawn });
        expect(await service.initialize()).toMatchObject({ configured: false, state: 'FAILED', lastError: { detail: '本地服务文件或目录不可用。' } });
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONFIGURATION_INVALID' });
        expect(fake.children).toHaveLength(0);
    });

    it('uses the strict duplicate-key parser for the external configuration', async () => {
        const data = await fixture();
        const configText = `{"version":1,"version":1,"profilePath":${JSON.stringify(data.profilePath)},` +
            `"profileSha256":"${data.profileSha256}","entryPoint":${JSON.stringify(data.entryPoint)}}`;
        await writeFile(data.configurationPath, configText);
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONFIGURATION_INVALID' });
        expect(fake.children).toHaveLength(0);
    });

    it('rejects an arbitrary QA script even when it exists beside the approved entry', async () => {
        const data = await fixture();
        const otherEntry = path.join(path.dirname(data.entryPoint), 'arbitrary-qa.py');
        await writeFile(otherEntry, 'synthetic arbitrary QA entry');
        await writeJson(data.configurationPath, {
            version: 1,
            profilePath: data.profilePath,
            profileSha256: data.profileSha256,
            entryPoint: otherEntry
        });
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_ENTRY_INVALID' });
        expect(fake.children).toHaveLength(0);
    });

    it('rejects concurrent lifecycle operations and keeps timed-out ownership until close', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'no-first-exit');
        const service = supervisor(data, fake, { exitTimeoutMs: 35 });
        await service.start();
        await expect(service.stop()).rejects.toMatchObject({ code: 'LOCAL_GAME_EXIT_TIMEOUT' });
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', lastError: { code: 'LOCAL_GAME_EXIT_TIMEOUT' } });
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_OWNERSHIP_UNRESOLVED' });

        const firstOwner = fake.children[0]!.ownerId;
        fake.children[0]!.emit('close', 0);
        await new Promise(resolve => setImmediate(resolve));
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', lastError: { code: 'LOCAL_GAME_EXIT_TIMEOUT' } });
        await expect(service.shutdownForQuit()).resolves.toBeUndefined();
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', lastError: { code: 'LOCAL_GAME_EXIT_TIMEOUT' } });
        const second = await service.start();
        expect(fake.children).toHaveLength(2);
        expect(second.ownerId).not.toBe(firstOwner);
        await service.stop();
    });

    it('serializes a pending status request and waits for startup before controlled quit', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'hold-initial-status');
        const service = supervisor(data, fake);
        const start = service.start();
        void start.catch(() => undefined);
        await waitFor(() => fake.children.length === 1, 'Synthetic child did not start.');
        await waitFor(() => fake.children[0]?.requests.length === 1, 'Synthetic status request did not arrive.');
        await expect(service.start()).rejects.toMatchObject({ code: 'SERVICE_BUSY' });
        await expect(service.stop()).rejects.toMatchObject({ code: 'SERVICE_BUSY' });
        const quitting = service.shutdownForQuit();
        fake.reply(0, 0);
        await start;
        await quitting;
        expect(service.getStatus()).toMatchObject({ state: 'STOPPED', serviceReady: false });
        expect(fake.commands).toEqual(['status', 'status', 'shutdown']);
    });

    it('cooperatively closes its pipe after protocol failure and clears ownership only on child close', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'eof-after-invalid-status');
        const service = supervisor(data, fake, { requestTimeoutMs: 120 });
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONTROL_INVALID' });
        expect(fake.children[0]?.stdin.writableEnded).toBe(true);
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic EOF shutdown did not close.');
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', canStart: true,
            lastError: { code: 'LOCAL_GAME_CONTROL_INVALID' } });
        expect(fake.children[0]?.closed).toBe(true);
    });

    it('allows quit after a failed owner reports a matching EOF stop and exits zero, while retaining FAILED', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'eof-after-invalid-status');
        const service = supervisor(data, fake);
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONTROL_INVALID' });
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic EOF shutdown did not close.');

        await expect(service.shutdownForQuit()).resolves.toBeUndefined();
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false,
            lastError: { code: 'LOCAL_GAME_CONTROL_INVALID' } });
    });

    it('does not treat a late stopped event for a different phase identity as cleanup evidence', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'eof-after-invalid-status-wrong-identity');
        const service = supervisor(data, fake);
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONTROL_INVALID' });
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic invalid EOF shutdown did not close.');

        await expect(service.shutdownForQuit()).rejects.toMatchObject({ code: 'LOCAL_GAME_EXIT_UNCONFIRMED' });
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false,
            lastError: { code: 'LOCAL_GAME_CONTROL_INVALID' } });
    });

    it('does not accept cleanup evidence before a READY phase identity was established', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'eof-before-ready');
        const service = supervisor(data, fake);
        await expect(service.start()).rejects.toMatchObject({ code: 'startup-failed' });
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic pre-READY EOF shutdown did not close.');

        await expect(service.shutdownForQuit()).rejects.toMatchObject({ code: 'LOCAL_GAME_EXIT_UNCONFIRMED' });
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false,
            lastError: { code: 'startup-failed' } });
    });

    it.each(['prestart-checking', 'prestart-preparing'] as const)(
        'allows quit after an owner reports a legal pre-start failure at %s and exits with code 1', async mode => {
            const data = await fixture();
            const fake = fakePython(data, mode);
            const service = supervisor(data, fake);
            await expect(service.start()).rejects.toMatchObject({ code: 'service-port-in-use' });
            await waitFor(() => fake.children[0]?.closed === true, 'Synthetic pre-start failure did not close.');

            await expect(service.shutdownForQuit()).resolves.toBeUndefined();
            expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false,
                lastError: { code: 'service-port-in-use' } });
        }
    );

    it.each([
        ['starting was reached', 'prestart-starting'],
        ['progress was missing', 'prestart-no-progress'],
        ['exit code 0 followed failure', 'prestart-exit-zero'],
        ['starting arrived after failure', 'prestart-late-starting'],
        ['stderr followed failure', 'prestart-stderr'],
        ['failure code was malformed', 'prestart-invalid-failure']
    ] as const)('does not treat a pre-start failure as safe to quit when %s', async (_reason, mode) => {
        const data = await fixture();
        const fake = fakePython(data, mode);
        const service = supervisor(data, fake);
        const expectedFailureCode = mode === 'prestart-invalid-failure' ? 'LOCAL_GAME_CONTROL_INVALID'
            : 'service-port-in-use';
        await expect(service.start()).rejects.toMatchObject({ code: expectedFailureCode });
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic pre-start case did not close.');

        await expect(service.shutdownForQuit()).rejects.toMatchObject({ code: 'LOCAL_GAME_EXIT_UNCONFIRMED' });
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false,
            lastError: { code: expectedFailureCode } });
    });
});

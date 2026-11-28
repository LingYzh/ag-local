import { afterEach, describe, expect, it } from 'vitest';
import { createHash, randomUUID } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import type { spawn } from 'node:child_process';
import path from 'node:path';
import os from 'node:os';
import { LocalGameSupervisor } from '../src/main/local-game-supervisor';
import { readLocalClientConfiguration, readLocalGameConfiguration } from '../src/main/local-game-config';
import type { GmControlPayload, GmSendRequest, GmView } from '../src/shared/gm-contracts';
import type { GmOrderCatalog, GmOrderReceipt } from '../src/shared/gm-order-contracts';
import type { RequestLogEntry, RequestLogQuery } from '../src/shared/request-log-contracts';

const createdDirectories = new Set<string>();

async function bindClientLauncher(data: Fixture): Promise<string> {
    const launcher = path.join(data.root, 'tools', 'lab', 'start-client-initialization-login.ps1');
    await writeFile(launcher, '# synthetic pinned launcher\n');
    const profile = JSON.parse(await readFile(data.profilePath, 'utf8'));
    profile.launch_files['tools/lab/start-client-initialization-login.ps1'] = sha(await readFile(launcher));
    const profileBytes = await writeJson(data.profilePath, profile);
    data.profileSha256 = sha(profileBytes);
    const config = JSON.parse(await readFile(data.configurationPath, 'utf8'));
    config.profileSha256 = sha(profileBytes);
    await writeJson(data.configurationPath, config);
    return launcher;
}

async function bindDeployment(data: Fixture): Promise<{ deploymentPath: string; value: Record<string, unknown> }> {
    const control = path.dirname(data.profilePath);
    const files: Record<string, string> = {};
    for (const name of ['account_ownership_path', 'network_guard_path', 'prior_summary_path']) {
        files[name] = path.join(control, `${name}.json`);
        await writeFile(files[name], '{}');
    }
    const value: Record<string, unknown> = {
        format_version: 1, installation_id: '123e4567-e89b-42d3-a456-426614174000',
        strategy: 'legacy-account', account_name: 'AGLocalLab', application_root: data.root,
        data_root: data.root, control_root: control, client_root: data.root, client_logs_root: data.root,
        reference_root: data.root, lab_root: data.root, runtime_root: control, account_profile: data.root,
        base_certificate_directory: data.root, open_certificate_directory: data.root,
        prior_run_directory: data.root, ...files,
    };
    const deploymentPath = path.join(control, 'deployment.json');
    const bytes = await writeJson(deploymentPath, value);
    const profile = JSON.parse(await readFile(data.profilePath, 'utf8'));
    profile.format_version = 2;
    profile.deployment_instance = { path: deploymentPath, sha256: sha(bytes) };
    for (const relative of ['tools/lab/deployment_instance.py', 'tools/lab/deployment-instance.ps1',
        'tools/lab/deployment-client-verification.ps1', 'tools/lab/client-network-guard.ps1']) {
        const source = path.join(data.root, ...relative.split('/'));
        await writeFile(source, `fixture ${relative}`);
        profile.launch_files[relative] = sha(await readFile(source));
    }
    const profileBytes = await writeJson(data.profilePath, profile);
    data.profileSha256 = sha(profileBytes);
    const config = JSON.parse(await readFile(data.configurationPath, 'utf8'));
    config.profileSha256 = sha(profileBytes);
    await writeJson(data.configurationPath, config);
    return { deploymentPath, value };
}

async function bindCurrentUserDeployment(data: Fixture): Promise<{
    deploymentPath: string;
    adapterManifestPath: string;
    value: Record<string, unknown>;
}> {
    const control = path.dirname(data.profilePath);
    const installationId = '123e4567-e89b-42d3-a456-426614174000';
    const stateRoot = path.join(data.root, 'client-state', installationId);
    await mkdir(stateRoot, { recursive: true });
    const networkGuardPath = path.join(control, 'network-guard.json');
    const priorSummaryPath = path.join(control, 'prior-summary.json');
    const adapterManifestPath = path.join(data.root, 'tools', 'lab', 'adapter-manifest.json');
    await writeFile(networkGuardPath, '{}');
    await writeFile(priorSummaryPath, '{}');
    const brokerPath = path.join(data.root, 'tools', 'lab', 'native', 'broker.bin');
    const adapterPath = path.join(data.root, 'tools', 'lab', 'native', 'adapter.bin');
    const policyPath = path.join(data.root, 'tools', 'lab', 'login_state_policy.py');
    await mkdir(path.dirname(brokerPath), { recursive: true });
    await writeFile(brokerPath, 'synthetic broker bytes');
    await writeFile(adapterPath, 'synthetic adapter bytes');
    await writeFile(policyPath, 'synthetic policy bytes');
    const value: Record<string, unknown> = {
        format_version: 2,
        installation_id: installationId,
        strategy: 'current-user-lightweight',
        application_root: data.root,
        data_root: data.root,
        control_root: control,
        client_root: data.root,
        client_logs_root: data.root,
        reference_root: data.root,
        runtime_root: control,
        network_guard_path: networkGuardPath,
        base_certificate_directory: data.root,
        open_certificate_directory: data.root,
        prior_summary_path: priorSummaryPath,
        prior_run_directory: data.root,
        state_root: stateRoot,
        registry_key: `Software\\AGLocal\\Instances\\${installationId}\\PlayerPrefs`,
        adapter_manifest_path: adapterManifestPath,
        current_user_sid: 'S-1-5-21-123456789-234567890-345678901-1001',
    };
    for (const relative of ['tools/lab/deployment_instance.py', 'tools/lab/deployment-instance.ps1',
        'tools/lab/deployment-client-verification.ps1', 'tools/lab/client-network-guard.ps1',
        'tools/lab/current_user_client.py', 'tools/lab/current_user_runtime.py',
        'tools/lab/start-current-user-client.ps1', 'tools/lab/login_state_policy.py']) {
        const source = path.join(data.root, ...relative.split('/'));
        if (source !== policyPath) await writeFile(source, `fixture ${relative}`);
    }
    const adapterManifest = {
        format_version: 1,
        tuple: '5.3.1-307-321',
        abi_version: 1,
        broker: { path: 'tools/lab/native/broker.bin', sha256: sha(await readFile(brokerPath)) },
        adapter: { path: 'tools/lab/native/adapter.bin', sha256: sha(await readFile(adapterPath)) },
        policy: { path: 'tools/lab/login_state_policy.py', sha256: sha(await readFile(policyPath)) },
        client_sha256: sha('synthetic client'),
        qualification_sha256: sha('synthetic qualification')
    };
    const adapterManifestBytes = await writeJson(adapterManifestPath, adapterManifest);
    const deploymentPath = path.join(control, 'deployment.json');
    const bytes = await writeJson(deploymentPath, value);
    const profile = JSON.parse(await readFile(data.profilePath, 'utf8'));
    profile.format_version = 3;
    profile.deployment_instance = { path: deploymentPath, sha256: sha(bytes) };
    profile.client_adapter_manifest = { path: adapterManifestPath, sha256: sha(adapterManifestBytes) };
    for (const relative of ['tools/lab/deployment_instance.py', 'tools/lab/deployment-instance.ps1',
        'tools/lab/deployment-client-verification.ps1', 'tools/lab/client-network-guard.ps1',
        'tools/lab/current_user_client.py', 'tools/lab/current_user_runtime.py',
        'tools/lab/start-current-user-client.ps1', 'tools/lab/login_state_policy.py']) {
        const source = path.join(data.root, ...relative.split('/'));
        profile.launch_files[relative] = sha(await readFile(source));
    }
    const profileBytes = await writeJson(data.profilePath, profile);
    data.profileSha256 = sha(profileBytes);
    const config = JSON.parse(await readFile(data.configurationPath, 'utf8'));
    config.profileSha256 = sha(profileBytes);
    await writeJson(data.configurationPath, config);
    return { deploymentPath, adapterManifestPath, value };
}

async function updateProfile(data: Fixture, change: (profile: Record<string, unknown>) => void): Promise<void> {
    const profile = JSON.parse(await readFile(data.profilePath, 'utf8')) as Record<string, unknown>;
    change(profile);
    const profileBytes = await writeJson(data.profilePath, profile);
    data.profileSha256 = sha(profileBytes);
    const config = JSON.parse(await readFile(data.configurationPath, 'utf8')) as Record<string, unknown>;
    config.profileSha256 = sha(profileBytes);
    await writeJson(data.configurationPath, config);
}

async function repinDeployment(data: Fixture, deploymentPath: string, bytes: Buffer): Promise<void> {
    await writeFile(deploymentPath, bytes);
    const profile = JSON.parse(await readFile(data.profilePath, 'utf8'));
    profile.deployment_instance.sha256 = sha(bytes);
    const profileBytes = await writeJson(data.profilePath, profile);
    const config = JSON.parse(await readFile(data.configurationPath, 'utf8'));
    config.profileSha256 = sha(profileBytes);
    await writeJson(data.configurationPath, config);
}

async function repinAdapterManifest(data: Fixture, adapterManifestPath: string, bytes: Buffer): Promise<void> {
    await writeFile(adapterManifestPath, bytes);
    await updateProfile(data, profile => {
        Object.assign(profile.client_adapter_manifest as Record<string, unknown>,
            { path: adapterManifestPath, sha256: sha(bytes) });
    });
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
    it('accepts a pinned v2 instance and forwards its binding to the client', async () => {
        const data = await fixture();
        await bindClientLauncher(data);
        const { deploymentPath } = await bindDeployment(data);
        expect(Object.keys(JSON.parse(await readFile(deploymentPath, 'utf8')))).toHaveLength(19);
        const game = await readLocalGameConfiguration(data.configurationPath);
        expect(game.repositoryRoot).toBe(data.root);
        if (process.platform === 'win32') {
            const client = await readLocalClientConfiguration(data.configurationPath);
            expect(client.deploymentPath).toBe(deploymentPath);
            expect(client.deploymentSha256).toBe(sha(await readFile(deploymentPath)));
            expect(client.deploymentStrategy).toBe('legacy-account');
        }
    });

    it('accepts current-user-lightweight with profile v3 and returns its strategy', async () => {
        const data = await fixture(3);
        await bindClientLauncher(data);
        const { deploymentPath, adapterManifestPath, value } = await bindCurrentUserDeployment(data);
        expect(Object.keys(value)).toHaveLength(19);
        const game = await readLocalGameConfiguration(data.configurationPath);
        expect(game.repositoryRoot).toBe(data.root);
        if (process.platform === 'win32') {
            const client = await readLocalClientConfiguration(data.configurationPath);
            expect(client.deploymentPath).toBe(deploymentPath);
            expect(client.deploymentSha256).toBe(sha(await readFile(deploymentPath)));
            expect(client.deploymentStrategy).toBe('current-user-lightweight');
        }

        const otherStateRoot = path.join(data.root, 'client-state', 'other-instance');
        await mkdir(otherStateRoot, { recursive: true });
        const outsideAdapterRoot = path.resolve(await mkdtemp(path.join(os.tmpdir(), 'ap-outside-adapter-')));
        createdDirectories.add(outsideAdapterRoot);
        const outsideAdapterPath = path.join(outsideAdapterRoot, 'adapter-manifest.json');
        await writeFile(outsideAdapterPath, '{}');

        for (const change of [
            { registry_key: 'Software\\AGLocal\\Instances\\wrong\\PlayerPrefs' },
            { state_root: otherStateRoot },
            { adapter_manifest_path: outsideAdapterPath },
            { strategy: 'unknown-strategy' },
            { format_version: 3 },
        ]) {
            await repinDeployment(data, deploymentPath, Buffer.from(JSON.stringify({ ...value, ...change })));
            await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        }
        await repinDeployment(data, deploymentPath, Buffer.from(JSON.stringify(value)));

        const originalAdapterManifest = await readFile(adapterManifestPath);
        await updateProfile(data, profile => {
            (profile.client_adapter_manifest as Record<string, unknown>).path = path.join(data.root, 'other-manifest.json');
        });
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        await repinAdapterManifest(data, adapterManifestPath, originalAdapterManifest);

        await updateProfile(data, profile => {
            (profile.launch_files as Record<string, string>)['tools/lab/login_state_policy.py'] = '0'.repeat(64);
        });
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        await updateProfile(data, profile => {
            (profile.launch_files as Record<string, string>)['tools/lab/login_state_policy.py'] = sha('synthetic policy bytes');
        });

        const badAdapterPathManifest = JSON.parse(originalAdapterManifest.toString('utf8'));
        badAdapterPathManifest.broker.path = '../outside.bin';
        await repinAdapterManifest(data, adapterManifestPath, Buffer.from(JSON.stringify(badAdapterPathManifest)));
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });

        const badAdapterHashManifest = JSON.parse(originalAdapterManifest.toString('utf8'));
        badAdapterHashManifest.adapter.sha256 = '0'.repeat(64);
        await repinAdapterManifest(data, adapterManifestPath, Buffer.from(JSON.stringify(badAdapterHashManifest)));
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        await repinAdapterManifest(data, adapterManifestPath, originalAdapterManifest);

        await updateProfile(data, profile => {
            (profile.client_adapter_manifest as Record<string, unknown>).sha256 = '0'.repeat(64);
        });
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        await repinAdapterManifest(data, adapterManifestPath, originalAdapterManifest);

        await updateProfile(data, profile => {
            profile.format_version = 2;
            delete profile.client_adapter_manifest;
        });
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
    });

    it('accepts process-loopback adapter manifests only with a bound receipt and unchanged images', async () => {
        const data = await fixture(3);
        await bindClientLauncher(data);
        const { adapterManifestPath, value } = await bindCurrentUserDeployment(data);
        const imagePaths = [
            'AetherGazer.exe',
            'UnityPlayer.dll',
            'GameAssembly.dll',
            'AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat',
            'AetherGazer_Data/StreamingAssets/Windows/AssetHash_Info.bytes',
            'AetherGazer_Data/StreamingAssets/Windows/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes',
            'AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys',
            'UnityCrashHandler64.exe',
            'AetherGazer_Data/Plugins/ZFGameBrowser.exe',
            'AetherGazer_Data/Plugins/ZFProxyWeb.dll',
            'AetherGazer_Data/Plugins/zf_cef.dll',
        ];
        const images: Record<string, string> = {};
        for (const relative of imagePaths) {
            const imagePath = path.join(data.root, ...relative.split('/'));
            await mkdir(path.dirname(imagePath), { recursive: true });
            await writeFile(imagePath, `synthetic client image:${relative}`);
            images[relative] = sha(await readFile(imagePath));
        }
        const manifest = JSON.parse(await readFile(adapterManifestPath, 'utf8')) as Record<string, any>;
        manifest.client_sha256 = images['AetherGazer.exe'];
        const receipt = {
            format_version: 2,
            policy: 'process-loopback-v1',
            client_root: data.root,
            client_build: 'baseline-307-321',
            client_images: images,
            adapter_sha256: manifest.adapter.sha256,
            broker_sha256: manifest.broker.sha256,
            configuration_lifetime: 'owned-client-process',
        };
        const receiptBytes = Buffer.from(JSON.stringify(receipt));
        await writeFile(value.network_guard_path as string, receiptBytes);
        manifest.format_version = 2;
        manifest.network_policy = { mode: 'process-loopback-v1', receipt_sha256: sha(receiptBytes) };
        const manifestBytes = Buffer.from(JSON.stringify(manifest));
        await writeFile(adapterManifestPath, manifestBytes);
        await updateProfile(data, profile => {
            Object.assign(profile.client_adapter_manifest as Record<string, unknown>, {
                path: adapterManifestPath,
                sha256: sha(manifestBytes),
            });
        });

        const game = await readLocalGameConfiguration(data.configurationPath);
        expect(game.repositoryRoot).toBe(data.root);

        await writeFile(path.join(data.root, 'AetherGazer.exe'), 'changed executable');
        await expect(readLocalGameConfiguration(data.configurationPath))
            .rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
    });

    it('rejects modified deployment files, invalid strategy, paths and source hashes', async () => {
        const data = await fixture();
        const { deploymentPath, value } = await bindDeployment(data);
        await writeFile(deploymentPath, '{}');
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        for (const change of [
            { strategy: 'current-user-profile' },
            { runtime_root: path.join(data.root, 'tools') },
            { application_root: path.dirname(data.root) },
            { data_root: `${data.root}${path.sep}..${path.sep}${path.basename(data.root)}` },
        ]) {
            await repinDeployment(data, deploymentPath, Buffer.from(JSON.stringify({ ...value, ...change })));
            await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        }
        await repinDeployment(data, deploymentPath, Buffer.from('{"format_version":1,"format_version":1}'));
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        await repinDeployment(data, deploymentPath, Buffer.alloc(32769, 32));
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
        await repinDeployment(data, deploymentPath, Buffer.from(JSON.stringify(value)));
        await writeFile(path.join(data.root, 'tools', 'lab', 'deployment-instance.ps1'), 'changed');
        await expect(readLocalGameConfiguration(data.configurationPath)).rejects.toMatchObject({ code: 'LOCAL_GAME_DEPLOYMENT_INVALID' });
    });
    it('accepts a format-three battle_udp listener from the manifest', async () => {
        const data = await fixture(3);
        const configuration = await readLocalGameConfiguration(data.configurationPath);
        expect(configuration.listeners.map(listener => listener.capability)).toEqual(
            ['sdk', 'gateway', 'authentication', 'battle_udp']);
        expect(configuration.listeners[3]?.port).toBe(18186);
    });

    it('retains format-two three-listener compatibility for legacy configuration', async () => {
        const data = await fixture(2);
        const configuration = await readLocalGameConfiguration(data.configurationPath);
        expect(configuration.listeners.map(listener => listener.capability)).toEqual(
            ['sdk', 'gateway', 'authentication']);
    });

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
    controlRoot?: string;
    listeners: Array<{ capability: 'sdk' | 'gateway' | 'authentication' | 'battle_udp'; address: '127.0.0.1'; port: number }>;
}

async function fixture(formatVersion: 2 | 3 = 3): Promise<Fixture> {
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
    const listeners: Fixture['listeners'] = [
        { capability: 'sdk', address: '127.0.0.1', port: 18443 },
        { capability: 'gateway', address: '127.0.0.1', port: 18080 },
        { capability: 'authentication', address: '127.0.0.1', port: 18444 }
    ];
    if (formatVersion === 3) {
        listeners.push({ capability: 'battle_udp', address: '127.0.0.1', port: 18186 });
    }
    const approved = {
        format_version: formatVersion,
        phase: 'initialization',
        entry: 'v5_server.business.h07_local_initialization',
        listeners,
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
    return { root, configurationPath, profilePath, entryPoint, profileSha256: sha(profileBytes), pythonSha256, listeners };
}

type FakeRequest = {
    version: number;
    ownerId: string;
    requestId: string;
    command: 'status' | 'shutdown';
} | {
    version: number;
    ownerId: string;
    requestId: string;
    command: 'gm';
    payload: GmControlPayload;
} | {
    version: number;
    ownerId: string;
    requestId: string;
    command: 'requests';
    payload: RequestLogQuery;
};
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
    setRequestEntries: (entries: RequestLogEntry[]) => void;
    getRequestEntries: () => RequestLogEntry[];
};

type FakeMode = 'normal' | 'hold-initial-status' | 'no-first-exit' | 'invalid-owner' | 'ready-extra'
    | 'bad-utf8' | 'duplicate-key' | 'oversized' | 'manifest-drift' | 'profile-drift' | 'instance-drift'
    | 'stderr-secret' | 'eof-after-invalid-status' | 'eof-after-invalid-status-wrong-identity'
    | 'eof-before-ready' | 'prestart-checking' | 'prestart-preparing' | 'prestart-starting'
    | 'prestart-no-progress' | 'prestart-exit-zero' | 'prestart-late-starting'
    | 'prestart-stderr' | 'prestart-invalid-failure'
    | 'cleanup-a' | 'cleanup-b' | 'cleanup-owner' | 'cleanup-profile' | 'cleanup-listener'
    | 'cleanup-extra' | 'cleanup-kind' | 'cleanup-code' | 'cleanup-no-close' | 'cleanup-stderr'
    | 'cleanup-controller-exit0' | 'cleanup-trailing'
    | 'gm-business-error' | 'gm-malformed-response' | 'gm-large-catalog' | 'order-business-error'
    | 'order-malformed-response' | 'hold-gm' | 'hold-requests' | 'requests-malformed-response';

function fakePython(fixtureData: Fixture, mode: FakeMode = 'normal') {
    const children: FakeChild[] = [];
    const commands: string[] = [];
    const spawnFake = ((_exe: string, args: string[], options: FakeChild['options']) => {
        const ownerId = args[args.indexOf('--desktop-control') + 1];
        let requestEntries: RequestLogEntry[] = [];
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
            expire: () => undefined,
            setRequestEntries: (entries: RequestLogEntry[]) => { requestEntries = entries.map(entry => ({ ...entry })); },
            getRequestEntries: () => requestEntries.map(entry => ({ ...entry }))
        }) as FakeChild;
        const index = children.push(child) - 1;
        const startTime = new Date(Date.now() - 1000).toISOString();
        const manifestSha256 = sha(`manifest-${index}`);
        let gmRevision = 92;
        let gmNextHistoryId = 1;
        let gmHistory: GmView['history'] = [];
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
                expiresAt: null,
                outputDirectory: path.join(fixtureData.controlRoot ?? path.join(fixtureData.root, 'qa', 'h05', 'local-token-login-20261014-a'),
                    `initialization-login-manual-${child.instanceId}`),
                listeners: fixtureData.listeners.map(listener => ({ ...listener, ready: state === 'READY' })),
                save: { verified: true, revision: gmRevision, transactionCount: 2, updatedAt: new Date().toISOString() },
                ...adjustments
            };
            return snapshot;
        };
        const makeGmView = (): GmView => ({
            revision: gmRevision,
            items: mode === 'gm-large-catalog'
                ? Array.from({ length: 623 }, (_, index) => ({ id: 10000 + index,
                    name: `完整附件目录物品 ${index}`, category: 'growth_material', category_name: '养成材料' }))
                : [{ id: 20002, name: '冷却剂', category: 'material', category_name: '养成材料' }, { id: 20003, name: '相位稳定剂', category: 'material', category_name: '养成材料' }],
            characters: [{ id: 90001, name: '薇儿丹蒂' }],
            history: gmHistory.slice(0, 20),
        });
        const makeGmOrderCatalog = (): GmOrderCatalog => ({
            revision: gmRevision,
            products: [{
                productId: 4171002,
                name: '誓约之戒折扣价',
                listedPriceFen: 2900,
                currency: 'CNY',
                kind: 'ring',
                grants: [{ id: 41710, num: 1 }],
                couponDiscountFen: 2000,
                limit: 0,
                purchased: 0,
                remaining: null,
            }],
            coupon: { available: true, itemId: 41721, expiresAt: 1_796_331_600, count: 1 },
        });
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
            if (request.command === 'requests') {
                if (mode === 'requests-malformed-response') {
                    send({ kind: 'requests-response', version: 1, ownerId, requestId: request.requestId,
                        result: { ok: true, value: { entries: [], nextCursor: 0, dropped: 0, account: 'private' } } });
                    return;
                }
                const query = request.payload as RequestLogQuery;
                const available = requestEntries.filter(entry => entry.id > query.after);
                const entries = available.slice(0, query.limit);
                const oldestId = requestEntries[0]?.id ?? null;
                const dropped = Math.max(0, (oldestId ?? query.after + 1) - 1 - query.after);
                const nextCursor = entries.at(-1)?.id ?? Math.max(query.after, (oldestId ?? query.after + 1) - 1);
                send({ kind: 'requests-response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: { entries, nextCursor, dropped } } });
                return;
            }
            if (request.command === 'shutdown') {
                sendProgress('stopping');
                sendStopped('command');
                send({ kind: 'response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: makeSnapshot('STOPPED') } });
                if (!(mode === 'no-first-exit' && index === 0)) setImmediate(() => close(0));
                return;
            }
            if (request.command === 'gm') {
                const payload = request.payload;
                if (!payload) throw new Error('GM control payload is missing.');
                if (payload.action === 'order') {
                    if (mode === 'order-business-error') {
                        send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                            result: { ok: false, error: { code: 'order-limit-reached' } } });
                        return;
                    }
                    if (mode === 'order-malformed-response') {
                        send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                            result: { ok: true, value: { ...makeGmOrderCatalog(), unexpected: true } } });
                        return;
                    }
                    if (payload.operation === 'catalog') {
                        send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                            result: { ok: true, value: makeGmOrderCatalog() } });
                        return;
                    }
                    if (payload.expectedRevision !== undefined && payload.expectedRevision !== gmRevision) {
                        send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                            result: { ok: false, error: { code: 'order-revision-conflict' } } });
                        return;
                    }
                    gmRevision += 1;
                    if (readySnapshot?.save && typeof readySnapshot.save === 'object') {
                        Object.assign(readySnapshot.save, { revision: gmRevision, updatedAt: new Date().toISOString() });
                    }
                    const receipt: GmOrderReceipt = {
                        orderId: payload.orderId,
                        status: 'fulfilled',
                        duplicate: false,
                        productId: payload.productId,
                        listedPriceFen: 2900,
                        currency: 'CNY',
                        discountFen: 2000,
                        finalPriceFen: 2900,
                        chargedFen: 0,
                        actualRecharge: false,
                        couponItemId: 41721,
                        grants: [{ id: 41710, num: 1 }],
                        revision: gmRevision,
                        delivery: 'online',
                    };
                    send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                        result: { ok: true, value: receipt } });
                    return;
                }
                if (mode === 'gm-business-error' && payload.action === 'send') {
                    send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                        result: { ok: false, error: { code: 'gm-revision-conflict' } } });
                    return;
                }
                if (mode === 'gm-malformed-response') {
                    send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                        result: { ok: true, value: { ...makeGmView(), unexpected: true } } });
                    return;
                }
                if (payload.action === 'view') {
                    send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                        result: { ok: true, value: makeGmView() } });
                    return;
                }
                if (payload.expectedRevision !== gmRevision) {
                    send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                        result: { ok: false, error: { code: 'gm-revision-conflict' } } });
                    return;
                }
                gmRevision += 1;
                if (readySnapshot?.save && typeof readySnapshot.save === 'object') {
                    Object.assign(readySnapshot.save, { revision: gmRevision, updatedAt: new Date().toISOString() });
                }
                const payloadKind = payload.payload.kind;
                const title = payloadKind === 'mail'
                    ? payload.payload.title
                    : '修正者消息 · 薇儿丹蒂';
                gmHistory = [{
                    id: gmNextHistoryId,
                    kind: payloadKind,
                    title,
                    createdAt: Math.floor(Date.now() / 1000),
                    delivery: 'saved',
                }, ...gmHistory];
                send({ kind: 'gm-response', version: 1, ownerId, requestId: request.requestId,
                    result: { ok: true, value: {
                        operationId: payload.operationId,
                        id: gmNextHistoryId,
                        kind: payloadKind,
                        revision: gmRevision,
                        duplicate: false,
                        delivery: 'online',
                    } } });
                gmNextHistoryId += 1;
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
                if (mode === 'hold-gm' && request.command === 'gm') continue;
                if (mode === 'hold-requests' && request.command === 'requests') continue;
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
        if (mode.startsWith('cleanup-')) {
            sendProgress('checking'); sendProgress('preparing'); sendProgress('starting');
            if (mode === 'cleanup-b') sendProgress('binding');
            sendProgress('stopping');
            const receipt: Record<string, unknown> = { kind: 'startup-cleaned', version: 1, ownerId,
                profileSha256: fixtureData.profileSha256, instanceId: child.instanceId, manifestSha256,
                listeners: fixtureData.listeners.map(row => ({ ...row })),
                cleanupKind: mode === 'cleanup-b' ? 'verified-phase-shutdown' : 'admission-rejected-no-listener',
                phaseExitCode: mode === 'cleanup-b' ? 0 : 1 };
            if (mode === 'cleanup-owner') receipt.ownerId = randomUUID();
            if (mode === 'cleanup-profile') receipt.profileSha256 = sha('wrong-profile');
            if (mode === 'cleanup-listener') receipt.listeners = fixtureData.listeners.map((row, i) => i ? row : { ...row, port: row.port + 1 });
            if (mode === 'cleanup-extra') receipt.extra = true;
            if (mode === 'cleanup-kind') receipt.cleanupKind = 'unknown';
            if (mode === 'cleanup-code') receipt.phaseExitCode = 0;
            send(receipt); send({ kind: 'failure', version: 1, ownerId, code: 'startup-failed' });
            setImmediate(() => {
                if (mode === 'cleanup-stderr') child.stderr.write('unexpected\n');
                if (mode === 'cleanup-trailing') child.stdout.write('unexpected');
                if (mode !== 'cleanup-no-close') setImmediate(() => close(mode === 'cleanup-controller-exit0' ? 0 : 1));
            });
        } else if (prestartStages[mode] !== undefined) {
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
            child.stdout.write(Buffer.concat([Buffer.alloc(1024 * 1024 + 1, 0x20), Buffer.from('\n')]));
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
        setRequestEntries(childIndex: number, entries: RequestLogEntry[]) {
            const child = children[childIndex];
            if (!child) throw new Error('Synthetic child is unavailable.');
            child.setRequestEntries(entries);
        },
        reply(childIndex: number, requestIndex: number) {
            const child = children[childIndex];
            const request = child?.requests[requestIndex];
            if (!child || !request) throw new Error('Synthetic request is unavailable.');
            if (request.command === 'gm' && request.payload.action === 'view') {
                const value: GmView = {
                    revision: 92,
                    items: [{ id: 20002, name: '冷却剂', category: 'material', category_name: '养成材料' }, { id: 20003, name: '相位稳定剂', category: 'material', category_name: '养成材料' }],
                    characters: [{ id: 90001, name: '薇儿丹蒂' }],
                    history: [],
                };
                child.stdout.write(`${JSON.stringify({ kind: 'gm-response', version: 1, ownerId: child.ownerId,
                    requestId: request.requestId, result: { ok: true, value } })}\n`);
                return;
            }
            if (request.command === 'requests') {
                const query = request.payload as RequestLogQuery;
                const available = child.getRequestEntries();
                const entries = available.filter(entry => entry.id > query.after).slice(0, query.limit);
                const oldestId = available[0]?.id ?? null;
                const dropped = Math.max(0, (oldestId ?? query.after + 1) - 1 - query.after);
                const nextCursor = entries.at(-1)?.id ?? Math.max(query.after, (oldestId ?? query.after + 1) - 1);
                child.stdout.write(`${JSON.stringify({ kind: 'requests-response', version: 1, ownerId: child.ownerId,
                    requestId: request.requestId, result: { ok: true, value: { entries, nextCursor, dropped } } })}\n`);
                return;
            }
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

function gmMailRequest(expectedRevision = 92): GmSendRequest {
    return {
        expectedRevision,
        operationId: randomUUID(),
        payload: {
            kind: 'mail',
            title: '合成测试邮件',
            sender: 'Équipe française',
            body: '中文 / déjà reçu / 🛰️',
            expiryDays: 30,
            attachments: [{ id: 20002, num: 1_000_000 }],
        },
    };
}

describe('private local game supervisor', () => {
    it('accepts only the v2 instance control root for the service output', async () => {
        const data = await fixture();
        await bindDeployment(data);
        data.controlRoot = path.dirname(data.profilePath);
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        const ready = await service.start();
        expect(service.getOwnedLogDirectory()).toBe(path.join(data.controlRoot,
            `initialization-login-manual-${ready.snapshot?.instanceId}`));
        await service.stop();
    });

    it('rejects a v2 service snapshot reporting another output root', async () => {
        const data = await fixture();
        await bindDeployment(data);
        data.controlRoot = data.root;
        const fake = fakePython(data);
        const service = supervisor(data, fake, { startupTimeoutMs: 120, requestTimeoutMs: 120 });
        await expect(service.start()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONTROL_INVALID' });
        expect(service.getOwnedLogDirectory()).toBeNull();
    });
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
        expect(fake.commands).toEqual(['status', 'status', 'status', 'requests', 'shutdown']);

        const next = await service.start();
        expect(fake.children).toHaveLength(2);
        expect(next.ownerId).not.toBe(ready.ownerId);
        expect(next.snapshot?.instanceId).not.toBe(ready.snapshot?.instanceId);
        await service.stop();
    });

    it('reads safe request pages, retains them after stop, and clears them for a new instance', async () => {
        const data = await fixture();
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        await service.start();
        const entries: RequestLogEntry[] = [
            { id: 51, at: new Date().toISOString(), transport: 'game', command: 4102,
                name: 'station_updated', status: 'ok', durationMs: 32, resultCode: 0, error: null },
            { id: 52, at: new Date().toISOString(), transport: 'http', command: null,
                name: 'story_chat', status: 'rejected', durationMs: 1_240, resultCode: 409, error: 'revision-conflict' },
        ];
        fake.setRequestEntries(0, entries);

        const first = await service.getRequests({ after: 0, limit: 1 });
        expect(first).toMatchObject({ entries: [entries[0]], nextCursor: 51, dropped: 50 });
        expect(fake.children[0]?.requests.at(-1)).toMatchObject({ command: 'requests', payload: { after: 0, limit: 100 } });
        const second = await service.getRequests({ after: first.nextCursor, limit: 10 });
        expect(second).toMatchObject({ entries: [entries[1]], nextCursor: 52, dropped: 0 });

        await service.stop();
        expect(await service.getRequests({ after: 0, limit: 100 })).toMatchObject({
            entries,
            nextCursor: 52,
            dropped: 50,
        });

        await service.start();
        expect(await service.getRequests({ after: 0, limit: 100 })).toMatchObject({ entries: [], nextCursor: 0, dropped: 0 });
        await service.stop();
    });

    it('continues a verified stop when the best-effort request-log drain times out', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'hold-requests');
        const service = supervisor(data, fake, { requestTimeoutMs: 50 });
        await service.start();

        await expect(service.stop()).resolves.toMatchObject({ state: 'STOPPED', serviceReady: false });
        expect(fake.commands).toEqual(['status', 'status', 'requests', 'shutdown']);
    });

    it('isolates malformed request telemetry from service ownership and shutdown', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'requests-malformed-response');
        const service = supervisor(data, fake);
        await service.start();

        await expect(service.getRequests({ after: 0, limit: 100 })).rejects.toMatchObject({ code: 'LOCAL_GAME_CONTROL_INVALID' });
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true, canStop: true });
        await expect(service.stop()).resolves.toMatchObject({ state: 'STOPPED', serviceReady: false });
        expect(fake.commands.at(-1)).toBe('shutdown');
    });

    it('retains only the latest 8192 control request identities during a long session', async () => {
        const data = await fixture();
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        await service.start();

        for (let index = 0; index < 8_200; index += 1) {
            await service.getRequests({ after: 0, limit: 1 });
        }
        const privateState = service as unknown as { child: { usedRequestIds: Set<string> } | null };
        expect(privateState.child?.usedRequestIds.size).toBe(8_192);
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true });
        await service.stop();
    });

    it('reads the GM catalog and serializes send with a verified service status refresh', async () => {
        const data = await fixture();
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        await service.start();

        const view = await service.gmView();
        expect(view).toMatchObject({ revision: 92, items: [{ id: 20002, name: '冷却剂', category: 'material', category_name: '养成材料' }, { id: 20003, name: '相位稳定剂', category: 'material', category_name: '养成材料' }],
            characters: [{ id: 90001, name: '薇儿丹蒂' }], history: [] });
        const receipt = await service.gmSend(gmMailRequest());
        expect(receipt).toMatchObject({ kind: 'mail', revision: 93, duplicate: false, delivery: 'online' });
        expect(receipt.operationId).toMatch(/^[0-9a-f-]{36}$/);
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true, canStop: true,
            save: { revision: 93 } });
        expect(fake.commands).toEqual(['status', 'gm', 'gm', 'status']);
        expect(fake.children[0]?.requests[1]).toMatchObject({ command: 'gm', payload: { action: 'view' } });
        expect(fake.children[0]?.requests[2]).toMatchObject({ command: 'gm', payload: {
            action: 'send', expectedRevision: 92, payload: { kind: 'mail', attachments: [{ id: 20002, num: 1_000_000 }] },
        } });
        const mailRequest = fake.children[0]?.requests[2];
        if (!mailRequest || mailRequest.command !== 'gm' || mailRequest.payload.action !== 'send') {
            throw new Error('Synthetic GM send request was not captured.');
        }
        expect(mailRequest.payload.payload).toEqual(gmMailRequest().payload);
    });

    it('routes offline order catalog and purchase as separate actions through the owned GM pipe', async () => {
        const data = await fixture();
        const fake = fakePython(data);
        const service = supervisor(data, fake);
        await service.start();

        const catalog = await service.gmOrder({ operation: 'catalog' });
        expect(catalog).toMatchObject({
            revision: 92,
            products: [{ productId: 4171002, listedPriceFen: 2900, couponDiscountFen: 2000 }],
            coupon: { available: true, itemId: 41721, count: 1 },
        });
        const orderId = 'f3a3b775-6878-44be-b4a9-1324a0bcb752';
        const receipt = await service.gmOrder({
            operation: 'purchase', orderId, productId: 4171002, expectedRevision: 92,
        });
        expect(receipt).toMatchObject({
            orderId, status: 'fulfilled', duplicate: false, listedPriceFen: 2900,
            discountFen: 2000, finalPriceFen: 2900, chargedFen: 0, actualRecharge: false,
            revision: 93, delivery: 'online',
        });
        expect(service.getStatus()).toMatchObject({ state: 'READY', save: { revision: 93 } });

        const requests = fake.children[0]?.requests.filter(
            (request): request is Extract<FakeRequest, { command: 'gm' }> => request.command === 'gm',
        ) ?? [];
        expect(requests.map(request => request.payload.action)).toEqual(['order', 'order']);
        expect(requests[0]?.payload).toEqual({ action: 'order', operation: 'catalog' });
        expect(requests[1]?.payload).toEqual({
            action: 'order', operation: 'purchase', orderId, productId: 4171002, expectedRevision: 92,
        });
        expect(fake.children[0]?.closed).toBe(false);
    });

    it('surfaces order business failures without losing the verified local service', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'order-business-error');
        const service = supervisor(data, fake);
        await service.start();

        await expect(service.gmOrder({
            operation: 'purchase',
            orderId: 'f3a3b775-6878-44be-b4a9-1324a0bcb752',
            productId: 4171002,
        })).rejects.toMatchObject({
            code: 'order-limit-reached',
            detail: '该商品已达到当前存档的累计购买上限。',
        });
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true, canStop: true });
        expect(fake.children[0]?.closed).toBe(false);
    });

    it('fails closed when the order catalog response does not match its contract', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'order-malformed-response');
        const service = supervisor(data, fake);
        await service.start();

        await expect(service.gmOrder({ operation: 'catalog' })).rejects.toMatchObject({
            code: 'LOCAL_GAME_CONTROL_INVALID',
        });
        expect(service.getStatus()).toMatchObject({
            state: 'FAILED', serviceReady: false, lastError: { code: 'LOCAL_GAME_CONTROL_INVALID' },
        });
    });

    it('rejects a GM business error without dropping healthy service ownership', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'gm-business-error');
        const service = supervisor(data, fake);
        await service.start();
        await service.gmView();

        await expect(service.gmSend(gmMailRequest())).rejects.toMatchObject({
            code: 'gm-revision-conflict',
            detail: '存档内容已变化，已刷新目录。请再次检查后重试。',
        });
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true, canStop: true });
        expect(fake.children[0]?.closed).toBe(false);
        expect(await service.gmView()).toMatchObject({ revision: 92 });
    });

    it('accepts a bounded full catalog larger than the former 64 KiB response budget', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'gm-large-catalog');
        const service = supervisor(data, fake);
        await service.start();
        const view = await service.gmView();
        expect(view.items).toHaveLength(623);
        expect(Buffer.byteLength(JSON.stringify(view))).toBeGreaterThan(64 * 1024);
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true });
        await expect(service.stop()).resolves.toMatchObject({ state: 'STOPPED' });
    });

    it('fails closed on an invalid GM response shape', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'gm-malformed-response');
        const service = supervisor(data, fake);
        await service.start();

        await expect(service.gmView()).rejects.toMatchObject({ code: 'LOCAL_GAME_CONTROL_INVALID' });
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false,
            lastError: { code: 'LOCAL_GAME_CONTROL_INVALID' } });
    });

    it('keeps GM pipe work exclusive with refresh and stop until its response arrives', async () => {
        const data = await fixture();
        const fake = fakePython(data, 'hold-gm');
        const service = supervisor(data, fake);
        await service.start();

        const viewPromise = service.gmView();
        await waitFor(() => fake.children[0]?.requests.length === 2, 'Synthetic GM view request did not arrive.');
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true, canStop: false });
        await expect(service.stop()).rejects.toMatchObject({ code: 'SERVICE_BUSY' });
        await expect(service.refresh()).rejects.toMatchObject({ code: 'SERVICE_BUSY' });
        fake.reply(0, 1);
        await expect(viewPromise).resolves.toMatchObject({ revision: 92 });
        expect(service.getStatus()).toMatchObject({ state: 'READY', serviceReady: true, canStop: true });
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
        expect(fake.commands).toEqual(['status', 'status', 'requests', 'shutdown']);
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

    it.each(['cleanup-a', 'cleanup-b'] as const)('allows quit only after verified pre-READY cleanup %s', async mode => {
        const data = await fixture(); const fake = fakePython(data, mode); const service = supervisor(data, fake);
        await expect(service.start()).rejects.toMatchObject({ code: 'startup-failed' });
        await waitFor(() => fake.children[0]?.closed === true, 'Synthetic startup cleanup did not close.');
        await expect(service.shutdownForQuit()).resolves.toBeUndefined();
        expect(service.getStatus()).toMatchObject({ state: 'FAILED', serviceReady: false, lastError: { code: 'startup-failed' } });
        expect(fake.children[0]?.readySnapshot).toBeNull(); expect(fake.commands).not.toContain('shutdown');
    });
    it.each(['cleanup-owner', 'cleanup-profile', 'cleanup-listener', 'cleanup-extra', 'cleanup-kind', 'cleanup-code', 'cleanup-stderr', 'cleanup-controller-exit0', 'cleanup-trailing'] as const)(
        'rejects tampered startup cleanup %s', async mode => {
            const data = await fixture(); const fake = fakePython(data, mode); const service = supervisor(data, fake);
            await expect(service.start()).rejects.toBeDefined();
            await waitFor(() => fake.children[0]?.closed === true, 'Synthetic bad cleanup did not close.');
            await expect(service.shutdownForQuit()).rejects.toMatchObject({ code: 'LOCAL_GAME_EXIT_UNCONFIRMED' });
        }
    );
    it('does not accept the receipt until the owned controller actually closes', async () => {
        const data = await fixture(); const fake = fakePython(data, 'cleanup-no-close');
        const service = supervisor(data, fake, { exitTimeoutMs: 30 });
        await expect(service.start()).rejects.toBeDefined();
        await expect(service.shutdownForQuit()).rejects.toBeDefined();
        expect(fake.children[0]?.closed).toBe(false);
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

import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { constants } from 'node:fs';
import { copyFile, mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import { dirname, join, relative, resolve } from 'node:path';
import { extractFile } from '@electron/asar';

const desktop = resolve('.');
const before = await jsonBefore();
async function jsonBefore() { return JSON.parse(await readFile(resolve(desktop, '../qa/h08-client-launch/before/metadata.json'), 'utf8')); }
const repo = resolve(desktop, '..');
const digest = data => createHash('sha256').update(data).digest('hex');
const json = async file => JSON.parse(await readFile(file, 'utf8'));
async function files(directory) {
    const entries = await readdir(directory, { withFileTypes: true });
    return (await Promise.all(entries.map(entry => entry.isDirectory() ? files(join(directory, entry.name)) : [join(directory, entry.name)]))).flat();
}
const metadata = await json(join(desktop, 'out/latest-package.json'));
const asar = join(metadata.directory, 'resources/app.asar');
assert.equal(digest(await readFile(asar)), metadata.asarSha256);
assert.equal(digest(await readFile(metadata.executable)), metadata.executableSha256);
assert.equal(digest(await readFile(join(metadata.directory, 'resources/local-runtime.json'))), metadata.localRuntimeSha256);
const buildSha256 = {};
for (const file of (await files(join(desktop, 'dist'))).sort()) {
    const name = relative(desktop, file).replaceAll('\\', '/');
    const hash = digest(await readFile(file));
    assert.equal(digest(extractFile(asar, relative(desktop, file))), hash, name);
    buildSha256[name] = hash;
}
assert.equal(digest(extractFile(asar, 'THIRD_PARTY_NOTICES.txt')), digest(await readFile(join(desktop, 'THIRD_PARTY_NOTICES.txt'))));
let mappedSources = 0;
for (const mapName of ['dist/main/main.cjs.map', 'dist/preload/preload.cjs.map', 'dist/service/worker.cjs.map']) {
    const mapFile = join(desktop, mapName);
    const map = await json(mapFile);
    for (let i = 0; i < map.sources.length; i++) {
        const file = resolve(dirname(mapFile), map.sources[i]);
        assert.equal(await readFile(file, 'utf8'), map.sourcesContent[i], file);
        mappedSources++;
    }
}

const preview = await json(join(desktop, 'qa/h08-client-ui/service-ui-smoke.json'));
const docs = await json(join(desktop, 'qa/h08-ui/library-ui-smoke.json'));
for (const result of [preview, docs]) {
    assert(result.passed && result.errors.length === 0);
    for (const [file, hash] of Object.entries(result.sourceSha256)) assert.equal(digest(await readFile(join(desktop, file))), hash, file);
}
const foundation = await json(join(desktop, 'qa/packaged/electron-smoke.json'));
assert(foundation.passed && foundation.checks.length === 19 && Date.parse(foundation.timestamp) > Date.parse(metadata.at));
const controlDirectories = await readdir(join(desktop, 'qa/h08-packaged'), { withFileTypes: true });
const controls = [];
for (const item of controlDirectories.filter(entry => entry.isDirectory())) {
    try {
        const file = join(desktop, 'qa/h08-packaged', item.name, 'local-game-smoke.json');
        controls.push({ file, result: await json(file) });
    } catch (error) { if (error.code !== 'ENOENT') throw error; }
}
controls.sort((a, b) => Date.parse(b.result.recordedUtc) - Date.parse(a.result.recordedUtc));
const control = controls[0];
assert(control.result.passed && control.result.applicationQuitShutdownVerified && control.result.applicationExitCode === 0);
assert(Date.parse(control.result.recordedUtc) > Date.parse(metadata.at));
assert.equal(control.result.instances.length, 2);
assert.equal(control.result.checks.length, 30);
for (let i = 0; i < control.result.instances.length; i++) {
    const instance = control.result.instances[i];
    const raw = await readFile(join(instance.outputDirectory, 'controller-report.json'));
    assert.equal(digest(raw), control.result.controllerSha256[i]);
    const report = JSON.parse(raw);
    assert(report.passed && report.private_identity_verified && report.listener_closed_by_exclusive_bind);
    assert.equal(report.instance, instance.instanceId);
    assert.equal(report.manifest_sha256, instance.manifestSha256);
    assert.equal(report.graceful_shutdown_exit_code, 0);
    assert.equal(report.service_stderr_bytes, 0);
}
const runtime = await json(join(metadata.directory, 'resources/local-runtime.json'));
const profile = await json(runtime.profilePath);
assert.equal(digest(await readFile(runtime.profilePath)), metadata.profileSha256);
const saveRaw = await readFile(profile.store_path);
assert.equal(digest(saveRaw), control.result.saveSha256);
const save = JSON.parse(saveRaw);
const pointer = await json(join(dirname(runtime.profilePath), 'manual-service-current.json'));
assert.equal(pointer.status, 'stopped');
assert.equal(pointer.instance, control.result.instances[1].instanceId);
const unitLog = await readFile(join(desktop, 'qa/client-launch-all-tests.log'), 'utf8');
assert.match(unitLog, /113 passed\s*\|\s*1 skipped/);
const sourceSha256 = {};
const sourceFiles = [
    ...(await files(join(desktop, 'src/renderer'))),
    ...['src/main/main.ts', 'src/main/smoke.ts', 'src/main/local-game-smoke.ts', 'src/main/local-game-supervisor.ts', 'src/main/local-game-config.ts', 'src/main/local-client-launcher.ts', 'src/main/desktop-close-guard.ts',
        'src/preload/preload.ts', 'src/shared/contracts.ts', 'src/shared/local-game-contracts.ts', 'src/shared/local-client-contracts.ts', 'tests/local-client-launcher.test.ts', 'tests/desktop-close-guard.test.ts', 'scripts/record-client-launch.mjs',
        'package.json', 'package-lock.json', 'tsconfig.renderer.json', 'vite.config.ts',
        'scripts/service-ui-smoke.mjs', 'scripts/ui-smoke.mjs', 'scripts/launch.mjs', 'scripts/package.mjs', 'scripts/third-party-notices.mjs',
        'THIRD_PARTY_NOTICES.txt'].map(file => join(desktop, file)),
];
for (const file of sourceFiles.sort()) sourceSha256[relative(desktop, file).replaceAll('\\', '/')] = digest(await readFile(file));
const result = {
    format_version: 1, recorded_utc: new Date().toISOString(), passed: true,
    scope: 'G1 historical closure plus independent GUI service/client entries, Windows native helper integration and packaged service control. No native credentials dialog or game launched in this automated run.',
    product: 'Masurca Regulus', library: { name: '@lingyzh/ui', version: '0.6.4', old_direct_vuetify_dependency_removed: true, headless_vuetify_v0_is_library_dependency: true },
    package: { ...metadata, current_dist_matches_asar: true, compiled_mapped_source_entries_matched: mappedSources, buildSha256 },
    validation: { strict_renderer_and_node_types: 'passed in package build', unit_tests: { passed: 113, skipped: 1, skipped_reason: 'Windows external symlink privilege' },
        service_preview: preview, library_docs_unchanged_source_prior_validation: docs, packaged_foundation: foundation, packaged_local_service: control.result,
        launcher_preview: { powershell_5_1: 'passed; no start', powershell_7: 'passed; no start' } },
    save: { format_version: save.format_version, revision: save.revision, transaction_count: save.role_transactions.length, sha256: digest(saveRaw), unchanged: digest(saveRaw) === before.saveSha256 },
    production_license_text: { packages: 157, texts: 163, missing: 0, sha256: sourceSha256['THIRD_PARTY_NOTICES.txt'] },
    sourceSha256,
    boundaries: { game_rpc_changes: false, account_snapshot_reimported: false, native_client_started: false, native_dialog_interaction_verified: false, native_client_close_prompt_verified: false,
        intermittent_title_screen_404: 'unconfirmed privacy-link candidate; no endpoint/status proof',
        native_settings_and_reward_values_independently_compared: false },
};
assert.equal(digest(saveRaw), before.saveSha256);
assert.equal(save.revision, before.saveRevision);
const launchSources = {};
for (const name of ['tools/lab/start-client-initialization-login.ps1', 'tools/validation/test_client_desktop_launch.ps1', 'tools/validation/test_client_initialization_login.ps1']) {
    launchSources[name] = digest(await readFile(join(repo, name)));
}
assert.equal(launchSources['tools/lab/start-client-initialization-login.ps1'], profile.launch_files['tools/lab/start-client-initialization-login.ps1']);
result.launchSources = launchSources;
result.nativeHelperValidation = {};
for (const shell of ['ps5', 'ps7']) {
    for (const mode of ['desktop', 'legacy']) {
        const file = join(repo, `qa/h08-client-launch/${mode}-validation-${shell}.log`);
        const log = await readFile(file, 'utf8');
        assert.match(log, mode === 'desktop' ? /PASS: desktop client launch validation/ : /Passed 544 synthetic initialization login/);
        result.nativeHelperValidation[`${mode}_${shell}`] = { passed: true, logSha256: digest(await readFile(file)) };
    }
}
for (const shell of ['ps5', 'ps7']) {
    const file = join(repo, `qa/h08-client-launch/launcher-preview-${shell}.json`);
    const previewResult = await json(file);
    assert(previewResult.mode === 'Preview' && previewResult.plan_valid && previewResult.static_bindings_verified);
    assert(!previewResult.credentials_requested && !previewResult.helper_started && !previewResult.client_started);
    result.nativeHelperValidation[`preview_${shell}`] = { passed: true, sha256: digest(await readFile(file)) };
}
const g1File = join(repo, 'docs/refactor/validation/h08/g1-hall-01.json');
const g1 = await json(g1File);
assert(g1.g1_passed);
result.g1 = { closed: true, scope: g1.scope, reportSha256: digest(await readFile(g1File)), historicalProfileSha256: g1.service_fingerprint.profile_sha256 };
const reportFile = join(repo, 'docs/refactor/validation/h08/client-launch-01.json');
await writeFile(reportFile, JSON.stringify(result, null, 4) + '\n');
await copyFile(join(desktop, 'qa/h08-client-ui/service-ui-smoke.json'), join(repo, 'docs/refactor/validation/h08/client-launch-ui-final-01.json'));

for (const [from, to] of [
    ['service-console-light-1440.png', 'h08-client-light.png'], ['service-console-dark-1440.png', 'h08-client-dark.png'],
    ['service-client-light-390.png', 'h08-client-mobile.png'],
]) await copyFile(join(desktop, 'qa/h08-client-ui', from), join(repo, 'docs/refactor/visual-qa', to));

const handoffFile = join(dirname(runtime.profilePath), 'manual-service-handoff-v1.json');
const handoff = await json(handoffFile);
await mkdir(join(dirname(handoffFile), 'backups'), { recursive: true });
await copyFile(handoffFile, join(dirname(handoffFile), 'backups', `handoff-before-ui-${Date.now()}.json`), constants.COPYFILE_EXCL);
handoff.recorded_utc = result.recorded_utc;
handoff.desktop_package = metadata;
handoff.desktop_validation = 'docs/refactor/validation/h08/client-launch-01.json';
handoff.desktop_validation_sha256 = digest(await readFile(reportFile));
handoff.profile_sha256 = metadata.profileSha256;
handoff.launch_files = profile.launch_files;
handoff.g1_passed = true;
handoff.h07_passed = true;
handoff.h07_acceptance_scope = 'Implemented hall core, role detail flows and settings/reward persistence; see G1 scoped acceptance.';
handoff.g1_validation = 'docs/refactor/validation/h08/g1-hall-01.json';
handoff.h08_passed = false;
handoff.h08_implementation_complete = true;
handoff.native_desktop_acceptance_pending = true;
handoff.native_client_entry_acceptance = 'Windows credentials UI, actual client launch/exit and close prompt pending user test';
handoff.next_business_gap = 'Validate the new GUI client entry with the user; then GM0 read-only catalog, preview and backup plan. Relationship story and other unsupported gameplay remain deferred.';
handoff.latest_instance = pointer.instance;
handoff.latest_output = control.result.instances[1].outputDirectory;
handoff.active_instance = null;
handoff.status = 'desktop-independent-service-client-ready-stopped';
handoff.settings = { format_version: save.format_version, revision: save.revision,
    role_transaction_count: save.role_transactions.length, sha256: digest(saveRaw),
    path: profile.store_path, unchanged_during_ui_validation: true };
handoff.exec_session_id = null;
handoff.user_controls_future_start = true;
handoff.native_desktop_runs_observed = ['0f73f3cc-6d1c-4873-951e-f5398f001df5', '719280db-35f0-4375-9747-4d35f6445acc'];
await writeFile(handoffFile, JSON.stringify(handoff, null, 4) + '\n');
console.log(JSON.stringify({ passed: true, foundation: foundation.checks.length, control: control.result.checks.length, preview: preview.checks.length, docs: docs.checks.length,
    mappedSources, distFiles: Object.keys(buildSha256).length, saveRevision: save.revision, transactions: save.role_transactions.length, asar: metadata.asarSha256 }));

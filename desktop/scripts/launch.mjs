import { spawn } from 'node:child_process';
import { mkdir, mkdtemp, readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import electron from 'electron';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { writeFile } from 'node:fs/promises';

const smoke = process.argv.includes('--smoke');
const localSmoke = process.argv.includes('--local-game-smoke');
const root = fileURLToPath(new URL('..', import.meta.url));
const packaged = process.argv.includes('--packaged');
let output = resolve(root, packaged ? 'qa/packaged' : 'qa/electron');
if (localSmoke) {
    const parent = resolve(root, packaged ? 'qa/h08-packaged' : 'qa/h08-electron');
    await mkdir(parent, { recursive: true });
    output = await mkdtemp(resolve(parent, 'run-'));
}
if (smoke) await mkdir(output, { recursive: true });
const metadata = packaged ? JSON.parse(await readFile(resolve(root, 'out/latest-package.json'), 'utf8')) : null;
const executable = metadata?.executable || electron;
const args = packaged ? [] : [root];
if (smoke) args.push('--foundation-smoke', `--smoke-output=${output}`);
if (localSmoke) args.push('--h08-desktop-smoke', `--smoke-output=${output}`);
const environment = { ...process.env };
delete environment.ELECTRON_RUN_AS_NODE;
const child = spawn(executable, args, { stdio: 'inherit', env: environment, windowsHide: smoke || localSmoke, cwd: packaged ? resolve(root, '..') : root });
try {
    const code = await new Promise((resolveExit, reject) => {
        child.once('error', reject);
        child.once('close', resolveExit);
    });
    process.exitCode = code ?? 1;
    if (localSmoke && code === 0) {
        const reportPath = resolve(output, 'local-game-smoke.json');
        const report = JSON.parse(await readFile(reportPath, 'utf8'));
        const controllerSha256 = [];
        for (const instance of report.instances) {
            const raw = await readFile(resolve(instance.outputDirectory, 'controller-report.json'));
            const controller = JSON.parse(raw);
            assert(controller.passed && controller.instance === instance.instanceId
                && controller.manifest_sha256 === instance.manifestSha256
                && controller.graceful_shutdown_exit_code === 0
                && controller.listener_closed_by_exclusive_bind && controller.private_identity_verified
                && controller.service_stderr_bytes === 0);
            controllerSha256.push(createHash('sha256').update(raw).digest('hex'));
        }
        const runtimePath = packaged ? resolve(metadata.directory, 'resources/local-runtime.json') : resolve(root, 'runtime.local.json');
        const runtime = JSON.parse(await readFile(runtimePath, 'utf8'));
        const profile = JSON.parse(await readFile(runtime.profilePath, 'utf8'));
        assert.equal(createHash('sha256').update(await readFile(profile.store_path)).digest('hex'), report.saveSha256);
        report.checks.push('application quit stops its running instance through the private lifecycle');
        report.checks.push('both controller reports confirm exit0, identity and listener release');
        report.checks.push('actual save bytes remain unchanged after application exit');
        report.applicationQuitShutdownPending = false;
        report.applicationQuitShutdownVerified = true;
        report.applicationExitCode = code;
        report.controllerSha256 = controllerSha256;
        await writeFile(reportPath, JSON.stringify(report, null, 4));
        console.log(JSON.stringify({ stage: 'local_game_smoke_after_quit', passed: true, checks: report.checks.length, output }));
    }
} catch (error) {
    console.error(error.message);
    process.exitCode = 1;
}

import { packager } from '@electron/packager';
import { createHash } from 'node:crypto';
import { cp, lstat, mkdir, mkdtemp, readFile, realpath, readdir, writeFile } from 'node:fs/promises';
import { isAbsolute, resolve, join, relative } from 'node:path';
import { buildDesktopLauncher } from './build-launcher.mjs';
import { prepareCharacterRuntime } from './prepare-character-runtime.mjs';

const root = resolve('.');
const metadata = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'));
const electronPackage = JSON.parse(await readFile(join(root, 'node_modules/electron/package.json'), 'utf8'));
const electronChecksums = JSON.parse(await readFile(join(root, 'node_modules/electron/checksums.json'), 'utf8'));
if (electronPackage.version !== metadata.devDependencies.electron
    || !/^[0-9a-f]{64}$/.test(electronChecksums[`electron-v${electronPackage.version}-win32-x64.zip`] ?? '')) {
    throw new Error('Installed Electron checksum metadata does not match the locked package');
}
await import('./third-party-notices.mjs');
const isolatedArgument = process.argv.find(value => value.startsWith('--isolated-output='));
const isolatedOutput = isolatedArgument?.slice('--isolated-output='.length);
if (isolatedArgument && (!isolatedOutput || !isAbsolute(isolatedOutput))) {
    throw new Error('Isolated output requires an absolute directory');
}
const output = isolatedOutput ?? join(root, 'out');
await mkdir(output, isolatedOutput ? { recursive: false } : { recursive: true });
// Each run gets a fresh workspace-owned staging and destination; no existing package is deleted.
const staging = await mkdtemp(join(output, 'stage-'));
const destination = await mkdtemp(join(output, 'portable-'));
await cp(join(root, 'dist'), join(staging, 'dist'), { recursive: true });
await cp(join(root, '../LICENSE'), join(staging, 'LICENSE'));
await cp(join(root, 'THIRD_PARTY_NOTICES.txt'), join(staging, 'THIRD_PARTY_NOTICES.txt'));
await writeFile(join(staging, 'package.json'), JSON.stringify({
    name: metadata.name, productName: metadata.productName, version: metadata.version,
    description: metadata.description, main: metadata.main,
    author: 'Alpha Persei Contributors', private: true
}, null, 4));
const firstRunArgument = process.argv.find(value => value.startsWith('--first-run-bundle='));
const candidate = process.argv.includes('--candidate');
const bundleRoot = firstRunArgument?.slice('--first-run-bundle='.length);
let runtimeRaw;
let runtime;
if (bundleRoot) {
    if (!isAbsolute(bundleRoot) || await realpath(bundleRoot) !== bundleRoot) {
        throw new Error('First-run bundle requires an absolute canonical directory');
    }
    const manifestRaw = await readFile(join(bundleRoot, 'bundle-manifest.json'));
    const manifest = JSON.parse(manifestRaw);
    if (manifest.format_version !== 1 || !Array.isArray(manifest.files) || !manifest.files.length
        || manifest.files.length > 100000) throw new Error('First-run bundle manifest is invalid');
    const names = new Set();
    for (const file of manifest.files) {
        if (typeof file.path !== 'string' || !file.path || file.path.includes('\\') || file.path.includes(':')
            || file.path.startsWith('/') || file.path.split('/').some(part => !part || part === '.' || part === '..')
            || names.has(file.path) || !/^[0-9a-f]{64}$/.test(file.sha256)
            || !Number.isSafeInteger(file.size) || file.size < 0 || file.size > 2 * 1024 ** 3) {
            throw new Error('First-run bundle file declaration is invalid');
        }
        const path = join(bundleRoot, ...file.path.split('/'));
        const info = await lstat(path);
        if (!info.isFile() || info.isSymbolicLink() || await realpath(path) !== path || info.size !== file.size
            || createHash('sha256').update(await readFile(path)).digest('hex') !== file.sha256) {
            throw new Error('First-run bundle file pin does not match');
        }
        names.add(file.path);
    }
    const actual = new Set();
    async function inspectDirectory(directory) {
        for (const entry of await readdir(directory, { withFileTypes: true })) {
            const path = join(directory, entry.name);
            if (entry.isSymbolicLink() || await realpath(path) !== path) throw new Error('First-run bundle has a reparse path');
            if (entry.isDirectory()) await inspectDirectory(path);
            else if (entry.isFile()) actual.add(relative(bundleRoot, path).replaceAll('\\', '/'));
            else throw new Error('First-run bundle has an unsupported entry');
        }
    }
    await inspectDirectory(bundleRoot);
    names.add('bundle-manifest.json');
    if (actual.size !== names.size || [...actual].some(name => !names.has(name))) {
        throw new Error('First-run bundle contains unlisted files');
    }
    runtime = { version: 2, bundle: { directory: 'first-run-bundle',
        manifestSha256: createHash('sha256').update(manifestRaw).digest('hex') } };
    runtimeRaw = Buffer.from(JSON.stringify(runtime, null, 4) + '\n');
} else {
    runtimeRaw = await readFile(join(root, 'runtime.local.json'));
    runtime = JSON.parse(runtimeRaw);
    if (Object.keys(runtime).sort().join(',') !== 'entryPoint,profilePath,profileSha256,version'
        || runtime.version !== 1 || !/^[0-9a-f]{64}$/.test(runtime.profileSha256)
        || createHash('sha256').update(await readFile(runtime.profilePath)).digest('hex') !== runtime.profileSha256) {
        throw new Error('Local runtime configuration must match the reviewed startup profile');
    }
}
const directories = await packager({
    dir: staging, out: destination, name: 'Masurca Regulus', executableName: 'MasurcaRegulus',
    icon: join(root, 'src/renderer/public/app-icon.ico'),
    platform: 'win32', arch: 'x64', electronVersion: metadata.devDependencies.electron,
    download: { checksums: electronChecksums },
    asar: true, prune: false, overwrite: false,
    appVersion: metadata.version, appCopyright: 'Alpha Persei Contributors'
});
const directory = directories[0];
if (!directory) throw new Error('Packager did not produce a portable application');
await prepareCharacterRuntime({ output: join(directory, 'resources', 'character-runtime') });
// Only the machine-local path/pin declaration is external to ASAR. Private artifacts stay in place.
await writeFile(join(directory, 'resources/local-runtime.json'), runtimeRaw, { flag: 'wx' });
if (bundleRoot) await cp(bundleRoot, join(directory, 'resources/first-run-bundle'), { recursive: true, errorOnExist: true, force: false });
const asar = await readFile(join(directory, 'resources/app.asar'));
const executable = join(directory, 'MasurcaRegulus.exe');
const report = {
    at: new Date().toISOString(), directory, executable, productName: 'Masurca Regulus',
    version: metadata.version, electron: metadata.devDependencies.electron,
    platform: 'win32', architecture: 'x64',
    asarSha256: createHash('sha256').update(asar).digest('hex'),
    executableSha256: createHash('sha256').update(await readFile(executable)).digest('hex'),
    iconSha256: createHash('sha256').update(await readFile(join(root, 'src/renderer/public/app-icon.ico'))).digest('hex'),
    localRuntimeSha256: createHash('sha256').update(runtimeRaw).digest('hex'),
    ...(runtime.version === 1 ? { profileSha256: runtime.profileSha256 }
        : { deployment: 'first-run', bundleManifestSha256: runtime.bundle.manifestSha256 })
};
await writeFile(join(output, isolatedOutput ? 'package-report.json' : candidate ? 'latest-setup-package.json' : 'latest-package.json'), JSON.stringify(report, null, 4));
if (!candidate && !isolatedOutput) buildDesktopLauncher();
console.log(JSON.stringify(report, null, 4));

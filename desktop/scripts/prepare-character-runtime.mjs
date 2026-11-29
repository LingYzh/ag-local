import { createHash, randomUUID } from 'node:crypto';
import { execFile } from 'node:child_process';
import { cp, mkdir, mkdtemp, readdir, readFile, realpath, rename, rm, stat, writeFile } from 'node:fs/promises';
import { promisify } from 'node:util';
import { isAbsolute, join, relative, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';

const execFileAsync = promisify(execFile);

const desktopRoot = resolve(fileURLToPath(new URL('..', import.meta.url)));
const repositoryRoot = resolve(desktopRoot, '..');
const lockPath = join(repositoryRoot, 'tools', 'python', 'requirements-win-cp314-x64.lock');
const runtimeSha256 = '75afa83f93b284d19040e24bc440ab741c09582c0d5310504d607a4e08c3dbaf';
const audioDecoder = {
    version: 'r2168',
    url: 'https://github.com/vgmstream/vgmstream/releases/download/r2168/vgmstream-win64.zip',
    sha256: '692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229',
};
const packageSourceFiles = [
    'tools/research/export_character_models.py',
    'tools/research/character_motion_audio.py',
    'tools/research/character_cel_material.py',
    'tools/research/character_weapon.py',
    'tools/research/character_scene.py',
    'tools/research/character_forms.json',
    'tools/research/character_names.json',
    'tools/research/character_outfits.json',
];

function sha256(data) {
    return createHash('sha256').update(data).digest('hex');
}

async function exists(path) {
    try {
        await stat(path);
        return true;
    } catch (error) {
        if (error?.code === 'ENOENT') return false;
        throw error;
    }
}

async function isDirectory(path) {
    try {
        return (await stat(path)).isDirectory();
    } catch (error) {
        if (error?.code === 'ENOENT') return false;
        throw error;
    }
}

function parseLock(contents) {
    const packages = [];
    for (const line of contents.split(/\r?\n/)) {
        if (!line || line.startsWith('#')) continue;
        const match = /^([A-Za-z0-9_.-]+)==([^\s]+)\s+--hash=sha256:([0-9a-f]{64})$/.exec(line);
        if (!match) throw new Error(`Unsupported dependency lock line: ${line}`);
        packages.push({ name: match[1], version: match[2], sha256: match[3] });
    }
    if (!packages.length) throw new Error('The character runtime dependency lock is empty');
    return packages;
}

function normalizedDistribution(value) {
    return value.toLowerCase().replaceAll('-', '_').replaceAll('.', '_');
}

function wheelMatches(filename, dependency) {
    const stem = filename.toLowerCase();
    const prefix = `${normalizedDistribution(dependency.name)}-${dependency.version.toLowerCase()}-`;
    return stem.startsWith(prefix) && stem.endsWith('.whl');
}

function powershellQuote(value) {
    return `'${String(value).replaceAll("'", "''")}'`;
}

async function expandZip(archive, destination) {
    await mkdir(destination, { recursive: true });
    const systemRoot = process.env.SystemRoot ?? 'C:\\Windows';
    const powershell = join(systemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
    if (!(await exists(powershell))) throw new Error(`Windows PowerShell is required to extract ${archive}`);
    const command = `$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.IO.Compression.FileSystem; [System.IO.Compression.ZipFile]::ExtractToDirectory(${powershellQuote(archive)}, ${powershellQuote(destination)})`;
    try {
        await execFileAsync(powershell, ['-NoProfile', '-EP', 'Bypass', '-Command', command], {
            windowsHide: true,
            maxBuffer: 1024 * 1024,
        });
    } catch (error) {
        throw new Error(`Failed to extract ${archive}: ${error?.message ?? error}`);
    }
}

async function canonicalDirectory(path, label) {
    if (!isAbsolute(path)) throw new Error(`${label} must be absolute`);
    if (!(await isDirectory(path))) throw new Error(`${label} is not a directory: ${path}`);
    return realpath(path);
}

async function findRuntimeSource(candidate, label = 'Runtime source') {
    const directory = await canonicalDirectory(candidate, label);
    const python = join(directory, 'python.exe');
    if (!(await exists(python))) throw new Error(`${label} must contain python.exe: ${directory}`);
    return directory;
}

async function discoverVerifiedEnvironment() {
    const parent = join(repositoryRoot, 'qa', 'python-environment');
    if (!(await isDirectory(parent))) return undefined;
    const entries = (await readdir(parent, { withFileTypes: true }))
        .filter(entry => entry.isDirectory())
        .sort((left, right) => right.name.localeCompare(left.name));
    const matches = [];
    for (const entry of entries) {
        const base = join(parent, entry.name);
        const runtime = join(base, 'runtime');
        const sitePackages = join(base, 'venv', 'Lib', 'site-packages');
        if (await exists(join(runtime, 'python.exe')) && await isDirectory(sitePackages)
            && await exists(join(sitePackages, 'UnityPy')) && await exists(join(sitePackages, 'PIL'))
            && await exists(join(sitePackages, 'lz4'))) {
            const wheelhouse = join(base, 'wheelhouse');
            matches.push({ name: entry.name, runtime, sitePackages, wheelhouse,
                hasWheelhouse: await isDirectory(wheelhouse) });
        }
    }
    matches.sort((left, right) => Number(right.hasWheelhouse) - Number(left.hasWheelhouse)
        || right.name.localeCompare(left.name));
    return matches[0];
}

async function copyFilter(source, destination) {
    const sourceRoot = resolve(source);
    await cp(sourceRoot, destination, {
        recursive: true,
        force: false,
        filter: async path => {
            const relativePath = relative(sourceRoot, path).replaceAll('\\', '/');
            const parts = relativePath.split('/');
            if (parts[0] === 'vgmstream') return false;
            if (parts.includes('__pycache__') || path.endsWith('.pyc') || path.endsWith('.pyo')) return false;
            const packageName = parts[0] === 'Lib' && parts[1]?.toLowerCase() === 'site-packages'
                ? parts[2] : parts[0];
            if (packageName?.toLowerCase() === 'pip' || /^pip-[^/]+\.dist-info$/i.test(packageName ?? '')) return false;
            return true;
        },
    });
}

async function validateSitePackages(directory, dependencies) {
    for (const dependency of dependencies) {
        const prefix = `${normalizedDistribution(dependency.name)}-${dependency.version.toLowerCase()}.dist-info`;
        const entries = await readdir(directory, { withFileTypes: true });
        const found = entries.some(entry => entry.isDirectory() && normalizedDistribution(entry.name)
            === normalizedDistribution(prefix));
        if (!found) throw new Error(`Bundled dependency metadata is missing: ${dependency.name} ${dependency.version}`);
    }
    for (const required of ['UnityPy', 'PIL', 'lz4']) {
        if (!(await exists(join(directory, required)))) throw new Error(`Bundled dependency is missing: ${required}`);
    }
}

async function selectWheels(wheelhouse, dependencies) {
    const directory = await canonicalDirectory(wheelhouse, 'Wheelhouse');
    const files = (await readdir(directory, { withFileTypes: true }))
        .filter(entry => entry.isFile() && entry.name.toLowerCase().endsWith('.whl'))
        .map(entry => entry.name);
    const selected = [];
    for (const dependency of dependencies) {
        const matches = files.filter(filename => wheelMatches(filename, dependency));
        if (matches.length !== 1) {
            throw new Error(`Wheelhouse must contain exactly one wheel for ${dependency.name} ${dependency.version}`);
        }
        const filename = matches[0];
        const path = join(directory, filename);
        const actual = sha256(await readFile(path));
        if (actual !== dependency.sha256) {
            throw new Error(`Wheel SHA-256 mismatch for ${filename}: expected ${dependency.sha256}, got ${actual}`);
        }
        selected.push({ ...dependency, filename, path });
    }
    return selected;
}

async function installFromWheels(wheels, destination, temporaryRoot) {
    await mkdir(destination, { recursive: true });
    for (const wheel of wheels) {
        const extracted = join(temporaryRoot, normalizedDistribution(wheel.name));
        await expandZip(wheel.path, extracted);
        await copyFilter(extracted, destination);
    }
}

async function resolveRuntimeSource(options, temporaryRoot) {
    if (options.runtimeSource) return { directory: await findRuntimeSource(options.runtimeSource), provenance: 'explicit-runtime-source' };
    if (options.runtimeArchive) {
        const archive = resolve(options.runtimeArchive);
        if (!(await exists(archive))) throw new Error(`Runtime archive does not exist: ${archive}`);
        if (sha256(await readFile(archive)) !== runtimeSha256) throw new Error('Runtime archive SHA-256 does not match the pinned Python 3.14.6 archive');
        const directory = join(temporaryRoot, 'runtime-from-archive');
        await expandZip(archive, directory);
        return { directory: await findRuntimeSource(directory), provenance: 'explicit-runtime-archive' };
    }
    const discovered = await discoverVerifiedEnvironment();
    if (discovered) return { directory: await findRuntimeSource(discovered.runtime), provenance: 'verified-local-runtime', discovered };
    if (options.offline && !options.wheelhouse) {
        throw new Error('No verified local Python runtime was found and --offline forbids the locked bootstrap');
    }
    const bootstrapTarget = join(temporaryRoot, 'verified-environment');
    const script = join(repositoryRoot, 'tools', 'python', 'verify-environment.ps1');
    if (!(await exists(script))) throw new Error(`Python environment verifier is missing: ${script}`);
    const systemRoot = process.env.SystemRoot ?? 'C:\\Windows';
    const powershell = join(systemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
    const nativeArgs = ['-NoProfile', '-EP', 'Bypass', '-File', script,
        '-TargetDirectory', bootstrapTarget];
    if (options.wheelhouse) nativeArgs.push('-WheelhouseDirectory', resolve(options.wheelhouse));
    else nativeArgs.push('-CreateWheelhouse');
    try {
        await execFileAsync(powershell, nativeArgs, { windowsHide: true, maxBuffer: 4 * 1024 * 1024 });
    } catch (error) {
        throw new Error(`Pinned Python environment bootstrap failed: ${error?.message ?? error}`);
    }
    return {
        directory: await findRuntimeSource(join(bootstrapTarget, 'runtime')),
        provenance: 'verified-bootstrap',
        discovered: { sitePackages: join(bootstrapTarget, 'venv', 'Lib', 'site-packages') },
    };
}

async function resolveSitePackagesSource(options, discovered) {
    if (options.sitePackagesSource) return canonicalDirectory(options.sitePackagesSource, 'Site-packages source');
    if (discovered?.sitePackages && await isDirectory(discovered.sitePackages)) return realpath(discovered.sitePackages);
    return undefined;
}

async function packageSources(destination) {
    for (const relativePath of packageSourceFiles) {
        const source = join(repositoryRoot, ...relativePath.split('/'));
        if (!(await exists(source))) throw new Error(`Character runtime source is missing: ${source}`);
        await cp(source, join(destination, relativePath.split('/').at(-1)), { force: false });
    }
}

async function packageAudioDecoder(destination, offline) {
    const cache = join(desktopRoot, 'out', 'downloads');
    const archive = join(cache, `vgmstream-${audioDecoder.version}-win64.zip`);
    if (!(await exists(archive)) || sha256(await readFile(archive)) !== audioDecoder.sha256) {
        if (offline) throw new Error(`Offline build requires the verified vgmstream archive at ${archive}`);
        const response = await fetch(audioDecoder.url);
        if (!response.ok) throw new Error(`vgmstream download returned ${response.status}`);
        const bytes = Buffer.from(await response.arrayBuffer());
        if (sha256(bytes) !== audioDecoder.sha256) throw new Error('vgmstream archive SHA-256 mismatch');
        await mkdir(cache, { recursive: true });
        const temporary = `${archive}.${randomUUID()}.tmp`;
        try {
            await writeFile(temporary, bytes, { flag: 'wx' });
            await rename(temporary, archive);
        } finally { await rm(temporary, { force: true }); }
    }
    await expandZip(archive, join(destination, 'vgmstream'));
}

async function writeManifest(destination, dependencies, provenance) {
    const licenseEntries = [];
    const entries = await readdir(join(destination, 'Lib', 'site-packages'), { withFileTypes: true });
    for (const entry of entries) {
        if (entry.isDirectory() && entry.name.endsWith('.dist-info')) {
            const licenses = join('Lib', 'site-packages', entry.name);
            licenseEntries.push(licenses.replaceAll('\\', '/'));
        }
    }
    const manifest = {
        format_version: 1,
        runtime: 'CPython 3.14.6 Windows x64 GIL-enabled',
        runtime_license: 'LICENSE.txt',
        audio_decoder: { ...audioDecoder, license: 'vgmstream/COPYING' },
        dependencies: dependencies.map(({ name, version, sha256 }) => ({ name, version, sha256 })),
        dependency_licenses: licenseEntries.sort(),
        source: provenance,
    };
    await writeFile(join(destination, 'character-runtime-manifest.json'), JSON.stringify(manifest, null, 4) + '\n');
}

export async function prepareCharacterRuntime({
    output = join(desktopRoot, 'out', 'character-runtime'),
    runtimeSource,
    runtimeArchive,
    sitePackagesSource,
    wheelhouse,
    offline = false,
    replace = false,
} = {}) {
    const target = resolve(output);
    const targetExists = await exists(target);
    if (targetExists) {
        if (!replace) throw new Error(`Character runtime output already exists; pass replace=true to replace it: ${target}`);
        if (!(await isDirectory(target)) || !(await exists(join(target, 'character-runtime-manifest.json')))) {
            throw new Error(`Refusing to replace an unmarked character runtime directory: ${target}`);
        }
    }
    const temporaryRoot = await mkdtemp(join(tmpdir(), 'masurca-character-runtime-'));
    const targetParent = resolve(target, '..');
    await mkdir(targetParent, { recursive: true });
    const stage = await mkdtemp(join(targetParent, '.character-runtime-stage-'));
    try {
        const dependencies = parseLock(await readFile(lockPath, 'utf8'));
        const resolvedRuntime = await resolveRuntimeSource({ runtimeSource, runtimeArchive, wheelhouse, offline }, temporaryRoot);
        const discovered = resolvedRuntime.discovered;
        const effectiveWheelhouse = resolvedRuntime.provenance === 'verified-bootstrap'
            ? undefined
            : wheelhouse ?? (discovered?.wheelhouse && await isDirectory(discovered.wheelhouse)
                ? discovered.wheelhouse : undefined);
        await copyFilter(resolvedRuntime.directory, stage);
        await mkdir(join(stage, 'Lib', 'site-packages'), { recursive: true });
        const sourceSitePackages = await resolveSitePackagesSource({ sitePackagesSource }, discovered);
        if (effectiveWheelhouse) {
            const wheels = await selectWheels(effectiveWheelhouse, dependencies);
            await installFromWheels(wheels, join(stage, 'Lib', 'site-packages'), join(temporaryRoot, 'wheel-extract'));
        } else if (sourceSitePackages) {
            await copyFilter(sourceSitePackages, join(stage, 'Lib', 'site-packages'));
        } else {
            throw new Error('No dependency source was found; provide --site-packages-source or --wheelhouse');
        }
        await validateSitePackages(join(stage, 'Lib', 'site-packages'), dependencies);
        await packageSources(stage);
        await packageAudioDecoder(stage, offline);
        await writeManifest(stage, dependencies, resolvedRuntime.provenance);
        const backup = targetExists ? join(targetParent, `.character-runtime-backup-${randomUUID()}`) : undefined;
        if (backup) await rename(target, backup);
        try {
            await rename(stage, target);
        } catch (error) {
            if (backup) await rename(backup, target);
            throw error;
        }
        if (backup) await rm(backup, { recursive: true, force: true });
        return { output: target, python: join(target, 'python.exe'), dependencies: dependencies.length };
    } finally {
        if (await exists(stage)) await rm(stage, { recursive: true, force: true });
        await rm(temporaryRoot, { recursive: true, force: true });
    }
}

function optionValue(args, name) {
    const prefix = `${name}=`;
    const inline = args.find(value => value.startsWith(prefix));
    if (inline) return inline.slice(prefix.length);
    const index = args.indexOf(name);
    if (index >= 0) {
        const value = args[index + 1];
        if (!value || value.startsWith('--')) throw new Error(`${name} requires a value`);
        return value;
    }
    return undefined;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
    const args = process.argv.slice(2);
    const result = await prepareCharacterRuntime({
        output: optionValue(args, '--output') ?? join(desktopRoot, 'out', 'character-runtime'),
        runtimeSource: optionValue(args, '--runtime-source'),
        runtimeArchive: optionValue(args, '--runtime-archive'),
        sitePackagesSource: optionValue(args, '--site-packages-source'),
        wheelhouse: optionValue(args, '--wheelhouse'),
        offline: args.includes('--offline'),
        replace: args.includes('--replace'),
    });
    console.log(JSON.stringify(result, null, 4));
}

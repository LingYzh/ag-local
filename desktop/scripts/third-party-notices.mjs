import { readFile, readdir, realpath, stat, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const desktopRoot = path.resolve(scriptDirectory, '..');
const lockPath = path.join(desktopRoot, 'package-lock.json');
const outputPath = path.join(desktopRoot, 'THIRD_PARTY_NOTICES.txt');
const packageRoot = path.join(desktopRoot, 'node_modules');
const packageNamePattern = /^(?:licenses?|licences?|copying|notices?|copyright|third[-_. ]party[-_. ](?:licenses?|notices?))(?:$|[._ -])/i;
const readmeLicenseFallbacks = new Map([
    ['fastdom@1.0.12', {
        resolved: 'https://registry.npmjs.org/fastdom/-/fastdom-1.0.12.tgz',
        integrity: 'sha512-LB+xjSTEbjHE1cWsxu+tN2Xqr1kpi+V9aADI7sVM5ZMaXyYGPHULQMzpJMYqOTULK/73pUkWVzzObFRBkPr+hg==',
        readmePath: 'README.md',
        readmeSha256: 'cc5669ab6f7741bb061c8a7244addc8e3af1f84ec7d2445744b59d0169a87d11'
    }],
    ['strictdom@1.0.1', {
        resolved: 'https://registry.npmjs.org/strictdom/-/strictdom-1.0.1.tgz',
        integrity: 'sha512-cEmp9QeXXRmjj/rVp9oyiqcvyocWab/HaoN4+bwFeZ7QzykJD6L3yD4v12K1x0tHpqRqVpJevN3gW7kyM39Bqg==',
        readmePath: 'README.md',
        readmeSha256: '9280accadb9c4d0aa2de2b304da7f477eacb0823504964b71370eb7ab99c202d'
    }]
]);

function compareText(left, right) {
    return left < right ? -1 : left > right ? 1 : 0;
}

function isWithin(parent, candidate) {
    const relative = path.relative(parent, candidate);
    return relative === '' || (!relative.startsWith(`..${path.sep}`) && relative !== '..' && !path.isAbsolute(relative));
}

function resolvePackageKey(packages, fromKey, dependencyName) {
    let cursor = fromKey;
    while (cursor) {
        const candidate = path.posix.join(cursor, 'node_modules', dependencyName);
        if (Object.hasOwn(packages, candidate)) return candidate;
        const parentMarker = cursor.lastIndexOf('/node_modules/');
        if (parentMarker < 0) break;
        cursor = cursor.slice(0, parentMarker);
    }

    const rootCandidate = path.posix.join('node_modules', dependencyName);
    return Object.hasOwn(packages, rootCandidate) ? rootCandidate : null;
}

function supportsTarget(values, target) {
    if (values === undefined) return true;
    const list = Array.isArray(values) ? values : [values];
    const normalized = list.map(value => String(value).toLowerCase());
    if (normalized.some(value => value.startsWith('!') && value.slice(1) === target.toLowerCase())) return false;
    const includes = normalized.filter(value => !value.startsWith('!'));
    return includes.length === 0 || includes.includes(target.toLowerCase());
}

function isCurrentPlatform(entry) {
    return supportsTarget(entry.os, process.platform) && supportsTarget(entry.cpu, process.arch);
}

function packageDirectory(packageKey) {
    if (!packageKey.startsWith('node_modules/')) {
        throw new Error(`Unsupported production package location in lockfile: ${packageKey}`);
    }
    const resolved = path.resolve(desktopRoot, ...packageKey.split('/'));
    if (!isWithin(packageRoot, resolved)) {
        throw new Error(`Production package path escapes node_modules: ${packageKey}`);
    }
    return resolved;
}

function mergeDependencies(entry) {
    const dependencies = new Map();
    for (const [name, version] of Object.entries(entry.dependencies ?? {})) {
        dependencies.set(name, { version, optional: false });
    }
    for (const [name, version] of Object.entries(entry.optionalDependencies ?? {})) {
        if (!dependencies.has(name)) dependencies.set(name, { version, optional: true });
    }
    return [...dependencies.entries()].sort(([left], [right]) => compareText(left, right));
}

async function installedPackage(packageKey, entry, optional) {
    const directory = packageDirectory(packageKey);
    try {
        await stat(directory);
    } catch (error) {
        if (optional && error?.code === 'ENOENT') return null;
        throw new Error(`Production package is missing from node_modules: ${packageKey}`);
    }

    let metadata;
    try {
        metadata = JSON.parse(await readFile(path.join(directory, 'package.json'), 'utf8'));
    } catch {
        throw new Error(`Installed package metadata is unavailable: ${packageKey}`);
    }
    if (typeof metadata.name !== 'string' || typeof metadata.version !== 'string'
        || metadata.version !== entry.version || (entry.name && metadata.name !== entry.name)) {
        throw new Error(`Installed package does not match package-lock.json: ${packageKey}`);
    }
    return { directory, name: metadata.name, version: metadata.version };
}

async function productionPackages(lock) {
    if (lock.lockfileVersion !== 3 || !lock.packages || !lock.packages['']) {
        throw new Error('Expected an npm package-lock v3 file with a root package entry.');
    }
    const entries = lock.packages;
    const roots = lock.packages[''];
    const directDependencies = new Map();
    for (const [name, version] of Object.entries(roots.dependencies ?? {})) {
        directDependencies.set(name, { version, optional: false });
    }
    for (const [name, version] of Object.entries(roots.optionalDependencies ?? {})) {
        if (!directDependencies.has(name)) directDependencies.set(name, { version, optional: true });
    }

    const included = new Map();
    const pending = [...directDependencies.entries()]
        .sort(([left], [right]) => compareText(left, right))
        .map(([name, dependency]) => ({ fromKey: '', name, ...dependency }));

    while (pending.length > 0) {
        const current = pending.shift();
        const packageKey = resolvePackageKey(entries, current.fromKey, current.name);
        if (!packageKey) {
            if (current.optional) continue;
            throw new Error(`Production dependency is missing from package-lock.json: ${current.name}`);
        }
        if (included.has(packageKey)) continue;

        const entry = entries[packageKey];
        if (!entry || entry.link === true) {
            throw new Error(`Unsupported or missing locked package entry: ${packageKey}`);
        }
        if (!isCurrentPlatform(entry)) {
            if (current.optional) continue;
            throw new Error(`Required production package does not support this platform: ${packageKey}`);
        }

        const installed = await installedPackage(packageKey, entry, current.optional);
        if (!installed) continue;

        const packageRecord = { key: packageKey, entry, ...installed };
        included.set(packageKey, packageRecord);
        for (const [name, dependency] of mergeDependencies(entry)) {
            pending.push({ fromKey: packageKey, name, ...dependency });
        }
    }

    return [...included.values()].sort((left, right) => compareText(left.name, right.name)
        || compareText(left.version, right.version) || compareText(left.key, right.key));
}

function isLicenseFilename(filename) {
    return packageNamePattern.test(filename);
}

async function findLicenseFiles(directory) {
    const found = [];
    const pending = [directory];
    while (pending.length > 0) {
        const current = pending.pop();
        const entries = await readdir(current, { withFileTypes: true });
        entries.sort((left, right) => compareText(left.name, right.name));
        for (const item of entries) {
            if (item.name === 'node_modules' || item.name === '.git') continue;
            const fullPath = path.join(current, item.name);
            if (item.isDirectory()) {
                pending.push(fullPath);
            } else if (item.isFile() && isLicenseFilename(item.name)) {
                found.push(fullPath);
            } else if (item.isSymbolicLink() && isLicenseFilename(item.name)) {
                const target = await realpath(fullPath);
                if (isWithin(directory, target) && (await stat(target)).isFile()) found.push(fullPath);
            }
        }
    }
    return found.sort((left, right) => compareText(path.relative(directory, left).replaceAll(path.sep, '/'),
        path.relative(directory, right).replaceAll(path.sep, '/')));
}

function decodeLicenseText(bytes, source) {
    let text;
    try {
        text = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    } catch {
        throw new Error(`License text is not valid UTF-8: ${source}`);
    }
    if (text.includes('\0')) throw new Error(`License file is not plain text: ${source}`);
    return text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
}

async function readLicenseText(filename) {
    return decodeLicenseText(await readFile(filename), filename);
}

function extractReadmeLicenseSection(readme, packageKey) {
    const lines = readme.split('\n');
    const start = lines.findIndex(line => /^##[ \t]+License[ \t]*$/i.test(line));
    if (start < 0) throw new Error(`Expected README License section is missing: ${packageKey}`);

    let end = lines.length;
    for (let index = start + 1; index < lines.length; index += 1) {
        const heading = /^(#{1,2})[ \t]+\S/.exec(lines[index]);
        if (heading && heading[1].length <= 2) {
            end = index;
            break;
        }
    }

    const section = lines.slice(start, end).join('\n').replace(/\n+$/, '');
    const normalized = section.toLowerCase();
    const requiredText = [
        'copyright (c)',
        'permission is hereby granted',
        'subject to the following conditions',
        'the above copyright notice and this permission notice',
        "the software is provided 'as is'",
        'without warranty of any kind'
    ];
    if (requiredText.some(marker => !normalized.includes(marker))) {
        throw new Error(`README License section is incomplete: ${packageKey}`);
    }
    return section;
}

async function readReadmeLicenseFallback(item) {
    const fallback = readmeLicenseFallbacks.get(`${item.name}@${item.version}`);
    if (!fallback) return null;
    if (item.entry.resolved !== fallback.resolved || item.entry.integrity !== fallback.integrity) {
        throw new Error(`README License fallback does not match package-lock.json: ${item.key}`);
    }

    const filename = path.join(item.directory, fallback.readmePath);
    let bytes;
    try {
        bytes = await readFile(filename);
    } catch {
        throw new Error(`Expected README License source is unavailable: ${item.key}`);
    }
    const readmeSha256 = createHash('sha256').update(bytes).digest('hex');
    if (readmeSha256 !== fallback.readmeSha256) {
        throw new Error(`README License source hash does not match the pinned package: ${item.key}`);
    }

    return {
        sourcePath: fallback.readmePath,
        readmeSha256,
        section: extractReadmeLicenseSection(decodeLicenseText(bytes, filename), item.key)
    };
}

async function main() {
    const lock = JSON.parse(await readFile(lockPath, 'utf8'));
    const packages = await productionPackages(lock);
    const sections = [
        'THIRD-PARTY NOTICES',
        'Generated from the npm package-lock production dependency graph and installed package files.',
        '',
        'Electron packaging note: Electron is a development dependency and is excluded from the list below. Its distribution-owned license files are retained by the Electron packager in packaged output; those files are separate from this generated notice.',
        ''
    ];
    const missing = [];
    let licenseFileCount = 0;

    for (const item of packages) {
        const files = await findLicenseFiles(item.directory);
        const nonemptyFiles = [];
        for (const filename of files) {
            if ((await stat(filename)).size > 0) nonemptyFiles.push(filename);
        }

        sections.push('================================================================================');
        sections.push(`${item.name}@${item.version}`);
        sections.push(`Installed package: ${item.key}`);
        if (nonemptyFiles.length === 0) {
            const readmeFallback = await readReadmeLicenseFallback(item);
            if (readmeFallback) {
                sections.push(`Source package: npm ${item.name}@${item.version}`);
                sections.push(`Package source URL: ${item.entry.resolved}`);
                sections.push(`Package-lock integrity: ${item.entry.integrity}`);
                sections.push(`Source file: ${readmeFallback.sourcePath} (complete README License section)`);
                sections.push(`Original README SHA-256: ${readmeFallback.readmeSha256}`);
                sections.push('--------------------------------------------------------------------------------');
                sections.push(readmeFallback.section);
                sections.push('');
                licenseFileCount += 1;
                continue;
            }
            sections.push('MISSING LICENSE TEXT: No non-empty LICENSE, LICENCE, COPYING, NOTICE, COPYRIGHT, or third-party license/notice text file was found in this installed package.');
            missing.push(`${item.name}@${item.version} (${item.key})`);
            sections.push('');
            continue;
        }

        for (const filename of nonemptyFiles) {
            const relative = path.relative(item.directory, filename).replaceAll(path.sep, '/');
            const text = await readLicenseText(filename);
            sections.push(`Source file: ${relative}`);
            sections.push('--------------------------------------------------------------------------------');
            sections.push(text.endsWith('\n') ? text.slice(0, -1) : text);
            sections.push('');
            licenseFileCount += 1;
        }
    }

    const output = `${sections.join('\n').replace(/\n+$/, '')}\n`;
    await writeFile(outputPath, output, 'utf8');
    process.stdout.write(`Production packages: ${packages.length}\nLicense texts included: ${licenseFileCount}\nPackages missing license text: ${missing.length}\n`);
    if (missing.length > 0) {
        throw new Error(`Missing production license text: ${missing.join('; ')}`);
    }
}

// Importing from the packager must await completion and propagate failures.
await main();

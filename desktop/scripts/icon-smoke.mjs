import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { join, resolve } from 'node:path';
import { Data, NtExecutable, NtExecutableResource, Resource } from 'resedit';
import { extractFile } from '@electron/asar';

const root = fileURLToPath(new URL('..', import.meta.url));
const assetRoot = join(root, 'src/renderer/public');
const sha = data => createHash('sha256').update(data).digest('hex');
const ico = await readFile(join(assetRoot, 'app-icon.ico'));
const expected = Data.IconFile.from(ico).icons.map(item => item.data);
const sizes = expected.map(item => item.width);
assert.deepEqual(sizes, [16, 20, 24, 32, 40, 48, 64, 128, 256]);
const expectedHashes = expected.map(item => sha(Buffer.from(item.bin))).sort();
const metadata = JSON.parse(await readFile(join(root, 'out', process.argv.includes('--candidate') ? 'latest-setup-package.json' : 'latest-package.json'), 'utf8'));
const launcherArgument = process.argv.find(value => value.startsWith('--launcher='));
const launcher = launcherArgument?.slice('--launcher='.length) ?? resolve(root, '../MasurcaRegulus.exe');
for (const executable of [metadata.executable, launcher]) {
    const resource = NtExecutableResource.from(NtExecutable.from(await readFile(executable)));
    const groups = Resource.IconGroupEntry.fromEntries(resource.entries);
    assert.equal(groups.length, 1, `Expected one app icon group: ${executable}`);
    const actual = groups[0].getIconItemsFromEntries(resource.entries);
    assert.deepEqual(actual.map(item => sha(Buffer.from(item.bin))).sort(), expectedHashes,
        `Embedded PE icon frames differ from the Argon artwork: ${executable}`);
}
const asar = join(metadata.directory, 'resources/app.asar');
for (const file of ['app-icon.svg', 'app-icon.png', 'app-icon.ico']) {
    assert((await readFile(join(assetRoot, file))).equals(extractFile(asar, join('dist/renderer', file))), `Packaged icon mismatch: ${file}`);
}
assert.equal(metadata.iconSha256, sha(ico));
const output = resolve(root, '../qa/app-icon-20261108');
await mkdir(output, { recursive: true });
const report = { recordedAt: new Date().toISOString(), passed: true, sizes, iconSha256: sha(ico), packagedExecutable: metadata.executable, launcher, embeddedIconGroupsMatched: 2, bundledSvgPngIcoMatched: true };
await writeFile(join(output, 'icon-check.json'), JSON.stringify(report, null, 4) + '\n');
console.log(JSON.stringify(report));

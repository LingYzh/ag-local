import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, mkdtemp, readFile, readdir, unlink, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { _electron } from 'playwright';

const packaged = process.argv.includes('--packaged');
const desktop = fileURLToPath(new URL('..', import.meta.url));
const parent = resolve(desktop, 'qa/character-precache-smoke');
await mkdir(parent, { recursive: true });
const output = await mkdtemp(join(parent, 'run-'));
const metadata = packaged ? JSON.parse(await readFile(join(desktop, 'out/latest-package.json'), 'utf8')) : null;
const client = join(output, 'client');
const keys = ['1084', '102201', '102201-naive'];
const checks = [];
const errors = [];
let passed = false;
let application;

async function exists(path) {
    try { await access(path); return true; }
    catch (error) {
        if (error?.code === 'ENOENT') return false;
        throw error;
    }
}

function fixture(key, sequence) {
    const binary = Buffer.alloc(44);
    const left = sequence * 0.2;
    for (const [index, value] of [left, 0, 0, left + 0.8, 0, 0, left, 0.9, 0].entries()) binary.writeFloatLE(value, index * 4);
    binary.writeUInt16LE(0, 36); binary.writeUInt16LE(1, 38); binary.writeUInt16LE(2, 40);
    const document = Buffer.from(JSON.stringify({
        asset: { version: '2.0', generator: `character-precache-smoke-${sequence}` }, scene: 0,
        scenes: [{ nodes: [0] }], nodes: [{ name: key, mesh: 0 }],
        meshes: [{ primitives: [{ attributes: { POSITION: 0 }, indices: 1, material: 0 }] }],
        materials: [{ pbrMetallicRoughness: { baseColorFactor: [0.2 * sequence, 0.5, 0.9, 1] } }],
        buffers: [{ byteLength: binary.length }],
        bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36, target: 34962 },
            { buffer: 0, byteOffset: 36, byteLength: 6, target: 34963 }],
        accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [left, 0, 0], max: [left + 0.8, 0.9, 0] },
            { bufferView: 1, componentType: 5123, count: 3, type: 'SCALAR', min: [0], max: [2] }],
    }));
    const jsonPadding = (4 - document.length % 4) % 4;
    const json = Buffer.concat([document, Buffer.alloc(jsonPadding, 0x20)]);
    const length = 12 + 8 + json.length + 8 + binary.length;
    const header = Buffer.alloc(20);
    header.write('glTF'); header.writeUInt32LE(2, 4); header.writeUInt32LE(length, 8);
    header.writeUInt32LE(json.length, 12); header.write('JSON', 16);
    const binHeader = Buffer.alloc(8);
    binHeader.writeUInt32LE(binary.length, 0); binHeader.write('BIN\0', 4);
    return Buffer.concat([header, json, binHeader, binary]);
}

try {
    assert.deepEqual(await readdir(output), []);
    const assets = join(client, 'AetherGazer_Data', 'StreamingAssets', 'Windows');
    await mkdir(assets, { recursive: true });
    const rows = ['1084ui_tpose', '102201ui_tpose', '102201ui_tpose$naive']
        .map(name => `comchar/char/${name}.ys|${'a'.repeat(32)}|1024`);
    const index = Buffer.from(JSON.stringify({ assetHashList: rows }));
    await writeFile(join(assets, 'AssetHash_Info.bytes'), index);
    const digest = createHash('sha256').update(index).digest('hex');
    const label = '资源包-' + digest.slice(0, 8) + '-R13';
    const scope = createHash('sha256').update(client).digest('hex').slice(0, 8);
    const legacy = join(output, '角色预览', label, '客户端' + scope);
    await mkdir(legacy, { recursive: true });
    for (const [sequence, key] of keys.entries()) {
        await writeFile(join(legacy, key + '.glb'), fixture(key, sequence + 1));
        await writeFile(join(legacy, key + '.cache.json'), JSON.stringify({ forms: key === '1084' ? ['equipped'] : [] }));
    }
    await writeFile(join(legacy, '1084-equipped.glb'), fixture('1084-equipped', 3));
    await writeFile(join(output, 'character-client.json'), JSON.stringify(client));
    const cacheDirectory = join(client, '角色模型缓存', label);
    const exported = join(output, 'selected-model.glb');

    const env = { ...process.env };
    delete env.ELECTRON_RUN_AS_NODE;
    application = await _electron.launch({ executablePath: metadata?.executable, cwd: packaged ? output : desktop,
        args: [...(packaged ? [] : ['.']), `--isolated-user-data=${output}`], env });
    const launcher = await application.firstWindow();
    launcher.on('pageerror', error => errors.push(error.message));
    if (metadata?.deployment === 'first-run') await launcher.getByRole('heading', { name: '配置本机环境' }).waitFor();
    await application.evaluate(({ dialog }, values) => {
        dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [values.output] });
    }, { output });

    const [page] = await Promise.all([application.waitForEvent('window'),
        launcher.getByRole('button', { name: '角色查看器', exact: true }).click()]);
    page.on('pageerror', error => errors.push(error.message));
    const viewer = page.getByRole('main', { name: '角色查看器' });
    await viewer.locator('.roster button').first().waitFor();
    const cacheButton = viewer.getByRole('button', { name: '预缓存全部外观', exact: true });
    await cacheButton.waitFor();

    await cacheButton.click();
    const confirmCache = page.getByRole('dialog', { name: '预缓存全部外观', exact: true });
    await confirmCache.getByRole('button', { name: '取消' }).click();
    assert.equal(await exists(cacheDirectory), false, 'cancel must not create the client cache directory');
    checks.push('precache confirmation cancel leaves the QA client cache untouched');

    await cacheButton.click();
    await confirmCache.getByRole('button', { name: '开始预缓存' }).click();
    await viewer.locator('.cache-only').waitFor();
    assert.equal(await viewer.getByRole('button', { name: '导出当前模型', exact: true }).count(), 0);
    const locked = await page.evaluate(async () => ({
        read: await window.apDesktop.readCharacterModel('1084'),
        export: await window.apDesktop.exportCharacterModel('1084', '1084.glb', false),
    }));
    assert.equal(locked.read.ok, false);
    assert.equal(locked.export.ok, false);
    checks.push('running precache hides browsing/export and main-process IPC rejects both operations');

    await viewer.getByRole('button', { name: '全部外观已缓存', exact: true }).waitFor({ timeout: 30000 });
    await assert.doesNotReject(async () => viewer.locator('.cache-only').waitFor({ state: 'detached', timeout: 30000 }));
    assert.equal((await readdir(cacheDirectory)).filter(file => file.endsWith('.glb')).length, keys.length + 1);
    checks.push('all legacy GLBs are atomically reused into the isolated QA client cache and browsing recovers');

    const roster = viewer.locator('.roster button');
    const hero = await roster.evaluateAll(buttons => buttons.findIndex(button => button.querySelector('small')?.textContent === '1022'));
    assert(hero >= 0, 'fixture outfit owner is available');
    await roster.nth(hero).click();
    const selectStudioOption = async (name, value) => {
        await viewer.getByRole('combobox', { name }).click();
        await page.locator(`.studio-select__option[data-value="${value}"]`).click();
    };
    await selectStudioOption('换装', '102201');
    await selectStudioOption('资源版本', 'naive');
    await page.waitForFunction(() => document.querySelector('.viewer .stage')?.dataset.model === '102201-naive');
    await viewer.getByRole('button', { name: '导出当前模型', exact: true }).click();
    const exportPanel = page.getByRole('dialog', { name: '导出当前模型', exact: true });
    assert.match(await exportPanel.getByLabel('文件名').inputValue(), /海滩漫步.*和谐版.*102201-naive/);
    await exportPanel.getByRole('button', { name: '更改目录' }).click();
    await exportPanel.getByLabel('文件名').fill('selected-model.glb');
    await exportPanel.getByRole('button', { name: '导出模型', exact: true }).click();
    await page.waitForFunction(path => document.querySelector('.tool-note')?.textContent.includes(path), exported);
    const expected = await page.evaluate(async () => {
        const result = await window.apDesktop.readCharacterModel('102201-naive');
        if (!result.ok) throw new Error(result.error.detail);
        const hash = await crypto.subtle.digest('SHA-256', new Uint8Array(result.value));
        return [...new Uint8Array(hash)].map(value => value.toString(16).padStart(2, '0')).join('');
    });
    assert.equal(createHash('sha256').update(await readFile(exported)).digest('hex'), expected);
    checks.push('selected outfit exports byte-for-byte from the styled export dialog');
    await unlink(join(cacheDirectory, '1084-equipped.glb'));
    await viewer.getByRole('button', { name: '继续预缓存' }).click();
    await confirmCache.getByRole('button', { name: '开始预缓存' }).click();
    await viewer.getByRole('button', { name: '全部外观已缓存' }).waitFor();
    assert.ok(await exists(join(cacheDirectory, '1084.glb')));
    assert.ok(await exists(join(cacheDirectory, '1084-equipped.glb')));
    checks.push('a deleted weapon is detected and regenerated alongside its existing base model');
    await writeFile(join(cacheDirectory, 'keep.txt'), 'keep');
    const clear = viewer.getByRole('button', { name: '清除预缓存', exact: true });
    const confirmClear = page.getByRole('dialog', { name: '清除预缓存', exact: true });
    await clear.click();
    await confirmClear.getByRole('button', { name: '取消' }).click();
    assert.ok(await exists(join(cacheDirectory, '1084.glb')));
    await clear.click();
    await confirmClear.getByRole('button', { name: '确认清除' }).click();
    await cacheButton.waitFor();
    assert.deepEqual(await readdir(cacheDirectory), ['keep.txt']);
    assert.ok(await exists(exported));
    checks.push('clear requires confirmation and preserves exports and unrelated files');
    assert.deepEqual(errors, []);
    passed = true;
    console.log(JSON.stringify({ passed, checks: checks.length, output }));
} finally {
    await application?.close();
    await writeFile(join(output, 'character-precache-smoke.json'), JSON.stringify({
        recordedUtc: new Date().toISOString(), passed, checks, errors,
        scope: 'Isolated Electron viewer dialogs, cache cancellation, lock, repair, clearing and model export.',
    }, null, 4));
}

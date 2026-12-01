import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { access, mkdir, mkdtemp, readdir, readFile, stat } from 'node:fs/promises';
import { resolve } from 'node:path';
import { _electron } from 'playwright';

const parent = resolve('../qa/character-viewer');
await mkdir(parent, { recursive: true });
const output = await mkdtemp(resolve(parent, 'run-'));
const env = { ...process.env };
delete env.ELECTRON_RUN_AS_NODE;
const packaged = process.argv.includes('--packaged');
const all = process.argv.includes('--all');
assert.deepEqual(await readdir(output), []);
const metadata = packaged ? JSON.parse(await readFile('out/latest-package.json', 'utf8')) : undefined;
const executablePath = metadata?.executable;
const args = packaged ? [] : ['.'];
const app = await _electron.launch({ executablePath, cwd: packaged ? output : process.cwd(),
    args: [...args, '--isolated-user-data=' + output.replaceAll('\\', '/')], env });
try {
    const paths = await app.evaluate(({ app }) => [app.getPath('userData'), app.getPath('sessionData')]);
    assert.deepEqual(paths.map(value => resolve(value)), [output, output]);
    const launcher = await app.firstWindow();
    const errors = [];
    launcher.on('pageerror', error => errors.push(error.message));
    if (metadata?.deployment === 'first-run') await launcher.getByRole('heading', { name: '配置本机环境' }).waitFor();
    const open = launcher.getByRole('button', { name: '角色查看器', exact: true });
    const openViewer = async () => {
        const [view] = await Promise.all([app.waitForEvent('window'), open.click()]);
        view.on('pageerror', error => errors.push(error.message));
        await view.getByRole('main', { name: '角色查看器' }).waitFor();
        return view;
    };
    let page = await openViewer();
    let dialog = page.getByRole('main', { name: '角色查看器' });
    await open.click();
    assert.equal(app.windows().length, 2, 'reopening focuses the existing viewer');
    assert.equal((await page.evaluate(() => window.apDesktop.getEnvironment())).ok, false);
    const viewWindow = await app.browserWindow(page);
    assert.ok(await viewWindow.evaluate(win => win.isResizable() && win.isMaximizable() && !win.getParentWindow()));
    assert.equal(await dialog.evaluate(el => el.clientHeight === window.innerHeight), true);
    const roster = dialog.locator('.roster button');
    const loaded = async (key = null) => {
        await page.waitForFunction(expected => {
            const current = document.querySelector('.viewer .stage')?.dataset.model;
            return (current && (!expected || expected === current)) || document.querySelector('.viewer .status button');
        }, key, { timeout: 185000 });
        assert.equal(await dialog.locator('.status button').count(), 0, (await dialog.locator('.status').allTextContents()).join(' '));
    };
    await loaded();
    await dialog.locator('.roster img').first().waitFor({ timeout: 60000 });
    const count = await roster.count();
    assert.ok(count > 0, 'requires local character models');
    const canvas = dialog.locator('canvas');
    const gpu = await canvas.evaluate(element => {
        const gl = element.getContext('webgl2');
        const info = gl.getExtension('WEBGL_debug_renderer_info');
        return {
            preference: gl.getContextAttributes().powerPreference,
            renderer: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
        };
    });
    assert.equal(gpu.preference, 'high-performance');
    if (process.platform === 'win32') {
        assert.ok(await app.evaluate(({ app }) => app.commandLine.hasSwitch('force_high_performance_gpu')));
    }
    const pixels = async () => createHash('sha256').update(await canvas.screenshot()).digest('hex');
    const sample = async () => page.evaluate(async encoded => {
        const image = new Image();
        image.src = 'data:image/png;base64,' + encoded;
        await image.decode();
        const context = new OffscreenCanvas(96, 96).getContext('2d');
        context.drawImage(image, 0, 0, 96, 96);
        return [...context.getImageData(0, 0, 96, 96).data];
    }, (await canvas.screenshot()).toString('base64'));
    const difference = (a, b) => a.reduce((sum, value, index) => sum + Math.abs(value - b[index]), 0) / a.length;
    const front = await pixels();
    const frontSample = await sample();
    const bounds = await canvas.boundingBox();
    const x = bounds.x + bounds.width / 2, y = bounds.y + bounds.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 88, y - 12, { steps: 8 });
    await page.mouse.up();
    assert.notEqual(await pixels(), front, 'drag rotates the model');
    const rotationDelta = difference(frontSample, await sample());
    assert.ok(rotationDelta > 0.15, 'rotation changes the visible silhouette');
    await dialog.screenshot({ path: resolve(output, 'viewer.png') });
    await dialog.getByRole('button', { name: '重置视角' }).click();
    const resetDelta = difference(frontSample, await sample());
    assert.ok(resetDelta < rotationDelta, 'reset returns the animated silhouette toward the front view: ' + resetDelta);
    await page.mouse.move(x, y);
    await page.mouse.wheel(0, -220);
    await page.waitForFunction(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true)))));
    assert.notEqual(await pixels(), front, 'wheel zooms');
    const catalog = await page.evaluate(() => window.apDesktop.listCharacterModels());
    assert.ok(catalog.ok);
    const models = new Set(catalog.value.models);
    assert.ok(catalog.value.clientDirectory, 'automatically found the installed client');
    assert.ok(models.has('1084') && models.has('102201-naive'));
    const cache = await page.evaluate(() => window.apDesktop.getCharacterCache());
    assert.ok(cache.ok);
    assert.equal(cache.value.total, models.size);
    assert.ok(cache.value.directory.startsWith(resolve(catalog.value.clientDirectory, '角色模型缓存') + '\\'));
    const visited = new Set();
    const costume = dialog.getByRole('combobox', { name: '换装' });
    const version = dialog.getByRole('combobox', { name: '资源版本' });
    const listComboOptions = async combo => {
        await combo.click();
        const values = await page.locator('.studio-select__menu .studio-select__option').evaluateAll(
            items => items.map(item => item.getAttribute('data-value') ?? ''),
        );
        await page.keyboard.press('Escape');
        return values;
    };
    const selectCombo = async (combo, target) => {
        await combo.click();
        const option = typeof target === 'string'
            ? page.locator(`.studio-select__menu .studio-select__option[data-value="${target}"]`)
            : page.locator('.studio-select__menu .studio-select__option').filter({ hasText: target.label }).first();
        await option.click();
    };
    const comboValue = combo => combo.getAttribute('data-value');
    const settingsButton = () => dialog.getByRole('button', { name: '显示与渲染设置', exact: true });
    await settingsButton().click();
    const qualityControl = name => dialog.getByRole('combobox', { name, exact: true });
    const aa = qualityControl('抗锯齿');
    const modes = await listComboOptions(aa);
    assert.ok(modes.includes('fxaa') && modes.includes('off'));
    const testedAA = modes.filter(mode => mode.startsWith('msaa')).pop() ?? 'off';
    await selectCombo(aa, testedAA);
    await selectCombo(qualityControl('阴影分辨率'), '512');
    assert.deepEqual(await listComboOptions(qualityControl('贴图质量')), ['512', '1024', '2048', '0']);
    await selectCombo(qualityControl('贴图质量'), '0');
    await selectCombo(qualityControl('各向异性过滤'), '1');
    await settingsButton().click();
    // Use a fixed studio background while comparing model silhouettes and floor lines.
    const backgroundButton = dialog.getByRole('button', { name: '选择舞台背景' });
    await backgroundButton.click();
    await dialog.getByRole('button', { name: '中性影棚', exact: true }).click();
    await dialog.getByRole('button', { name: '动作与声音面板' }).click();
    let compared = false;
    for (let i = 0; i < count; i++) {
        const hero = await roster.nth(i).locator('small').innerText();
        if (!all && !['1022', '1084', '1170', '1284'].includes(hero)) continue;
        await roster.nth(i).click();
        await loaded();
        const outfits = await listComboOptions(costume);
        for (const id of outfits) {
            await selectCombo(costume, id);
            const looks = [id, id + '-naive'].filter(key => models.has(key));
            let previous;
            for (const key of looks) {
                if (looks.length > 1) await selectCombo(version, key === id ? 'base' : 'naive');
                await loaded(key);
                assert.equal(await dialog.locator('.single-version').count(), Number(key.endsWith('-naive')));
                visited.add(key);
                if (!compared && looks.length === 2) {
                    const view = await pixels();
                    if (previous && view !== previous) {
                        compared = true;
                        await dialog.screenshot({ path: resolve(output, 'outfit.png') });
                    }
                    previous = view;
                }
                if (id === '102201' || id === '1170' || id === '1284') {
                    await dialog.screenshot({ path: resolve(output, key + '.png') });
                    const file = resolve(output, key + '.glb');
                    await app.evaluate(({ dialog }, folder) => {
                        dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [folder] });
                    }, output);
                    await dialog.getByRole('button', { name: '导出当前模型' }).click();
                    const panel = page.getByRole('dialog', { name: '导出当前模型', exact: true });
                    if (key === '1284') await panel.screenshot({ path: resolve(output, 'export-dialog.png') });
                    await panel.getByRole('button', { name: '更改目录' }).click();
                    await panel.getByLabel('文件名').fill(key + '.glb');
                    await panel.getByRole('button', { name: '导出模型', exact: true }).click();
                    await page.waitForFunction(path => document.querySelector('.tool-note')?.textContent.includes(path), file);
                    const saved = await readFile(file);
                    if (key === '1170') {
                        const gltf = JSON.parse(saved.toString('utf8', 20, 20 + saved.readUInt32LE(12)));
                        assert.ok(!gltf.materials.some(material => material.extensions?.KHR_materials_unlit));
                        assert.equal(gltf.asset.extras.winding, 'CCW');
                        assert.ok(gltf.materials.some(mat => mat.occlusionTexture && mat.pbrMetallicRoughness.metallicRoughnessTexture));
                        assert.ok(gltf.materials.some(mat => mat.emissiveTexture));
                        const embeddedPng = image => image?.mimeType === 'image/png'
                            && Number.isInteger(image.bufferView) && gltf.bufferViews[image.bufferView]?.buffer === 0;
                        const faceSdf = gltf.materials.find(material => Number.isInteger(material.extras?.studioCel?.faceSdfTexture));
                        assert.ok(faceSdf && embeddedPng(gltf.images[gltf.textures[faceSdf.extras.studioCel.faceSdfTexture].source]));

                        assert.ok(gltf.materials.some(material => {
                            const normal = material.normalTexture;
                            return normal && embeddedPng(gltf.images[gltf.textures[normal.index].source]);
                        }), 'the client normal map is embedded in the lit GLB');
                        const body = gltf.nodes.find(node => node.name === 'body' && node.mesh !== undefined);
                        const position = gltf.meshes[body.mesh].primitives[0].attributes.POSITION;
                        const height = gltf.accessors[position].max[1] - gltf.accessors[position].min[1];
                        assert.ok(height > 2 && height < 3, `1170 body height in client units: ${height}`);
                        // Sample the floor to the left of the character, away from UI and meshes.
                        const gridEdges = await page.evaluate(async encoded => {
                            const image = new Image();
                            image.src = 'data:image/png;base64,' + encoded;
                            await image.decode();
                            const context = new OffscreenCanvas(image.width, image.height).getContext('2d');
                            context.drawImage(image, 0, 0);
                            let edges = 0;
                            for (const ratio of [0.85, 0.90, 0.95]) {
                                const row = context.getImageData(12, Math.floor(image.height * ratio), Math.floor(image.width * 0.22), 1).data;
                                for (let i = 4; i < row.length; i += 4) if (Math.abs(row[i] - row[i - 4]) > 8) edges++;
                            }
                            return edges;
                        }, (await canvas.screenshot()).toString('base64'));
                        assert.ok(gridEdges >= 4, `1170 floor grid edges: ${gridEdges}`);
                        assert.ok(gltf.skins?.length && gltf.animations?.length, '1170 exports its rig and motion');
                        for (const name of ['Face', 'Eye', 'Eyebrow', 'Mouth', 'Pupil']) {
                            const node = gltf.nodes.find(part => part.name === name && part.mesh !== undefined);
                            const skin = gltf.skins[node?.skin];
                            assert.ok(skin?.joints.length, `1170 ${name} follows its animated bones`);
                            for (const primitive of gltf.meshes[node.mesh].primitives) {
                                const accessor = gltf.accessors[primitive.attributes.JOINTS_0];
                                assert.equal(gltf.bufferViews[accessor.bufferView].byteLength, accessor.count * 4 * 2);
                            }
                        }
                        const before = await pixels();
                        await dialog.getByRole('button', { name: '播放动作', exact: true }).click();
                        const started = Date.now();
                        while (await pixels() === before && Date.now() - started < 4000) {
                            await page.waitForTimeout(120);
                        }
                        assert.notEqual(await pixels(), before, '1170 motion changes the rendered character');
                        await dialog.getByRole('button', { name: '停止动作', exact: true }).click();
                        await page.waitForTimeout(280);
                        const idle = await pixels();
                        let nextIdle = idle;
                        for (let attempt = 0; nextIdle === idle && attempt < 15; attempt++) {
                            await page.waitForTimeout(180);
                            nextIdle = await pixels();
                        }
                        assert.notEqual(nextIdle, idle, 'the character returns to a moving idle');
                        await dialog.getByRole('button', { name: '声音试听', exact: true }).click();
                        await dialog.getByRole('button', { name: '播放声音', exact: true }).click();
                        await dialog.getByRole('button', { name: '停止声音', exact: true }).click();
                        await dialog.getByRole('button', { name: '动作', exact: true }).click();
                        const audible = await page.evaluate(async () => {
                            const catalog = await window.apDesktop.listCharacterAudio('1170');
                            if (!catalog.ok || !catalog.value.length) return false;
                            const wav = await window.apDesktop.readCharacterAudio('1170', catalog.value[0].id);
                            if (!wav.ok) return false;
                            const context = new AudioContext();
                            try {
                                const audio = await context.decodeAudioData(new Uint8Array(wav.value).buffer);
                                return audio.duration > 0 && audio.getChannelData(0).some(value => Math.abs(value) > 0.001);
                            } finally { await context.close(); }
                        });
                        assert.ok(audible, '1170 has decodable, non-silent client audio');
                    }
                    const sourceDigest = await page.evaluate(async key => {
                        const response = await window.apDesktop.readCharacterModel(key);
                        if (!response.ok) throw Error(response.error.detail);
                        const digest = await crypto.subtle.digest('SHA-256', new Uint8Array(response.value));
                        return [...new Uint8Array(digest)].map(n => n.toString(16).padStart(2, '0')).join('');
                    }, key);
                    assert.equal(createHash('sha256').update(saved).digest('hex'), sourceDigest);
                    if (key === '1170') {
                        const motions = dialog.getByRole('combobox', { name: '动作', exact: true });
                        await page.evaluate(() => {
                            const start = AudioBufferSourceNode.prototype.start;
                            window.scheduledCues = [];
                            AudioBufferSourceNode.prototype.start = function (...args) {
                                window.scheduledCues.push({ at: args[0], offset: args[1], length: this.buffer.duration });
                                return start.apply(this, args);
                            };
                        });
                        await selectCombo(motions, 'battle/attack1');
                        const stop = dialog.getByRole('button', { name: '停止动作', exact: true });
                        await stop.waitFor({ timeout: 180000 });
                        await page.waitForTimeout(350);
                        assert.ok(await page.evaluate(() => window.scheduledCues.some(cue => cue.length > 0)));
                        await dialog.screenshot({ path: resolve(output, '1170-attack.png') });
                        await stop.click();
                        await dialog.getByRole('button', { name: '导出当前模型' }).click();
                        await panel.getByLabel('文件名').fill('1170-attack1.glb');
                        await panel.getByRole('button', { name: '导出模型', exact: true }).click();
                        const path = resolve(output, '1170-attack1.glb');
                        await page.waitForFunction(path => document.querySelector('.tool-note')?.textContent.includes(path), path);
                        const motion = await readFile(path);
                        const gltf = JSON.parse(motion.toString('utf8', 20, 20 + motion.readUInt32LE(12)));
                        assert.ok(gltf.animations.some(clip => clip.name === 'battle/attack1' && clip.channels.length > 1));
                        const events = gltf.animations.find(clip => clip.name === 'battle/attack1').extras.audioEvents;
                        assert.ok(events.some(event => event.time === 0 && event.cue === 'c_1170_attack1'));
                        assert.ok(events.some(event => event.probability === 0.5 && event.cue === 'v_b_1170_atk_l'));
                        await dialog.getByRole('button', { name: '原始分段' }).click();
                        await page.evaluate(() => { window.scheduledCues.length = 0; });
                        await selectCombo(motions, 'battle/run');
                        await page.waitForFunction(() => window.scheduledCues.length >= 2, undefined, { timeout: 180000 });
                        const interval = await page.evaluate(() => window.scheduledCues[1].at - window.scheduledCues[0].at);
                        assert.ok(Math.abs(interval - 0.4) < 0.002, 'golden crow footsteps follow the timeline');
                        await stop.click();
                        await dialog.getByRole('button', { name: '原始分段' }).click();
                        await selectCombo(dialog.getByRole('combobox', { name: '动作声音' }), 'ja');
                        await page.evaluate(() => { window.scheduledCues.length = 0; });
                        await selectCombo(motions, 'battle/skill3');
                        await page.waitForFunction(() => window.scheduledCues.length >= 2, undefined, { timeout: 180000 });
                        assert.equal(await page.evaluate(() => window.scheduledCues[0].at === window.scheduledCues[1].at), true);
                        await stop.click();
                        await selectCombo(dialog.getByRole('combobox', { name: '动作声音' }), 'off');
                        await page.evaluate(() => { window.scheduledCues.length = 0; });
                        await dialog.getByRole('button', { name: '播放动作', exact: true }).click();
                        await page.waitForTimeout(300);
                        assert.equal(await page.evaluate(() => window.scheduledCues.length), 0);
                        await stop.click();
                    }
                }
            }
            if (looks.length === 2) {
                await selectCombo(version, 'game');
                const expected = catalog.value.isLocalization === false ? id + '-naive' : id;
                await loaded(expected);
            }
        }
    }
    if (all) assert.deepEqual(visited, models);
    else assert.ok(['1084', '1170', '1284', '102201', '102201-naive'].every(key => visited.has(key)));
    assert.ok(!(await dialog.innerText()).includes('非和谐'));
    if ([...models].some(key => key.endsWith('-naive') && models.has(key.split('-')[0]))) {
        assert.ok(compared, 'at least one paired appearance differs visibly');
    }
    const search = dialog.getByRole('searchbox');
    const forms = dialog.getByRole('combobox', { name: '战斗形态' });
    await search.fill('1054');
    await roster.first().click();
    await loaded('1054');
    await dialog.screenshot({ path: resolve(output, '1054-pair.png') });
    const dual = await page.evaluate(async () => {
        const result = await window.apDesktop.readCharacterModel('1054');
        const bytes = new Uint8Array(result.value);
        const document = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + new DataView(bytes.buffer).getUint32(12, true))));
        return { pose: document.asset.extras?.restPose,
            meshes: document.nodes.filter(node => node.mesh !== undefined).map(node => node.name.toLowerCase()),
            fabric: document.materials.some(mat => mat.alphaMode === 'BLEND') };
    });
    assert.equal(dual.pose, 'pose0');
    assert.ok(dual.meshes.includes('face') && dual.meshes.includes('6148face') && dual.fabric);
    await search.fill('1020');
    await roster.first().click();
    await loaded();
    await selectCombo(forms, 'awakened');
    await page.locator('.stage[data-form="awakened"][data-model]').waitFor({ timeout: 185000 });
    const mask = dialog.getByRole('combobox', { name: '面具', exact: true });
    assert.equal(await comboValue(mask), 'on');
    await dialog.screenshot({ path: resolve(output, '1020-awakened.png') });
    await selectCombo(mask, 'off');
    assert.equal(await comboValue(mask), 'off');
    await dialog.screenshot({ path: resolve(output, '1020-unmasked.png') });
    const sourceKey = await dialog.locator('.stage').getAttribute('data-model');
    const alternate = await page.evaluate(key => window.apDesktop.listCharacterMedia(key, 'awakened'), sourceKey);
    assert.ok(alternate.ok && alternate.value.motions.includes('attack10') && alternate.value.motions.includes('stand_battle'));
    await dialog.getByRole('button', { name: '导出当前模型' }).click();
    const unmasked = page.getByRole('dialog', { name: '导出当前模型', exact: true });
    await unmasked.getByLabel('文件名').fill('1020-unmasked.glb');
    await unmasked.getByRole('button', { name: '导出模型', exact: true }).click();
    await page.waitForFunction(path => document.querySelector('.tool-note')?.textContent.includes(path), resolve(output, '1020-unmasked.glb'));
    const maskFile = await readFile(resolve(output, '1020-unmasked.glb'));
    const bare = JSON.parse(maskFile.toString('utf8', 20, 20 + maskFile.readUInt32LE(12)));
    assert.ok(!bare.nodes.some(node => node.name === 'clothes01' && node.mesh !== undefined));
    assert.ok(bare.nodes.some(node => node.name === 'Face' && node.mesh !== undefined));
    assert.ok(bare.nodes.some(node => node.name === 'weapon01_01' && node.mesh !== undefined));
    const awakenedAudio = await page.evaluate(key => window.apDesktop.listCharacterAudio(key), sourceKey);
    assert.ok(awakenedAudio.ok && awakenedAudio.value.some(track => track.id.includes('c_6056_attack6')));
    await search.fill('1011');
    await roster.first().click();
    await loaded('1011');
    await selectCombo(forms, 'equipped');
    await page.locator('.stage[data-form="equipped"][data-model="1011"]').waitFor({ timeout: 185000 });
    await dialog.screenshot({ path: resolve(output, '1011-weapon.png') });
    await search.fill('1076');
    await roster.first().click();
    await page.waitForFunction(() => {
        const icon = document.querySelector('.roster [data-hero="1076"] img');
        return icon?.complete && icon.naturalWidth > 0;
    });
    await selectCombo(costume, { label: '海上的私语' });
    await loaded(await comboValue(costume));
    const motions = dialog.getByRole('combobox', { name: '动作', exact: true });
    await page.waitForFunction(
        () => [...document.querySelectorAll('.motion-row')].some(el => el.textContent?.includes('跳跃')),
        undefined,
        { timeout: 90000 },
    );
    const motionValues = await listComboOptions(motions);
    assert.ok(motionValues.includes('sequence/jump'));
    assert.equal(motionValues.includes('battle/jump_land'), false);
    await selectCombo(motions, 'sequence/jump');
    const stopMotion = dialog.getByRole('button', { name: '停止动作', exact: true });
    await stopMotion.waitFor({ timeout: 180000 });
    await dialog.screenshot({ path: resolve(output, '1076-jump.png') });
    await dialog.getByRole('button', { name: '播放动作', exact: true }).waitFor({ timeout: 15000 });
    await dialog.getByRole('button', { name: '导出当前模型' }).click();
    const sequencePanel = page.getByRole('dialog', { name: '导出当前模型', exact: true });
    await sequencePanel.getByLabel('文件名').fill('1076-jump.glb');
    await sequencePanel.getByRole('button', { name: '导出模型', exact: true }).click();
    const jumpPath = resolve(output, '1076-jump.glb');
    await page.waitForFunction(path => document.querySelector('.tool-note')?.textContent.includes(path), jumpPath);
    const jumpData = await readFile(jumpPath);
    const jump = JSON.parse(jumpData.toString('utf8', 20, 20 + jumpData.readUInt32LE(12)));
    for (const name of ['jump_start', 'jump_up_loop', 'jump_air', 'jump_down_loop', 'jump_land']) {
        assert.ok(jump.animations.some(clip => clip.name === 'battle/' + name && clip.channels.length > 1));
    }
    await dialog.getByRole('button', { name: '原始分段' }).click();
    await selectCombo(motions, 'battle/jump_land');
    await stopMotion.waitFor({ timeout: 180000 });
    await dialog.getByRole('button', { name: '原始分段' }).click();
    await selectCombo(motions, 'sequence/jump');
    await selectCombo(motions, 'battle/stand');
    await stopMotion.waitFor({ timeout: 180000 });
    await page.waitForTimeout(3500);
    assert.equal(await comboValue(motions), 'battle/stand');
    assert.ok(await stopMotion.isVisible());
    await viewWindow.evaluate(win => win.setSize(720, 480));
    await dialog.screenshot({ path: resolve(output, '1076-compact.png') });
    assert.ok((await canvas.boundingBox()).height > 120);
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight));
    const compactCanvas = await canvas.boundingBox();
    assert.ok(Math.abs(compactCanvas.width - await dialog.evaluate(el => el.clientWidth)) <= 1,
        'full-bleed studio canvas fills the actual client area at the current Windows DPI');
    await dialog.getByRole('button', { name: '收起角色库' }).click();
    await dialog.locator('.roster-drawer').waitFor({ state: 'hidden' });
    await dialog.getByRole('button', { name: '展开角色库' }).click();
    await dialog.locator('.roster-drawer').waitFor({ state: 'visible' });
    await viewWindow.evaluate(win => win.setSize(1280, 860));
    await dialog.locator('input[type=file]').setInputFiles({ name: '完整跳跃 [107602].glb', mimeType: 'model/gltf-binary', buffer: jumpData });
    await loaded('107602');
    await dialog.getByRole('button', { name: '声音试听' }).waitFor({ state: 'hidden' });
    await selectCombo(motions, 'sequence/jump');
    await stopMotion.waitFor();
    await dialog.getByRole('button', { name: '播放动作', exact: true }).waitFor({ timeout: 15000 });
    const formCases = [
        ...['1095', '109501', '109502', '109503'].map(key => ['1095', key, 'qiansi']),
        ['1028', '1028', 'thunder'], ['1150', '1150', 'demonblade'],
    ];
    for (const [hero, key, form] of formCases) {
        await search.fill(hero);
        await roster.first().click();
        await selectCombo(costume, key);
        await loaded(key);
        await forms.waitFor();
        const ordinary = await sample();
        await dialog.screenshot({ path: resolve(output, key + '-normal.png') });
        await selectCombo(forms, form);
        await page.waitForFunction(form => document.querySelector('.stage')?.dataset.form === form, form, { timeout: 180000 });
        const changed = await sample();
        assert.ok(difference(ordinary, changed) > 0.2, key + ' changes visible appearance');
        await dialog.screenshot({ path: resolve(output, key + '-' + form + '.png') });
        await selectCombo(forms, '');
        await loaded(key);
        const restored = await sample();
        assert.ok(difference(restored, ordinary) < difference(ordinary, changed), key + ' restores original appearance');
    }
    await search.fill('');
    const firstID = await roster.first().locator('small').innerText();
    await search.fill(firstID);
    assert.equal(await roster.count(), 1);
    await search.fill('no-matching-character');
    assert.equal(await roster.count(), 0);
    await page.close();
    assert.equal(launcher.isClosed(), false);
    let defaultFile = resolve(cache.value.directory, '1084.glb');
    try { await access(defaultFile); }
    catch {
        const cacheRoot = resolve(output, '角色预览');
        const files = await readdir(cacheRoot, { recursive: true });
        defaultFile = resolve(cacheRoot, files.find(path => path.endsWith('1084.glb')));
    }
    const cold = await stat(defaultFile);
    assert.ok(cold.size > 1000);
    page = await openViewer();
    dialog = page.getByRole('main', { name: '角色查看器' });
    await loaded();
    assert.equal((await stat(defaultFile)).mtimeMs, cold.mtimeMs, 'reopened from cache');
    await settingsButton().click();
    assert.equal(await comboValue(qualityControl('抗锯齿')), testedAA);
    assert.equal(await comboValue(qualityControl('阴影分辨率')), '512');
    assert.equal(await comboValue(qualityControl('贴图质量')), '0');
    assert.equal(await comboValue(qualityControl('各向异性过滤')), '1');
    await settingsButton().click();
    await app.evaluate(({ dialog }, folder) => {
        dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [folder] });
    }, catalog.value.clientDirectory);
    await dialog.getByRole('button', { name: '更换客户端目录' }).click();
    await page.waitForFunction(() => !document.querySelector('.viewer .status'));
    assert.equal(JSON.parse(await readFile(resolve(output, 'character-client.json'), 'utf8')), catalog.value.clientDirectory);
    await page.close();
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ client: catalog.value.clientDirectory, characters: count, available: models.size, checked: visited.size, compared, gpu, output }));
} finally {
    await app.close();
}

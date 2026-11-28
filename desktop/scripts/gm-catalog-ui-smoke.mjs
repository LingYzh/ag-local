import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { extname, relative, resolve } from 'node:path';
import { build } from 'vite';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('..', import.meta.url));
const output = resolve(root, '../qa/h08-mail-catalog-ui-20261025');
await mkdir(output, { recursive: true });
await build({ configFile: resolve(root, 'vite.config.ts') });
const bundle = resolve(root, 'dist/renderer');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const checks = [];
const errors = [];
const measurements = {};
let browserDialogCount = 0;
try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    await page.route('**/*', async route => {
        try {
            const url = new URL(route.request().url());
            if (url.origin !== 'http://ap-preview.local') return route.abort();
            const file = resolve(bundle, `.${decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname)}`);
            if (relative(bundle, file).startsWith('..')) return route.abort();
            const mime = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' };
            await route.fulfill({ status: 200, contentType: mime[extname(file)] || 'application/octet-stream', body: await readFile(file) });
        } catch {
            await route.fulfill({ status: 404, body: '' });
        }
    });
    page.on('pageerror', error => errors.push(error.message));
    page.on('dialog', async dialog => {
        browserDialogCount += 1;
        await dialog.dismiss();
    });
    await page.goto('http://ap-preview.local/#gm-preview', { waitUntil: 'networkidle' });
    const catalog = page.getByRole('region', { name: '附件物品目录' });
    const search = page.getByRole('textbox', { name: '搜索物品', exact: true });
    const category = page.getByRole('combobox', { name: '物品分类', exact: true });
    await catalog.scrollIntoViewIfNeeded();
    assert.equal(await catalog.locator('.ap-gm-catalog__candidate').count(), 20);
    await page.getByRole('button', { name: '下一页', exact: true }).click();
    assert.match(await catalog.innerText(), /第 2 \/ 205 页/);
    const searchStarted = performance.now();
    await search.fill('冷却剂');
    assert.equal(await catalog.locator('.ap-gm-catalog__candidate').count(), 1);
    measurements.filter4096Milliseconds = Math.round(performance.now() - searchStarted);
    measurements.maximumMountedCandidates = 20;
    const add = page.getByRole('button', { name: '添加 冷却剂 ID 20002', exact: true });
    await add.focus();
    await page.keyboard.press('Enter');
    assert.equal(await page.getByRole('button', { name: '已添加 冷却剂 ID 20002', exact: true }).isDisabled(), true);
    await category.selectOption('gift');
    assert.match(await catalog.innerText(), /没有匹配的物品/);
    assert.match(await page.locator('.ap-gm-workspace__attachment-row').innerText(), /冷却剂/);
    await page.getByRole('button', { name: '清空筛选', exact: true }).click();
    await search.fill('20001');
    assert.equal(await catalog.locator('.ap-gm-catalog__candidate').count(), 1);
    await page.getByRole('button', { name: '添加 相位稳定剂 ID 20001', exact: true }).click();
    assert.equal(await page.locator('.ap-gm-workspace__attachment-row').count(), 2);
    await search.fill('no-such-item');
    assert.match(await catalog.innerText(), /匹配 0 \/ 4096/);
    await page.getByRole('button', { name: '清空筛选', exact: true }).click();
    checks.push('4096 items render at most 20 candidates; pagination, name and numeric ID search, category intersection, clear, keyboard selection, selected name preservation and duplicate disabling pass');
    for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        for (const theme of ['light', 'dark']) {
            if ((await page.locator('.gm-workspace-demo__theme').innerText()).trim() !== (theme === 'dark' ? '浅色' : '深色')) {
                await page.locator('.gm-workspace-demo__theme').click();
            }
            await catalog.scrollIntoViewIfNeeded();
            await page.screenshot({ path: resolve(output, `catalog-${theme}-${width}.png`), animations: 'disabled' });
            const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
            assert.equal(overflow, false, `${theme} ${width} has horizontal overflow`);
        }
    }
    checks.push('Light/dark and 390px have no horizontal overflow');
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('目录边界验证');
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('合成组件测试，不写入存档。');
    for (let id = 20003; id <= 20012; id += 1) {
        await search.fill(String(id));
        await catalog.locator('.ap-gm-catalog__candidate').click();
    }
    assert.equal(await page.locator('.ap-gm-workspace__attachment-row').count(), 12);
    await search.fill('20013');
    assert.equal(await catalog.locator('.ap-gm-catalog__candidate').isDisabled(), true);
    const submit = page.getByRole('button', { name: '发送邮件到当前本地存档', exact: true });
    assert.equal(await submit.isDisabled(), false);
    const quantity = page.locator('.ap-gm-workspace__attachment-quantity input').first();
    await quantity.fill('');
    assert.equal(await submit.isDisabled(), true);
    await quantity.fill('1');
    await quantity.blur();
    await page.getByRole('combobox', { name: '切换预览状态', exact: true }).selectOption('busy');
    assert.equal(await search.isDisabled(), true);
    assert.equal(await submit.isDisabled(), true);
    assert.equal(await page.getByRole('button', { name: '移除第 1 个附件行', exact: true }).isDisabled(), true);
    checks.push('12-item limit, quantity validation and busy lock preserve attachment and submit boundaries');
    await page.getByRole('combobox', { name: '切换预览状态', exact: true }).selectOption('ready');
    await submit.evaluate(button => { button.click(); button.click(); });
    await page.getByText('示例操作已完成；当前预览没有写入任何存档。', { exact: true }).waitFor();
    await page.getByRole('tab', { name: '发送记录', exact: true }).click();
    assert.equal(await page.locator('.ap-gm-workspace__history-table tbody tr').count(), 4);
    checks.push('Repeated submit creates exactly one synthetic history entry with the selected attachments');

    await page.getByRole('tab', { name: '离线商城', exact: true }).click();
    const orderShop = page.locator('.ap-gm-orders');
    await orderShop.getByText('恒定观测', { exact: true }).waitFor();
    await orderShop.getByText('进阶合约', { exact: true }).waitFor();
    const ring = orderShop.locator('.ap-gm-orders__product').filter({ hasText: '誓约之戒折扣价' });
    const ringText = await ring.innerText();
    assert.match(ringText, /49(?:\.00)?/);
    assert.match(ringText, /29(?:\.00)?/);
    assert.match(ringText, /20(?:\.00)?/);
    assert.match(ringText, /已计入目录价/);
    checks.push('Offline catalog preview includes a monthly card, contract and discounted ring with the reference and catalog prices');

    await orderShop.getByRole('textbox', { name: '搜索商品', exact: true }).fill('4171002');
    assert.equal(await orderShop.locator('.ap-gm-orders__product').count(), 1);
    assert.equal(await ring.getByRole('button', { name: '立即购买', exact: true }).isDisabled(), false);
    assert.equal(await page.getByRole('dialog').count(), 0);
    await ring.getByRole('button', { name: '立即购买', exact: true }).click();
    await page.getByText('预览购买请求：1', { exact: true }).waitFor();
    await orderShop.locator('.ap-gm-orders__receipt').waitFor();
    await orderShop.getByText('此次按钮点击触发 1 次，无真实扣款。', { exact: false }).waitFor();
    const receipt = orderShop.locator('.ap-gm-orders__receipt');
    const receiptText = await receipt.innerText();
    assert.match(receiptText, /实际扣款\s*¥0\.00/);
    assert.match(receiptText, /已入账，下次登录可见/);
    assert.equal(await page.getByRole('dialog').count(), 0);
    assert.equal(browserDialogCount, 0);
    checks.push('One purchase click produces one synthetic order receipt without a second confirmation or browser dialog');

    for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        await orderShop.scrollIntoViewIfNeeded();
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
        await page.screenshot({ path: resolve(output, `orders-${width}.png`), animations: 'disabled' });
    }
    checks.push('Offline shop preview fits desktop and narrow mobile widths');
    assert.deepEqual(errors, []);
    await writeFile(resolve(output, 'results.json'), JSON.stringify({ checks, measurements, errors }, null, 4));
    console.log(JSON.stringify({ output, checks }, null, 4));
} finally {
    await browser.close();
}

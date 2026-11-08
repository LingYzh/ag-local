import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { extname, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { build } from 'vite';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('..', import.meta.url));
const output = resolve(root, 'qa/interaction-fixes-20261108');
await mkdir(output, { recursive: true });
if (!process.argv.includes('--reuse-build')) await build({ configFile: resolve(root, 'vite.config.ts'), logLevel: 'error' });
const bundle = resolve(root, 'dist/renderer');
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const checks = [];
const errors = [];
const screenshots = [];
const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
await page.route('**/*', async route => {
    try {
        const url = new URL(route.request().url());
        if (url.origin !== 'http://ap-interaction.local') return route.abort();
        const file = resolve(bundle, `.${decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname)}`);
        if (relative(bundle, file).startsWith('..')) return route.abort();
        await route.fulfill({ status: 200, contentType: ({ '.html': 'text/html; charset=utf-8', '.js': 'application/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' })[extname(file)] ?? 'application/octet-stream', body: await readFile(file) });
    } catch { await route.fulfill({ status: 404, body: '' }); }
});
page.on('pageerror', error => errors.push(error.message));
const nav = name => page.getByRole('tab', { name: name === '服务总览' ? '指挥台' : name, exact: true });
async function screenshot(name) {
    await page.waitForTimeout(300);
    await page.screenshot({ path: resolve(output, name), animations: 'disabled' });
    screenshots.push(name);
}
try {
    await page.goto('http://ap-interaction.local/#service-preview', { waitUntil: 'networkidle' });
    await nav('GM 工作台').click();
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('保留的交互验收草稿');
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('切换页面后应继续保留。');
    await page.getByRole('textbox', { name: '搜索物品', exact: true }).fill('20002');
    await nav('修正者消息').click();
    await nav('自定义邮件').click();
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '20002');
    await nav('服务总览').click();
    await nav('GM 工作台').click();
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), '保留的交互验收草稿');
    checks.push('GM draft and catalog filters survive inner tabs and primary navigation');
    await page.getByRole('button', { name: '添加 冷却剂 ID 20002', exact: true }).click();
    for (const width of [1360, 800, 390]) {
        await page.setViewportSize({ width, height: width === 800 ? 640 : 900 });
        await page.waitForTimeout(100);
        const dimensions = await page.evaluate(() => ({
            overflow: document.documentElement.scrollWidth > innerWidth,
            quantity: document.querySelector('.ap-gm-workspace__attachment-quantity input').getBoundingClientRect().width,
        }));
        assert.equal(dimensions.overflow, false);
        assert(dimensions.quantity >= 60, `Quantity input too narrow: ${width}px -> ${dimensions.quantity}px`);
        await page.locator('.ap-gm-workspace__form-row').scrollIntoViewIfNeeded();
        await screenshot(`gm-form-light-${width}.png`);
        await page.locator('.ap-gm-workspace__attachment-quantity').scrollIntoViewIfNeeded();
        await screenshot(`gm-quantity-light-${width}.png`);
        await nav('发送记录').click();
        await page.waitForTimeout(100);
        const summary = await page.locator('.ap-gm-workspace__history-summary').boundingBox();
        assert(summary.width >= 150, `History summary too narrow: ${width}px -> ${summary.width}px`);
        await screenshot(`gm-history-light-${width}.png`);
        await nav('自定义邮件').click();
        checks.push(`GM inputs and history remain readable at ${width}px`);
    }
    await page.setViewportSize({ width: 800, height: 640 });
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click();
    await page.locator('.ap-gm-workspace__form-row').scrollIntoViewIfNeeded();
    await screenshot('gm-form-dark-800.png');
    const expiry = page.locator('.ap-gm-workspace__form-row input').nth(1);
    await expiry.fill('1.5');
    await expiry.blur();
    await page.getByText('有效天数须为 1 到 365 的整数。', { exact: true }).waitFor();
    assert.equal(await expiry.getAttribute('aria-invalid'), 'true');
    assert(await page.getByRole('button', { name: '发送邮件到当前本地存档', exact: true }).isDisabled());
    checks.push('GM invalid integer receives visible, accessible field feedback');
    await page.setViewportSize({ width: 1360, height: 900 });
    await nav('服务总览').click();
    const help = page.getByRole('button', { name: '客户端启动步骤', exact: true });
    await help.click();
    await page.getByRole('button', { name: '关闭', exact: true }).click();
    await page.getByRole('dialog').waitFor({ state: 'hidden' });
    await page.waitForTimeout(350);
    assert.equal(await page.evaluate(() => document.activeElement?.textContent?.trim()), '客户端启动步骤');
    checks.push('Mouse-opened help restores focus to its trigger');
    await page.goto('http://ap-interaction.local/#setup-preview', { waitUntil: 'networkidle' });
    const presets = page.getByRole('combobox', { name: '选择部署配置预览状态', exact: true });
    await presets.selectOption('unknown-client');
    await page.getByText('未识别为受支持的客户端', { exact: true }).waitFor();
    assert(await page.getByRole('button', { name: '完成配置', exact: true }).isDisabled());
    await screenshot('setup-unrecognized-light.png');
    await presets.selectOption('new-save');
    await page.getByRole('textbox', { name: '存档名称', exact: true }).fill('测试　存档');
    assert(await page.getByRole('button', { name: '完成配置', exact: true }).isDisabled());
    await page.getByText('名称支持文字、数字、符号和半角空格；请替换全角空格或不可见字符。', { exact: true }).waitFor();
    await presets.selectOption('pending');
    await page.getByText('保留了上次准备的存档', { exact: true }).waitFor();
    assert(await page.getByRole('textbox', { name: '存档名称', exact: true }).isDisabled());
    assert(await page.getByRole('contentinfo').getByRole('button', { name: '继续上次准备', exact: true }).isEnabled());
    await screenshot('setup-pending-light.png');
    checks.push('Setup demos cover unknown client, shared name rules and recoverable preparation');
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ checks, screenshots, errors }, null, 4));
} finally {
    await writeFile(resolve(output, 'component-results.json'), JSON.stringify({ syntheticOnly: true, checks, screenshots, errors }, null, 4));
    await browser.close();
}

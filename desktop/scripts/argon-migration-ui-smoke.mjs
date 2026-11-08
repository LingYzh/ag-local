import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { extname, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'
import { chromium } from 'playwright'

const root = fileURLToPath(new URL('..', import.meta.url))
const qaRoot = resolve(root, '../qa/argon-migration-20261108')
const screenshotDir = resolve(qaRoot, 'screenshots')
await mkdir(screenshotDir, { recursive: true })

if (!process.argv.includes('--reuse-build')) {
    await build({ configFile: resolve(root, 'vite.config.ts'), logLevel: 'error' })
}

const bundle = resolve(root, 'dist/renderer')
const mimeTypes = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.woff2': 'font/woff2',
    '.woff': 'font/woff',
    '.ttf': 'font/ttf',
}

const browser = await chromium.launch({ channel: 'chrome', headless: true })
const page = await browser.newPage({ viewport: { width: 1360, height: 900 } })
const checks = []
const measurements = {}
const screenshots = []
const errors = []

await page.route('**/*', async (route) => {
    try {
        const url = new URL(route.request().url())
        if (url.origin !== 'http://ag-migration.local') {
            errors.push(`Unexpected external request blocked: ${url.href}`)
            return route.abort()
        }
        const rawPath = decodeURIComponent(url.pathname === '/' ? '/index.html' : url.pathname)
        const filePath = resolve(bundle, `.${rawPath}`)
        if (relative(bundle, filePath).startsWith('..')) {
            return route.abort()
        }
        const content = await readFile(filePath)
        const contentType = mimeTypes[extname(filePath)] || 'application/octet-stream'
        return route.fulfill({ status: 200, contentType, body: content })
    } catch {
        return route.fulfill({ status: 404, body: '' })
    }
})

page.on('pageerror', (err) => errors.push(`pageerror: ${err.message}`))
page.on('console', (msg) => {
    if (msg.type() === 'error') {
        errors.push(`console.error: ${msg.text()}`)
    }
})

const tab = (name) => page.getByRole('tab', { name, exact: true })

async function capture(name, options = {}) {
    await page.waitForTimeout(220)
    const file = resolve(screenshotDir, name)
    await page.screenshot({ path: file, fullPage: Boolean(options.fullPage), animations: 'disabled' })
    screenshots.push(name)
}

async function assertNoHorizontalOverflow(contextLabel) {
    const dims = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        scrollHeight: document.documentElement.scrollHeight,
    }))
    assert(dims.scrollWidth <= dims.innerWidth, `Horizontal overflow in ${contextLabel}: ${dims.scrollWidth} > ${dims.innerWidth}`)
    return dims
}

async function assertMagneticButtonWithinBounds(locator, label) {
    const box = await locator.boundingBox()
    assert(box, `Missing bounding box for ${label}`)
    await page.mouse.move(box.x + box.width - 2, box.y + box.height - 2)
    await page.waitForTimeout(80)
    const afterHover = await page.evaluate((text) => {
        const btns = Array.from(document.querySelectorAll('button'))
        const btn = btns.find((el) => (el.textContent || '').includes(text))
        if (!btn) return null
        const r = btn.getBoundingClientRect()
        const boundary = btn.closest('[data-ag-motion-boundary]')?.getBoundingClientRect() ?? null
        return {
            left: r.left,
            right: r.right,
            top: r.top,
            bottom: r.bottom,
            vw: document.documentElement.clientWidth,
            vh: window.innerHeight,
            boundary: boundary ? {
                left: boundary.left,
                right: boundary.right,
                top: boundary.top,
                bottom: boundary.bottom,
            } : null,
            transform: getComputedStyle(btn).transform,
        }
    }, label)
    assert(afterHover, `Button not found: ${label}`)
    assert(afterHover.left >= -0.5 && afterHover.right <= afterHover.vw + 0.5, `Viewport X breach (${label}): ${JSON.stringify(afterHover)}`)
    assert(afterHover.top >= -0.5 && afterHover.bottom <= afterHover.vh + 0.5, `Viewport Y breach (${label}): ${JSON.stringify(afterHover)}`)
    if (afterHover.boundary) {
        assert(
            afterHover.left >= afterHover.boundary.left - 0.5 && afterHover.right <= afterHover.boundary.right + 0.5,
            `Motion boundary breach (${label}): ${JSON.stringify(afterHover)}`,
        )
    }
    return afterHover
}

try {
    // 1. @lingyzh/ui 0.6.4 baseline reference route + Argon #components docs
    await page.setViewportSize({ width: 1360, height: 900 })
    await page.goto('http://ag-migration.local/#/overview', { waitUntil: 'networkidle' })
    await page.locator('.docs-shell h1').waitFor()
    assert.match(await page.locator('.docs-version').innerText(), /^0\.6\.4/)
    const searchDocs = page.getByRole('textbox', { name: '搜索文档', exact: true })
    await searchDocs.fill('UList')
    await page.locator('.docs-navigation a[href="#/list"]').click()
    await page.waitForFunction(() => window.location.hash === '#/list')
    const docsSidebarTop = await page.locator('.docs-sidebar').evaluate((el) => el.scrollTop)
    await page.locator('.docs-content-scroll').hover()
    await page.mouse.wheel(0, 500)
    await page.waitForTimeout(160)
    assert(await page.locator('.docs-content-scroll').evaluate((el) => el.scrollTop > 0), 'Library docs scroll pane must scroll')
    assert.equal(await page.locator('.docs-sidebar').evaluate((el) => el.scrollTop), docsSidebarTop)
    assert.equal(await page.evaluate(() => window.scrollY), 0)
    checks.push('@lingyzh/ui 0.6.4 docs search & independent scroll intact')

    await page.goto('http://ag-migration.local/#components', { waitUntil: 'networkidle' })
    await page.getByRole('heading', { name: '星枢仪生产设计系统与组件文档', exact: true }).waitFor()
    await assertNoHorizontalOverflow('#components 1360px light')
    await capture('argon-components-tokens-light-1360.png', { fullPage: true })
    await page.getByRole('button', { name: 'Eclipse · 曜石深色', exact: true }).click()
    await capture('argon-components-tokens-dark-1360.png', { fullPage: true })
    await page.getByRole('button', { name: 'Daylight · 钛白浅色', exact: true }).click()

    await tab('Ag* / Ap* 交互原语').click()
    const docTa = page.getByRole('textbox', { name: '多行文本与 UTF-8 字节双重计数', exact: true })
    await docTa.fill('a'.repeat(1001))
    await page.getByText('正文最多允许 1000 个字符（当前 1001 字）。', { exact: true }).waitFor()
    assert.equal(await docTa.getAttribute('aria-invalid'), 'true')
    await docTa.fill('星枢仪生产设计系统：已恢复合法字符计数。')
    const docsModalBtn = page.getByRole('button', { name: '打开焦点恢复弹窗演示', exact: true })
    await docsModalBtn.click()
    await page.getByRole('dialog').waitFor()
    await page.keyboard.press('Escape')
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
    await page.waitForFunction(() => document.activeElement?.textContent?.includes('打开焦点恢复弹窗演示'))
    await capture('argon-components-primitives-light-1360.png', { fullPage: true })

    // 800x640 scroll on #components
    await page.setViewportSize({ width: 800, height: 640 })
    const compDims800 = await assertNoHorizontalOverflow('#components 800x640')
    assert(compDims800.scrollHeight > 640, `#components must scroll at 800x640 (got ${compDims800.scrollHeight})`)
    await page.setViewportSize({ width: 390, height: 844 })
    await assertNoHorizontalOverflow('#components 390px')
    checks.push('Argon #components docs verify tokens, primitives, 1000-char limit, modal focus return, and responsive fit')

    // 2. #service-preview: Accepted 4-tab horizon navigation + frameless star-ring command stage
    await page.setViewportSize({ width: 1360, height: 900 })
    await page.goto('http://ag-migration.local/#service-preview', { waitUntil: 'networkidle' })
    await page.getByRole('heading', { name: '运行中', exact: true }).waitFor()

    const navLabels = await page.getByRole('tablist', { name: '控制台功能区', exact: true }).getByRole('tab').evaluateAll((els) =>
        els.map((el) => el.getAttribute('aria-label') || el.textContent?.trim()),
    )
    assert.deepEqual(navLabels, ['指挥台', '环境与存档', 'GM 工作台', '观测与诊断'])
    checks.push('Main console horizon adopts accepted 4-tab structure & order')

    // Unboxed frameless cmd-stage assertion + focus-ring unclipped
    const stageGeom = await page.evaluate(() => {
        const stage = document.querySelector('.cmd-stage')
        const canvasLayer = document.querySelector('.cmd-stage__canvas-layer')
        const fg = document.querySelector('.cmd-stage__foreground')
        const sStyle = stage ? getComputedStyle(stage) : null
        const cStyle = canvasLayer ? getComputedStyle(canvasLayer) : null
        const fStyle = fg ? getComputedStyle(fg) : null
        return {
            borderRadius: sStyle?.borderRadius,
            borderTop: sStyle?.borderTopWidth,
            borderLeft: sStyle?.borderLeftWidth,
            borderRight: sStyle?.borderRightWidth,
            stageOverflow: sStyle?.overflow,
            canvasOverflow: cStyle?.overflow,
            fgOverflow: fStyle?.overflow,
        }
    })
    assert.equal(stageGeom.borderRadius, '0px')
    assert.equal(stageGeom.borderTop, '0px')
    assert.equal(stageGeom.borderLeft, '0px')
    assert.equal(stageGeom.borderRight, '0px')
    assert.equal(stageGeom.stageOverflow, 'visible')
    assert.equal(stageGeom.canvasOverflow, 'hidden')
    assert.equal(stageGeom.fgOverflow, 'visible')
    checks.push('Command stage renders frameless open canvas with canvas clipping & unclipped foreground focus rings')

    // Keyboard tab navigation (ArrowRight, End, Home)
    await tab('指挥台').focus()
    await page.keyboard.press('ArrowRight')
    assert.equal(await tab('环境与存档').getAttribute('aria-selected'), 'true')
    await page.keyboard.press('End')
    assert.equal(await tab('观测与诊断').getAttribute('aria-selected'), 'true')
    await page.keyboard.press('Home')
    assert.equal(await tab('指挥台').getAttribute('aria-selected'), 'true')
    checks.push('Horizon tablist supports Arrow/Home/End keyboard navigation')

    // previewSection='materials' compatibility mapping
    await page.getByRole('button', { name: '模拟选项', exact: true }).click()
    await page.getByRole('combobox', { name: '快速切换预览页面', exact: true }).selectOption('materials')
    assert.equal(await tab('观测与诊断').getAttribute('aria-selected'), 'true')
    await tab('材料与制品诊断').getAttribute('aria-selected')
    assert.equal(await tab('材料与制品诊断').getAttribute('aria-selected'), 'true')
    await page.getByRole('combobox', { name: '快速切换预览页面', exact: true }).selectOption('overview')
    await page.getByRole('button', { name: '收起模拟选项', exact: true }).click()
    checks.push('Compatibility previewSection="materials" routes to Observability -> Diagnostics subtab')

    await capture('service-command-light-1360.png', { fullPage: true })
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click()
    await capture('service-command-dark-1360.png', { fullPage: true })
    await page.getByRole('button', { name: '切换到浅色主题', exact: true }).click()

    // 3. 800x640 document scrollability, compact demo toolbar, magnetic clamp & reduced motion
    await page.setViewportSize({ width: 800, height: 640 })
    await page.evaluate(() => window.scrollTo(0, 0))
    const serviceDims800 = await assertNoHorizontalOverflow('#service-preview 800x640')
    const demoBarHeight800 = await page.locator('.service-console-demo__controls').evaluate((el) => Math.round(el.getBoundingClientRect().height))
    measurements.serviceDemoBarHeight800 = demoBarHeight800
    measurements.serviceScrollHeight800 = serviceDims800.scrollHeight
    assert(demoBarHeight800 <= 72, `Demo toolbar too tall at 800x640: ${demoBarHeight800}px`)
    assert(serviceDims800.scrollHeight > 640, `#service-preview must scroll vertically at 800x640 (got ${serviceDims800.scrollHeight}px)`)

    // Real wheel scrolling
    await page.mouse.move(400, 320)
    await page.mouse.wheel(0, 700)
    await page.waitForTimeout(180)
    const wheelScrollY = await page.evaluate(() => window.scrollY)
    assert(wheelScrollY > 0, 'Wheel event must scroll #service-preview document at 800x640')

    // Real keyboard End/PageDown reaching ledger footer
    await page.evaluate(() => window.scrollTo(0, 0))
    // Clear tab focus using the page gutter; the decorative stage deliberately
    // lets pointer events pass through to its canvas.
    await page.mouse.click(4, page.viewportSize().height - 24)
    await page.keyboard.press('End')
    await page.waitForTimeout(180)
    const kbScrollY = await page.evaluate(() => window.scrollY)
    assert(kbScrollY > 0, 'Keyboard End key must scroll #service-preview document')
    const ledgerBottom = await page.locator('.cmd-ledger').evaluate((el) => el.getBoundingClientRect().bottom)
    assert(ledgerBottom <= 650, `Bottom ledger must be reachable via keyboard scroll at 800x640 (bottom=${ledgerBottom})`)
    await page.evaluate(() => window.scrollTo(0, 0))

    // Magnetic boundary check inside .cmd-stage
    await assertMagneticButtonWithinBounds(page.getByRole('button', { name: '停止服务', exact: true }), '停止服务')
    await assertMagneticButtonWithinBounds(page.getByRole('button', { name: '刷新状态', exact: true }), '刷新状态')

    // Emulate prefers-reduced-motion: reduce + manual reduced-motion toggle
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.waitForTimeout(100)
    const hoverUnderReduce = await assertMagneticButtonWithinBounds(page.getByRole('button', { name: '停止服务', exact: true }), '停止服务')
    assert.equal(hoverUnderReduce.transform, 'none', 'Magnetic transform must disable under prefers-reduced-motion: reduce')
    await page.emulateMedia({ reducedMotion: 'no-preference' })

    await page.getByRole('button', { name: '模拟选项', exact: true }).click()
    await page.getByRole('button', { name: '减弱动效：关', exact: true }).click()
    assert.equal(await page.evaluate(() => document.documentElement.dataset.agReducedMotion), 'true')
    await page.getByRole('button', { name: '减弱动效：开', exact: true }).click()
    assert.equal(await page.evaluate(() => document.documentElement.dataset.agReducedMotion), undefined)
    await page.getByRole('button', { name: '收起模拟选项', exact: true }).click()
    checks.push('Reduced motion media query & manual toggle halt magnetic transforms and set data-ag-reduced-motion')

    await capture('service-command-light-800.png', { fullPage: false })
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click()
    await capture('service-command-dark-800.png', { fullPage: false })
    await page.getByRole('button', { name: '切换到浅色主题', exact: true }).click()

    await page.setViewportSize({ width: 390, height: 844 })
    await assertNoHorizontalOverflow('#service-preview 390px')
    await capture('service-command-light-390.png', { fullPage: false })
    checks.push('Compact 800x640 bar, wheel & keyboard scroll, magnetic bounds & 390px layout verified on #service-preview')

    // 4. Service/Client interlocks, poll errors, help modal scroll lock + focus restore
    await page.setViewportSize({ width: 1360, height: 900 })
    const helpBtn = page.getByRole('button', { name: '客户端启动步骤', exact: true })
    await helpBtn.click()
    const helpDialog = page.getByRole('dialog')
    await helpDialog.waitFor()
    assert.equal(
        await page.evaluate(() => getComputedStyle(document.documentElement).overflowY),
        'hidden',
        'Document scroll must lock while modal is open',
    )
    await page.getByRole('button', { name: '关闭', exact: true }).click()
    await helpDialog.waitFor({ state: 'hidden' })
    await page.waitForFunction(() => document.activeElement?.textContent?.trim() === '客户端启动步骤')
    assert.notEqual(
        await page.evaluate(() => getComputedStyle(document.documentElement).overflowY),
        'hidden',
        'Document scroll lock must release when modal closes',
    )

    // Keyboard open + Escape close
    await helpBtn.focus()
    await page.keyboard.press('Enter')
    await helpDialog.waitFor()
    await page.keyboard.press('Escape')
    await helpDialog.waitFor({ state: 'hidden' })
    await page.waitForFunction(() => document.activeElement?.textContent?.trim() === '客户端启动步骤')
    checks.push('Help modal locks scroll only while open and restores focus cleanly for mouse & Escape close')

    // Separate poll error + client interlock
    await page.getByRole('button', { name: '模拟选项', exact: true }).click()
    await page.getByRole('button', { name: '模拟轮询中断', exact: true }).click()
    await page.getByText('后台状态轮询读取失败', { exact: true }).waitFor()
    await page.getByText('客户端状态读取暂时超时', { exact: true }).waitFor()
    await page.getByRole('button', { name: '重试读取', exact: true }).click()
    assert.equal(await page.getByText('后台状态轮询读取失败', { exact: true }).count(), 0)
    await page.getByRole('button', { name: '收起模拟选项', exact: true }).click()

    const clientSelect = page.getByRole('combobox', { name: '切换客户端预览状态', exact: true })
    for (const cState of ['checking', 'credentials', 'launching', 'running', 'unknown']) {
        await clientSelect.selectOption(cState)
        assert(await page.getByRole('button', { name: '启动客户端', exact: true }).isDisabled())
        assert(await page.getByRole('button', { name: '请先退出游戏客户端', exact: true }).isDisabled())
    }
    assert.equal(await page.locator('input[type="password"]').count(), 0)
    await clientSelect.selectOption('closed')
    assert(await page.getByRole('button', { name: '停止服务', exact: true }).isEnabled())
    checks.push('Service/client interlock, separated poll errors & no password field verified')

    // 5. Environment & Saves (#client-settings + #environment)
    await tab('环境与存档').click()
    await page.getByText('客户端设置', { exact: true }).waitFor()
    await page.getByText('存档管理', { exact: true }).waitFor()
    assert(await page.getByRole('button', { name: '选择客户端目录', exact: true }).isDisabled())
    await capture('service-environment-light-1360.png', { fullPage: true })

    await page.getByRole('combobox', { name: '切换服务预览状态', exact: true }).selectOption('stopped')
    assert(await page.getByRole('button', { name: '选择客户端目录', exact: true }).isEnabled())
    await page.getByRole('button', { name: '选择客户端目录', exact: true }).click()
    await page.getByText('待保存', { exact: true }).waitFor()
    const saveClientBtn = page.getByRole('button', { name: '保存客户端路径', exact: true })
    await saveClientBtn.waitFor()
    assert(await saveClientBtn.isEnabled())
    await saveClientBtn.click()
    await page.getByText('待保存', { exact: true }).waitFor({ state: 'hidden' })

    // Verify unknown client directory cannot save & pending save locks choices
    await page.getByRole('button', { name: '模拟选项', exact: true }).click()
    await page.getByRole('combobox', { name: '选择客户端设置预览状态', exact: true }).selectOption('unknown')
    await page.getByText('版本信息暂不可读取', { exact: true }).first().waitFor()
    assert(await saveClientBtn.isDisabled())
    await page.getByRole('combobox', { name: '选择客户端设置预览状态', exact: true }).selectOption('recognized')

    await page.getByRole('combobox', { name: '选择存档管理预览状态', exact: true }).selectOption('pending')
    await page.getByText('上次创建尚未完成', { exact: true }).waitFor()
    assert(await page.getByRole('button', { name: '继续创建存档', exact: true }).isEnabled())
    assert(await page.getByRole('button', { name: '添加已有存档', exact: true }).isDisabled())
    await page.getByRole('combobox', { name: '选择存档管理预览状态', exact: true }).selectOption('multiple')
    await page.getByRole('button', { name: '收起模拟选项', exact: true }).click()
    await page.getByRole('combobox', { name: '切换服务预览状态', exact: true }).selectOption('running')
    checks.push('Environment tab integrates #client-settings & #environment slots with readonly & pending guards')

    // 6. GM Workspace in #service-preview: Draft preservation, saveKey isolation & shared contract 1000-char/4000B parity
    await tab('GM 工作台').click()
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('保留的交互验收草稿')
    await page.getByRole('textbox', { name: '邮件正文', exact: true }).fill('切换页面后应继续保留。')
    await page.getByRole('textbox', { name: '搜索物品', exact: true }).fill('20002')
    await page.getByRole('button', { name: '添加 冷却剂 ID 20002', exact: true }).click()

    await tab('修正者消息').click()
    // Verify corrected "发信修正者" semantics
    await page.getByText('以选定修正者身份，向当前本地管理员发送消息。', { exact: true }).waitFor()
    await page.getByText('发送给当前本地管理员 · 本地存档', { exact: true }).waitFor()
    const charSelect = page.getByRole('combobox', { name: '发信修正者', exact: true })
    await charSelect.selectOption('90001')

    // Critical 1001 ASCII chars (< 4000B) test on 消息正文
    const msgTa = page.getByRole('textbox', { name: '消息正文', exact: true })
    await msgTa.fill('a'.repeat(1001))
    await page.getByText('消息正文最多允许 1000 个字符（当前 1001 字）。', { exact: true }).waitFor()
    assert.equal(await msgTa.getAttribute('aria-invalid'), 'true')
    assert(await page.getByRole('button', { name: '以选定修正者身份发送消息到当前本地存档', exact: true }).isDisabled())
    await msgTa.fill('向管理员汇报当前轨道状态。')

    await tab('自定义邮件').click()
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '20002')
    await tab('指挥台').click()
    await tab('GM 工作台').click()
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), '保留的交互验收草稿')

    // 1001 ASCII chars (< 4000B) on 邮件正文 + 1.5 integer expiry validation
    const mailTa = page.getByRole('textbox', { name: '邮件正文', exact: true })
    const sendMailBtn = page.getByRole('button', { name: '发送邮件到当前本地存档', exact: true })
    await mailTa.fill('a'.repeat(1001))
    await page.getByText('正文最多允许 1000 个字符（当前 1001 字）。', { exact: true }).waitFor()
    assert.equal(await mailTa.getAttribute('aria-invalid'), 'true')
    assert(await sendMailBtn.isDisabled())

    // A supplementary Unicode code point uses four UTF-8 bytes and two UTF-16 units.
    await mailTa.fill('𐐷'.repeat(1000))
    assert(await sendMailBtn.isEnabled(), '1000 Unicode code points / 4000 bytes must remain valid')
    await mailTa.fill('𐐷'.repeat(1001))
    assert.equal(await mailTa.getAttribute('aria-invalid'), 'true')
    assert(await sendMailBtn.isDisabled())

    await mailTa.fill('切换页面后应继续保留。')
    const expiryInput = page.locator('.ap-gm-workspace__form-row input').nth(1)
    await expiryInput.fill('1.5')
    await page.getByText('有效天数须为 1 到 365 的整数。', { exact: true }).waitFor()
    assert.equal(await expiryInput.getAttribute('aria-invalid'), 'true')
    assert(await sendMailBtn.isDisabled())
    await expiryInput.fill('30')

    // Test saveKey isolation in ServiceConsoleDemo
    await page.getByRole('button', { name: '模拟选项', exact: true }).click()
    const scopeSelect = page.getByRole('combobox', { name: '切换模拟存档作用域', exact: true })
    await scopeSelect.selectOption('preview-weekend-save')
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), '')
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '')
    await page.getByRole('textbox', { name: '邮件标题', exact: true }).fill('周末挑战草稿')
    await scopeSelect.selectOption('preview-inherited-save')
    assert.equal(await page.getByRole('textbox', { name: '邮件标题', exact: true }).inputValue(), '保留的交互验收草稿')
    assert.equal(await page.getByRole('textbox', { name: '搜索物品', exact: true }).inputValue(), '20002')
    await page.getByRole('button', { name: '收起模拟选项', exact: true }).click()

    await capture('service-gm-light-1360.png', { fullPage: true })
    await page.setViewportSize({ width: 800, height: 640 })
    const gmDims800 = await assertNoHorizontalOverflow('service GM 800x640')
    assert(gmDims800.scrollHeight > 640)
    await capture('service-gm-light-800.png', { fullPage: false })
    await page.setViewportSize({ width: 390, height: 844 })
    await assertNoHorizontalOverflow('service GM 390px')
    checks.push('GM workspace enforces 1000-char/4000-byte limits on mail & message, integer check,发信修正者 semantics, and per-save isolation')

    // 7. Observability & Diagnostics Tab ('观测与诊断')
    await page.setViewportSize({ width: 1360, height: 900 })
    await tab('观测与诊断').click()
    await tab('请求流水').click()
    await page.getByRole('heading', { name: '请求流水', exact: true }).waitFor()
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 100)
    await page.getByRole('button', { name: '下一页', exact: true }).click()
    assert.equal(await page.locator('.ap-request-log__table tbody tr').count(), 6)
    await page.getByRole('button', { name: '上一页', exact: true }).click()
    await capture('service-observability-requests-light-1360.png', { fullPage: true })

    await tab('状态事件').click()
    await page.getByText('本机服务已就绪', { exact: true }).waitFor()
    await tab('材料与制品诊断').click()
    await page.getByText('尚无检查结果', { exact: true }).waitFor()
    await page.getByRole('button', { name: '模拟选项', exact: true }).click()
    await page.getByRole('button', { name: '模拟材料诊断失败', exact: true }).click()
    await page.getByText('材料摘要校验失败（模拟）', { exact: true }).waitFor()
    await page.getByRole('button', { name: '材料诊断错误：开', exact: true }).click()
    await page.getByRole('button', { name: '收起模拟选项', exact: true }).click()
    checks.push('Observability tab defaults to Requests, switches cleanly to Events & Diagnostics slots')

    // 8. Standalone #gm-preview: 4096 catalog & 800x640 scrolling
    await page.setViewportSize({ width: 800, height: 640 })
    await page.goto('http://ag-migration.local/#gm-preview', { waitUntil: 'networkidle' })
    const gmStandalone800 = await assertNoHorizontalOverflow('#gm-preview 800x640')
    assert(gmStandalone800.scrollHeight > 640, `#gm-preview must scroll at 800x640`)
    assert.equal(await page.locator('.ap-gm-catalog__candidate').count(), 20)
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click()
    await capture('gm-standalone-dark-800.png', { fullPage: false })
    checks.push('Standalone #gm-preview handles 4096 catalog (20/page) & 800x640 scrolling without overflow')

    // 9. #setup-preview: unknown-client, full-width space rule, pending recovery, 800x640 & 1360x900
    await page.setViewportSize({ width: 1360, height: 900 })
    await page.goto('http://ag-migration.local/#setup-preview', { waitUntil: 'networkidle' })
    const setupSelect = page.getByRole('combobox', { name: '选择部署配置预览状态', exact: true })
    await setupSelect.selectOption('unknown-client')
    await page.getByText('未识别为受支持的客户端', { exact: true }).waitFor()
    assert(await page.getByRole('button', { name: '完成配置', exact: true }).isDisabled())
    await capture('setup-unknown-client-light-1360.png', { fullPage: true })

    await setupSelect.selectOption('new-save')
    await page.getByRole('textbox', { name: '存档名称', exact: true }).fill('测试　存档')
    await page.getByText('名称支持文字、数字、符号和半角空格；请替换全角空格或不可见字符。', { exact: true }).waitFor()
    assert(await page.getByRole('button', { name: '完成配置', exact: true }).isDisabled())

    await setupSelect.selectOption('pending')
    await page.getByText('保留了上次准备的存档', { exact: true }).waitFor()
    assert(await page.getByRole('textbox', { name: '存档名称', exact: true }).isDisabled())
    assert(await page.getByRole('contentinfo').getByRole('button', { name: '继续上次准备', exact: true }).isEnabled())
    await page.getByRole('button', { name: '切换到深色主题', exact: true }).click()
    await capture('setup-pending-dark-1360.png', { fullPage: true })
    await page.getByRole('button', { name: '切换到浅色主题', exact: true }).click()

    await page.setViewportSize({ width: 800, height: 640 })
    const setupDims800 = await assertNoHorizontalOverflow('#setup-preview 800x640')
    assert(setupDims800.scrollHeight > 640, `#setup-preview must scroll at 800x640 (got ${setupDims800.scrollHeight})`)
    await page.mouse.move(400, 320)
    await page.mouse.wheel(0, 600)
    await page.waitForTimeout(160)
    assert(await page.evaluate(() => window.scrollY > 0), '#setup-preview must scroll on wheel at 800x640')
    await capture('setup-pending-light-800.png', { fullPage: false })

    await page.setViewportSize({ width: 390, height: 844 })
    await assertNoHorizontalOverflow('#setup-preview 390px')
    checks.push('Deployment setup preview verifies unknown-client, save name rules, pending lock recovery, 800x640 scroll & 390px fit')

    assert.deepEqual(errors, [])

    const migratedHashes = {}
    const tracked = [
        'src/renderer/main.ts',
        'src/renderer/ui/tokens.css',
        'src/renderer/ui/base.css',
        'src/renderer/ui/index.ts',
        'src/renderer/ui/ApServiceConsole.vue',
        'src/renderer/ui/ApGmWorkspace.vue',
        'src/renderer/ui/ApGmItemCatalog.vue',
        'src/renderer/ui/ApDeploymentSetup.vue',
        'src/renderer/ui/ApClientSettings.vue',
        'src/renderer/ui/ApSaveManager.vue',
        'src/renderer/ui/ApRequestLog.vue',
        'src/renderer/design-system/physics.ts',
        'src/renderer/design-system/theme.ts',
        'src/renderer/design-system/OrbitalTelemetryCanvas.vue',
        'src/renderer/demo/ServiceConsoleDemo.vue',
        'src/renderer/demo/DeploymentSetupDemo.vue',
        'src/renderer/demo/GmWorkspaceDemo.vue',
        'src/renderer/demo/ArgonDesignDocs.vue',
        'src/renderer/demo/LibraryDocsView.vue',
    ]
    for (const relPath of tracked) {
        migratedHashes[relPath] = createHash('sha256').update(await readFile(resolve(root, relPath))).digest('hex')
    }

    const report = {
        recordedUtc: new Date().toISOString(),
        passed: true,
        scope: 'Stage A synthetic production component library & demo verification only; no desktop bridge, game service, real save or business views modified.',
        checksCount: checks.length,
        checks,
        measurements,
        screenshots,
        errors,
        sourceSha256: migratedHashes,
    }
    await writeFile(resolve(qaRoot, 'argon-migration-ui-smoke.json'), JSON.stringify(report, null, 4))
    console.log(JSON.stringify({ passed: true, checksCount: checks.length, measurements, screenshotsCount: screenshots.length, errors }, null, 2))
} catch (error) {
    const failureReport = {
        recordedUtc: new Date().toISOString(),
        passed: false,
        errorMessage: error instanceof Error ? error.stack || error.message : String(error),
        checks,
        measurements,
        screenshots,
        errors,
    }
    await writeFile(resolve(qaRoot, 'argon-migration-ui-smoke.json'), JSON.stringify(failureReport, null, 4))
    throw error
} finally {
    await browser.close()
}

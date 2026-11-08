# 星枢仪生产组件库与业务接入

## 已验收设计与实施顺序

用户于 2026-11-08 验收 `desktop/prototypes/argon/`。Argon 以 `gemini-4-argon / high` 完成生产组件初稿及四项导航/开放舞台纠正后遇到账户配额限制，用户授权 root 接手剩余迁移。root 完成组件库、真实 demo 复核后，才修改生产业务入口。

## 组件和主题

- `src/renderer/ui/tokens.css`：已验收浅深主题、字体、空间、焦点、动效；旧 `--ap-*` 变量映射至本套语义。
- `src/renderer/design-system/`：离线 BrandMark、OrbitalTelemetryCanvas、主题与减弱动效、受边界约束的磁吸和数值弹簧。
- `src/renderer/ui/Ag*.vue`：按钮、卡片、状态、提示、输入、整数、下拉、路径、进度、页签、焦点托管弹窗和通知。
- 原 `Ap*` 导出、props、事件和默认插槽继续兼容。`ApTabs` 同时透传具名面板与原默认面板，并保留已访问页签。
- `ApServiceConsole` 使用指挥台、环境与存档、GM 工作台、观测与诊断四项导航。原 `materials` 预览值仍可映射到诊断子页；新 `client-settings` 与 `diagnostics` 插槽按职责分开。
- `ApDiagnostics` 为纯展示组件；生产 FoundationView 和合成 DiagnosticsDemo 使用同一实现，诊断进程与游戏服务保持独立。
- `ApGmWorkspace` 保留草稿、筛选、分类和分页；文本字符数/UTF-8 字节数、整数、附件上限与原共享契约一致。

## 真实组件预览

在 `desktop/` 执行 `npm run dev:ui`，或使用当前 `http://127.0.0.1:5175/`：

- `#components`：本套生产 tokens 与组件文档。
- `#service-preview`：生产服务台组合组件，包含环境、存档、GM、请求和只读诊断合成场景。
- `#setup-preview`：生产首配组件的加载、未知目录、准备进度、系统确认和中断恢复。
- `#gm-preview`：生产 GM 组件，包含大目录、分页、草稿及反馈。
- `#/overview`：保留底层 `@lingyzh/ui` 参考文档。

预览只有合成 adapter；生产组件不依赖原型目录或 synthetic engine，不访问实际存档、游戏或凭据。

## 组件关卡与业务迁移

root 已通过15组组件迁移检查、24个实际页尾滚动场景与诊断交互 demo，并复核截图。过程中修复了具名页签插槽未透传、长页面被祖先容器截断、磁吸边界、GM超长文本与预览主题按钮等问题。

随后 ServiceView 接入新插槽和分离错误反馈，保留所有请求、GM revision/operationId、活动存档 KeepAlive、运行锁与主进程语义 API。App 的组件入口改为本套文档；首配增加共享主题控制；FoundationView 复用已验证的诊断组件，原业务函数继续负责调用现有语义接口。

迁移前快照对照确认：四个业务编排文件中43个业务函数正文未变，唯一文本差异是目录错误提示改指向“环境与存档”；50个受保护的后端、preload、shared、依赖和契约测试文件摘要未变。另以自动化行为验收覆盖组件内部的校验与状态保留。

## 验证与既有脚本适配

验证记录位于 `qa/argon-migration-20261108/`，原脚本证据仍保留在 `desktop/qa/interaction-fixes-20261108/`。

- `node scripts/argon-migration-ui-smoke.mjs`：15组设计组件契约与截图。
- `node scripts/service-ui-smoke.mjs`：30项服务/客户端状态、守卫、独立启动、键盘、主题、布局及纯合成提交。
- `node scripts/interaction-ui-smoke.mjs`：原7组交互断言。
- `node scripts/interaction-runtime-smoke.mjs`：原14组真实 Vue 页面异常断言，使用内存 bridge。
- `node scripts/redesign-business-smoke.mjs`：11组 root 独立业务流程，使用真实构建 App 与内存语义 bridge，含停服后配置刷新时的等待提示。
- `node scripts/redesign-layout-smoke.mjs [预览服务URL]`：默认使用5175开发服务，验证24组滚动场景和诊断 demo。

旧侧栏独立滚动、五导航、拓扑中心文字与固定白色主按钮等视觉断言，已改为用户验收的文档滚动/吸顶导航、四导航、实时轨道画布和主题 accent ink；原状态、操作锁、输入、草稿保留与生命周期断言保留。Electron smoke 仅更新 UI 名称、定位与真实主题切换断言，没有扩大 IPC 白名单或削弱生命周期检查。

原生检查捕捉到停服后刷新配置期间短暂显示未配置引导。组件库与 demo 已先改为“正在完成操作…”及处理中提示，再用生产页面延迟元数据回包验证禁用、提示和恢复；没有改变任何运行锁或后端等待过程。

当前原生验收进度与最终结论以 [验收与迁移记录](acceptance-and-migration.md) 为准。

## 应用图标与提交证据

沿用已验收原型 favicon 的 SVG 图案，源文件为 `desktop/src/renderer/public/app-icon.svg`。`npm run icons:build` 使用现有 Playwright 离线渲染512px PNG，并生成16、20、24、32、40、48、64、128、256px共9帧ICO；正常构建直接使用已纳入Git的图标，不要求重新渲染。

Vite将公共图标复制到渲染包；BrowserWindow使用PNG，Windows打包EXE和原生根启动器分别嵌入同一ICO。`npm run smoke:icons` 逐帧比较两个EXE的PE图标资源，并核对ASAR内SVG/PNG/ICO。启动器构建回滚测试同步使用图标并核对摘要。

可随Git保存的精简验收汇总为 [ui-redesign-20261108.json](../refactor/validation/ui-redesign-20261108.json)。原始截图、真实存档备份、运行绑定及本机产物继续保留在忽略目录，未作为源码提交。

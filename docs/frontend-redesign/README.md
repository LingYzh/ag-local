# Argon 前端重设计交接包

此目录包含前端重设计交接资料。2026-11-08 用户已验收 `desktop/prototypes/argon/` 的星枢仪原型，并授权按“生产组件库与 demo → 业务界面接入 → root 业务验收”的顺序迁移。阶段进展与边界见 [验收与迁移记录](acceptance-and-migration.md)。

阅读顺序：

1. [可直接交给 Argon 的任务书](argon-brief.md)
2. [功能与交互契约](interaction-contract.md)
3. [现有修复与验收](../refactor/ui-interaction-fixes-20261108.md)
4. 项目根 `AGENTS.md`、`desktop/README.md`

当前框架为 Vue 3.5 / Electron 44 / TypeScript / `@lingyzh/ui@0.6.4`。主进程与 Python 控制器继续承担运行所有权、配置校验、生命周期和存档持久化；新前端通过现有窄 IPC 访问这些能力。

现有信息架构、装饰、导航和布局仅供理解产品，不是新方案的限制。新方案必须保留功能、安全边界、可恢复状态和可访问性，并遵守先设计 tokens / UI 组件库 / 真实 demo，视觉验收通过后才迁移业务的顺序。

## 启动与对照

在 `D:\ag-local\desktop`：

```powershell
npm run dev:ui
```

浏览器入口默认展示库文档；`#service-preview` 为管理器组件预览，`#setup-preview` 为首次配置，`#gm-preview` 为独立 GM。预览使用合成数据，不启动真实游戏、服务或写存档。首配预览包含未知目录、处理进度、系统确认、失败、继续上次准备等状态。

迁移后默认入口及 `#components` 展示星枢仪生产组件文档；`#/overview` 保留底层库参考。当前可复用组件与已接入业务说明见 [component-migration.md](component-migration.md)。

真实桌面通过仓库根 `MasurcaRegulus.exe` 启动。设计探索不得用真实游戏数据作为可随意重置的 demo，不得将复制真实路径、日志、存档、凭据作为设计交付物。

## 关键实现位置

| 内容 | 位置 |
| --- | --- |
| 主题与 tokens | `desktop/src/renderer/ui/theme.ts`、`tokens.css`、`base.css` |
| 产品组件与 demo | `desktop/src/renderer/ui/`、`demo/` |
| 页面与状态编排 | `App.vue`、`DeploymentSetupView.vue`、`ServiceView.vue`、`useDeploymentSettings.ts`、`FoundationView.vue` |
| 前端语义 API | `desktop/src/renderer/api/` |
| IPC 与状态契约 | `desktop/src/shared/*contracts.ts` |
| 组件验收 | `desktop/scripts/interaction-ui-smoke.mjs` |
| 真实 Vue 页面异常回归 | `desktop/scripts/interaction-runtime-smoke.mjs` |

## 设计阶段应先明确的选择

这些是后续设计阶段的选择，不阻塞本轮修复，也未替用户预先决定：

- 是否保留法式编辑风格、暖纸色与酒红；可以提出新的方向供用户比较。
- 首轮方案采用当前库原语换肤，还是需要引入其他基础库；新增依赖需说明必要性和迁移成本。
- 桌面最小窗口仍为 800×640，390 宽度作为组件预览健壮性检查；是否扩大正式平台范围须另行决定。

交接包没有包含密钥、正式存档正文、账号数据或原始请求 payload。

# REGULUS CHRONOMETRICS · 「星枢仪」设计系统与迁移规划（DESIGN.md）

## 1. 视觉概念与信息架构重构

原版本采用暖米白纸张底色与酒红固定侧栏矩形卡片堆叠；为贯彻 Awwwards 级视觉表现力并同时守护严肃本地运维工具的精准可读性，Argon 建立了一套独立原创的 **Swiss-Cybernetic Precision Observatory（精密天文钟观测台 · 星枢仪）** 语言：

1. **打破“固定侧栏 + 方框卡片”惯性**：
   - 取消固定窄侧栏，改为单列全幅通透顶栏地平线导航（`ag-horizon`），最大化主舞台宽度（在 `800×640` 小桌面窗内也能零挤压排版）。
   - 首屏 **指挥台（`01 // COMMAND STAGE`）** 摒弃包围主状态的矩形外框，直接将 `OrbitalTelemetryCanvas` 透明融于工程微格图纸底面上，主文字状态与控制动作以非对称左锚重排版叠合其上；指针悬停整个主舞台即可引发天体轨道与粒子引力的实时物理偏转。
   - 下方监控账簿采用 **开放式 3 列垂直细线分割排版**，以清晰字重等级与 `tabular-nums` 数据取代繁重卡片边框。
2. **双光学精密配色体系**：
   - **曜石星穹 Dark（Eclipse Observatory）**：深炭曜石 `#080A0E` 基底 + 象牙文字 `#F3EFE6` + 天青物理脉冲 `#4DE2FF` + 朱砂核心动作 `#FF5538`。
   - **钛白星盘 Light（Daylight Chronometer）**：暖工程图纸 `#EFEBE2` 基底 + 深石墨文字 `#111318` + 制图蓝 `#1444C4` + 印泥朱 `#C72C14`。
   - 全部核心语义严格配置 **非颜色独占识别**（`✓ / ● / ▲ / ✕` 几何符号 + 中文文案标签 + ≥ 4.5:1 前后景对比度）。
3. **严格离线字体排印（适配 Windows 本机渲染 + strict `'self'` CSP）**：
   - 三轨并行：`--ag-font-editorial`（`Bodoni MT` / `Noto Serif SC`）确立社论级标题震撼感；`--ag-font-display`（`Bahnschrift` / `Segoe UI Variable Display`）提供冷峻技术标牌感；`--ag-font-mono`（`Cascadia Code`）保证端口号、SHA-256、UUID 与计时器等宽对齐。
4. **物理阻尼动力学与无障碍退化**：
   - 数值计数器、进度填充和微磁按钮使用统一的谐振阻尼方程（`useSpringValue` / `useMagneticOffset`）。
   - 监测操作系统 `prefers-reduced-motion: reduce` 或原型切换开关，一旦激活即切换为静态高对比精密刻度绘制与零延迟跳转。
   - 磁吸位移以按钮静止位置计算，并受显式舞台边界、祖先裁剪区与视口共同约束；贴边按钮只向可用空间内移动，触屏与减弱动效模式不产生磁吸位移。星轨裁剪仅作用于背景层，前景按钮和键盘焦点环保持完整。
5. **页面滚动与浮层边界**：
   - 控制台、首配向导、Tokens 和组件图谱统一使用文档纵向滚动，顶栏吸顶；不以全局 `overflow: hidden` 截断长页面。滚动条预留固定槽位，切页及打开浮层时避免横向跳动。
   - 仅在模态弹窗或模拟面板打开期间锁定背景滚动，浮层内容保留自身滚动，关闭后恢复页面滚动。

---

## 2. 设计 Tokens 规范体系

所有原子标记定义于 [`tokens.css`](src/styles/tokens.css)：

| Token 类别 | 核心变量 | 语义用途与设计标准 |
| --- | --- | --- |
| 表面层级 | `--ag-bg-canvas` / `surface` / `elevated` / `recessed` | 明确 4 层海拔：基底蓝图 -> 表面层 -> 浮层/输入框 -> 内凹路径槽 |
| 信号色彩 | `--ag-accent` / `telemetry` / `success` / `warning` / `danger` | 严格区分“主操作强调”、“物理遥测”、“就绪”、“只读/系统等待”与“阻断级错误” |
| 字体字阶 | `--ag-text-hero` (`clamp(2.45rem, 5vw, 4.35rem)`) ~ `--ag-text-micro` (`0.64rem`) | `h1` 与 Hero 状态具备强烈尺幅对比，正文字号保持可读不萎缩 |
| 空间节律 | `--ag-space-1` (`4px`) ~ `--ag-space-7` (`48px`) | 严格以 `4px` 倍数为步长，避免零碎像素值 |
| 线框圆角 | `--ag-border` / `border-strong` + `--ag-radius-xs..lg` (`2/4/6/10px`) | 锐利精密仪器微圆角 + 1px 细线工程边界 |
| 层级栈序 | `--ag-z-canvas` (`0`) .. `--ag-z-nav` (`50`) .. `--ag-z-toast` (`120`) | 确保吸顶预览卡（`top: 112px`）永不穿透顶栏导航 |
| 焦点与动效 | `--ag-focus-ring` / `--ag-ease-kinetic` / `--ag-duration-*` | 2px 双层高对比蓝环焦点；减弱动效下全部持续时间归 `0ms` |

---

## 3. 可复用 `Ag*` 组件库与现有 `Ap*` 对照映射

| 原型组件（`Ag*`） | 对照原组件（`Ap*`） | 关键设计强化与契约特性 |
| --- | --- | --- |
| [`AgButton.vue`](src/components/ui/AgButton.vue) | `ApButton` | 5 种语义变体、微磁指针吸附（减弱动效自动关闭）、显式 `busy` 与 `disabled` 防连点 |
| [`AgCard.vue`](src/components/ui/AgCard.vue) | `ApCard` | 工程编号标牌、四角微型准星线、半透明表面呼吸感 |
| [`AgBadge.vue`](src/components/ui/AgBadge.vue) | `ApBadge` | `○/◆/◉/✓/▲/✕` 非颜色独占图元 + 可选脉冲呼吸 |
| [`AgNotice.vue`](src/components/ui/AgNotice.vue) | `ApNotice` | 分离的操作报错 / 后台轮询提示 / 锁定恢复横幅容器 |
| [`AgInput.vue`](src/components/ui/AgInput.vue) / `AgTextarea` | `UTextField` / `UTextarea` | 实时字数及 UTF-8 字节计数、显式 `aria-invalid` 与报错区域关联 |
| [`AgNumberInput.vue`](src/components/ui/AgNumberInput.vue) | `UNumberInput` | 严禁静默修改 `1.5` 等小数输入；390px 下保障数字框 `min-width >= 60px` |
| [`AgPathPlate.vue`](src/components/ui/AgPathPlate.vue) | `ApDeploymentSetup` 路径框 | `role="textbox"` + `tabindex="0"` + `overflow-wrap: anywhere` 长路径零溢出可聚焦 |
| [`AgProgressTrack.vue`](src/components/ui/AgProgressTrack.vue) | `ApDeploymentSetup` / `SaveManager` 进度条 | 同时兼容确定百分比、未知 `null` 脉冲扫描条、`confirming` 等待窗状态 |
| [`AgTabs.vue`](src/components/ui/AgTabs.vue) | `ApTabs` | 支持键盘方向键/`Home`/`End` 切换及单面板无重渲染 ID 冲突模式 |
| [`AgModal.vue`](src/components/ui/AgModal.vue) | 自定义帮助浮层 | 内置 Focus Trap、Esc/遮罩关闭、并在关闭后将焦点精确归还触发按钮 |
| [`AgToast.vue`](src/components/ui/AgToast.vue) | — | 底部居中极简通知条，确保不遮挡右侧操作按钮 |
| [`OrbitalTelemetryCanvas.vue`](src/components/visual/OrbitalTelemetryCanvas.vue) | — | 自适应 DPR 的实时天体遥测画布（含无边框主舞台与组件卡片两种模式） |

---

## 4. 全量交互契约映射矩阵

1. **首次配置与恢复（[`DeploymentSetupView.vue`](src/views/DeploymentSetupView.vue)）**：
   - 启动配置检查失败不误判为空白首配，提供「重试配置检查」入口；
   - 未识别客户端目录阻断进入下一步及提交按钮；
   - 「新存档」模式输入失败或含全角空格（如 `测试　存档`）保留在新建模式并给出精确行内错误，不会静默切回继承档；
   - `pendingPreparation` 存在时锁定目录/名称/跳过序章选项，突出「继续上次准备」主动作；
   - 配置完成画面明确提示“本地服务与游戏客户端当前均未自动启动”。
2. **手动控制与分离报错（[`CommandOverviewView.vue`](src/views/CommandOverviewView.vue)）**：
   - 启动服务与启动客户端严格分离为两个独立手动按钮，服务停止受客户端活动态与外部接管锁定（附清晰中文原因）；
   - 服务操作错误（`serviceActionError`）与后台轮询瞬时读错（`servicePollError`）独立展示与清理，轮询恢复不会误清未解决的用户操作报错。
3. **环境、目录与日志隔离（[`EnvironmentSavesView.vue`](src/views/EnvironmentSavesView.vue)）**：
   - 待保存目录（`clientPendingDirectory`）与正式已保存目录分离，切换/新建存档绝不顺手提交待保存路径；
   - 服务运行时整个配置区受只读锁保护；
   - 存档元数据缺省显示「等级暂不可读取」，「新存档位置」附带只作用于后续新建的提示，「打开本次日志目录」拥有独立 `logsError` 错误域。
4. **GM 工作台语义与分档隔离（[`GmStudioView.vue`](src/views/GmStudioView.vue)）**：
   - **修正者消息统一为「以选定修正者身份，向当前本地管理员发送消息」**，表单使用「发信修正者」，实时预览清晰标明 `FROM · 发信修正者` 与 `TO · 当前本地管理员 · 活动存档`；
   - 全部草稿与目录搜索/分类/页码按 `activeSaveId` 隔离存储并跨越切换及发送保留；
   - 严检整数天/数量（拒绝 `1.5`）与纯空格文本；发送记录摘要列保证宽度可读。
5. **请求观测与独立诊断（[`TelemetryDiagView.vue`](src/views/TelemetryDiagView.vue)）**：
   - 请求流水支持 `#command`/名称检索与失败/慢请求（`>= 1000ms`）筛选并跨导航保留；服务停止后保留排空尾日志并禁用实时跟随；
   - 独立只读诊断进程与游戏服务完全脱钩，制品静态闭环报告显式标记 **「manifest 摘要齐全 ≠ 大厅或业务通过（`businessReady: false`）」**。

---

## 5. 已确认的设计决策（2026-11-08）

用户已明确验收当前原型，并授权迁移业务界面。保留当前画布密度、双主题、两行水平导航和滚动结构；生产组件在保持既有契约的前提下统一迁入本套视觉语言。阶段安排见 [验收与迁移记录](../../../docs/frontend-redesign/acceptance-and-migration.md)。

---

## 6. 视觉验收通过后的阶段二迁移计划

> **状态**：第一阶段原型已验收，现按用户授权进入生产组件库与 demo 完善阶段，root 复核后接入业务逻辑。完整状态以验收与迁移记录为准。

1. **Step 1 — Tokens 与底座迁移**：将 `prototypes/argon/src/styles/tokens.css`（重命名/桥接 `--ag-*`）与 `base.css` 合入 `desktop/src/renderer/ui/tokens.css`，同步更新 `index.html` 安全 CSP，验证现有 Playwright 与 Vitest 基准仍可编译。
2. **Step 2 — `Ag*` 基础原语合流**：将 14 个受控且经过契约验收的 `Ag*` 原语迁入 `desktop/src/renderer/ui/`（保留与原有 `Ap*` Props 兼容适配层或逐一替换 `UTextField`/`UNumberInput`/`ApModal` 调用点）。
3. **Step 3 — 逐页绑定真实 IPC Hooks**：
   - 将 `useSyntheticEngine` 中的状态切换替换为现有 `useDeploymentSettings.ts` 与 `api/*` 的真实 IPC 调用；
   - 逐页迁移 `DeploymentSetupView` -> `ServiceView`（含主舞台与独立客户端启动器）-> `ApSaveManager` / `ApClientSettings` -> `ApGmWorkspace` -> `ApRequestLog` / `FoundationView` 诊断面板；
   - **严格保留现有 `root` 未提交的交互契约修复**，严禁绕过 preload 窄口。
4. **Step 4 — 生产全量回归验证**：运行 `desktop` 现有单测、类型检查、`interaction-ui-smoke.mjs`、`interaction-runtime-smoke.mjs`、真实 Electron 主进程窗口联调及无障碍全键盘复核，通过后清理原型目录或归档。

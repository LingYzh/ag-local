# MASURCA REGULUS · 星枢仪前端设计原型（Argon / Stage 1）

> 本目录为完全隔离的 **Argon 前端设计 Tokens、可复用 Vue UI 组件库与可交互原型**（代号 **星枢仪 / Chronometric Observatory**），完全运行在合成状态机之上，**不访问 `window.apDesktop`**，不读写正式配置、存档或游戏进程。

## 快速启动与构建命令

以下命令均在 `D:\ag-local\desktop` 工作目录执行，完全复用现有 `desktop/node_modules`，不修改 `package.json` 或生产 `vite.config.ts`：

```powershell
Set-Location 'D:\ag-local\desktop'

# 1. 启动原型交互开发服务器（http://127.0.0.1:5174）
node node_modules/vite/bin/vite.js --config prototypes/argon/vite.config.mjs --host 127.0.0.1 --port 5174

# 2. 生产构建验证（产物输出至 prototypes/argon/dist/）
node node_modules/vite/bin/vite.js build --config prototypes/argon/vite.config.mjs

# 3. 执行 Playwright Headless Chrome 契约与响应式截图验收（输出至 ..\qa\argon-design-20261108\）
node prototypes/argon/scripts/verify-argon.mjs

# 4. 开发服务器运行时，验证真实滚轮、键盘滚动、磁吸边界与浮层滚动恢复
node prototypes/argon/scripts/verify-layout.mjs
```

## 快捷预览 URL 参数

打开原型页面时可直接附带查询参数快速直达目标状态或主题，也可点击右上角 **「模拟面板」** 在界面内随时切换：

- `?theme=dark` / `?theme=light`：切换 **曜石星穹（Dark）** 与 **钛白星盘（Light）** 光学主题。
- `?mode=console` / `?mode=setup` / `?mode=design-system`：直达主控制台、首次配置向导、设计 Tokens 与组件图谱页。
- `?section=overview` / `environment` / `gm` / `telemetry`：直达控制台对应工作区。
- `?motion=reduced`：强制启用减弱动效模式（同系统 `prefers-reduced-motion: reduce`）。
- `?scenario=...`：加载边界测试预设（如 `console-poll-isolation`、`console-env-pending-dir`、`setup-pending-resume`、`console-diag-incomplete` 等）。

## 目录结构说明

```text
prototypes/argon/
├── index.html                          # 严格离线安全 CSP + 内联 SVG 图标
├── vite.config.mjs                     # 隔离 Vite 构建与开发服务器配置（port 5174）
├── dist/                               # 原型隔离构建产物
├── README.md                           # 本说明文档
├── DESIGN.md                           # 视觉语言、Tokens、组件映射、验收清单与迁移计划
├── scripts/
│   └── verify-argon.mjs                # Playwright 自动化交互、适配与截图验收脚本
└── src/
    ├── main.js                         # 入口挂载
    ├── App.vue                         # 开放式顶栏 Horizon 导航与多模式外壳
    ├── styles/
    │   ├── tokens.css                  # Light/Dark 语义色、三轨字体、4px 空间、z-index、物理动效 Tokens
    │   └── base.css                    # 重置、微格纸纹理、无障碍辅助、tabular-nums
    ├── contracts/
    │   └── validation.js               # 只读复用 shared/* 契约常量与字段校验规则
    ├── composables/
    │   ├── useTheme.js                 # Light/Dark 光学切换与 prefers-reduced-motion 状态同步
    │   ├── usePhysics.js               # 阻尼弹簧数值跟随与指针微磁效应
    │   └── useSyntheticEngine.js       # 全合成交互状态机（按存档/实例严格隔离）
    ├── components/
    │   ├── ui/                         # 14 个可复用 Ag* 基础原语组件及 barrel index.js
    │   └── visual/                     # BrandMark.vue、无边框天体拓扑 OrbitalTelemetryCanvas.vue
    └── views/
        ├── CommandOverviewView.vue     # 01 指挥台（非对称全幅动态舞台 + 发散式细线遥测账簿）
        ├── EnvironmentSavesView.vue    # 02 环境与存档（待保存/已保存分离 + 存档管理 + 日志打开）
        ├── GmStudioView.vue            # 03 GM 工作台（分档隔离邮件、以选定修正者身份发信、目录与历史）
        ├── TelemetryDiagView.vue       # 04 观测与诊断（事件流、请求流水、独立只读诊断）
        ├── DeploymentSetupView.vue     # 首次配置向导（探测重查、客户端核验、中断锁定续传、完成不自动开服）
        ├── DesignSystemView.vue        # Tokens 标本与交互原语图库页
        └── LabDrawer.vue               # 右侧滑出仅合成模拟实验台（隔离所有测试/演示说明）
```

## 已验证与未验证边界声明

- **页面边界回归**：43 个页面/主题/尺寸及减弱动效组合实际滚轮到达页尾并返回页首；24 个按钮角落悬停验证磁吸边界；另含键盘滚动、弹窗焦点归还和模拟面板独立滚动。结果见 [`layout-regression-results.json`](../../../qa/argon-design-20261108/layout-regression-results.json)。
- **已验证（合成态 + Headless Chrome 实时交互与构建）**：Vite 隔离构建、1360×900 / 800×640 / 390×844 浅深主题零横向溢出、键盘导航与弹窗 Esc 焦点归还、操作错与轮询错分离、待保存客户端路径与切档隔离、GM 整数字段（拒绝 `1.5`）/ 空白校验 / 发信修正者语义 / 分档隔离、请求流水与排空尾日志跟随停止、首配探测失败重查与中断锁定续传、独立诊断 `businessReady: false` 不变量。
- **未验证（阶段一明确边界）**：未连接 Electron preload `window.apDesktop`、原生系统文件选择对话框、Windows 系统凭据交互框、真实存档文件迁移以及实际游戏启停进程链路；待用户明确验收通过后在阶段二迁移实施。

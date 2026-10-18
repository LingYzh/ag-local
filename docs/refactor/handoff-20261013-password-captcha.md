# H04—H06 暂停交接：密码登录与验证码契约

日期：2026-10-13（UTC+8）。用户要求留下 handoff 后结束工作。本次仅收尾记录，不继续实现、不启动客户端、不提交推送。

## 恢复入口与任务边界

- 工作仓库为 `D:\ag-local`，默认终端目录仍可能是 `D:\Alpha-Persei-Cluster`，每次显式指定路径。原项目仅供只读参考。
- 目标仍为完成 H06：本地 10039 被接受并收到 10042；本地 10043 被接受并收到 10200。尚无这两项真实接受证据，G0/G1、大厅未通过。
- 继续采用隔离 Python 服务，由新壳管理；冻结桌面扩展。依照计划阶段准入，仅校验本阶段实际工具、处理器及数据，后续阶段禁用，不放占位制品。
- 仓库存在大量本轮未提交代码及文档，保留现状。旧 P0 的提交推送授权不自动扩展到本轮。
- 用户默认完成观察后关闭客户端。需要保持运行时，必须在下一次试跑前明确说明。

## 最新官方密码登录证据

用户正常使用新注册账号登录，并额外完成实名制认证：

- 私有运行目录：`C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\f2957d23-7463-46c4-b14b-8813f057c62a`
- 抓包：`C:\Users\AnnaC\Documents\password-login.pcapng`
- Player.log：233542 字节，5120 个物理 LF 行，SHA-256 `d27fe4558d53426ced6e0fe6c5beba218f289535e7606afa684fea9bc7a92e35`。
- PCAP：18619712 字节，SHA-256 `753d38f7891a120688f7d85c1af43aeba8e21bc8c58b3f275f4bd6f458f40df7`。

root 已直接检查日志的字段结构：captcha/init 成功，密码登录响应 errorCode 字符串 `0`；随后有实名认证流程。Mix SDK 响应为字符串错误码 `52015`，没有成功 data，未见网关登录证据。不能把用户所说“正常登录完成”扩大为 Mix、网关或 H06 已通过，也不能未经依据解释 52015 的具体含义。

物理行号使用 `raw.decode(...).split('\n')`，不要使用会拆分额外控制字符的 splitlines：

| 位置 | 证据 |
| --- | --- |
| 3915 / 3945 | captcha/init 请求 / 成功响应 |
| 3951、3957 | webstatic 验证码页面 URL、原生回调日志 |
| 3963 | JS 成功结果对象：三个 geetest 字段 |
| 4025 / 4047 | 密码请求 / 成功响应 |
| 4205 | 实名流程中的第二次 captcha 响应 |
| 4253 / 4277 | 实名提交 / 响应（敏感内容只留原目录） |
| 4421 / 4434 | Mix 请求 / 52015 响应 |
| 4764 | NotifyEXEExit 日志；不等同于已核验进程退出码 |

captcha/init 成功结构：`errorCode: "0"`，`data.providerType: "geetest_v3"`，`data.success: true`；`clientInitParam` 含 `success: true`、字符串 captchaId/challenge/geetestUserId（各 32 字符）、`newFailback: true`、`offline: false`。不复制任何官方不透明值到实验响应。

原生成功回调对象只有已观察到的 `geetest_challenge`（34 字符）、`geetest_validate`（32）、`geetest_seccode`（39）。实际密码 HTTP 请求体仍需本地观察，不能从方法签名臆造完整字段。

私有分析脚本/结果在 `D:\ag-local\qa\h05`：

- `inspect_official_password_01.py` / `official-password-01-inspection.json`
- `inspect_captcha_password_details_01.py` / `captcha-password-details-01.json`
- `inspect_native_captcha_callback_shapes.py`、`inspect_mix_error_keywords.py`
- `check_password_pcap_root.py` / `password-capture-metadata-root-01.json`

root 独立扫描 PCAP：12955 包，完整、错误 0、截断 0，3 个接口，12893 条 443 TCP 包，无解密密钥块，未恢复 HTTPS 正文。时间范围 2026-10-12 22:33:38—22:35:23（UTC+8）。不要把子代理未复现的 SNI/流细节写成 root 验证事实。

官方手机号、密码、token、姓名、证件号码及验证码值只留受限本地材料。尚需完成脱敏公开报告、采样 ACL/源码绑定及采样后客户端关键文件哈希复核；不能标记这些工作已完成。新账号实名流程不是所有本地登录都必须重复的依据。

## 网页契约与本地测试页

已匿名读取公开静态页 `https://webstatic.ys4fun.com/gameweb/prod/geetest.html`，2863 字节，SHA-256 `e8e651e0fa5ee190d50f489e3267f889dfc0c7d32dd942def28b84922d226ca5`。私有文件已移到 `D:\ag-local\qa\h05\captcha-web-current-20261012-a`；原项目误放的临时资料已移走，未改原项目源码。

静态页使用 captchaId/challenge/success 查询参数，onSuccess 调用 `unityPostMessage(captchaObj.getValidate())`，onClose 调用无参 `unityPostMessageClose()`；与当前客户端日志相互印证。官方文档参考：<https://docs.geetest.com/captcha/apirefer/api/web>。不需要加载外部 GeeTest 脚本来实现本地合成回调测试。

已新增但尚未接入服务：

- `v5_server/business/assets/local-captcha.html`，SHA-256 `65ea16833570cec2e6a9b687ef078804aa496447ad3e5dca6354cc8f5fc1d0fa`。
- `tests/lab/test_local_captcha_page.py`，SHA-256 `70c47790415695da5862cb64715b76fe644ec9e9dc69ae15c52e8aed87999e1e`。

测试页无外部资源，严格校验查询参数，原生桥存在且用户点击后才单次发送固定本地合成结果；未连接客户端时继续按钮禁用。root 使用固定 Python 跑过 5 项 Node VM 测试，全部通过。测试文件已从子代理误放的 `v5_server/tests/lab` 移到正确位置并修正路径。

**视觉验收未完成**：本地预览服务 TTL 到期，浏览器连接失败，不能写“界面验收通过”。按 UI-first 约定，先完成预览和记录，再接入处理器。

## 暂停时运行状态

- resources-live-e 已按受控生命周期退出，实例 `5ed4319a-2df5-47a8-9637-2d9929d5ab9d`，manifest `f84d50a86f402a63b1eef264f61360605d69bba9a3e2cc8e8da706341c462753`。之前已确认 exit 0、独占绑定成功、stderr 为空。
- 预览 helper `qa/h05/preview_local_captcha.py` 的实例 `e2901def-dad0-4271-8917-85ada7b3d012`（原端口 8246，PTY 59458）已返回 stopped、exit 0。
- 本次收尾只读查询未发现 18183、8246 监听。没有按 PID/进程名强杀任何服务。
- 子代理已完成或停止；暂停时 pending_init 的 sdk_login_rejection_labels 已中断，不继续后台实现。
- 旧 ResourcesObserve 计划仍指向关闭的服务，不能让用户直接重跑旧命令。
- 已批准的实验用户、ACL、防火墙以及 base/open 证书保留；本次不撤销，也不新增系统变更。

## 下次按此顺序继续

1. 阅读本 handoff、计划 §5.5/§8.2/§9，核对工作树。固定解释器为 `D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe`（3.14.6）；分析/测试用 `-I -B`，业务遵循原 bootstrap 的环境校验。
2. 完成新官方样本的脱敏报告、ACL/源码和采样后关键文件复核；更新 h05-official-captcha-sampling、入口契约及进度文档。已有资料充分，不要重复要求用户重新采相同登录。
3. 重开有身份和 shutdown 协议的短期本地 HTML 预览，使用已支持的浏览器工具完成视觉验收，结束后确认退出。此前工具连接失败不是页面验收失败，也不是验收通过。
4. root 明确新阶段契约，再实现独立 `tls-captcha-bridge` 阶段。现有 resources.prepare 写死旧 entry/mode/8 类制品，不能伪造旧 manifest 或猴子补丁绕过。需明确重构共用校验还是建立新入口，并在监听前验证实际入口、依赖模块、运行环境及本阶段全部制品哈希。
5. 拟定实验仅返回本地生成的 captcha/init 和自包含 webstatic 页面，停在实际密码 API 请求并做有界字段/类型观察，仍拒绝身份成功。暂不开放 Mix、网关、认证或大厅；不复用真实账号/验证码/实名材料，不向官方转发。
6. 此方案需要 webstatic.ys4fun.com 的新叶证书；**尚未生成、尚未批准、尚未导入**。先完成脚本、准确指纹、单域名 SAN、30 天有效期、AGLocalLab CurrentUser\\Root 范围、预览测试和精确撤销文档，再按 §9 单独询问用户。已有 base/open 批准不覆盖新域名。
7. 接入完成后跑对应测试和实际源码绑定报告，再准备新的受控试跑命令。旧的 121 项、37 项记录仅覆盖旧阶段；新的 HTML 5 项不能代替整体集成验收。
8. 后续 SDK 身份桥接还需解决 h06_service 当前 `ag-local-` 前缀要求与当前 SDK 数字 id → Lua tostring 的冲突，以本地身份来源/绑定校验设计解决，不能接受任意账号或冒用官方 token。

当前仅到验证码契约补证和本地测试页准备。H05、H06 都不标完成；本次暂停不产生提交或推送。

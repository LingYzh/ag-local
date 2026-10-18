# 本地验证码桥接实验

2026-10-14 当前状态：[观察11](validation/h04-h06/client-observation-11.json)确认 captcha/init 返回 HTTP 200，但用户截图显示浏览器 ERR_UNKNOWN，本地服务未观察到 web 或账号登录请求。live-b 已通过自身控制协议关闭并核验端口释放。用户已选择优先 [单个本地身份的登录态初始化与自动恢复](h05-local-token-bootstrap.md)，本页验证码浏览器修复暂时后置；下方运行步骤保留历史，不能复用已结束的 live-b 计划启动客户端。

2026-10-14：当前官方样本已提供 captcha/init 成功结构、webstatic 页面路径及 native callback 三个字段。实验目标是让隔离客户端使用本地合成验证码回调，触发实际密码请求并记录有界字段结构。此阶段不返回身份登录成功，不开放 Mix、网关、认证或大厅。

## UI 验收

测试页 `v5_server/business/assets/local-captcha.html` 使用自身 CSS tokens、无外部资源。root 在 in-app browser 打开短期 loopback 预览，检查了标题、说明、按钮、状态文字、居中布局；1280×720 下无截断，未连接客户端时继续禁用。截图：[预览](validation/h04-h06/local-captcha-preview-20261014.png)。HTML SHA-256 为 `65ea16833570cec2e6a9b687ef078804aa496447ad3e5dca6354cc8f5fc1d0fa`。原生桥行为由 5 项合成测试覆盖，真实嵌入浏览器显示及回调仍待客户端试跑。

预览实例 `5e5a4f78-3dcb-422a-9bb7-5214983d0994` 已经 status → shutdown → stopped → exit 0 收尾。预览不设置客户端证书或账号状态。

## 阶段设计

新入口及 mode 独立声明为 `h05_tls_captcha_bridge` / `tls-captcha-bridge`。复用资源阶段的有界连接、固定 321 索引和生命周期，通过显式共用校验与扩展接口接入；不伪造旧资源阶段的 entry、mode 或制品角色。

在启动校验之前加入本阶段全部实际制品：既有 base/open 身份、响应和资源索引，新增 webstatic TLS 身份、合成 captcha/init 响应及本地 HTML。入口、全部依赖模块、解释器和安装环境仍由 phase_runtime 在导入业务、监听之前校验。

仅固定三个 CONNECT 域名；HTTPS 名称、SNI、Host 和处理器角色一致。captcha/init 仅接受已观察到的四字段 POST/form 格式；页面仅接受固定 geetest.html 路径、绑定本地生成 captchaId/challenge 的查询。其他密码请求仅提取白名单字段名与类型、未知字段数量，所有值丢弃并拒绝成功。原始官方验证码、token、账号及实名内容不作为运行制品。

## 当前限制与信任变更

2026-10-14 用户已批准 webstatic.ys4fun.com 的单域名新证书仅导入 AGLocalLab CurrentUser\\Root；[信任方案与执行步骤](h05-captcha-trust-experiment.md)绑定具体指纹和撤销方式，Apply 尚待用户在本机控制台执行。此批准不扩展到其他域名、用户或全机信任。本阶段的服务就绪及合成测试不能代替客户端接受证据。

## 实际制品验证

[三域名 TLS 自测](validation/h04-h06/captcha-bridge-selftest-01.json) 通过实际 phase_runtime 入口完成 3910 项运行时文件、10 个模块、12 类制品的启动校验，然后测试 base/update、完整及 Range 索引、合成 captcha、绑定查询的测试页、未知查询拒绝和密码请求 400。密码及不透明参数未写入服务事件；受控身份 status/shutdown/stopped、exit 0、独占端口再绑定通过，stderr 为空。

[六项负向准入](validation/h04-h06/captcha-bridge-admission-negative-01.json) 仅修改私有副本：入口、依赖、HTML、合成响应、web 私钥和配置内容被替换时，实际 bootstrap 均在业务导入/监听前返回 FILE_HASH_MISMATCH，没有 ready。源文件未被修改。报告绑定 manifest 与实际源码，原始私钥及替换副本继续只留受限 QA 目录。

上述测试未启动游戏、未安装证书；真实原生嵌入页面和接受行为尚待验证。

最终 [Python 回归记录](validation/h04-h06/captcha-bridge-regression-20261014.json)：network 102、lab 31、controlled_service 25，共 158 项，157 通过、1 跳过、0 失败/错误，sources_unchanged=true。跳过项是既有 directory symlink 逃逸测试，本机创建目录符号链接失败；不影响实际入口/依赖/制品哈希负向阻断的六项独立验证。TLS 截断用例仅接受 CPython 的固定 EOF 提示，其余 stderr、循环异常和遗留任务会使测试失败；真实制品正常启停自测 stderr 为 0。

Windows 5.1/7 各自的 [57 项启动计划/健康状态校验](validation/h04-h06/captcha-launcher-validation-01.json)通过。新启动脚本固定 26 字段计划及 11 字段健康身份，在实际测试用户下验证三张证书后才创建副本进程；本次仅执行纯校验测试，不输入凭据或启动游戏。生成真实客户端计划的 `tools/lab/build_captcha_client_plan.py` 要求真实且已应用的信任归属及运行中实例，不创建占位 ownership。

## 当前真实试跑准备

用户已应用 webstatic 证书，[导入归属核验](validation/h04-h06/captcha-trust-applied-01.json)通过。新 live-a 实例 `6ba75fc1-f78f-4932-bb6f-cee1e2faa0de`，manifest `5ee6e4d70a1b35dc432491eb90889167deac0b4d1d316bba352b0d0ccd011b8a`，端口 18183、TTL 1800 秒。私有目录 `qa/h05/tls-captcha-20261014-a/captcha-live-a`，控制会话 53956。root 已经 ready/status 及实际健康检查验证归属；关闭只能通过该已验证控制链执行，不按 PID 或进程名终止。

真实 26 字段计划已写入实验 data 的 `sdk-captcha-probe.json`。PowerShell 5.1/7 对这份实际计划的健康身份、前次记录、信任工具/归属文件、五项原始/副本受保护输入、公钥证书/HTML 和防火墙规则只读检查通过。[实际准备报告](validation/h04-h06/captcha-live-preparation-01.json)。这些检查不启动客户端、不输入密码，也没有冒充测试用户做证书存储 Verify；后者由用户运行的 launcher 子进程在创建客户端之前执行。

在 live-a 仍有效时运行：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-client-captcha-observation.ps1' -Mode CaptchaObserve
```

输入实验 Windows 用户密码。SDK 选择密码登录，实验手机号 `13800000000`、实验密码 `AGLocalProbe2026`；点击登录一次。如果出现“本地验证（实验）”窗口，点击“继续”一次，等待约 15 秒后正常关闭客户端。若未出现该窗口，等待约 30 秒后关闭并记录现象。语音更新失败仍按先前方式取消。此轮需要知道是否出现测试页、点击后是否进入密码请求，而不以登录成功为目标；返回 Run directory 和观察结果即可，无须保持客户端运行。

如果 TTL 已到期，先核验已关闭的实例并保存旧计划，再生成新的受控实例/计划。不得直接反复执行旧命令或删除旧运行记录来绕过校验。

## 观察10：四字段请求被错误的跨接口约束拒绝

用户运行 `63c6337d-ec4e-4a77-9b5c-e928f3921773`，尝试实验密码登录，未见测试页并已关闭客户端。[源码绑定报告](validation/h04-h06/client-observation-10.json)：版本/索引及差异验证仍完成，物理 LF 3890 出现 captcha/init 请求，3920 为 SDK 400；没有 webstatic 页面或密码 API 请求。实际服务看到 POST/form 118 字节，appId/timestamp/nonce/signature 四字符串、未知字段 0，但将它判为 invalid。

首版处理器误把 Mix 版本 GET 的 appId 固定值、13 位 timestamp、nonce 和 signature 格式作为 native captcha POST 的准入条件。这些字段值条件没有该接口的证据。旧日志只保留类型，无法回溯哪个值条件失败，因此不把具体字段或秒/毫秒差异写成已定位事实。

修正方向为本阶段专用的有界 opaque-form 契约：固定 POST/Host/path/Content-Type/完整头校验，四个字段唯一且齐全，无未知字段；值为非空、非纯空白字符串，每项最长 128 字符，无 ASCII 控制字符或 DEL，整体仍限 8192 字节。该边界是实验资源限制，不冒充对官方签名或身份的校验。生成的本地验证码响应仍只用于回调实验，所有身份/网关/大厅成功标志保持 false。

新增诊断只记录四项已知字段的长度、字符类型和旧条件匹配布尔值；不记录值、值哈希或未知名称，也不对密码请求增加长度信息。扩展响应事件显式注明 HTTP 状态，以免把“发送了响应”误读为发送了成功响应。

live-a 已核验 status/shutdown/stopped、exit 0、端口释放、stderr 0，控制会话 53956 已关闭。它的旧计划仍在 data 中，已失效；修正验收完成后，先保全旧计划再创建新实例。既有三张证书无需重导入或再次请求授权。

修正已完成：[实际制品自测02](validation/h04-h06/captcha-bridge-selftest-02.json)覆盖不符合全部旧条件的合成四字段请求得到本地响应、显式 HTTP 状态、值不落日志与密码 400；[负向准入02](validation/h04-h06/captcha-bridge-admission-negative-02.json)六项通过；[回归](validation/h04-h06/captcha-opaque-regression-20261014.json)共 161 项，160 通过、1 目录符号链接权限跳过、0 失败/错误，sources_unchanged=true。合成请求是测试变体，不冒充已恢复实际 native 字段值。

旧计划 SHA `0e9a4848a2a34ef41611574bf72a7e802b3d461a8b2f4d2bbe638b7e9c68b93e` 已核验闭环后移入 live-a 私有目录的 `client-plan-preserved.json`，保留原字节。新 live-b 实例 `e106c621-98a9-4cfd-ad3c-bff9f3baec89`、manifest `5a3e18f93fa9d276190019bac0a106ded3667f9bc98b6ea052c78bef125e3d00`、控制会话 49008、端口 18183、TTL 1800 秒，已启动并写入新 26 字段计划。客户端尚未运行新版；同一 CaptchaObserve 命令读取已更新的计划。后续以 [实际准备02](validation/h04-h06/captcha-live-preparation-02.json) 为准，旧准备01及首版 selftest 都只代表历史源码。

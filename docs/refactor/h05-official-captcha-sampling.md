# H05 正常官方密码登录的验证码补证

日期：2026-10-14（UTC+8；样本采集于 2026-10-12）。用户已明确授权正常官方密码登录采样；该样本现已完成来源核验和脱敏整理。没有新增系统信任、路由或实验用户配置，也没有转发实验签名。

## 缺口与已核验事实

第九次隔离 run 已取得固定captcha/init请求形状：POST、form、118字节，只有appId/timestamp/nonce/signature四个字符串字段，未知字段0；没有账号、手机号、密码或设备字段。请求shape与同connection的固定400拒绝已直接关联。[观察09](validation/h04-h06/client-observation-09.json)

用户报告登录点击后面板disabled，日志进入LoginByPwd和GetCaptchaInitData，SDK报400，之后没有账号密码登录。现有材料支持它停在验证码初始化等待链，不证明原生UI为什么没有恢复点击。语音取消后当前索引/差异处理继续接受；本地SDK身份、10039/10043仍未通过。

根代理只做一次不复用客户端参数、不带签名或身份的公开POST，HTTP200但errorCode字符串50013，无成功data；[匿名查询](validation/h04-h06/public-captcha-unsigned-01.json)。此前正常官方样本走Token恢复，没有captcha；旧Geetest离线返回没有当前结构证明。2026-10-12 的正常密码样本补上了密码接口响应和原生验证码后续结构，完整的白名单脱敏证据见[官方密码验证码报告](validation/h04-h06/official-password-captcha-01.json)。该证据仍不代表 Mix、网关或隔离实验通过。

## 2026-10-12 样本结果与来源核验

用户报告在原官方客户端以新注册账号完成正常密码登录，并额外完成实名验证。日志显示 captcha/init 成功，`providerType` 为 `geetest_v3`；密码接口响应的字符串 `errorCode` 为 `0`。原生回调仅确认字段名、类型和长度，不导出任何验证码值。密码请求正文没有写入公开报告。

日志随后记录了第二次 captcha/init、实名提交和 Mix 请求。Mix 响应的字符串错误码为 `52015`，没有成功 `data`；本报告不解释该错误码。日志没有 `GateWayLogin` 标记。`NotifyEXEExit` 只是一条日志记录，没有核验进程退出码。因此，用户报告的正常登录完成不能扩展为 Mix、网关或 H05/H06 通过；额外实名步骤也不能推出所有账号都必须实名。

采样目录 `capture.json` 的来源哈希与当前采样脚本一致。记录中的五项受保护输入哈希与脚本清单、采样后只读核验的原安装文件和隔离副本全部一致。私有目录关闭 ACL 继承，仅有当前用户、SYSTEM 和 Administrators 三项完全控制 ACE；`capture.json` 与 `Player.log` 继承相同访问范围。检查结果只导出规范化类别和布尔状态，不导出 SID。

抓包重新扫描结果与既有 root 摘要一致：12,955 个包记录，完整扫描，0 错误、0 截断；12,893 条 TCP/443 包、0 条明文 HTTP 前缀、0 个解密密钥块。HTTPS 正文未恢复，抓包未用于证明请求正文结构。报告保留日志、抓包、采样脚本和五项输入的 SHA-256，未包含正式账号值、密码、验证码值、实名资料、SID、进程 ID或本机路径。

## 采样前准备与边界

以本机正常用户运行原客户端，由用户通过原生“用户/切换账号”入口退出登录，再选择SDK“密码登录”正常登录一次。若客户端当前保存Token，只启动或自动恢复不会触发这条密码验证码链，因此需要这次原生账号切换；不删除Token文件、注册表或手工改账号缓存。正常SDK登出/登录会更新正常会话，是用户本次明确授权的操作，正式状态不复制进AGLocalLab。

采样入口复用`tools/lab/start-official-sdk-sample.ps1`，新增`-Purpose password-captcha`。默认startup用途继续保留此前无手动账号的行为；新增用途仅改变采样目的记录及操作提示，脚本仍不输入账号、点击UI、自动退出或终止进程。原始旧采样脚本快照留在本机qa/h05，已提交/历史报告的旧源码hash保留，不改写为新版本。

启动前核验本机正常用户身份及Known Folder、无进程代理环境、原客户端未运行、五项关键输入；只增加-logFile参数。新日志目录关闭ACL继承，只有当前用户、SYSTEM和Administrators完全控制。正式登录信息可能出现在Player.log中，原始日志留本机私有目录，只向代理提供Run directory；公开证据只输出字段形状、hash和白名单状态。

新增用途的PS5.1和7.6.5 Preview/Capture-PrepareOnly均通过：实际建立两个受限空目录、核对五项输入，不启动客户端或执行账号操作；[准备证据](validation/h04-h06/official-captcha-sampling-preparation.json)。26项lab回归通过、零失败/错误/跳过，前后源码一致；[回归](validation/h04-h06/official-captcha-sampling-lab-tests-26.json)。这些准备记录只证明采样入口和回归检查完成；实际用户采样结果见上方报告。

## 本次采样操作记录（已完成）

1. 用户在正常用户终端运行下方命令；该命令只准备私有日志目录并启动原官方客户端，不输入账号、不点击UI、不自动登出或终止进程。
2. 客户端自动恢复已有Token时，用户通过原生账号切换入口进入SDK面板，再选择密码登录并使用自己的正常账号。用户完成验证码和登录，并报告随后完成了新账号实名验证。
3. 用户没有在原官方客户端使用实验账号或实验密码。正式登录和实名数据只留在受限本地材料中。
4. 可选抓包在本次样本中保存为 `password-login.pcapng`；其扫描限制和结果见上方脱敏报告。

采样命令（本次已执行；无需为复现文档而重复登录）：

   ```powershell
   & 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose password-captcha
   ```

## 脱敏报告复核与复现

私有采样目录的ACL由`tools/evidence/check_official_sample_acl.ps1`只读检查。它要求绝对`RunDirectory`和`Output`路径，核验目录及`capture.json`、`Player.log`的受限访问规则，不修改ACL；输出仅含规范化主体类别、ACE数量、布尔结果及检查器源码哈希，不包含SID或路径。

`tools/evidence/extract_official_password_sample.py`从仓库根目录定位采样入口和检查器，要求七个路径参数均为绝对路径。它核对`capture.json`绑定的采样脚本源码哈希、五项受保护输入与采集清单/原安装/隔离副本的哈希、ACL检查器源码哈希，并重新扫描PCAP与既有root摘要比对，再写入白名单脱敏报告。在仓库根目录打开PowerShell后，可按本机布局替换下方占位路径；输出目标保持在仓库的验证目录：

```powershell
$repo = (Resolve-Path '.').Path
$run = '<absolute-private-run-directory>'
$pcap = '<absolute-private-password-login.pcapng>'
$original = '<absolute-protected-original-client-directory>'
$clone = '<absolute-protected-isolated-clone-directory>'
$aclResult = '<absolute-private-sanitized-acl-result.json>'
$previousPcapSummary = '<absolute-private-prior-pcap-summary.json>'
$output = Join-Path $repo 'docs\refactor\validation\h04-h06\official-password-captcha-01.json'
$python = '<absolute-path-to-pinned-python-3.14.6.exe>'

& "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -EP Bypass -File (Join-Path $repo 'tools\evidence\check_official_sample_acl.ps1') -RunDirectory $run -Output $aclResult
& $python -I -B (Join-Path $repo 'tools\evidence\extract_official_password_sample.py') --run $run --pcap $pcap --original $original --clone $clone --acl-result $aclResult --previous-pcap-summary $previousPcapSummary --output $output
```

该提取器专用于本报告对应的2026-10-12固定样本，固定日志和PCAP哈希并使用已复核的物理日志行号；它不会自动适配后续采样。处理其他样本前，需单独复核并更新相应哈希、行号和验证预期。当前结果见[官方密码验证码报告](validation/h04-h06/official-password-captcha-01.json)，其中记录提取器与ACL检查器源码哈希。
## 可选Wireshark条件

主要证据是Player.log。未有TLS会话密钥时，pcapng中的HTTPS正文不可直接恢复；本次不安装证书、不修改TLS校验或注入密钥。抓包用于连接/时序补充。

捕获筛选填：

```text
tcp port 443 or udp port 53 or tcp port 53
```

覆盖通常的HTTPS与DNS，不需要全量网卡抓取，也不采集本任务不需要的明文游戏TCP端口。条件说明参照[Wireshark捕获筛选文档](https://wiki.wireshark.org/CaptureFilters)。

分析时可用如下显示筛选定位SDK的TLS ClientHello：

```text
tls.handshake.extensions_server_name == "open.ys4fun.com"
```

字段参照[Wireshark TLS字段定义](https://www.wireshark.org/docs/dfref/t/tls.html)。该条件只定位握手，不包含该连接全部数据；需要时选择对应TCP流查看`tcp.stream == N`，其中N是实际流编号。保存抓包时保留捕获筛选得到的全部包，不仅导出SNI显示筛选结果。

## 验收结论

[脱敏机器可读报告](validation/h04-h06/official-password-captcha-01.json) 与本机受限原始材料逐项核对。日志 233,542 字节、SHA-256 `d27fe4558d53426ced6e0fe6c5beba218f289535e7606afa684fea9bc7a92e35`，按 `decode(...).split('\n')` 计 5,120 个物理 LF 行；抓包 18,619,712 字节、SHA-256 `753d38f7891a120688f7d85c1af43aeba8e21bc8c58b3f275f4bd6f458f40df7`。报告也记录采样脚本哈希和五项输入哈希，未复制原始私有检查结果。

可确认的接口契约仅限于验证码初始化成功、Geetest v3 字段结构、原生回调字段形状，以及密码接口返回字符串错误码 `0`。Mix 的 `52015` 没有成功数据，且没有网关登录标记。PCAP 未解密 HTTPS 正文，因而不提供密码请求正文结构。此样本只作官方契约参考，不增加隔离客户端通过数，也不标记 H05/H06 完成；后续实现仍需由本地合成响应和明确的身份契约支持。

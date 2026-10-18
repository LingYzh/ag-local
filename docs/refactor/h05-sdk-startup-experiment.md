# H05 最小 SDK 启动试验：当前版本响应

状态：两域名服务已通过离线验证；用户已批准并完成仅向 AGLocalLab 导入新增 C，实际 token、DER、归属及退出码已核验，真实客户端试跑未执行。此阶段不开放游戏端口，不代表 H05 / H06 / 大厅通过。

## 本次只验证哪一步

第三次 BaseObserve 已接受六项基础配置，阻塞于版本查询失败后的原生回调。正常官方采样恢复了当前 307 / 321 响应及其 `info1` / `info2` 映射，因此下一轮只增加 `open.ys4fun.com` 的固定版本 GET，观察客户端是否结束 SDK 初始化、进入登录界面。其他 SDK 请求保持拒绝；缺少成功字段的接口不返回空成功。

每次阶段试验仅要求本阶段实际工具、处理器、响应、证书及资源索引校验；网关、认证、初始化和大厅明确禁用，不要求后续 LoginPlan 或种子，也不得用占位文件绕过。正式账号、令牌、设备数据和官方网关地址不复制到实验 profile 或响应。

## 新证书的具体变更

既有 B 证书只覆盖 `prod-api-activity.ys4fun.com`。新增 C 为独立自签服务器叶证书，SAN **仅 `open.ys4fun.com`**，CA=false，EKU 仅 Server Authentication，RSA 3072 / SHA-256；不能签发其他证书。

- 指纹：`ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6`。
- DER SHA-256：`05d8e56f851b47070f0b6c14f30e78b2843c66f5b9c24951353f8744d6aecdea`。
- UTC 有效期：2026-10-11 18:31:40 至 2026-11-10 18:31:40（30 天）。
- 公共 DER：`D:\ag-local-lab\data\5.3.1-307-321\tls-startup-20261012-c\server-cert.cer`。
- 私钥仅在 `D:\ag-local\qa\h05\tls-startup-20261012-c` 的受限目录，ACL 不继承，只有当前用户、SYSTEM、Administrators。AGLocalLab 不读取私钥。
- 工具：`tools/lab/client-startup-certificate-trust.ps1`，默认 Preview；Apply / Verify / Remove 使用实际 AGLocalLab token，只访问该用户 CurrentUser Root 的固定指纹，写独立归属记录。无全机/AnnaC 信任、hosts、代理或防火墙变更；该工具不启动客户端。

计划 §9 要求确认此前未授权的系统信任变更；已有 B 的批准不包含 C。离线证书生成、Preview 和只读回归不等于导入许可。2026-10-12 用户已单独批准仅向测试用户导入 C；仍需本机执行 Apply 并输入测试账户密码。

已批准的应用命令（AnnaC 本机普通终端即可；凭据只输入 AGLocalLab 密码）：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\client-startup-certificate-trust.ps1' -Mode Apply
```

精确撤销新增 C（保留既有 B）：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\client-startup-certificate-trust.ps1' -Mode Remove
```

## 运行制品与生命周期

入口 `v5_server.business.h05_tls_startup_probe`，复用已核验的基础 TLS 解析与清理；固定两套 TLS 身份和两个路径，拒绝其他主机、路径、方法、Cookie/Authorization、请求正文和额外查询键。不转发外网，不记录 URL 参数、签名或请求正文。HTTP 头 4 KiB / 32 项、并发 4、读取与握手限时 5 秒。

八个制品角色为 sdk_probe_config、base_tls_certificate_pem、base_tls_private_key_pem、open_tls_certificate_pem、open_tls_private_key_pem、sdk_base_response、sdk_update_response、sdk_resource_index。清单还绑定实际入口、基础 TLS 模块、package 间接导入、bootstrap、解释器、运行时文件和环境；所有校验在监听前执行。版本响应 hash 为 `4cd711f941f06c7b4a8c4796625e3e56b16e759939edc6a70493fcbf7d82164b`，资源索引 hash 为 `35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda`。

控制器 `tools/lab/run_sdk_startup_probe.py` 通过私有 stdio 验证实例、清单、READY / STATUS，独立健康检查同样要求 mode=tls-startup、sdk_passed=false、hall_passed=false。关闭前再次核验实例，发送 shutdown 并检查退出 0、stderr 为空和 Windows exclusive bind 证实端口释放；不按 PID 或进程名终止。

新启动工具 `tools/lab/start-client-startup-observation.ps1` 绑定第三次匿名实验记录和两套证书归属，父子分别核验健康，子进程核验真实 SID / LocalLow、原目录与副本关键输入、资源索引及完整网络规则后才启动。代理仅传入副本进程。实际计划需 Apply 后的归属文件哈希，不使用占位文件。

## 验证与真实接受边界

提取器 `tools/evidence/extract_sdk_update_sample.py` 以物理 LF 行定位唯一版本响应与后十行内的回调；严格检查类型、顺序、当前版本、重复键、非有限数、采样身份及输入哈希。原始响应仅保存受限本机目录，提交摘要只含形状与哈希。

离线合成 TLS 测试允许 Python 进程自己信任两个 PEM，不改变 Windows 证书库。其通过只说明准入、协议处理及清理正确。真实客户端必须另有本机 run ID、绑定清单和日志，才能记录 SDK 初始化接受；10039 / 10043 仍分别以真实后续 10042 / 10200 为门槛。

本轮验证材料：

- [100 项网络及本机工具回归](validation/h04-h06/sdk-startup-network-lab-tests-100.json)：77 项网络、23 项 lab，全部通过，执行前后源码一致。含新增服务 15 项、版本提取器 12 项；不宣称覆盖后续新增 PowerShell 启动器。
- [实际制品的隔离进程自检](validation/h04-h06/sdk-startup-probe-selftest.json)：八个模块及 3,910 个运行时文件准入，两域名 TLS 与固定正文哈希一致，私有身份再次验证后关闭，退出 0、stderr 0、exclusive bind 证实端口释放。首次控制器因健康响应新增两个明确 false 字段而严格拒绝；失败目录保留、EOF 清理退出 1；修正契约后重试通过，没有绕过准入。
- [受限版本提取结果](validation/h04-h06/sdk-update-extraction.json)：官方样本的唯一响应与回调相等，正式登录正文未输出。
- [新增信任准备](validation/h04-h06/sdk-startup-trust-preparation.json)：PowerShell 5.1 / 7 的 20 项只读用例和 Preview 通过；AnnaC 与 LocalMachine Root 同指纹数量均为 0，AGLocalLab 的新证书库尚未检查，归属记录不存在。

随后用户执行 Apply，run `fcbeeecb-c57d-494f-9544-7c467679fb60` 的 helper_exit_code=0、verified=true；实际 SID 与已登记测试用户匹配、store=CurrentUser/Root、DER 与固定指纹匹配，归属 applied=true。AnnaC 与 LocalMachine Root 同指纹数量仍为 0。详见 [实际导入](validation/h04-h06/sdk-startup-trust-applied.json)。上述准备记录保留准备时状态；实际导入也不计为客户端 SDK 接受。

新增启动器通过 [30 项计划及活跃服务校验](validation/h04-h06/sdk-startup-launcher-tests-30.json)，PowerShell 5.1 / 7.6.5 均通过；整数兼容两版本的 Int32 / Int64，拒绝布尔值冒充数值。第三次执行所需三份私有记录均重新核验，截图仅绑定在先前摘要中，不要求测试用户读取 AnnaC 的截图。

本次活跃服务的实例为 `499f9d51-59e6-414a-814d-2cef3cfc10c8`，清单 SHA-256 `909713d0725c032852d6e0eb535be06b32001d9279b579746f0929c2206fa1c8`，仅监听 `127.0.0.1:18183`，控制器期限 1,800 秒。实际计划由本轮 READY 与健康绑定生成；启动器每次读取计划并核对活跃身份，不把该实例写死在代码中。服务到期正常关闭后，旧计划拒绝启动，需重新生成实际绑定。

本机试跑命令（输入 AGLocalLab 密码，不输入正式游戏账号）：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-client-startup-observation.ps1' -Mode StartupObserve
```

观察 SDK 初始化；出现登录界面后正常退出。若仍卡住约 90 秒，退出并记录现象和实际退出方式。返回 Run directory，原始日志留本机。只有真实记录与本轮源码 / 制品对应，才判断这一具体初始化步骤是否接受。

# H05 固定 SDK 主机的 HTTPS 信任试验

状态：用户已批准并完成仅向 AGLocalLab 导入下述固定证书；run `cert-c8e2c18a-d7f6-4c80-8faa-19e08c56fdf7` 的实际测试 SID、CurrentUser/Root、固定指纹及 helper 退出 0 已核验。AnnaC 与 LocalMachine Root 的同指纹证书数量均为 0；[应用记录](validation/h04-h06/https-trust-applied.json) 保存白名单结果与输入哈希。第三次 BaseObserve 已接受真实 TLS 和 base 配置，后续 SDK 版本回调阻塞；10039 / 10043 仍未执行。

## 一次变更的明确范围

只在实际 Windows 测试用户 **AGLocalLab** 的 `Cert:\CurrentUser\Root` 添加一张自签名服务器证书。这是该用户的信任变更，对该用户的应用生效，不能称为仅游戏进程可见。依据：[微软 CurrentUser / LocalMachine 定义](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.x509certificates.storelocation)、[当前用户 Root 导入示例](https://learn.microsoft.com/en-us/powershell/module/pki/import-certificate)。

| 项目 | 固定值 |
| --- | --- |
| 唯一 DNS SAN | prod-api-activity.ys4fun.com |
| Subject / Issuer | CN=AGLocalLab SDK base 20261012-b |
| 公钥 / 签名 | RSA 3072 / SHA-256 |
| 证书用途 | serverAuth，CA:FALSE；不签发其他证书 |
| 生效 / 到期 UTC | 2026-10-11 17:23:33 / 2026-11-10 17:23:33 |
| SHA-256（DER） | 963f076f38e90d52d01f4970b5af4f6f048a0ac76d1303463976ca171735aa78 |
| Windows Thumbprint | B3D4A7023FDF454E7261EE4420EF96CB69597D9C |
| 公开证书路径 | D:\ag-local-lab\data\5.3.1-307-321\tls-base-20261012-b\server-cert.cer |
| 归属报告路径 | 同目录 trust-ownership.json，只有实际应用时才生成 |

不修改 AnnaC 的信任库、LocalMachine 信任库、hosts、注册表代理或防火墙，不取消客户端证书校验。路由继续使用已经证实的副本进程代理环境。公开证书不含私钥；私钥仅保留在本地 QA 的新目录，该目录关闭继承，只有 AnnaC、SYSTEM、Administrators 可访问，不给 AGLocalLab 访问权，不提交仓库。

30 天后证书验证应因过期失败，但信任条目不会自行删除；应按下文精确撤销。旧的离线身份 a 因 OpenSSL 默认配置和额外选项造成重复 basicConstraints，被预览拒绝，从未导入；保留失败材料，不作为待批准身份。身份 b 使用独立显式配置，无重复约束。

## 应用工具和准入

`tools/lab/client-certificate-trust.ps1` 默认 Preview，只读取公开证书和已有账户归属，不打开任何证书库。它锁定文件哈希、指纹、Subject、日期、唯一 DNS SAN、非 CA 约束与 serverAuth，用 `Apply / Verify / Remove` 时才要求本机输入 AGLocalLab 密码。

父脚本使用固定系统 PowerShell 5.1、LoadUserProfile=true 和直接创建句柄。实际子进程先验证 token 名称、SID、ProfileList 和已加载用户 hive；匹配测试用户后才打开 CurrentUser Root。Apply 拒绝无归属的既有同指纹证书；先记录未应用归属，再添加并复核。部分应用只允许恢复精确记录，已声明应用却证书丢失时拒绝自动修补。Verify 只读；Remove 只按相同用户、存储位置、文件哈希和指纹删除本张证书，并记录撤销，不按主题名称或通配符清理其他证书。超时不强杀 helper，保留当次目录复核。

公开身份和归属的 20 项只读回归在 PowerShell 5.1 / 7.6.5 执行；测试不访问证书库、不输入凭据或启动客户端。路径及父目录拒绝 reparse point。跨用户导入、SDK 是否认可该用户信任库以及真实 TLS 握手尚未执行，不由回归代替。

## 后续试验边界

2026-10-12 已完成 [62 项网络回归](validation/h04-h06/sdk-tls-network-tests-62.json) 与 [真实隔离入口自检](validation/h04-h06/sdk-tls-base-selftest.json)：固定实际证书、Python 客户端进程内信任、正确主机名与 SNI、TLS 握手、当前匿名 635 字节 base 响应的逐字节哈希、正常 shutdown 退出 0 和端口关闭均通过。这是合成客户端验收，原生 SDK 接受仍未执行。握手中停机、对端断开、超时和 EOF 的回归捕获 loop 错误、stderr 和遗留 task；修复有界清理后均通过，没有把测试进程退出 0 当作未处理异常也通过。

`run_sdk_route_probe.py --mode tls-base` 的输出限定在私有身份目录，TLS 加载来自已验证制品字节，短暂 PEM 文件仅落于私有 cwd 并在加载后删除。活跃阶段实例及清单由本地 `sdk-base-probe.json` 绑定。`BaseObserve` 在父、子进程核验活跃服务，绑定第二次匿名观察和证书归属报告；子进程在实际测试 token 下只读 Verify 本张证书，之后核验原目录及副本的 GameAssembly、UnityPlayer、metadata、scripts 和三份 EXE，再启动副本。辅助进程/阶段计划 19 项回归、活跃健康标识三项检查在 PowerShell 5.1 / 7.6.5 均通过。已提供的 `RouteObserve` 绑定旧 502 探针，当前应使用新准备的 `BaseObserve`。

信任导入本身不启动客户端。后续 SDK 服务必须在监听前核验实际入口、所有依赖、环境、证书/私钥和当前匿名 base 响应制品；固定主机 CONNECT 之后只接受该主机的 TLS，限制 SNI、HTTP 方法、路径、头大小、并发及时间。只处理当前 base 配置请求，不任意转发隧道，不接受正式游戏身份，不提前开放网关、认证、大厅或存档能力。

匿名公开 GET 的六键响应是当前有限候选，真实 SDK 是否接受仍需验证；不将配置响应成功等同于 SDK 身份就绪。若 TLS 信任失败、SDK 拒绝解析或请求未知 endpoint，就记录最早阻塞并停止在本阶段，不扩大系统信任或返回通用成功。

上述段落记录运行前准备。第三次真实 BaseObserve（run `b0b88212-948f-4fa3-b707-b54a9365acfe`）已完成启动时证书 Verify，实际 TLS 建立、base 响应解析及进入 SDK 初始化；[脱敏结果](validation/h04-h06/client-observation-03.json) 绑定实例与输入。后续 open.ys4fun.com 请求被拒绝，版本 failure 回调出现空引用并等待热更信息。用户已强制关闭客户端；代理通过私有控制通道正常停机，退出 0、监听关闭。当前证书仍只覆盖原固定主机，没有向其他主机扩展信任；完整 SDK / 身份、10039 / 10043 和大厅仍未通过。

## 精确操作与撤销

Preview 可立即运行；Apply 仅在用户批准本证书变更后运行，密码由用户本机输入，通常无需管理员控制台。先正常退出实验客户端；操作输出新的 cert-run 目录，留作完整生命周期证据。

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\client-certificate-trust.ps1' -Mode Preview
# Apply has been approved for the exact identity above; enter the lab password locally.
# Read-only confirmation: -Mode Verify.
# After owned client/service normal exit, revoke this certificate: -Mode Remove.
```

Remove 不删除公开证书、私钥或运行日志，也不撤销已批准的用户/网络配置。实验期间证书私钥不离开私有目录；日后删除该目录需另行核对目标和保留材料。

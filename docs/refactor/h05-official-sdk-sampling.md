# H05 版本回调的最小补证

2026-10-16 21:44的新Capture已完成，用户正常登录后关闭。`dec44272-29d0-48ce-aabe-1e793d1c621c`的主日志已核验并提取当前区服契约，见[来源记录](validation/h04-h06/official-region-contract-20261016-01.json)；无需再次采样。当前操作转至[本地区服与H06网关试验](h06-local-gateway-trial.md)。下文“等待采样”属于历史状态。

2026-10-16接续：用户直接通过官方客户端正常登录，已找到当天19:43浏览器及CrashSight旁日志，但未找到主Player.log；boot.config含`nolog=`，旁日志无SDK/Mix响应标记。[来源核对](validation/h04-h06/official-sdk-sample-selection-01.json)。原采样目录最新完整记录仍为12日22:33（Mix52015），Mix成功参考为12日02:19；不能混称“最新正常成功样本”。现复用下方已获批采样器的`Capture -Purpose startup`，只增加logFile参数保存16日主日志，沿用正常登录态，不要求退出账号或重做密码登录。关键5输入和5.1只读Preview已核验；等待用户操作并返回新Run directory。以下为原补证目标和12日历史结果。

状态：用户已选择按此方案补采正常官方启动日志；PowerShell 5.1 / 7.6.5 的只读 Preview 及 `Capture -PrepareOnly` 准备分支通过。准备分支实际校验五份关键输入并建立受限空日志目录，不启动客户端；[准备记录](validation/h04-h06/official-sdk-sampling-preparation.json) 绑定源码与输入哈希。该准备记录生成时，实际 Capture 尚未执行。这是正常官方启动的补充取证，不是隔离服务验收，也不推进 H06。

第三次 BaseObserve 已接受固定主机 TLS 和六键 base 配置。随后 `open.ys4fun.com` 的公告、游戏配置、安装上报和版本查询被当前固定 base 探针拒绝。日志在版本请求失败后出现 `UnityToPC.GameUpdateInfoCallback` 空引用，再持续等待热更版本信息。下一步需要版本成功响应或成功回调的结构。

当前 Lua 只能证明 `CheckVersion` 发出 `UpdateInfoGet`、`SDKCallBack` 将 `info1 / info2` 交给处理器，不能证明 HTTPS JSON 到这两个字段的映射。原生 metadata 不具有标准 IL2CPP magic，简单字符串匹配不足以恢复解析分支。旧服务的 install / noInstall 响应仍只是线索，不能把其 229 / 311 资源值迁入当前 321。一次无账号、无设备、无签名的公开配置 GET 返回 HTTP 200 / errorCode `50001`，没有提供成功结构；不会转发实验日志中的签名、设备值或应用密钥补请求。

建议用户在自己的 AnnaC 正常会话中完成一次官方启动，停在登录或标题界面并正常关闭，保存 SDK 初始化日志。无需手动输入账号；已有官方用户状态可能自动恢复正常账号，采样仍只保留本地，不复制到实验用户。若自动进入大厅，立即正常退出，不进行其他操作。官方启动会使用并可能更新正常 SDK 缓存和客户端运行日志；因此不承诺原用户状态完全不变。隔离试跑仍使用 AGLocalLab。

`tools/lab/start-official-sdk-sample.ps1` 默认 Preview，只有用户选择后才手动运行 Capture。它核对正常用户 token / Known Folder，拒绝进程代理环境和已经运行的原客户端，核对 EXE 与四份关键输入。日志放入 `C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\<new UUID>`；新目录关闭 ACL 继承，仅当前用户、SYSTEM 和 Administrators 完全控制。启动只增加 `-logFile` 参数，不修改客户端文件、hosts、信任、代理设置或防火墙，不启动本地服务器，不自动点击或终止客户端。采样程序自身没有登录或账号操作逻辑；原客户端正常行为仍可能使用已有官方会话。

若选择采样，在普通 AnnaC 终端运行，无需管理员或测试用户密码：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture
```

只需返回打印出的 Run directory。不要把原始 Player.log 上传或粘贴聊天；代理本地读取，公开材料仅记录字段形状、白名单状态和文件哈希。若日志没有成功响应或回调结构，再根据具体缺口设计下一项采样，不先扩大测试用户的证书信任。当前 base 探针已通过私有 status / shutdown 正常关闭，退出 0、端口关闭。


## 正常官方样本结果（2026-10-12）

用户报告正常官方会话已完成登录，并在主界面出现前退出。capture 只记录观察性 PID，没有记录进程退出码。该样本仅作为官方成功参照，不构成本地实验室验收，也不提供 H06 证据；正式用户状态没有迁入实验用户。

只读核验确认 capture 中的 5 项关键输入均与当前客户端匹配，采样脚本 SHA-256 与 capture 记录一致。私有采样目录关闭 ACL 继承，恰有 3 条完整控制规则，分别对应当前用户、SYSTEM 和 Administrators；报告不含 SID。原始 Player.log 留在本机私有目录，没有复制到公开材料。

按原始字节以 LF 分行计数，Player.log 共 4,874 个物理 LF。文件大小为 223,217 字节，SHA-256 为 `e225e4df82cb0df12a01c41704735d941f08da159688f283afa1e47de2e22fbc`；capture.json SHA-256 为 `afee7e466ad9c7075ba440565cfdc5a65a09b62057847f514e51488cb918f12f`。成功响应 JSON 位于物理 LF 第 1,074 行，`errorCode="0"`（字符串） 且 `data` 有 2 项；响应体 SHA-256 为 `4cd711f941f06c7b4a8c4796625e3e56b16e759939edc6a70493fcbf7d82164b`。其中安全字段显示 `noInstall`、版本 `321`、`v5.3.1`、匹配版本 `307`；资源文件名为 `assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes`，与当前克隆文件名匹配，文件大小为 7,341,633 字节。URL 和 `extraData` 值未导出。

物理 LF 第 1,080 行的 SDK 回调为 code 0、`UpdateInfoGet`；`info1` 与 `info2` 均为 JSON 字符串。解析后按对象键序无关、数组顺序保留的规范化比较，`info1` 等于 HTTP `data[0]`，`info2` 等于 `data[1]`，反向对应不成立。规范化回调对象的 SHA-256、字段形状和行锚点见 [最小证据记录](validation/h04-h06/official-sdk-observation-01.json)。

登录成功响应含身份字段，网关数据仅记录数组数量及 `server` / `gameUserData` 形状；具体值均未导出。此记录不含账号、设备、令牌、签名、请求头、应用密钥或 SDK 网关地址值。

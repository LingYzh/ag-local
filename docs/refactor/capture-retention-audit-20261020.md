# 抓包保留盘点（2026-10-20）

## 后续决定与执行状态

用户已明确选择：核验精简包后删除 `55583ca6-5a07-4720-917d-105c904d0392\role-detail-completion.pcapng` 这份 4.25 GiB 原件，接受丢弃未选中的 HTTPS 和其他流量。下面初次盘点的“唯一原件保留”建议已被这项具体选择替代，仅该文件属于本轮删除范围。

已重新计算原件 SHA-256，确认 `94971e…d11`、4,559,857,076 字节；644,560 字节精简 PCAP 的 SHA-256 为 `a1ffce…0ac`。使用当前 schema 重新解码精简包，与原有 JSON 的全部行、时间、wire／stream／boundary 摘要和元数据完全相同：445 帧业务解码、313 帧受保护协议保留在 PCAP 中，包含 6 条完整官方 TCP 流。保留原片段提取记录、完整游戏 TCP 精简包、解码文件、时间线及 Player.log；这些足以继续本次角色业务研究，但不能逐字还原未选中网络流量。

**删除没有执行成功**：精确单文件 `Remove-Item -LiteralPath` 命令被工具的自动审核拒绝，只有 `blocked by policy`，未提供更细原因。没有换工具绕过；原件仍存在。可由用户在资源管理器中手动删除下列文件，勿删整个 Run 目录或 analysis 子目录：

```text
C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\55583ca6-5a07-4720-917d-105c904d0392\role-detail-completion.pcapng
```

公开状态和保留材料摘要见[清理核验记录](validation/h08/capture-retention-01.json)。其他原件及同哈希副本本轮都未删除。

## 初次只读盘点

只读取指定目录的文件元数据、仓库既有报告和文档；未读取SDK凭据，未重算大文件哈希，未改动、删除、压缩或搬移文件。本文哈希均来自既有报告；“无记录”表示本轮未找到现成哈希，绝不代表文件完整或可删。

## 结论

不要删掉三个唯一的大原始证据：正常启动 `official-startup-01.pcapng`（125.5 MiB）、导航采样 `hall-navigation.pcapng`（866.2 MiB）、角色详情采样 `role-detail-completion.pcapng`（约4.25 GiB）。现有衍生 pcap 与解码 JSON 都只含选中流/帧，不能逐字重建完整 PCAPNG，也不保留全部接口、非目标流量和逐包时间线。尤其官方启动报告里的238个业务帧只是从61,616个包中选出的 TCP 目标流，不足以替代原始抓包。

`own-account-hall.pcapng` 有一份可由既有同哈希记录确认的重复副本：Documents 与 SDK Run目录各27,244,536字节，SHA-256 `b7c9aef7…e8ef3da`。如需释放空间，Documents 那份是明确的冗余候选；保留 SDK Run目录版本，因为该目录还绑定 `capture.json`、`Player.log`、私有解码结果和采集上下文。不要删掉两份中的全部副本。

`password-login.pcapng`（17.8 MiB）是唯一可见原件，并被验证码/登录审计引用；当前扫描没解密 TLS，也没恢复请求正文。它可以按隐私敏感数据单独评估生命周期，但仓库里的脱敏摘要不能还原原包。几个小型旧握手/本地登录 pcap 没有发现仓库引用或既有哈希报告，可列作低优先级历史清理候选；缺少来源报告，不能据此断言可从证据链删除。

## 原始 PCAPNG 清单

| 原件路径 | 字节数 | 现成 SHA-256 | 用途、保真与结论 |
|---|---:|---|---|
| `C:\Users\AnnaC\Documents\official-startup-01.pcapng` | 131,622,688 | `e1218b5dcff6d89578fcc7f8d47df0932f3c02f37d207fb0a6a43b3d0f8449db` | 被 `hall-contract.md`、`business-progress.md`、启动证据及帧提取报告引用。报告记录61,616个EPB、3接口、95.2811225秒、321 TCP流、126,539,478字节 TCP payload；无捕获截断记录。目标业务帧探针只解析238帧/目标端口前缀，SDK TLS 正文不可见；原 PCAP 唯一，保留。 |
| `C:\Users\AnnaC\Documents\password-login.pcapng` | 18,619,712 | `753d38f7891a120688f7d85c1af43aeba8e21bc8c58b3f275f4bd6f458f40df7` | `h05-official-captcha-sampling.md`、密码抓包报告与 HTTP 审计引用。现成元数据记12,955包、3接口、扫描完整、TLS无解密密钥；账户归属/登录业务只保留有限报告。原件唯一，按隐私敏感程度评估，但不能用报告重建原包。 |
| `C:\Users\AnnaC\Documents\own-account-hall.pcapng` | 27,244,536 | `b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da` | 与下一行是同哈希副本。账号快照路线和连续奖励文档引用该证据。只保留一份即可，但不要删掉 SDK Run目录中的上下文完整副本。 |
| `C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\f258619e-b9ea-4e55-932a-3961f2353028\own-account-hall.pcapng` | 27,244,536 | `b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da` | 同上；私有 Run目录另有1.5MB解码业务 JSON、455KB `Player.log`、采集元数据。该原件已被解码为224帧/单一唯一游戏流，提取清单明确不是全连接/全消息完整性断言。保留此Run副本。 |
| `C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\d34f8f5d-c922-4276-a531-428dbe497cdf\hall-navigation.pcapng` | 908,091,012 | `bb837face02b4c00caa6df7467330ea943447fb0591f01d95fcc81dce1a45f37` | 导航批次的原始证据；对应选择后的 `navigation-analysis-v2\business-selected.pcapng` 为560,968字节、哈希 `8cbef2a58f20fe9044f52035165bb53fdb3183721937d6fa2bd9373f7e9bc169`。再解码为390个业务帧，另有236个受保护帧跳过；保存了选中游戏流摘要/边界哈希与人工时间线，但不是全部包。唯一原件，保留。 |
| `C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\55583ca6-5a07-4720-917d-105c904d0392\role-detail-completion.pcapng` | 4,559,857,076 | `94971e1304aa2c6541379e223113a777a27ba4c9139cc030406cc1ddd6f22d11` | 角色详情批次原件；同目录分析 v1/v2 的 `business-selected.pcapng` 分别942,260和644,560字节，v2哈希 `a1ffcebe46e67409ec606e6fb775717d1e4dfbf1671616ddd75ada50593de0ac`。v2得到445个业务帧、32个成功请求/回包候选、21个唯一C2S命令，313个受保护帧跳过。v2选中流还有流/边界哈希和时间线，但不包含全原始记录。唯一原件且为最大空间占用；若未来需要重选页面流、分析旁路/加密连接或重算事件时间线，必须保留。 |
| `C:\Users\AnnaC\Documents\local-game-login.pcapng` | 1,912 | 未找到 | 未找到引用、采集元数据或哈希记录。极小历史文件；如用户明确不再需要本地登录取证，可作为清理候选。 |
| `C:\Users\AnnaC\Documents\official--handshake-startup-01.pcapng` | 72,488 | 未找到 | 未找到引用、采集元数据或哈希记录。极小旧握手样本；有条件清理候选，不是大空间项。 |
| `C:\Users\AnnaC\Documents\offline-startup-01.pcapng` | 328,024 | 未找到 | 未找到引用、采集元数据或哈希记录。小型离线启动样本；有条件清理候选。 |
| `C:\Users\AnnaC\Documents\offline-handshake-launcher-01.pcapng` | 382,980 | 未找到 | 未找到引用、采集元数据或哈希记录。小型离线握手样本；有条件清理候选。 |
| `C:\Users\AnnaC\Documents\offline-handshake-launcher-02.pcapng` | 1,066,664 | 未找到 | 未找到引用、采集元数据或哈希记录。小型离线握手样本；有条件清理候选。 |

`C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk` 其余顶层子目录中有未含最终抓包的准备/自测 Run；本次仅发现上述3个正式原始抓包及3个衍生 `business-selected.pcapng`。准备目录里的 `capture.json` 不是抓包，也不证明采集已发生。

## 衍生材料是否可替代原件

- `desktop/qa/capture-evidence/official-startup-events.json`、`official-startup-frame-probe*.json`、`official-startup-evidence.md`保留结构完整性、目标帧、流统计和部分时间/哈希，而不保留每个原始包字节。原始文件另含三接口的完整包序、时间戳和目标以外流量；TLS应用正文仍不可读。
- `navigation-analysis-v2/business-selected.pcapng` 和 `role-detail-analysis-v1/v2/business-selected.pcapng` 是 Wireshark 选择过滤后的新 pcap，不是原件副本。它们可供重跑当前选中流分析，但不能还原筛选掉的包、三接口的全局顺序、外围流量、完整原始时间线或原始哈希。
- `decoded-business*.json` 是脱敏/受限范围的解码投影：保存选中消息的字段、部分时间戳和帧哈希；不保存所有原始帧、所有 TCP 分段、所有连接/协议层、PCAPNG块布局或SDK TLS正文。即使字段/业务投影在一定范围可从原件重算，也不能反向重建逐字原包。
- own-account 的私有解码结果与本地账号快照面向大厅初始化，不等于完整官方账号导出。原件保留的其它流量可能帮助后续调查，但不能保证未采到的服务器状态能从任何一份抓包恢复。

因此，现有“238帧 TCP 提取”不是官方启动抓包可删的充分条件。删除唯一原件会永久丢失全包/全时序证据；唯一大文件清理应以空间决策为先，不能把衍生提取描述为等价备份。本轮没有执行任何清理。

## 交叉引用

- `docs/refactor/hall-contract.md`、`docs/refactor/business-progress.md`：官方启动原件哈希、接口、包数及238帧目标协议证据。
- `desktop/qa/capture-evidence/official-startup-evidence.md`、`desktop/qa/business/official-startup-frame-probe-v2.json`：原件完整扫描与目标流观察范围。
- `docs/refactor/h05-official-captcha-sampling.md`、`docs/refactor/validation/h07/existing-capture-http-audit-01.json`：密码登录原件与TLS扫描限制。
- `docs/refactor/h07-own-account-snapshot.md`、`docs/refactor/handoff-20261017-h07-initialization.md`、`docs/refactor/h07-continuous-rewards.md`：own-account 原件归属、副本和业务使用。
- `qa/h07/official-sdk-navigation-sample-d34f8f5d-audit.json`、`qa/h07/navigation-batch-decoded-metadata-01.json`、`qa/h07/capture-gap-inventory-r26.md`：导航原件与衍生记录。
- `qa/h07/role-detail-completion-decoded-metadata-02.json`、`qa/h07/capture-gap-inventory-r26.md`、`docs/refactor/role-detail-completion-sampling.md`：角色详情原件与分析结果。

# Progression capture evidence — 2026-10-21

本记录只使用本地 run `593e6be2-113e-4135-96e0-87a503c55e87` 的业务帧、UTC timeline、批准目录和惰性客户端静态 trace。没有包含邮件正文、凭据或完整初始化数据；没有运行 Lua、游戏或服务。

Capture variant 为 `native-hotfix-20261020-307-321`，PCAP SHA-256 为 `06fbb4e39f04bdb50b2b8c665e64737e3868d153d5f456de7c982e4af4c32229`。解码标记 `analysis_passed=true`、`analysis_complete=true`；336 个原始解码行中有 2 行是等价 TLS flow 的完全重复观测。去重后为 334 个包时观测，含 60 个客户端请求和 274 个服务端帧。批准 manifest `D:\ag-local\qa\h05\local-token-login-20261014-a\initialization-login-approved-station-shop-20261020-dd3423239d2a45279b44c1ae04c4b8a0\binding\phase-manifest.json` SHA-256 `4038b0dc96d17c699ab02cfd630d02586556b4bc4f745aa2061baa7a16787235`，其 artifacts 声明 `navigation_catalog`。

## UTC timeline

12 个采样步骤均为 `done`。所有去重后的请求/服务端帧都落在 timeline 窗口内，步骤外请求和帧均为 0。下表请求数包括查询和状态观察 RPC。

| 步骤 | 状态 | UTC 区间 | 秒 | 客户端请求 | 服务端帧 |
|---|---|---|---:|---:|---:|
| login-hall | done | 2026-10-20T16:20:04.988Z–2026-10-20T16:21:19.525Z | 74.538 | 4 | 199 |
| task-before | done | 2026-10-20T16:21:19.533Z–2026-10-20T16:21:42.864Z | 23.331 | 1 | 1 |
| hero-exp | done | 2026-10-20T16:21:42.867Z–2026-10-20T16:22:45.360Z | 62.493 | 7 | 10 |
| hero-skill | done | 2026-10-20T16:22:45.366Z–2026-10-20T16:23:19.347Z | 33.981 | 1 | 2 |
| hero-break | done | 2026-10-20T16:23:19.353Z–2026-10-20T16:23:37.817Z | 18.464 | 1 | 3 |
| weapon-exp | done | 2026-10-20T16:23:37.820Z–2026-10-20T16:24:52.100Z | 74.280 | 4 | 5 |
| weapon-break | done | 2026-10-20T16:24:52.105Z–2026-10-20T16:24:58.754Z | 6.648 | 1 | 3 |
| passport-tasks | done | 2026-10-20T16:24:58.759Z–2026-10-20T16:25:35.375Z | 36.617 | 5 | 7 |
| passport-free-reward | done | 2026-10-20T16:25:35.384Z–2026-10-20T16:26:16.770Z | 41.387 | 3 | 6 |
| mail-attachments | done | 2026-10-20T16:26:16.775Z–2026-10-20T16:26:43.976Z | 27.201 | 8 | 10 |
| task-after | done | 2026-10-20T16:26:43.984Z–2026-10-20T16:27:03.305Z | 19.321 | 4 | 6 |
| state-reopen-exit | done | 2026-10-20T16:27:03.311Z–2026-10-20T16:31:58.653Z | 295.343 | 21 | 22 |

全部客户端请求按命令计数：`10200`×1、`12112`×1、`14014`×3、`14030`×1、`14036`×1、`14044`×1、`19036`×1、`27012`×19、`28010`×2、`30002`×2、`30004`×1、`30008`×2、`30020`×2、`32132`×10、`34032`×1、`34036`×1、`38016`×8、`46016`×1、`46018`×1、`46020`×1。

已观察到相邻命令号响应的请求族中，整数 `result` 非零响应为 **0**。有明确结果字段的进度/属性/装备、通行证和邮件操作均成功返回 `result=0`。`27012→27013` 与 `30020→30021` 响应帧多于请求数，按聚合观察记录，不把额外状态帧硬配给请求或算作失败。`19036`（1）、`32132`（10）、`38016`（8）没有观察到命令号相邻的直接回包；本次不推断其成功或失败。具体计数和不确定映射见 QA JSON。

重点业务 RPC：

- `12112→12113`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `14014→14015`：3 requests / 3 response frames；result 0: 3，nonzero: 0，resultless: 0；matching-index count exact。
- `14030→14031`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `14036→14037`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `14044→14045`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `30002→30003`：2 requests / 2 response frames；result 0: 0，nonzero: 0，resultless: 2；matching-index count exact。
- `30004→30005`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `30008→30009`：2 requests / 2 response frames；result 0: 2，nonzero: 0，resultless: 0；matching-index count exact。
- `30020→30021`：2 requests / 3 response frames；result 0: 0，nonzero: 0，resultless: 3；aggregate only; possible pushed/additional state responses。
- `34032→34033`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `34036→34037`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `46016→46017`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `46018→46019`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。
- `46020→46021`：1 requests / 1 response frames；result 0: 1，nonzero: 0，resultless: 0；matching-index count exact。

## 邮件 30004

邮件 ID `281475045250030` 的 `30004` 请求发生在 `2026-10-20T16:26:41.237Z` UTC。前置 `30003` 列表显示 `read_flag=1, attach_flag=1`，附件 ID 有 `2, 20002, 1`。`30009` 详情回包 `result=0`、`mail_template_id=0`；仅记录内容行数，不复制内容文本。

`30005` 回包 `result=0`，`success_mail_ids` 包含该邮件，返回附件 `20002×1、1×400、2×20000`。随后的 `17023` 提供 item ID 20002、2 和 1 的 `normal_items` 绝对快照值；不据此计算余额增量。后续 `30003` 列表显示 `read_flag=2, attach_flag=2`；邮件返回项仍带有附件 ID。随后 `30009` 详情再回 `result=0`。

批准导航目录 `D:\ag-local\qa\h05\local-token-login-20261014-a\h07-navigation-catalog-v1.json` SHA-256 `e825b3449b3d412ff16130684a3b4c4bb41bb327ced37b9a820cb426f5f1f1fe` 与 plan template 中 `navigation_catalog_sha256` 一致。目录 inbox/details/collect_details 三处均不含邮件 ID `281475045250030`。因此在本次采样时，这封邮件尚未进入当前批准目录，采样记录本身没有触发自动导入。之后 root 已获用户明确授权，仅将该邮件加入测试目录；那是独立于本次采样的后续操作。

静态客户端 trace 复用既有提取目录 `D:\ag-local\qa\h07\current-mail-contract-20261017-a`，其冻结 bundle SHA `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019` 与本次 variant 的 bundle 相同；`MailAction.lua` SHA `861dd9556f234d30d70f3e30c38072df5ba3727c653cd804c175928d57b8f843`，`MailData.lua` SHA `a8bd7b23eec31236e1de51b0e48ec492f053c0c450eb631887dcdac06141dd84`。附件成功回调按 `result` 分支，调用 `MailData.GetMailAttachment(success_mail_ids)`，遍历附件并使用 `ItemCfg`/`ItemTools` 有效期及奖励格式化 helper；trace 路径没有 `CurrencyData` 或 `ItemAction` 写入字面调用。详情成功回调调用 `MailData.OnGetMailDetailFromServer`，更新邮件详情通知和未读状态。实际库存更新在单独 `17023 normal_items` 帧中。以上来自静态 trace，不执行 Lua。

固定上游参考 `D:\ag-local\qa\upstream-followup-next-20261020\v5_server\mail_service.py` SHA-256 `66a0741f075b34d006f44f52e8b88423bd059bc8f2b5a8c44b695e6ec9eb1ace` 中，`get_mail_detail` 标记邮件已读；`claim_mail_attachments` 要求 `attach_flag=1`，经 `InventoryService` 发奖后置 `read_flag/attach_flag=2` 并返回附件与成功邮件 ID。该文件只是参考，不能证明捕获的本地服务使用了同样实现。

## 额外动作与通行证

据用户说明，白泽 1012 的升级/技能/突破操作对应成功的 `14014→14015`（3 次）、`14030→14031`、`14036→14037`。用户说明伽梨 1156 的属性 `14044→14045` 是额外操作（请求字段 `hero_id=1156, index=4, num=1`，回包 `result=0`）；它发生在 `state-reopen-exit` 步骤内，不是时间线越界。

捕获中另观察到两项用户未主动报告的动作：
- `46020→46021` at 2026-10-20T16:24:16.222Z UTC, step `weapon-exp`, response result `0`; fields `{"hero_id":1012,"servant_id":1653}`.
- `12112→12113` at 2026-10-20T16:25:20.277Z UTC, step `passport-tasks`, response result `0`; fields `{"mod_guide_id":3001}`.

`34036→34037` 与 `34032→34033` 均返回 `result=0`。`34032` 请求为 `id=33001, is_pay=1`，回包奖励 `20003×2` 与物品 `1×1000`。尽管时间线步骤名为 `passport-free-reward`，本次领取是付费轨道，不能称为免费奖励。

## 限制

报告只陈述可见网络帧、批准目录、timeline 和静态 trace。未包含邮件正文/凭据，未运行游戏或服务，未比较精确前后货币余额。

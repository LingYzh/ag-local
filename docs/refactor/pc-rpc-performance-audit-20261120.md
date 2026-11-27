# PC RPC 业务性能审计（2026-11-20）

## 后续补测

刻印购买发放新装备时，三份库存投影中大部分 SQLite 页仍引用上次已提交的装备行。两次按装备编号分页后，若某页的行数、顺序和每行的对象身份均一致，可沿用该页已提交的摘要。对 r677 副本按旧、新、新、旧顺序各购买八次，排除每轮首笔后，每版 14 笔的服务端中位数为 276.4 和 244.1 毫秒。本轮首购为 646–721 毫秒，未观察到稳定改善。八次响应逐字节相同，冷恢复一致，模拟写页失败回滚后重试只新增一件装备。此前另一轮负载下测得的 213.9 毫秒不参与这组对照。[同轮计时及故障验证](../../qa/resume-20261118/shop-unchanged-pages-20261120/comparison.json)

在同一份 r705 隔离备份上重放玩家的 16 次有效黑区切档，仅替换餐厅及其调用者的三个模块，前后版本交替各跑两轮。每次点击前推进 3 秒时，各版本分别合并 30 笔连续切档，服务端中位从 110.4 降到 98.7 毫秒。固定时钟下分别为 96.2 与 95.6 毫秒。每轮含原档位重选、非法档位拒绝、冷重开和 SQLite 完整性检查。前后回包和冷开初始化摘要一致。改动按本次请求的字段渲染餐厅详情，只有实际经过经营结算点或每日重置点才复制对应的状态。两组时钟的数据差异说明本次收益随维护工作而变化。[推进时钟](../../qa/resume-20261118/canteen-same-root-tier-3s-20261120.json) · [固定时钟](../../qa/resume-20261118/canteen-same-root-tier-0s-20261120.json)

在同一固定时间、相同账号和随机输入下，分别用九、十章打包版与工作区运行完整的虚构推演三层模拟流程。六个 RPC 合计 73 次，逐笔返回码、通知顺序和回包字节一致，两版均通过流程内的冷重开断言。节点选择 `88004` 和事件领奖 `88200` 以前每次各查询 248 次单条凭证，现按积分档与当前相关局号合并成四次索引查询。各取 20 个未启用剖析器的成功请求，节点选择服务端中位由 445.0 降至 166.5 毫秒，事件领奖由 431.5 降至 182.9 毫秒。计时包括同步提交。新手、灰烬、奥西里斯与 Skuld 的固定凭证目录也已使用批量查询。[固定输入对照](../../qa/resume-20261118/rogue-batch-paired-after/comparison.json) · [节点改动前](../../qa/resume-20261118/rogue-batch-paired-before/88004.txt) · [改动后](../../qa/resume-20261118/rogue-batch-paired-after/88004.txt)

角色和两个任务投影各自发放刻印时，沿用该投影已经持有的旧装备行，只为本次新增的装备建立新行。r677 副本同件商品交替测试，每版 14 笔连续购买，中位由 254.7 降到 213.9 毫秒。合入工作区后，八笔回包与基线逐字节一致，注入页写入故障后重试只增加一件装备。两份隔离档随后各经 CLI 冷开两次，r679 保留 197 条凭证、1,149 件装备及 1,940 刻印核心。[购买计时](../../qa/resume-20261118/equipment-grant-hot-20261120/comparison-summary.json) · [故障与重发](../../qa/resume-20261118/equipment-grant-hot-20261120/root-integrated-rollback.json) · [购买后冷开](../../qa/resume-20261118/flat-fields-r679-cli.log)

更换看板角色时，只有档案文本、收藏、好感解锁、关系解锁或剧情已读发生变化才复制角色状态。两版各 18 笔连续切换的完整服务端请求中位由 118.9 降到 99.8 毫秒，每笔处理设置字段的中位由 18.55 降到 0.43 毫秒。十次切换的回包、冷开修订号、最终看板和存档摘要一致。[隔离档交替计时](../../qa/resume-20261118/flat-checkpoint-20261120/poster-summary.json)

SQLite 编码器在检查图引用时一并识别字符串键、简单标量值的记录，减少再次遍历。同一历史登录的 103 个分区逐项交替编码，每项四次取中位再求和，由 640.6 降至 529.1 毫秒。另以完整登录交替四轮，各次 198 帧、冷开和事务效果摘要一致。黑区 48 个分区编码对应 6.48 与 6.38 毫秒，这项改动集中改善登录。合入后登录逐区对比全量编码，两次准备实际分别编码 103 和 0 个分区。[分区配对](../../qa/resume-20261118/flat-checkpoint-20261120/login-repeated.json) · [完整调用](../../qa/resume-20261118/flat-checkpoint-20261120/actual-requests.json) · [全量编码对照](../../qa/resume-20261118/flat-checkpoint-20261120/root-login-full.json)

黑区连续选档的写入范围随真实时间变化。用同一份 r705 副本按玩家的顺序切换 16 次，每次推进 3 秒，15 次更新黑区菜单、周常、流水奖励记录和角色上次处理时间，第 11 次还更新餐厅经营分区。下文的三分区记录使用同一个固定时刻。优化提交前的检查时，需覆盖选档期间恰好到期的业务。[逐笔分区和时间戳](../../qa/resume-20261118/black-maintenance-20261120/current-tier-writes-moving-clock.json)

固定客户端的协议编码器复用单字节整数编码及每种消息的字段名集合，并在常用的 `uint32` 路径直接校验类型和范围。取同一份 r677 副本的 196 个初始化消息，两个版本交替编码各 12 次，耗时中位由 171.0 毫秒降到 120.6 毫秒。282,380 字节的回包逐项相同，解码后再编码也相同。另在历史登录副本重跑完整 `10200`，198 帧回包、冷开摘要和提交效果摘要与改动前一致。该次完整调用耗时 2.37 秒。[同输入协议计时](../../qa/resume-20261118/wire-perf-20261120/comparison.json) · [完整登录](../../qa/resume-20261118/wire-perf-20261120/actual-login.json)

r705 玩家连续 16 次有效黑区切档，每次均写入一条选档事实，61 个分区中每次只改变三个，即黑区菜单、周常玩法投影及本次流水的奖励记录。其余分区仍有提交前遍历和比较的开销。通用的后宅疲劳恢复预览现只复制本次会改动的表和角色行。在同一隔离档、相同数据和时钟下，分别交替运行前后版本，当前时刻的普通预览中位由 1.42 毫秒降到 0.27 毫秒。另核对往后 1 秒至 7 天、普通操作及涉及宿舍状态变更的操作，预览结果和原始状态均一致。此计时只覆盖疲劳恢复预览。[黑区逐笔写入](../../qa/resume-20261118/black-maintenance-20261120/current-tier-writes.json) · [14 组预览对照](../../qa/resume-20261118/black-maintenance-20261120/recovery-preview.json)

仅在第四次购买调用期间启用探针，确认商品 32000021 的发放会复制三次装备库存。该请求调用初始化包编码器的次数为零。此前把登录编码中的两次复制也计入了购买；独立窗口显示它们发生在关闭并重新打开服务时，合计约 9.6 毫秒。针对这两次复制的候选仅保留在实验目录。[分窗口计数](../../qa/resume-20261118/equipment-grant-work-20261120/comparison-summary.json)

刻印商店购买商品 32000021 时，SQLite 提交前会检查角色及任务名下的装备库存是否存在共享对象。在同一笔提交中，完整检查已经证明一份库存没有共享引用时，按装备 ID 分页可直接复用这个结论。r677 的四份独立副本交替运行，两版各十四笔连续购买的服务端中位耗时由 271.2 降到 255.1 毫秒。带探针观察到每笔树遍历从五次减为两次。每版仅两笔首购，波动较大。三笔购买另与全量编码逐分区比对，迁移布局时写入 121/214 个分区，其后两笔各写 11/214 个。故障回滚、重试、重发及冷恢复均已核对。[交替测试和编码对照](../../qa/resume-20261118/shop-calendar-20261120/summary.json) · [故障和重试](../../qa/resume-20261118/shop-calendar-20261120/pages-rollback.json)

在当前版本重新提取客户端可调用的服务端路由，较原审计新增生日设置 `12030` 一项，从 312 个增至 313 个。已检查 CLI 打包使用的命令清单，并在 r677 副本记录改动、同值重发、非法日期及冷重开后重发的五次计时。[路由差分](../../qa/resume-20261118/sqlite-task-rows-20261120/rpc-audit-delta.json) · [请求计时](../../qa/resume-20261118/sqlite-task-rows-20261120/r677-birthday.json)

黑区 Ω 的档位校验本身低于 0.1 毫秒，客户端在 `44025` 成功回调中刷新选中的数字。单机已开放配置内全部 30 档。保留 SQLite 提交确认后，减少任务状态和装备库存复制的交替测试中，r705 连续切档的中位数由 92.8 降到 81.3 毫秒，r677 连续购买刻印由 319.2 降到 297.9 毫秒。新旧版各使用两份独立恢复的相同副本，每份首笔单列。两版回包、冷重开摘要和重发结果一致。[黑区客户端证据](../../qa/resume-20261118/tier-experiment/ack-client-contract.md) · [交替测试](../../qa/resume-20261118/sqlite-task-rows-20261120/abba-summary.json)

刻印研发商店在 r677 隔离副本连续购买同一件刻印八次，每次扣费并增加一个装备实例。独占计时首笔 608 毫秒，其后七笔中位 345 毫秒。另一次只采样第四笔调用栈，耗时主要落在为 SQLite 准备本次业务分区、遍历结构和比较编码，以及重复生成角色投影。实际 SQLite 写入以外还有优化空间。带采样器的耗时仅用于定位热点。两次的回包摘要和冷开后存档摘要分别相同，重发均未重复扣费或入库。[独占计时](../../qa/resume-20261118/tier-experiment/early-batch-idle-shop.json) · [第四笔调用栈](../../qa/resume-20261118/tier-experiment/tier-ack-hot-purchase-profile.txt) · [重发与冷开核对](../../qa/resume-20261118/tier-experiment/tier-ack-shop-profile-integrity.json)

将下列审计表原先缺计时的 44 个唯一命令逐一对照新增的逐请求记录后，312 个分派命令均至少有一条计时。记录包含成功、符合协议的单向请求和业务拒绝，覆盖认证 SQLite、普通设置存储测试及此前的原生采样。相同命令的不同业务分支仍需各自验收，性能也需按具体请求分布判断。[按命令列出的来源和去重结果](../../qa/resume-20261118/rpc-timing-coverage-reconciled.json)

在 r677 副本中，侍从合成缺合格供体，种族收集奖励已领；这两个请求实测都返回 2。另用满足资格的新档经 `52022` 领取一次，耗时约 52 毫秒，重复领取耗时约 17 毫秒，冷开后奖励和余额一致。战棋火炮和船舶控制两个接口在本地与 APC 5.0.5 均只返回业务拒绝。[旧档与受控新档对照](../../qa/resume-20261118/four-rpc-timing-20261120/report.md) · [固定客户端战棋动作与上游处理](../../qa/resume-20261118/warchess-cannon-ship-boundaries-20261120.md)

章节地图五个命令通过已认证的 SQLite 入口验证持久化。后宅和 Rogue Team 的补测覆盖更换皮肤、召回角色、赠送家具和查看遗物，以及无私人舞步或无活动运行时的拒绝。[章节地图样本](../../qa/resume-20261118/map-rpc-timing-20261120/report.md) · [后宅与 Rogue Team 样本](../../qa/resume-20261118/home-chess-timing-20261120/report.md)

### 刻印商店购买复测

对商品 `32000021`，报价需要的是交易前的钱包。SQLite 角色流水与当前已提交版本相同且没有待处理事件时，报价直接读已提交余额和来源。装备实例、购买条件、库存变动和通知在本次购买的候选事务中统一校验。有待处理角色事件时，报价仍按这些事件推导余额。

用同一份 r677 备份交替运行旧、新、新、旧四轮，每轮八次真实协议购买。每版各十四次连续购买，服务端处理中位数从 297.5 降到 270.7 毫秒。每轮首笔单列，旧版为 708、609 毫秒，新版为 404、572 毫秒。四轮的回包摘要和冷开摘要各自一致。这个结果仍高于快速连续点击的体验要求。[交替计时](../../qa/resume-20261118/shop-purchase-cost-20261120/quote-abba.json)

整合第五章后另跑一轮，刻印首购 542.5 毫秒，后续七笔中位数 240.4 毫秒。黑区首次改档 189.7 毫秒，后续十五笔中位数 70.3 毫秒。梦境一场结算 111.5 毫秒，两笔单领分别 99.7、96.5 毫秒，一笔全领 83.5 毫秒。均从认证请求进入服务端开始计时。[整合版本计时](../../qa/resume-20261118/shop-purchase-cost-20261120/integrated-summary.json)

另在独立源码副本验证了分区编码时缓存子树比较结果的方案。四组购买中位数只差 4.4 毫秒，主要的跨分区共享引用检查耗时仍在，保留现有编码逻辑。[分区编码实验](../../qa/resume-20261118/shop-encode-next-20261120/report.md)

黑区的另一个候选是切档时跳过任务投影。隔离档实际重放了十六笔改档，满足候选跳过条件的次数为零，任务投影本身的中位耗时约 1.2 毫秒。此项排查将后续优化重点留在角色投影和状态分区准备上。[黑区对照结果](../../qa/resume-20261118/shop-encode-next-20261120/task-projector-skip-trial.md)

## 范围与结论

本审计只读取当前工作树、已留存的 QA JSON/JSONL 证据，以及可选的 sibling lab 日志目录。路由通过 Python AST 静态检查，不导入业务模块；没有启动服务或游戏，也没有改生产代码。QA 脚本只会在显式输出目标上写审计 Markdown。

当前 `h07_local_initialization.STAGE_CONTRACT.authentication_handlers` 有 **311** 个唯一准入 ID；它只说明服务准许接收，不等于 311 个业务场景均实现或成功。静态读取覆盖 `h07_initialization._dispatch_frame`、`h07_account_snapshot._handle_extension_rpc`、`h07_gear_rpc.modules()` 注册表及其已知局部处理器，并识别到 **312** 个唯一 gateway/业务分派 selector，分布于 **92** 个模块。认证 ID 静态未映射 **0** 个，gateway ID 未映射 **0** 个。静态可分派不等于客户端页面自然可达或有效请求成功。

QA game `request_completed` 共 **9827** 条，覆盖 **96** 个命令；其中 `10050` 心跳占 **7552 (76.8%)**，其余请求 2275 条。排除心跳后 `status=ok` 的 2237 条 p50/p95/max = **0.55/637.10/10,403.31 ms**。计入原生请求、离线 RPC、合成 fixture 及本次另附的 5 个带 command 独立手测后，有计时记录的静态 command ID **268/312**，仍无 command ID 计时 **44** 个；共享 command 跨模块或业务语义，命令级记录不保证每个 owner/path 都测过。历史计时不等同于当前客户端入口实测。

QA `service-events.jsonl` 共 **347** 个文件，其中 **67** 个含 game `request_completed`；提取 10037 条 game 请求，按 instance/时间/command/duration 去重后 **9827** 条、**96** 种命令。该跨日期/副本分布 p50/p95/max = **0.38/185.10/10,403.31 ms**；另有 701 条 validation JSON 原生计时副本单独计入覆盖判断，不与此分布相加。两组均不代表 r677 当前基线。

已保存的计时显示两个不同瓶颈：r677 的冷登录路径仍以秒计；普通 H07/H08 持久化 RPC 的历史分析曾从 5–6 秒降至数百毫秒，但这些历史数据不能代表 2026-11-20 的完整路由面。H09 新玩法及多数商业入口缺少当前版本、逐 RPC 的正向端到端测量。

## 路由覆盖口径

- `authentication_handlers` 是服务端准入清单；它不等价于所有场景均已实现，也不证明有效路径返回成功。gateway handshake 与 post-login command 分开解析。
- 静态 selector 来自连接/初始化状态分派、命令比较、局部 handler 表、RPC schema 表和注册模块调用链；多模块可以共享 command，模块计数会重叠，唯一 ID 按集合去重。
- 按 h07/h08/h09 统计的族计数也会因为共享 command 跨模块而重叠，不能相加替代总唯一 ID。
- `10038/10042/10050/10200` 属于 gateway/auth/heartbeat/login initialization 生命周期；`38014/38016` 是 telemetry/stay-time。它们保留在总表中，但不按普通用户业务交易解释。
- 命令数字不保证业务语义唯一。native event table 同时列出持久化 `name`；例如 `11010` 两种签到、`20012` 三类商店、`54030/54032` 的周玩法与夺回记录按 name 区分。无 name 的独立手测只按 supplied scope 标注。
- 测试覆盖列只表示存在命名匹配的 `tests/network/test_*.py` 文件，不表示本轮运行了测试。

### 高层覆盖

| 路由族 | 唯一静态 command ID | 有 command 级计时 | 无 command 级计时 |
| --- | ---: | ---: | ---: |
| h07 | 137 | 128 | 9 |
| h08 | 124 | 103 | 21 |
| h09 | 78 | 64 | 14 |

静态路由模块中 **84/92** 个有名称匹配的网络测试文件；当前审计未执行任何测试。

### 静态路由与计时覆盖明细

| 模块/handler 来源 | command ID 数 | 明确路由 ID | 原生 game 请求样本 | 独立 RPC 样本 | 合成 fixture 计时记录 | 独立手测 ID 数 | 全局无计时的 command ID | 匹配测试文件数 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |
| `h07_account_snapshot` | 18 | 11010, 11081, 14046, 14102, 19034, 19036, 32016, 32038, 32044, 34024, 54030, 54032, 54034, 54038, 54300, 75006, 75010, 75012 | 170 | 10 | 3456 | 1 | — | 1 |
| `h07_astrolabe` | 5 | 14026, 14028, 14038, 14040, 71116 | 0 | 4 | 1 | 0 | — | 1 |
| `h07_battle_target` | 2 | 43002, 43004 | 4 | 5 | 2 | 0 | — | 1 |
| `h07_character_growth` | 9 | 14012, 14014, 14030, 14036, 14044, 14120, 46016, 46018, 46034 | 3 | 2 | 20 | 0 | — | 1 |
| `h07_chips` | 5 | 50002, 50006, 50014, 50016, 50018 | 0 | 2 | 60 | 0 | 50006, 50014, 50016 | 1 |
| `h07_client_guides` | 1 | 12112 | 0 | 0 | 48 | 0 | — | 1 |
| `h07_equipment` | 7 | 13012, 13014, 13016, 13018, 13022, 13052, 13058 | 1 | 7 | 76 | 0 | 13022 | 4 |
| `h07_equipment_enchant` | 7 | 13028, 13030, 13032, 13034, 13044, 13046, 13060 | 0 | 20 | 50 | 0 | 13032, 13034 | 1 |
| `h07_equipment_plans` | 4 | 13026, 13036, 13038, 13040 | 3 | 15 | 5 | 0 | — | 0 |
| `h07_formations` | 3 | 63000, 63002, 63010 | 4 | 3 | 0 | 0 | — | 1 |
| `h07_gear_rpc` | 11 | 42002, 58018, 58100, 58102, 58104, 58106, 58114, 58138, 58164, 58166, 58186 | 23 | 2 | 38 | 0 | — | 1 |
| `h07_hero_fragment_exchange` | 2 | 14016, 14032 | 1 | 0 | 0 | 0 | 14016 | 1 |
| `h07_initialization` | 14 | 10038, 10042, 10050, 10200, 12026, 14034, 14042, 19036, 27012, 32054, 32108, 32132, 38014, 38016 | 9185 | 24 | 4033 | 1 | — | 1 |
| `h07_local_resources` | 5 | 12046, 15012, 15016, 17012, 67012 | 6 | 0 | 22 | 0 | — | 1 |
| `h07_mail_attachments` | 2 | 30004, 30006 | 5 | 8 | 83 | 0 | 30006 | 1 |
| `h07_mimir_plans` | 4 | 50008, 50010, 50012, 50014 | 0 | 4 | 10 | 0 | 50014 | 0 |
| `h07_navigation` | 7 | 14106, 14108, 30002, 30008, 30014, 30020, 30022 | 141 | 2 | 185 | 0 | — | 1 |
| `h07_passport` | 4 | 34030, 34032, 34034, 34036 | 1 | 0 | 241 | 0 | — | 3 |
| `h07_progression` | 4 | 12002, 14104, 73016, 73020 | 1 | 0 | 517 | 0 | — | 1 |
| `h07_role_collections` | 2 | 52004, 52014 | 0 | 0 | 200 | 0 | — | 0 |
| `h07_role_transactions` | 6 | 14100, 71106, 71108, 71114, 73012, 73014 | 0 | 0 | 981 | 0 | — | 1 |
| `h07_servant_exchange` | 2 | 46030, 46032 | 1 | 0 | 0 | 0 | 46030 | 1 |
| `h07_servants` | 3 | 46012, 46014, 46020 | 0 | 0 | 90 | 0 | — | 1 |
| `h07_station` | 5 | 67002, 67004, 67006, 67008, 67010 | 0 | 74 | 121 | 0 | — | 3 |
| `h07_station_shop` | 1 | 20012 | 37 | 0 | 13 | 1 | — | 1 |
| `h07_task_rewards` | 3 | 28010, 28014, 28016 | 5 | 4 | 1141 | 0 | — | 1 |
| `h07_trust_exchange` | 1 | 73010 | 1 | 0 | 0 | 0 | — | 1 |
| `h07_weapon_modules` | 2 | 14116, 14118 | 2 | 0 | 0 | 0 | — | 1 |
| `h08_accumulate_sign` | 2 | 17028, 17030 | 20 | 0 | 1 | 0 | — | 1 |
| `h08_achievement` | 2 | 53004, 53006 | 4 | 0 | 3 | 0 | — | 1 |
| `h08_activity_point_rewards` | 1 | 60054 | 0 | 0 | 30 | 0 | — | 1 |
| `h08_backhome_details` | 3 | 58002, 58054, 58058 | 82 | 0 | 14 | 0 | — | 1 |
| `h08_battle_preferences` | 1 | 13054 | 0 | 0 | 5 | 0 | — | 0 |
| `h08_canteen_business` | 3 | 58104, 58106, 58114 | 10 | 0 | 11 | 0 | — | 0 |
| `h08_canteen_claim` | 5 | 58012, 58018, 58100, 58102, 58138 | 13 | 0 | 14 | 0 | — | 1 |
| `h08_captured_queries` | 7 | 15024, 19030, 32042, 56002, 58180, 58216, 69002 | 34 | 0 | 26 | 0 | — | 1 |
| `h08_captured_selections` | 2 | 44016, 44024 | 35 | 0 | 9 | 1 | — | 1 |
| `h08_chapter19_map` | 5 | 24030, 24032, 24034, 24036, 24038 | 0 | 0 | 4 | 0 | 24034, 24036, 24038 | 0 |
| `h08_chapter_rewards` | 1 | 24014 | 0 | 0 | 4 | 0 | — | 0 |
| `h08_chapter_v2_map` | 4 | 24062, 24064, 24066, 24068 | 0 | 0 | 3 | 0 | 24062, 24068 | 0 |
| `h08_combo_skill_upgrade` | 1 | 73018 | 0 | 0 | 0 | 0 | 73018 | 1 |
| `h08_configured_shop` | 1 | 20012 | 37 | 0 | 13 | 1 | — | 1 |
| `h08_daily_shop` | 3 | 20012, 20014, 20016 | 39 | 0 | 16 | 1 | — | 1 |
| `h08_dance_sequences` | 1 | 58200 | 0 | 0 | 0 | 0 | 58200 | 1 |
| `h08_diamond_exchange` | 1 | 15020 | 1 | 0 | 0 | 0 | — | 1 |
| `h08_dorm_layout` | 1 | 58010 | 2 | 0 | 0 | 0 | — | 1 |
| `h08_dorm_preferences` | 6 | 58126, 58130, 58132, 58134, 58136, 58218 | 0 | 0 | 7 | 0 | 58126, 58134, 58136, 58218 | 1 |
| `h08_draw_queries` | 5 | 16010, 16012, 16016, 16018, 16020 | 28 | 0 | 44 | 0 | — | 1 |
| `h08_equipment_decompose` | 1 | 13024 | 1 | 0 | 0 | 0 | — | 1 |
| `h08_expired_materials` | 1 | 17018 | 1 | 0 | 32 | 0 | — | 1 |
| `h08_gm` | 2 | 19034, 19036 | 67 | 0 | 50 | 0 | — | 1 |
| `h08_hall_interaction` | 1 | 32054 | 1 | 24 | 54 | 0 | — | 2 |
| `h08_idol_pve` | 3 | 58164, 58166, 58186 | 1 | 0 | 3 | 0 | — | 1 |
| `h08_item_exchange` | 1 | 15022 | 2 | 0 | 0 | 0 | — | 1 |
| `h08_item_use` | 1 | 17012 | 5 | 0 | 14 | 0 | — | 1 |
| `h08_joint_rotation` | 1 | 42004 | 0 | 0 | 26 | 0 | — | 1 |
| `h08_letter_read_marks` | 1 | 30018 | 3 | 0 | 0 | 0 | — | 1 |
| `h08_loading_preferences` | 2 | 52016, 52018 | 3 | 0 | 0 | 0 | — | 1 |
| `h08_month_card_tip` | 2 | 34110, 34116 | 0 | 0 | 4 | 0 | — | 1 |
| `h08_newbie_level_rewards` | 1 | 59004 | 0 | 0 | 2 | 0 | — | 1 |
| `h08_normal_guides` | 1 | 12012 | 6 | 0 | 0 | 0 | — | 1 |
| `h08_oath_story_reads` | 4 | 14510, 14512, 14514, 14516 | 0 | 0 | 0 | 0 | 14510, 14512, 14514, 14516 | 1 |
| `h08_polyhedron_redpoint` | 1 | 18034 | 1 | 0 | 0 | 0 | — | 1 |
| `h08_profile` | 10 | 23012, 32012, 32014, 32032, 32034, 32038, 32056, 32114, 32116, 32120 | 3 | 0 | 118 | 0 | — | 1 |
| `h08_race_collect` | 1 | 52022 | 0 | 0 | 0 | 0 | 52022 | 1 |
| `h08_recharge_rewards` | 2 | 34012, 34118 | 0 | 0 | 0 | 0 | 34012, 34118 | 1 |
| `h08_relation_story_rewards` | 1 | 73022 | 1 | 0 | 0 | 0 | — | 1 |
| `h08_rogue_collection` | 1 | 88312 | 0 | 0 | 0 | 0 | 88312 | 1 |
| `h08_seizure_battle` | 5 | 54030, 54032, 54034, 54038, 54300 | 56 | 2 | 2939 | 1 | — | 1 |
| `h08_seizure_rewards` | 1 | 35014 | 0 | 1 | 46 | 0 | — | 1 |
| `h08_shop_read_marks` | 1 | 20020 | 0 | 0 | 1 | 0 | — | 1 |
| `h08_skin_story_rewards` | 1 | 68156 | 0 | 0 | 0 | 0 | 68156 | 1 |
| `h08_story_chat` | 4 | 91002, 91006, 91014, 91016 | 12 | 0 | 125 | 0 | — | 1 |
| `h08_transition` | 2 | 14112, 14114 | 30 | 0 | 0 | 0 | — | 1 |
| `h08_unclaimed_tips` | 1 | 12024 | 0 | 0 | 0 | 0 | 12024 | 1 |
| `h08_weekly_modes` | 18 | 44010, 44012, 44014, 44016, 44024, 44026, 44028, 44030, 45004, 45006, 45102, 45104, 45106, 45108, 45110, 45112, 45202, 45204 | 63 | 0 | 58 | 2 | — | 1 |
| `h08_weekly_read_marks` | 2 | 44014, 44032 | 0 | 0 | 2 | 0 | — | 1 |
| `h09_ash_adapter` | 1 | 12120 | 0 | 0 | 7 | 0 | — | 6 |
| `h09_core_challenge_adapter` | 17 | 89014, 89016, 89018, 89022, 89026, 89028, 89030, 89034, 89036, 89038, 89432, 89434, 89436, 89438, 89802, 89804, 89806 | 0 | 0 | 80 | 0 | — | 2 |
| `h09_core_normal_adapter` | 3 | 75006, 75010, 75012 | 0 | 0 | 12 | 0 | — | 4 |
| `h09_hero_appearance` | 2 | 14110, 14122 | 0 | 0 | 2 | 0 | — | 1 |
| `h09_hodur_adapter` | 3 | 89422, 89424, 89426 | 0 | 0 | 12 | 0 | — | 6 |
| `h09_newbie_sign` | 2 | 59002, 59006 | 0 | 0 | 31 | 0 | — | 1 |
| `h09_newbie_v3_adapter` | 3 | 59004, 59012, 59014 | 0 | 0 | 21 | 0 | — | 16 |
| `h09_osiris_adapter` | 1 | 60054 | 0 | 0 | 30 | 0 | — | 8 |
| `h09_pinball_adapter` | 2 | 89402, 89404 | 0 | 0 | 29 | 0 | — | 5 |
| `h09_polyhedron_adapter` | 19 | 18010, 18012, 18014, 18016, 18018, 18020, 18022, 18024, 18026, 18028, 18030, 18032, 18034, 66000, 66002, 66004, 66034, 66036, 66038 | 1 | 0 | 71 | 0 | 18024, 18026, 18028, 18030, 18032, 66002, 66004, 66034, 66036, 66038 | 5 |
| `h09_resident_music` | 2 | 61048, 61050 | 0 | 0 | 6 | 0 | — | 1 |
| `h09_rogueteam_adapter` | 16 | 60054, 88004, 88008, 88024, 88030, 88100, 88102, 88200, 88202, 88212, 88218, 88222, 88224, 88300, 88306, 88316 | 0 | 0 | 251 | 0 | 88202, 88224 | 50 |
| `h09_skuld_adapter` | 3 | 24052, 24054, 60054 | 0 | 0 | 79 | 0 | — | 7 |
| `h09_warchess` | 6 | 49002, 49004, 49006, 49008, 49016, 49024 | 0 | 0 | 80 | 0 | 49016, 49024 | 7 |
| `h09_warchess_adapter` | 4 | 49002, 49006, 49016, 49024 | 0 | 0 | 57 | 0 | 49016, 49024 | 7 |

### 准入表中未映射到静态 selector 的 ID

—

gateway_handlers 未映射：—。目前两组均无静态未映射 ID；此前读取器遗漏的局部 callable 字典、`getattr(frame, 'command')` selector、会话分派和 Gear 子处理器已纳入本版 AST 扫描。

| 路由层 | 唯一 ID | 命令 ID | 说明 |
| --- | ---: | --- | --- |
| session/gateway/auth/login lifecycle | 4 | 10038, 10042, 10050, 10200 | 包含 gateway handler `10038, 10050`；`10050` 与认证准入重合。 |
| post-login initialization ack/push | 8 | 12026, 14034, 14042, 19036, 27012, 32054, 32108, 32132 | 本地确认、通知回执和初始化选择回调；按实际 event name 区分用途。 |
| telemetry/stay-time | 2 | 38014, 38016 | 分别为遥测和停留时长入口。 |


## 已有耗时分布

原生服务请求日志中的 `duration_ms` 含服务端排队、处理和发送路径；它不是 UI 端到端时间。离线 direct RPC 样本调用业务/编解码/持久化路径，不包含客户端动画、网络传输或页面停顿。不同证据版本与资格状态不应直接当成同一基线。分位数采用 nearest-rank。

原生请求汇总：9827 条，状态统计 `{'ok': 9789, 'rejected': 38}`；全体 min/p50/p95/max = **0.05/0.38/185.10/10,403.31 ms**。排除 `10050` 心跳后的 2275 条请求，min/p50/p95/max = **0.05/0.55/633.43/10,403.31 ms**。两组都跨日期和副本，只用于查看已存档分布，不是 r677/r705 SLA。

### 原生服务请求：按命令

| 请求 command | 样本数 | p50 ms | p95 ms | max ms | status counts | 日志 event name | 静态路由归属 |
| ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| 10038 | 68 | 0.64 | 1.05 | 1.48 | {'ok': 68} | gateway_relogin_ticket_issued; new_session_ticket_issued | `h07_initialization` |
| 10042 | 68 | 0.60 | 2.08 | 2.45 | {'ok': 68} | local_auth_accepted | `h07_initialization` |
| 10050 | 7552 | 0.37 | 144.74 | 4,845.91 | {'ok': 7552} | heartbeat_replied | `h07_initialization` |
| 10200 | 68 | 488.85 | 5,573.61 | 10,403.31 | {'ok': 68} | initialization_batch_ready | `h07_initialization` |
| 11010 | 31 | 1,238.84 | 3,538.80 | 3,609.17 | {'ok': 30, 'rejected': 1} | daily_sign_claimed; settings-store-candidate-invalid; seven_day_sign_claimed | `h07_account_snapshot` |
| 12002 | 1 | 3.52 | 3.52 | 3.52 | {'rejected': 1} | business_operation_rejected | `h07_progression` |
| 12012 | 6 | 0.50 | 0.83 | 0.83 | {'rejected': 6} | business_contract_pending | `h08_normal_guides` |
| 13018 | 1 | 637.10 | 637.10 | 637.10 | {'ok': 1} | equipment_updated | `h07_equipment` |
| 13024 | 1 | 417.55 | 417.55 | 417.55 | {'ok': 1} | equipment_decomposed | `h08_equipment_decompose` |
| 13026 | 1 | 703.16 | 703.16 | 703.16 | {'ok': 1} | equipment_updated | `h07_equipment_plans` |
| 13036 | 1 | 677.28 | 677.28 | 677.28 | {'ok': 1} | equipment_updated | `h07_equipment_plans` |
| 13040 | 1 | 439.50 | 439.50 | 439.50 | {'ok': 1} | equipment_updated | `h07_equipment_plans` |
| 14012 | 1 | 2,434.94 | 2,434.94 | 2,434.94 | {'ok': 1} | growth_updated | `h07_character_growth` |
| 14014 | 1 | 1,651.55 | 1,651.55 | 1,651.55 | {'ok': 1} | growth_updated | `h07_character_growth` |
| 14030 | 1 | 1,821.87 | 1,821.87 | 1,821.87 | {'ok': 1} | growth_updated | `h07_character_growth` |
| 14032 | 1 | 241.29 | 241.29 | 241.29 | {'ok': 1} | hero_fragments_exchanged | `h07_hero_fragment_exchange` |
| 14034 | 3 | 28.01 | 31.70 | 31.70 | {'ok': 3} | owned_skin_selected | `h07_initialization` |
| 14042 | 11 | 0.55 | 0.69 | 0.69 | {'ok': 11} | local_hero_info_acknowledged | `h07_initialization` |
| 14046 | 1 | 27.79 | 27.79 | 27.79 | {'ok': 1} | owned_battle_skin_selected | `h07_account_snapshot` |
| 14106 | 1 | 95.77 | 95.77 | 95.77 | {'ok': 1} | owned_hero_favorited | `h07_navigation` |
| 14112 | 3 | 554.36 | 643.94 | 643.94 | {'ok': 3} | transition_updated | `h08_transition` |
| 14114 | 27 | 453.38 | 699.90 | 5,630.49 | {'ok': 27} | transition_updated | `h08_transition` |
| 14116 | 1 | 481.03 | 481.03 | 481.03 | {'ok': 1} | weapon_module_upgraded | `h07_weapon_modules` |
| 14118 | 1 | 3,722.38 | 3,722.38 | 3,722.38 | {'ok': 1} | module_material_resolved | `h07_weapon_modules` |
| 15012 | 1 | 340.75 | 340.75 | 340.75 | {'ok': 1} | local_resource_updated | `h07_local_resources` |
| 15020 | 1 | 3,930.07 | 3,930.07 | 3,930.07 | {'ok': 1} | diamonds_exchanged | `h08_diamond_exchange` |
| 15022 | 2 | 261.06 | 340.85 | 340.85 | {'ok': 2} | materials_exchanged | `h08_item_exchange` |
| 15024 | 1 | 0.28 | 0.28 | 0.28 | {'ok': 1} | expired_currency_prompt_cleared | `h08_captured_queries` |
| 16012 | 14 | 238.10 | 4,534.06 | 4,534.06 | {'ok': 14} | draw_history_local_seed_query | `h08_draw_queries` |
| 16016 | 5 | 574.17 | 771.19 | 771.19 | {'ok': 5} | draw_up_selection_updated | `h08_draw_queries` |
| 16018 | 9 | 234.01 | 356.72 | 356.72 | {'rejected': 1, 'ok': 8} | draw_pool_details_local_projection; draw_pool_details_not_configured | `h08_draw_queries` |
| 17012 | 5 | 222.14 | 441.85 | 441.85 | {'ok': 4, 'rejected': 1} | ordinary_item_use_rejected; ordinary_item_used | `h07_local_resources`, `h08_item_use` |
| 17018 | 1 | 150.70 | 150.70 | 150.70 | {'ok': 1} | expired_materials_claimed | `h08_expired_materials` |
| 17028 | 20 | 276.73 | 3,482.87 | 3,714.66 | {'ok': 20} | accumulate_sign_opened | `h08_accumulate_sign` |
| 18034 | 1 | 271.37 | 271.37 | 271.37 | {'ok': 1} | polyhedron_redpoint_cleared | `h08_polyhedron_redpoint`, `h09_polyhedron_adapter` |
| 19030 | 1 | 0.21 | 0.21 | 0.21 | {'ok': 1} | friends_refresh_local_acknowledged | `h08_captured_queries` |
| 19036 | 67 | 3.13 | 50.56 | 239.42 | {'ok': 67} | gm_chat_cache_acknowledged; gm_chat_unknown_ack_ignored | `h07_account_snapshot`, `h07_initialization`, `h08_gm` |
| 20012 | 37 | 1,751.91 | 3,005.04 | 3,977.53 | {'ok': 32, 'rejected': 5} | configured_shop_rejected; configured_shop_updated; daily_shop_updated; station_shop_rejected; +1 names | `h07_station_shop`, `h08_configured_shop`, `h08_daily_shop` |
| 20014 | 2 | 251.02 | 353.81 | 353.81 | {'ok': 2} | daily_shop_updated | `h08_daily_shop` |
| 27012 | 411 | 0.41 | 1.32 | 417.19 | {'ok': 411} | chat_ui_notification_local_accepted; local_chat_room_created | `h07_initialization` |
| 28010 | 2 | 281.39 | 4,056.69 | 4,056.69 | {'ok': 2} | local_task_claimed | `h07_task_rewards` |
| 28014 | 3 | 303.74 | 341.35 | 341.35 | {'ok': 3} | local_daily_task_batch_claimed | `h07_task_rewards` |
| 30002 | 44 | 4.77 | 6.04 | 108.29 | {'ok': 44} | local_mail_list_served | `h07_navigation` |
| 30004 | 5 | 347.71 | 2,278.24 | 2,278.24 | {'ok': 5} | mail_attachment_batch_claimed; mail_attachment_claimed | `h07_mail_attachments` |
| 30008 | 49 | 10.97 | 16.13 | 24.27 | {'ok': 49} | local_mail_detail_read | `h07_navigation` |
| 30018 | 3 | 227.52 | 383.98 | 383.98 | {'ok': 3} | letter_read_mark_updated | `h08_letter_read_marks` |
| 30020 | 44 | 3.28 | 4.44 | 4.96 | {'ok': 44} | local_collect_mail_list_served | `h07_navigation` |
| 30022 | 3 | 3.34 | 3.84 | 3.84 | {'ok': 3} | local_collect_mail_detail_served | `h07_navigation` |
| 32032 | 1 | 147.84 | 147.84 | 147.84 | {'ok': 1} | profile_updated | `h08_profile` |
| 32034 | 2 | 203.87 | 209.97 | 209.97 | {'ok': 2} | profile_updated | `h08_profile` |
| 32054 | 1 | 374.06 | 374.06 | 374.06 | {'ok': 1} | hall_interaction_recorded | `h07_initialization`, `h08_hall_interaction` |
| 32132 | 234 | 3.55 | 84.71 | 513.93 | {'ok': 234} | owned_poster_selection_confirmed | `h07_initialization` |
| 34024 | 15 | 303.87 | 3,189.99 | 3,189.99 | {'ok': 15} | monthly_card_claimed | `h07_account_snapshot` |
| 34034 | 1 | 177.18 | 177.18 | 177.18 | {'ok': 1} | local_passport_bulk_reward_claimed | `h07_passport` |
| 38014 | 510 | 0.31 | 82.95 | 487.91 | {'ok': 510} | local_telemetry_discarded | `h07_initialization` |
| 38016 | 192 | 0.28 | 0.42 | 230.72 | {'ok': 192} | local_stay_time_discarded | `h07_initialization` |
| 43002 | 4 | 39.98 | 512.59 | 512.59 | {'ok': 4} | battle_target_read | `h07_battle_target` |
| 44016 | 1 | 191.03 | 191.03 | 191.03 | {'ok': 1} | mythic_difficulty_updated | `h08_captured_selections`, `h08_weekly_modes` |
| 44024 | 34 | 349.89 | 2,833.75 | 2,948.28 | {'ok': 34} | mythic_difficulty_updated; weekly_black_zone_selected | `h08_captured_selections`, `h08_weekly_modes` |
| 44028 | 6 | 435.12 | 2,488.09 | 2,488.09 | {'ok': 3, 'rejected': 3} | business_contract_pending; weekly_mode_business_rejected; weekly_reward_claimed | `h08_weekly_modes` |
| 44030 | 3 | 347.85 | 405.57 | 405.57 | {'ok': 3} | weekly_reward_claimed; weekly_reward_empty | `h08_weekly_modes` |
| 45102 | 4 | 0.59 | 2,409.11 | 2,409.11 | {'rejected': 2, 'ok': 2} | weekly_mode_business_rejected; weekly_reward_claimed | `h08_weekly_modes` |
| 45104 | 8 | 282.00 | 2,700.09 | 2,700.09 | {'ok': 8} | weekly_boss_selected | `h08_weekly_modes` |
| 45106 | 2 | 0.51 | 158.70 | 158.70 | {'rejected': 1, 'ok': 1} | business_contract_pending; weekly_boss_reset | `h08_weekly_modes` |
| 45112 | 4 | 361.49 | 2,683.45 | 2,683.45 | {'ok': 4} | weekly_reward_claimed | `h08_weekly_modes` |
| 45202 | 1 | 252.06 | 252.06 | 252.06 | {'ok': 1} | weekly_mode_selected | `h08_weekly_modes` |
| 46032 | 1 | 1,847.18 | 1,847.18 | 1,847.18 | {'ok': 1} | servant_updated | `h07_servant_exchange` |
| 52016 | 1 | 422.75 | 422.75 | 422.75 | {'ok': 1} | loading_preferences_updated | `h08_loading_preferences` |
| 52018 | 2 | 240.65 | 243.66 | 243.66 | {'ok': 2} | loading_preferences_updated | `h08_loading_preferences` |
| 53004 | 4 | 208.60 | 326.16 | 326.16 | {'ok': 4} | achievement_updated | `h08_achievement` |
| 54030 | 19 | 54.67 | 5,192.79 | 5,192.79 | {'ok': 18, 'rejected': 1} | seizure_battle_replied; weekly_battle_entry_rejected; weekly_mode_battle_replied | `h07_account_snapshot`, `h08_seizure_battle` |
| 54032 | 18 | 142.10 | 2,792.29 | 2,792.29 | {'ok': 18} | seizure_battle_replied; weekly_mode_battle_replied | `h07_account_snapshot`, `h08_seizure_battle` |
| 54038 | 1 | 1,416.29 | 1,416.29 | 1,416.29 | {'ok': 1} | seizure_battle_replied | `h07_account_snapshot`, `h08_seizure_battle` |
| 54300 | 18 | 2.01 | 231.74 | 231.74 | {'ok': 18} | battle_telemetry_accepted; battle_telemetry_discarded | `h07_account_snapshot`, `h08_seizure_battle` |
| 56002 | 8 | 0.07 | 0.23 | 0.23 | {'ok': 8} | captured_red_point_notification_consumed; unsupported_red_point_notification_discarded | `h08_captured_queries` |
| 58002 | 17 | 297.18 | 2,752.74 | 2,752.74 | {'ok': 15, 'rejected': 2} | backhome_details_served; business_contract_pending | `h08_backhome_details` |
| 58010 | 2 | 139.61 | 155.24 | 155.24 | {'ok': 2} | dorm_layout_saved | `h08_dorm_layout` |
| 58012 | 1 | 317.53 | 317.53 | 317.53 | {'ok': 1} | dorm_hero_lock_updated | `h08_canteen_claim` |
| 58018 | 1 | 180.70 | 180.70 | 180.70 | {'ok': 1} | canteen_task_claimed | `h07_gear_rpc`, `h08_canteen_claim` |
| 58054 | 11 | 249.23 | 336.71 | 336.71 | {'ok': 10, 'rejected': 1} | backhome_room_like_queried; unsupported-client-command | `h08_backhome_details` |
| 58058 | 54 | 0.38 | 0.66 | 0.73 | {'ok': 53, 'rejected': 1} | backhome_visit_local_empty; unsupported-client-command | `h08_backhome_details` |
| 58100 | 1 | 205.83 | 205.83 | 205.83 | {'rejected': 1} | local_gear_rejected | `h07_gear_rpc`, `h08_canteen_claim` |
| 58102 | 9 | 318.80 | 468.54 | 468.54 | {'rejected': 3, 'ok': 6} | canteen_task_cancelled; canteen_task_dispatched; local_gear_rejected | `h07_gear_rpc`, `h08_canteen_claim` |
| 58104 | 1 | 167.96 | 167.96 | 167.96 | {'ok': 1} | canteen_job_set | `h07_gear_rpc`, `h08_canteen_business` |
| 58106 | 3 | 225.30 | 228.68 | 228.68 | {'ok': 2, 'rejected': 1} | business_contract_pending; canteen_business_claimed | `h07_gear_rpc`, `h08_canteen_business` |
| 58114 | 6 | 183.46 | 188.78 | 188.78 | {'ok': 6} | canteen_menu_set | `h07_gear_rpc`, `h08_canteen_business` |
| 58138 | 1 | 329.09 | 329.09 | 329.09 | {'ok': 1} | dorm_hero_lock_updated | `h07_gear_rpc`, `h08_canteen_claim` |
| 58180 | 5 | 0.42 | 0.56 | 0.56 | {'ok': 5} | local_cricket_opponents_empty | `h08_captured_queries` |
| 58186 | 1 | 0.59 | 0.59 | 0.59 | {'rejected': 1} | business_contract_pending | `h07_gear_rpc`, `h08_idol_pve` |
| 58216 | 3 | 0.46 | 0.48 | 0.48 | {'ok': 3} | local_shared_dance_statistics_empty | `h08_captured_queries` |
| 63000 | 4 | 0.61 | 421.05 | 421.05 | {'ok': 2, 'rejected': 2} | business_contract_pending; formation_updated | `h07_formations` |
| 69002 | 16 | 41.60 | 452.45 | 452.45 | {'ok': 12, 'rejected': 4} | mythic_rank_query_branch_not_supported; mythic_rank_unranked_local_query | `h08_captured_queries` |
| 73010 | 1 | 529.43 | 529.43 | 529.43 | {'ok': 1} | trust_gifts_exchanged | `h07_trust_exchange` |
| 73022 | 1 | 261.72 | 261.72 | 261.72 | {'ok': 1} | relation_story_reward_claimed | `h08_relation_story_rewards` |
| 91002 | 1 | 227.64 | 227.64 | 227.64 | {'ok': 1} | story_chat_updated | `h08_story_chat` |
| 91014 | 11 | 214.35 | 316.71 | 316.71 | {'ok': 11} | story_chat_updated | `h08_story_chat` |

### 共用 command 的 event name 耗时拆分

只列 raw service event 中一个 command 对应多个 `name` 的组。这样保留商店、签到、玩法或拒绝分支的语义差异；无 `name` 的独立手测仍在上节按提供的玩法上下文单列。

| command | event name | 样本数 | p50 ms | p95 ms | max ms | status counts |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 10038 | gateway_relogin_ticket_issued | 1 | 0.57 | 0.57 | 0.57 | {'ok': 1} |
| 10038 | new_session_ticket_issued | 67 | 0.64 | 1.05 | 1.48 | {'ok': 67} |
| 11010 | daily_sign_claimed | 15 | 62.67 | 2,308.70 | 2,308.70 | {'ok': 15} |
| 11010 | settings-store-candidate-invalid | 1 | 2,158.96 | 2,158.96 | 2,158.96 | {'rejected': 1} |
| 11010 | seven_day_sign_claimed | 15 | 2,327.50 | 3,609.17 | 3,609.17 | {'ok': 15} |
| 16018 | draw_pool_details_local_projection | 8 | 234.01 | 356.72 | 356.72 | {'ok': 8} |
| 16018 | draw_pool_details_not_configured | 1 | 0.33 | 0.33 | 0.33 | {'rejected': 1} |
| 17012 | ordinary_item_use_rejected | 1 | 0.66 | 0.66 | 0.66 | {'rejected': 1} |
| 17012 | ordinary_item_used | 4 | 222.14 | 441.85 | 441.85 | {'ok': 4} |
| 19036 | gm_chat_cache_acknowledged | 1 | 26.12 | 26.12 | 26.12 | {'ok': 1} |
| 19036 | gm_chat_unknown_ack_ignored | 66 | 3.13 | 50.56 | 239.42 | {'ok': 66} |
| 20012 | configured_shop_rejected | 4 | 123.46 | 312.37 | 312.37 | {'rejected': 4} |
| 20012 | configured_shop_updated | 18 | 2,081.69 | 3,005.04 | 3,005.04 | {'ok': 18} |
| 20012 | daily_shop_updated | 4 | 285.96 | 745.29 | 745.29 | {'ok': 4} |
| 20012 | station_shop_rejected | 1 | 0.52 | 0.52 | 0.52 | {'rejected': 1} |
| 20012 | station_shop_updated | 10 | 1,731.81 | 3,977.53 | 3,977.53 | {'ok': 10} |
| 27012 | chat_ui_notification_local_accepted | 176 | 0.25 | 0.81 | 407.39 | {'ok': 176} |
| 27012 | local_chat_room_created | 235 | 0.49 | 51.19 | 417.19 | {'ok': 235} |
| 30004 | mail_attachment_batch_claimed | 1 | 152.61 | 152.61 | 152.61 | {'ok': 1} |
| 30004 | mail_attachment_claimed | 4 | 347.71 | 2,278.24 | 2,278.24 | {'ok': 4} |
| 44024 | mythic_difficulty_updated | 3 | 196.65 | 243.04 | 243.04 | {'ok': 3} |
| 44024 | weekly_black_zone_selected | 31 | 354.61 | 2,833.75 | 2,948.28 | {'ok': 31} |
| 44028 | business_contract_pending | 1 | 0.40 | 0.40 | 0.40 | {'rejected': 1} |
| 44028 | weekly_mode_business_rejected | 2 | 435.12 | 554.35 | 554.35 | {'rejected': 2} |
| 44028 | weekly_reward_claimed | 3 | 1,648.57 | 2,488.09 | 2,488.09 | {'ok': 3} |
| 44030 | weekly_reward_claimed | 2 | 193.69 | 347.85 | 347.85 | {'ok': 2} |
| 44030 | weekly_reward_empty | 1 | 405.57 | 405.57 | 405.57 | {'ok': 1} |
| 45102 | weekly_mode_business_rejected | 2 | 0.38 | 0.59 | 0.59 | {'rejected': 2} |
| 45102 | weekly_reward_claimed | 2 | 285.36 | 2,409.11 | 2,409.11 | {'ok': 2} |
| 45106 | business_contract_pending | 1 | 0.51 | 0.51 | 0.51 | {'rejected': 1} |
| 45106 | weekly_boss_reset | 1 | 158.70 | 158.70 | 158.70 | {'ok': 1} |
| 54030 | seizure_battle_replied | 4 | 82.45 | 5,192.79 | 5,192.79 | {'ok': 4} |
| 54030 | weekly_battle_entry_rejected | 1 | 34.98 | 34.98 | 34.98 | {'rejected': 1} |
| 54030 | weekly_mode_battle_replied | 14 | 51.04 | 659.50 | 659.50 | {'ok': 14} |
| 54032 | seizure_battle_replied | 4 | 0.36 | 700.27 | 700.27 | {'ok': 4} |
| 54032 | weekly_mode_battle_replied | 14 | 186.88 | 2,792.29 | 2,792.29 | {'ok': 14} |
| 54300 | battle_telemetry_accepted | 16 | 2.12 | 231.74 | 231.74 | {'ok': 16} |
| 54300 | battle_telemetry_discarded | 2 | 0.91 | 1.07 | 1.07 | {'ok': 2} |
| 56002 | captured_red_point_notification_consumed | 6 | 0.07 | 0.23 | 0.23 | {'ok': 6} |
| 56002 | unsupported_red_point_notification_discarded | 2 | 0.05 | 0.13 | 0.13 | {'ok': 2} |
| 58002 | backhome_details_served | 15 | 301.02 | 2,752.74 | 2,752.74 | {'ok': 15} |
| 58002 | business_contract_pending | 2 | 0.50 | 0.56 | 0.56 | {'rejected': 2} |
| 58054 | backhome_room_like_queried | 10 | 249.23 | 336.71 | 336.71 | {'ok': 10} |
| 58054 | unsupported-client-command | 1 | 0.23 | 0.23 | 0.23 | {'rejected': 1} |
| 58058 | backhome_visit_local_empty | 53 | 0.38 | 0.66 | 0.73 | {'ok': 53} |
| 58058 | unsupported-client-command | 1 | 0.21 | 0.21 | 0.21 | {'rejected': 1} |
| 58102 | canteen_task_cancelled | 3 | 401.84 | 468.54 | 468.54 | {'ok': 3} |
| 58102 | canteen_task_dispatched | 3 | 327.03 | 434.96 | 434.96 | {'ok': 3} |
| 58102 | local_gear_rejected | 3 | 159.11 | 278.29 | 278.29 | {'rejected': 3} |
| 58106 | business_contract_pending | 1 | 0.64 | 0.64 | 0.64 | {'rejected': 1} |
| 58106 | canteen_business_claimed | 2 | 225.30 | 228.68 | 228.68 | {'ok': 2} |
| 63000 | business_contract_pending | 2 | 0.54 | 0.61 | 0.61 | {'rejected': 2} |
| 63000 | formation_updated | 2 | 144.89 | 421.05 | 421.05 | {'ok': 2} |
| 69002 | mythic_rank_query_branch_not_supported | 4 | 0.31 | 294.54 | 294.54 | {'rejected': 4} |
| 69002 | mythic_rank_unranked_local_query | 12 | 42.30 | 452.45 | 452.45 | {'ok': 12} |

### 离线直接 RPC 耗时证据：按命令

表中仅包含非合成 fixture 的 `rpc_ms`/`ms` 记录，来自多个时间点和隔离副本；不合并成单一当前版本 SLA。没有 `command` 字段的 provider 初始化/冷回放微基准另见下面的基线说明。

| command | 记录条数 | p50 ms | p95 ms | max ms | 证据文件 |
| ---: | ---: | ---: | ---: | ---: | --- |
| 11010 | 4 | 33.81 | 2,329.91 | 2,329.91 | `real-after.json`, `real-before.json` |
| 13014 | 1 | 828.98 | 828.98 | 828.98 | `native-fixes-26.json` |
| 13016 | 6 | 1,003.37 | 5,174.35 | 5,174.35 | `rpc-performance-23.json`, `real-after.json`, `real-before.json`, +1 files |
| 13026 | 4 | 443.24 | 823.01 | 823.01 | `loadout-settings-integration-30.json`, `real-after.json`, `real-before.json` |
| 13028 | 4 | 204.26 | 6,004.73 | 6,004.73 | `rpc-performance-23.json`, `parity-benchmark.json` |
| 13030 | 4 | 210.73 | 6,230.92 | 6,230.92 | `rpc-performance-23.json`, `parity-benchmark.json` |
| 13036 | 3 | 393.27 | 1,149.27 | 1,149.27 | `loadout-settings-integration-30.json`, `real-after.json`, `real-before.json` |
| 13038 | 7 | 1,723.59 | 2,386.61 | 2,386.61 | `equipment-plan-rename-31.json`, `loadout-settings-integration-30.json`, `seizure-rewards-32.json` |
| 13040 | 1 | 360.82 | 360.82 | 360.82 | `loadout-settings-integration-30.json` |
| 13044 | 4 | 298.84 | 5,668.21 | 5,668.21 | `rpc-performance-23.json`, `parity-benchmark.json` |
| 13046 | 8 | 277.99 | 6,854.26 | 6,854.26 | `rpc-performance-23.json`, `parity-benchmark.json` |
| 14014 | 2 | 1,286.98 | 2,053.04 | 2,053.04 | `real-after.json`, `real-before.json` |
| 14026 | 1 | 1,076.22 | 1,076.22 | 1,076.22 | `loadout-settings-integration-30.json` |
| 14028 | 1 | 960.26 | 960.26 | 960.26 | `loadout-settings-integration-30.json` |
| 14038 | 1 | 1,223.29 | 1,223.29 | 1,223.29 | `loadout-settings-integration-30.json` |
| 14040 | 1 | 1,059.64 | 1,059.64 | 1,059.64 | `loadout-settings-integration-30.json` |
| 28010 | 4 | 21.58 | 268.07 | 268.07 | `real-after.json`, `real-before.json` |
| 30002 | 2 | 2.56 | 3.17 | 3.17 | `real-after.json`, `real-before.json` |
| 30004 | 8 | 737.53 | 2,173.54 | 2,173.54 | `native-fixes-26.json`, `real-after.json`, `real-before.json` |
| 32054 | 24 | 229.66 | 1,156.94 | 1,525.49 | `real-after.json`, `real-before.json` |
| 34024 | 4 | 2,183.41 | 2,255.49 | 2,255.49 | `real-after.json`, `real-before.json` |
| 35014 | 1 | 1.29 | 1.29 | 1.29 | `seizure-rewards-32.json` |
| 42002 | 2 | 22.66 | 23.82 | 23.82 | `real-after.json`, `real-before.json` |
| 43002 | 4 | 22.93 | 820.79 | 820.79 | `loadout-settings-integration-30.json`, `real-after.json`, `real-before.json` |
| 43004 | 1 | 275.65 | 275.65 | 275.65 | `loadout-settings-integration-30.json` |
| 50008 | 1 | 1,089.80 | 1,089.80 | 1,089.80 | `loadout-settings-integration-30.json` |
| 50010 | 1 | 291.19 | 291.19 | 291.19 | `loadout-settings-integration-30.json` |
| 50012 | 2 | 180.93 | 192.29 | 192.29 | `loadout-settings-integration-30.json` |
| 50018 | 2 | 1,020.54 | 1,105.16 | 1,105.16 | `loadout-settings-integration-30.json`, `native-fixes-26.json` |
| 54038 | 2 | 231.01 | 268.06 | 268.06 | `real-after.json`, `real-before.json` |
| 63002 | 1 | 1,756.62 | 1,756.62 | 1,756.62 | `loadout-settings-integration-30.json` |
| 63010 | 2 | 236.65 | 1,297.95 | 1,297.95 | `loadout-settings-integration-30.json` |
| 67004 | 30 | 198.67 | 6,475.63 | 6,475.63 | `cultivation-chips-24.json`, `rpc-performance-23.json`, `station-success-after.json`, +4 files |
| 67006 | 40 | 256.84 | 5,155.49 | 6,637.16 | `cultivation-chips-24.json`, `rpc-performance-23.json`, `station-success-after.json`, +4 files |
| 67008 | 4 | 63.97 | 293.19 | 293.19 | `real-after.json`, `real-before.json`, `station-success-after.json`, +1 files |

### 合成 disposable fixture 计时：按调用边界

扫描到 12528 条记录、228 个命令、5 个 fixture 文件。它们使用小型合成/隔离 fixture，不含 service/client/network E2E；调用边界可能嵌套，所以下表只列观测条数和命令覆盖，不跨边界计算延迟分位数或相加。

| 调用边界 | 计时记录数 | 命令数 | 文件数 |
| --- | ---: | ---: | ---: |
| regression/sqlite | 4511 | 136 | 2 |
| regression/fixture | 2185 | 56 | 1 |
| boundary 未记录 | 1282 | 85 | 2 |
| extension-dispatch | 695 | 85 | 1 |
| connection-dispatch | 559 | 35 | 1 |
| v5_server.business.h08_captured_queries.handle_captured_queries_rpc | 417 | 67 | 1 |
| v5_server.business.h07_gear_rpc.handle_gear_rpc | 391 | 60 | 1 |
| v5_server.business.h07_character_growth.handle_growth_rpc | 246 | 28 | 1 |
| v5_server.business.h07_gear_rpc.handle_pending_rpc | 240 | 23 | 1 |
| v5_server.business.h07_client_guides.handle_guide_rpc | 236 | 21 | 1 |
| v5_server.business.h07_passport.handle_passport_rpc | 228 | 20 | 1 |
| v5_server.business.h07_mail_attachments.handle_mail_rpc | 217 | 16 | 1 |
| v5_server.business.h07_local_resources.handle_resource_rpc | 214 | 19 | 1 |
| v5_server.business.h08_seizure_battle.handle_battle_rpc | 211 | 4 | 1 |
| v5_server.business.h07_station_shop.handle_shop_rpc | 206 | 16 | 1 |
| v5_server.business.h07_task_rewards.handle_task_rpc | 196 | 15 | 1 |
| v5_server.business.h07_role_transactions.handle_archive_rpc | 112 | 12 | 1 |
| v5_server.business.h07_progression.handle_progression_rpc | 101 | 8 | 1 |
| v5_server.business.h07_role_collections.handle_collection_rpc | 99 | 9 | 1 |
| v5_server.business.h07_role_transactions.handle_role_rpc | 85 | 7 | 1 |
| v5_server.business.h07_navigation.handle_navigation_rpc | 77 | 12 | 1 |
| v5_server.business.h08_profile.handle_layout_rpc | 12 | 1 | 1 |
| v5_server.business.h08_gm.handle_chat_rpc | 8 | 2 | 1 |

### 重点历史/当前 A/B

| 路径 | 已有测量 | 范围与限制 |
| --- | --- | --- |
| 角色装备/交易 H07 | 旧 revision 194 单笔基线 5.65–6.05 s；检查点后常见 0.2–0.35 s；连续收取 5 个 2.114 s、派遣 5 个 0.976 s。 | 直接业务 RPC + 持久化，临时副本；历史优化证据，不代表当前 r677 所有交易。见 `docs/refactor/validation/h08/rpc-performance-23.json`。 |
| 初始化及 196 provider 冷回放 | warm 196 462→380 ms；forced-cold 196 2,899→2,794 ms。 | 10/25 前后 r463 附近的离线样本；仍约 2.8 s 冷回放。见 `docs/refactor/validation/h08/catalog-performance-review-58.json`。 |
| r600 签到/商店/跃迁 | 新领取和持久化交易约 1.6–2.3 s；跃迁保存最终约 166–268 ms。 | 冻结副本、真实 codec/save 路径；用户资格和正式 UI 等待不等同。见 `docs/refactor/h08-overall-performance-20261031.md`。 |

### 本次另附的独立实测

以下数据来自同一任务中的独立输入，不属于脚本扫描到的历史事件分布；不把不同版本、实机与离线数据合并成一个 percentile。

| 测量 | 数据与口径 |
| --- | --- |
| r677 冷登录离线 A/B | `bench_native_login.py`：8,085 ms → 6,931 ms；198 帧、冷启动摘要及登录事务效果摘要一致。 |
| r705 黑区切档离线 A/B | 回放实机的 16 次切档，冻结版中位 477 ms，优化版中位 304 ms，另一次复跑为 370 ms。两次规则校验合计中位 0.079 ms。回包和冷恢复摘要一致。 |
| 刻印研发购买离线 A/B | 同一份购买前备份、固定时间，各测三轮。材料 32000230 中位从 2.61 s 降到 1.68 s，刻印 32000021 从 2.74 s 降到 2.07 s。两笔购买各自的三帧回包与通知逐字节相同，扣款及冷重开到账一致。 |
| r677 实机登录及带分析器 profile | 10200 实机登录 7,111 ms；分析器开销下 3 次状态编码累计 8.28 s、183 次分区编码。profile 累计值是带分析器采样，不能当作 7,111 ms 墙钟时间。 |
| r677→r705 最新手测入口 | 20012 两件购买：2,265/1,913 ms；44024：16 次调用，325–526 ms；梦境 54032：546 ms；梦境 45112：361 ms。该组独立提供，保留在混合历史分布之外。 |

### 检出的持久化计时证据文件

| 文件 | 样本对象数 | SHA-256 |
| --- | ---: | --- |
| `docs\refactor\validation\h08\canteen-refresh-meal-20261105.json` | 2 | 3e987ed6ae7b859b125d4bf436dfcf0c0ad88c2929bf7ab576540bc776501752 |
| `docs\refactor\validation\h08\collected-integration-81.json` | 6 | 79c2f7c52a0ccb014faec57b7c80ffd5fc00f65510c5a7b7c3a4c05c90eb0ebe |
| `docs\refactor\validation\h08\cultivation-chips-24.json` | 10 | a54e7f70e71dedba176298a09131f7912c0559a724ce7e7ab55118b690563ad2 |
| `docs\refactor\validation\h08\equipment-plan-rename-31.json` | 3 | 9d6d8d9affa61882bfc3647083b9a124cc1605f1f39207ac7b8a368e6bf3724b |
| `docs\refactor\validation\h08\loadout-settings-integration-30.json` | 20 | 60ea79307701a8d6a82f48a7dcf010886c131d1b16fc6c985456bc63b368d1ae |
| `docs\refactor\validation\h08\native-fixes-26.json` | 6 | b1a00dac241358897fe7d4597e2a7f2d5ee3ee729a9acea4022fdb0a25ef561c |
| `docs\refactor\validation\h08\overall-performance-78.json` | 676 | 16a2c441e313d6973e73132b6c8632ad3bf651e094f3e1e216cbe8e86141270c |
| `docs\refactor\validation\h08\performance-followup-77.json` | 7 | 1c9c3fdd140ddf2cfc4b74a9abfda545d0fad20ed5216455735bead8032234f4 |
| `docs\refactor\validation\h08\purchase-cache-20261106.json` | 5 | 50aa030473a385e80b580b06ac5535db28ec849ac7d60641576520e282a6c80a |
| `docs\refactor\validation\h08\rpc-performance-23.json` | 38 | 31d6086526c1df8bab8420fd184172109b870fa8462b885491d714d74abf90cd |
| `docs\refactor\validation\h08\seizure-rewards-32.json` | 4 | b2a7fe1b73752edfb77f460b59dd74b4d8fa3aba6415520b8cde60b44a5fae2e |
| `docs\refactor\validation\h08\shop-purchases-20261105.json` | 5 | 4c4ac25586a5208bc1216f686f5fd0c0865b98784937c8b9d8cc3793d954eebd |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-01f90855-5156-4d8f-b191-d6987f77ebc5\service-events.jsonl` | 214 | 1a66a5b7cb4ccc91b1a297b263874dd5dabd1343cf86d93ef62d05ee184bdd69 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-023fe2e7-9f40-45ea-adde-777c02e3f6a2\service-events.jsonl` | 94 | bcc74f57ee836083b55cd953b760480bac46a15bf6c6ed3383215631ff505256 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-06a2a3b2-5ec9-4fc4-9dd6-eb3691461b47\service-events.jsonl` | 76 | dfe4ce8043cfe1cce995ee8a3ea464e294a5bb051ae936806367b248b449ba2c |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-070fefdd-84ea-4919-b444-b0e864c79cc5\service-events.jsonl` | 44 | 6d73948b31d128587fac07886b161f5766637dfd5191a54887b49bd2fa463800 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-136dd8b8-c91a-41e3-b627-851ee9d8e50a\service-events.jsonl` | 114 | da358a049ca37cd1e3a47b4dc2726c66e213376649b742603fe39c3791e2f7d6 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-18691086-f3d6-49c2-b8e0-6c57e5d076e7\service-events.jsonl` | 84 | b28199feb9b21bfa1869e2759b73b1c26c60ae4c936ed18968121802b5ffc75a |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-1f11c02b-4b83-4797-bc11-d6f903435458\service-events.jsonl` | 60 | 0473c703adaabfb40d61de856a3bb0eb3db55a6e4ad46bed7d8bad1a41114141 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-20f7c93f-d7a8-44b4-a529-0db8968b790c\service-events.jsonl` | 16 | 5145078bac748a75c2001c4ee536462aa2f51c5b4864f322125735ac0f29cf12 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-214ded2e-c86f-45ed-866a-579489fdbaf8\service-events.jsonl` | 166 | 504bc3237491e44b5415880312b4d46ad07df2fafff77bc58956f9be9d23cf29 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-25fe5fbc-d928-4c32-b32f-8809cb217d6d\service-events.jsonl` | 213 | c7cd34db1bceda194aa88609daa8354846f2ebf31fbe8345b95973c6e8d1a330 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-28829d8c-68a9-4091-b6cf-f5ebf55b56b2\service-events.jsonl` | 49 | e99407e1e03c1963ec21ae71e42a15e7126da6413e06fbbdcc830e3a1e766990 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-2e02cfb0-49ce-4f66-8311-fb425908e6d9\service-events.jsonl` | 92 | a144b78939770c329043a92694d2e915f1a763cc0ab63096f825defdba06569f |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-341bc381-1b96-4ff5-a432-f5c1d6fe7656\service-events.jsonl` | 135 | c9f0adad136565ecd11c08f2780d3650a574b0a9b4a6a466c670e66a8d603a4a |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-36849855-6b50-46d0-9e11-0b57ebba65cc\service-events.jsonl` | 126 | e009b039f404954d274b64d43b6cba4edb1fd07ecdc9852aa539bdc5101ca684 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-3afab4ea-31bd-48e3-8432-3abdfb084e54\service-events.jsonl` | 71 | 9714310e124da06f99adb246c29b68def1e596cc728a32c0bcdddcb216b57e58 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-3e17e590-1d05-4705-a485-e6572f49f2b5\service-events.jsonl` | 134 | b29d8c814205cc7bddfc91586c38e61ac4e6854bb55e1570e78dc681b712979c |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-4f8f3b0a-5b14-41a9-bdad-b6242169c7cb\service-events.jsonl` | 53 | 5b65b586ccc41821be1fa9cc66e037fd67852d8036491b8f0e3678c91a893daf |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-5825831d-7694-4aa3-8fde-3f45db18d59d\service-events.jsonl` | 128 | dd3658e76da086133af81bb82846a1474ffe648cdac47348afb79fc8405f4df1 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-5988608a-4edf-468e-b1c7-d27abc404143\service-events.jsonl` | 177 | 60db9b98686f70a668d7c6bf2a2abe4ddb91743d43a4d961a8993bd2ec8ae6e3 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-5c1ce441-7f1a-411c-a1e7-55b1e4a0e3c6\service-events.jsonl` | 63 | 7d5563b5d75f833192fedf5f4927b25b909588b6b229c5f1c689ff0471d5fb00 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-5cdac12b-70eb-479c-9756-44492e38afe2\service-events.jsonl` | 319 | 5d6aa1fb8738a7b423333842f47b12d5a9dd699b0be0cc15872e34687277e4da |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-5e025077-ee7f-40ea-9eba-f10220ea439a\service-events.jsonl` | 52 | 61ce1f130fb473d5fc35e9edd842a56c917847f3878259acd2a786a682815014 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-5e602bcc-5269-4310-b7c8-0c10b6eadf4c\service-events.jsonl` | 78 | 4f2bfeae64aea241f656bd60c7db4628b8b523f13ce2471085727a77283c8340 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-616bd3d5-8ae6-43b9-8d50-1e1de28eb127\service-events.jsonl` | 209 | a50373e2cbc3eb4488ce1e12c684998278b5130ef3a322e0bd33c1491e15edb2 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-68cf74cd-f20d-4368-a882-69c2c0a8efbe\service-events.jsonl` | 151 | c70d2edbb2bdfd6243ca0240ad2ee0b22c3b19104d9b98f8f9699ad82c94d3e3 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-6a96b0e7-2717-4bec-896e-df8ff433238d\service-events.jsonl` | 304 | 19c963f515f3b6da9320be774e20a53e5ab96fc5290c8ed2001808fbf60d9ff7 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-6ccc987f-2e3a-4725-be23-993f6c8f18b2\service-events.jsonl` | 241 | 61b8285a354fe13617469ab987462eec482dcabe589d114ac1747cdd5fb4615d |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-6ec51d8e-3a22-4bf3-b90e-aae6d75aaedb\service-events.jsonl` | 108 | 19ca32f8c5178a123f56a5bf45e7a929cdb77eb4c2fb8a6a4dd044c78eb7cf79 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-7048838b-cb76-45cb-99e6-70d837ce9bf7\service-events.jsonl` | 155 | 48b56b74c01528bf4cef20bee9bcbddb2182b7c4b39329c8554db10cbde4f3ee |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-71f72970-8904-4ce3-94ba-e0c7c3059a82\service-events.jsonl` | 130 | 741c3e648eb7f31f9d1b849d0963135e35d0f332df10e2cad431e7e8e318c87c |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-72b1e0b7-3dde-49b4-b7f1-e1e5f4054c45\service-events.jsonl` | 117 | f4345fa910fc5dfcd40b9deb43e30b08eb4213395bb2bcc3a3a33ef442f5a41c |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-73f11c77-657b-4899-aacb-54f8de1bbf85\service-events.jsonl` | 174 | c0e2ad0daa82e729fb24f26478a528f893b0a5f0eebffb92d146c4559d147650 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-7a7c0e5e-be93-4f03-b2d4-bbe44388e15f\service-events.jsonl` | 79 | 379c3f93e27d8e8ca67e30af09f07fbe7554267bcfbef2c1b7179a430f12a918 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-85d84437-900f-43bd-93df-4e60666b265b\service-events.jsonl` | 56 | c70a181e8cd90a8e39b283da7d123f6ac9a453996ea55ecfd5a3978301e14ac7 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-8ad8d637-1ccc-4858-921f-dbff980d5825\service-events.jsonl` | 74 | 28eacc5e06958b65de36dc00a771591dfa812a19be3225dfba6177fa07cfc05b |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-8ed250ed-95db-4eb2-82b5-636266b771ab\service-events.jsonl` | 28 | 8661ca4609d621b5a277252d2aa72b8068690d0cb1d65c9f18ac89dac8d53d54 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-981cba1a-d9fc-4ce8-9d7a-fd4b1cb56202\service-events.jsonl` | 83 | 3f5c97c1e4efa89bd0987bcb2e1c543c8f8f3e95de3d4aeec24d3997fe31dfbb |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-9cde7575-45a5-474e-bc3c-1197ac49caca\service-events.jsonl` | 832 | 955f3cf6a70fd075eb6b90f1ad0e1e98306d6beede7ffccf6a3963c0860c5463 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-9ec2524f-7c40-436a-a567-45b922722d30\service-events.jsonl` | 71 | e8e2b6872a84cd554b70fd7aa6a7963f9199162873d17fc0f61a2ba896de802f |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-a078647e-17e9-47a7-9f26-4ca075ee105c\service-events.jsonl` | 397 | 963d0e3f498e02da066e869ee061eb0cff30e78a1f4825dd9d2ec45998f96b3e |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-a44408f0-e530-49f2-8add-d81b1ac87ac1\service-events.jsonl` | 73 | 1a06a012c98008bbbde19028092c1a6fa1f84d4dcc7de8e3c23ce9c826d6c6a6 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-ae2ecc30-5cba-49e7-8117-4a8794efcaed\service-events.jsonl` | 194 | e264b4c74f09a5175375c94350753871e7794fca796d2e197abf8bc26477dcdb |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-b34811eb-70df-4fd0-b0b8-2335a0b3d43b\service-events.jsonl` | 24 | 36d1d9db5fa1fffe89cccf7fab3cdb393afe9ad531bdcc5efed1dd36442fe0f7 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-ba7f55d2-6a72-4e35-b703-0d8ab193baee\service-events.jsonl` | 339 | ee1e8f1b3f7190405ac2b81680c25aff21b4e5d89566825a3639465340ff8762 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-bcd37f57-6a04-4cde-9d11-3b00ced0415a\service-events.jsonl` | 44 | 80cf7c5e2dc6ea885594339d0acd6d75ee4bc1331b545021129dfca52995b290 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-ccd751d2-5de8-41e6-bb61-97fe8085bac9\service-events.jsonl` | 144 | 7f525d7f3147087851f0c0093a14f6dd47923193462deac3a05b9051a1331ed1 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-cdcd5354-826d-48a8-9a04-34edb2c1551d\service-events.jsonl` | 162 | 8b5179a001a4a5588aa13d087ba0a6b9168cf14dad74660445983093fe85f283 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-ce5d703a-4185-4439-8f7b-fbd17294f747\service-events.jsonl` | 203 | 32f477287f6444794f3a29384705fc084a26da30ada86f3d9ee2129b2c94c889 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-cf54c706-c7a3-4deb-b904-34d1816b229a\service-events.jsonl` | 46 | f43786ff8b5551b9df779b71d3c5fa4cafa265c9b1549826b4fab775063e90ae |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-d2633a0b-b464-4e32-b4bd-4a2ca23fb178\service-events.jsonl` | 277 | 1c1557519a3073b77408a652cb5bf7abd3dda1d02af019aabddfd5138fae8840 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-d7ccf58f-75de-4e10-abc7-e38132e0ae0d\service-events.jsonl` | 57 | 1d6c86aee6801081b65198eac50cd74235e9558a071a5d8854fb6013aefd6e19 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-e03dadcf-83c8-4575-b6cd-065b5c8966a5\service-events.jsonl` | 29 | e206d224c1560e63e4466b9d17050833de568ab6dee2b9c58482329c8cf878f0 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-e0becffe-7631-43ba-84f5-c7a3ae61d66b\service-events.jsonl` | 102 | 948edb8aa486efabdcd010c99a3f3e2348a3a52b4b93314a7556aa10e9a6f350 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-e346857f-97a4-4e31-9fd6-e3d21b547e4b\service-events.jsonl` | 651 | 2f43e789d711079d1da20a5fafec06e2b21f95a5b6c43e5c08e1cfa029bed1ee |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-e75fd6a2-15e9-4311-974c-1516a9073234\service-events.jsonl` | 204 | 7ac17bbe505cb792e159f901afcececadddfb676378c6cd3f5124924c1918e83 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-ec77dc51-4233-4167-b63c-40de3da41721\service-events.jsonl` | 161 | 31db036619f3b8ea45af35311ca027c1df9b37ea2b449cc2bae9d4e05601c092 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-fbe263aa-29c3-4643-8a35-dfce17242e1c\service-events.jsonl` | 110 | 9cf6f02f7a6b5cd1fabac1d2e4eb5080a3bc27286614bbe9dbe5840ac822eed7 |
| `qa\h05\local-token-login-20261014-a\initialization-login-manual-ff0dabcc-1ee2-41ca-9239-fe2a7ba0430c\service-events.jsonl` | 195 | a6d180fef67fd34bf0f5a749b670be66f59dc12506cb0faf0d8711d6eb8997ef |
| `qa\h08-full-performance-20261025\fixture-rpc-audit-509.json` | 587 | 10180f738e69b154c0d00d788274c7b7962f1b0283303a07a6305c79cdaae2dd |
| `qa\h08-full-performance-20261025\fixture-rpc-audit-883-before-module-count-fix.json` | 695 | 2c03a4ec4800f7d4b7790f029cfa85a95dbe785ce64d5d02f643320c49840524 |
| `qa\h08-full-performance-20261025\fixture-rpc-audit.json` | 4550 | df7d7c3d0377971f81e6032db2c511d844bab4ec3f682a8a31f86838dfb8ef6c |
| `qa\h08-full-performance-20261025\real-after.json` | 29 | 4d04d77ae7c3a88db0ef584ca34876a40909603e1ebb23073e51d1a3b754129b |
| `qa\h08-full-performance-20261025\real-before.json` | 29 | 78f07fcef36b84b602b1ea3a359a785644a0c00041da04d2bc6ac8feacd8dd70 |
| `qa\h08-overall-performance-20261030\native-audit.json` | 676 | cada4b46076d3ba62ab5f8fbc39fbcda15b45b9f853279740008982d8feef747 |
| `qa\h08-performance-followup-20261030\native-audit.json` | 7 | 9d85f3edb57acd40fd393c4943fa596b3f876225158682cf0af4f62251b3e28e |
| `qa\h08-request-performance-20261025\station-success-after.json` | 4 | 3071dca5e661ea4c32dcebd221fa5f634107009b3a0f0b1826816bc1e75dc573 |
| `qa\h08-request-performance-20261025\station-success-before.json` | 4 | 551c2869ba97afc85db4daf308be12c0e4050d1f92f6b32c32563dd2c81b94a9 |
| `qa\h08-rpc-performance-20261022\parity-benchmark.json` | 20 | a2806791beff931588c5e7c421ebbe7bf4a1fe657f3b92e612f3cb30efdc7e76 |
| `qa\h08-rpc-performance-20261022\station-batch.json` | 18 | 05a6b3fd818d4f68760ef55336fcd0c868a58170b70be1df5fcaf9948047fe56 |
| `qa\h08-rpc-performance-20261022\station-profile.json` | 2 | 4923d33052d58c6fc92fe11de1ca70f63eb2652a9712679ef4cbe2c1902f0129 |
| `qa\h08-sdk-producers-20261031\final-snapshot\cold\service-events.jsonl` | 84 | b28199feb9b21bfa1869e2759b73b1c26c60ae4c936ed18968121802b5ffc75a |
| `qa\h08-sdk-producers-20261031\final-snapshot\warm\service-events.jsonl` | 126 | e009b039f404954d274b64d43b6cba4edb1fd07ecdc9852aa539bdc5101ca684 |
| `qa\long-term-save-design-20261109\native-claim-f8fb1936-30a2-4fb0-a183-10be902cb381\control\initialization-login-manual-e8387b24-49b7-4513-bf2c-642f1243c21a\service-events.jsonl` | 53 | 0c1bc7221b2f89fd7989e90ca6830b5698332cb0dd134bdca9f66fa364114f8e |
| `qa\long-term-save-design-20261109\native-claim-f8fb1936-30a2-4fb0-a183-10be902cb381\control\initialization-login-manual-ede1412b-4555-451f-bd47-cd6e2f2f8544\service-events.jsonl` | 171 | 933fbd9d0627f8eb09ea51c29d3228d5d61e010640bd8282de31372a31cc33a4 |
| `qa\long-term-save-design-20261109\native-ready-c7b67b05-2736-4ab5-838f-d27ab458f81b\control\initialization-login-manual-d2b8c6ca-afa6-45bb-afae-a2900ac5e1e8\service-events.jsonl` | 27 | 558743799d595e1ddfd27cb3af32d28cb4388e5cf4f7f04e63fe7cd1c708a8b0 |
| `qa\long-term-save-design-20261109\w02-native-instance-f08bd45a-4b99-4c6a-b267-35d076599b87\control\initialization-login-manual-1b520194-3d77-417f-9736-77cdd65e7eb3\service-events.jsonl` | 31 | e2fdd491a8b4afa79f655358e26cf34f0a24b811fc6fc49029271811ae142ec0 |
| `qa\long-term-save-design-20261109\w02-native-instance-f08bd45a-4b99-4c6a-b267-35d076599b87\control\initialization-login-manual-98847294-d499-48cf-ba64-080d66fe9766\service-events.jsonl` | 87 | 36152ae77415bbcde4136ebabf21c0a3886ba0a2e28dfcc2089d08fbdce44a7a |
| `qa\resume-20261118\auth-read-marks-extended-20261120.jsonl` | 14 | e2ad0468c758372c4f8e1fb1b675199305a3a52e1a463505c0b6e25dfeb9ec4b |
| `qa\resume-20261118\native-formal-check-211b4bd611b546b7b607195fe36a7247\retry-app-a5ce68ae\control\initialization-login-manual-8b324740-0aad-49c0-9d43-f20f798dbcc1\service-events.jsonl` | 282 | a9a4abe7d683736eac56e261685acdade9ecd9c614216f52fd035bbb3d92dc56 |
| `qa\resume-20261118\native-formal-check-86ae2bcd7a9ee29bf374b6cdc149e78d\instance\control\initialization-login-manual-8c4ad341-b834-4a96-b785-e77ef9b36b78\service-events.jsonl` | 127 | a5348a2d33842f810db784c34003ec028ff343a49bc9308a762d1e80f080db94 |
| `qa\resume-20261118\native-formal-check-f0f68d96cdea4e7bb02aa2c77875d86d\instance\control\initialization-login-manual-02ab1b02-05cc-43d3-be8c-4fba68eb881f\service-events.jsonl` | 179 | e461f3233c59a129798670e2ac335d61f5282f1daf5557ce7082c387f740f820 |
| `qa\resume-20261118\native-formal-check-tier-20261120-02\instance-retry\control\initialization-login-manual-997b0239-3bef-44d6-b4b6-93c43a38e0e8\service-events.jsonl` | 88 | 874ba4fe1f9ee597ba9e042453d1b59dc964188443ed3b0c946c99c0c2b6cccb |
| `qa\resume-20261118\pc-business-83fe8b3cc98441d1a752911bdba2b48f\rpc.jsonl` | 6682 | 1cb0cc51cbe3d6d655b4bd77d71be93640cfea9bb57dcb0f012dfbbe3ebd8c8f |

### Raw lab 日志目录清点

目录：`D:\ag-local-lab\logs`。脚本看到 1689 个 `.json/.jsonl/.log/.bin` 文件；扩展名分布：`.bin` 2, `.json` 1527, `.log` 160。JSON 命令计时对象 0，文本计时标记 0，命中文本文件 0。marker 扫描是可复跑的读取统计，不会输出原始日志行。

## 未实测入口与优先级

“未实测”指在审计可读的现有证据里没有足够的 route-specific latency sample；静态网络测试、可见 client callback、某次 handler 执行，以及 native success/拒绝，均不能互相替代。

| 优先级 | 路径 | 现状 | 下一轮测量边界 |
| --- | --- | --- | --- |
| P0 | 冷登录、10200 初始化、登录事务和 198 帧状态发布 | r677 实机仍 7.111 s；离线 A/B 下降到 6.931 s，仍为秒级。 | 继续以当前 revision 的隔离副本做 A/B：统一输入/保存副本、无分析器墙钟、拆分状态投影/编码/持久化；核对 198 帧内容和冷态一致，保留真机 7.111 s 作为服务实测参照。 |
| P1 | H07 gear / role ledger：装备、角色成长、背包、商店、任务、邮件、通行证 | 有历史 fixture/离线读写证据；混合历史不足以说明 r705 当前提交、目标存档规模和真实成功资格。 | 在隔离副本对常见读/写、长账本、重复拒绝、冷首请求分层采样；逐项记录 handler、codec、持久化和 end-to-end。每笔 CAS/原子落盘保持原语义。 |
| P1 | 黑区/周常、核心验证、Ω、虚构推演、战棋与 H09 小游戏的入场/操作/结算 | 统计上有 44 个静态路由 ID 没有任何 route-specific timing sample；H09 玩法多数缺当前客户端有效请求与结算时延。 | 按一次准备、一次非战斗操作、一次真实有效结算分别量 handler、编码/推送、保存；失败请求单独列出；不把 63000/result2 的拒绝当成功路径耗时。 |
| P2 | 大列表/目录/记录类查询：主界面 provider、抽取历史、邮件、捕获内容、每周玩法目录 | 现有 196 provider 初始化已有 2.8 s 冷回放基线，页面单路 query 多为少样本。 | 确认 provider 输出大小与 codec 时间，覆盖冷首次/热重复/最大有效列表，区分静态资源加载和服务端处理。 |
| P3 | 心跳、遥测/停留时长、聊天等低成本/非核心路径 | 心跳有 7552/9827 个原生请求样本并主导总体分布；遥测本地丢弃样本也较多。 | 维持健康阈值/拒绝稳定性监控即可；从业务性能汇总排除心跳。 |

优先级基于用户等待、状态投影/持久化复杂度和当前缺测程度，不代表每项都已确认存在回归。

## 可重复运行

从仓库根目录运行：

```powershell
python -B tools/evidence/audit_pc_rpc_performance_20261120.py
```

默认读取 `docs/refactor/validation/**`、`qa/**/service-events.jsonl`、名称匹配 performance/rpc/request 的 `qa` 子目录，以及存在时的 sibling `ag-local-lab/logs`；只写回本审计文档。若 lab 路径不同，可传 `--lab-root D:\path\to\ag-local-lab`。要只预览输出，传 `--no-write`。脚本不启动游戏或服务，不执行测试。

静态 allowlist 解析状态：成功。输入 JSON 解析错误：0；handler 模块解析错误：0。


## 本次网络回归的请求耗时

按响应结果与存储后端分组。计时覆盖处理器返回，客户端网络传输和界面刷新另行实测。

| 存储 | 响应结果 | 请求数 | 命令数 | p50 ms | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: |
| fixture | 成功 | 923 | 32 | 0.12 | 4.51 |
| fixture | 未含结果码 | 1207 | 10 | 0.02 | 0.95 |
| fixture | 非零结果 | 55 | 22 | 0.20 | 2.64 |
| sqlite | 成功 | 3776 | 127 | 99.64 | 478.96 |
| sqlite | 未含结果码 | 478 | 3 | 297.08 | 718.43 |
| sqlite | 非零结果 | 257 | 48 | 20.97 | 84.54 |

成功响应至少三次的 SQLite 命令按 p95 降序列出前十项。

| 命令 | 样本 | p50 ms | p95 ms |
| ---: | ---: | ---: | ---: |
| 16010 | 8 | 68.53 | 603.77 |
| 58104 | 4 | 82.31 | 590.52 |
| 88200 | 56 | 482.58 | 573.42 |
| 88222 | 4 | 491.86 | 566.38 |
| 54032 | 1009 | 245.91 | 554.58 |
| 88004 | 66 | 469.66 | 542.45 |
| 88024 | 33 | 432.85 | 510.07 |
| 28010 | 35 | 18.50 | 506.32 |
| 88008 | 9 | 403.64 | 496.15 |
| 88306 | 12 | 402.45 | 478.65 |

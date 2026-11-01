# H08 样本补全：实现范围与证据

本文记录 2026-10-26 至 27 日样本补全批次的实现覆盖、基于本地权威状态的限制，以及可复核的验证结果。完整 capture marker、请求命令和残余证据逐项见[残余证据矩阵](../../qa/h08-sample-completion-20261026/residual-evidence/residual-evidence-matrix.md)。

## 证据索引

| 证据 | 用途 |
|---|---|
| [residual-evidence-matrix.md](../../qa/h08-sample-completion-20261026/residual-evidence/residual-evidence-matrix.md) | 22 个阶段 marker、21 个唯一 C2S 命令及子分支、成就、礼包、日商店、猫技能和未知行为的完整逐段对照。 |
| [final-sku-matrix.json](../../qa/h08-sample-completion-20261026/shop-evidence/final-sku-matrix.json) | 7 个配置商店、410 个 SKU、逐行库存/条件/奖励类别，以及“样本时钟下可实施”的支持分类。 |
| [integration.json](../../qa/h08-sample-completion-20261026/integration.json) | 精确账户副本与隔离合成礼包测试的结果；标记原生 gameplay 未运行。 |
| [tests.json](../../qa/h08-sample-completion-20261026/tests.json) | 全套自动化测试摘要及源码哈希检查。 |
| [actual-copy-daily-shop-task-replay.json](../../qa/h08-sample-completion-20261026/residual-evidence/actual-copy-daily-shop-task-replay.json) | 日商店 13 槽购买在真实历史副本上的专项回归记录。 |

## 配置商店：410 行配置与当前库存边界

新增购买处理位于 [h08_configured_shop.py](../../v5_server/business/h08_configured_shop.py)，规则表位于 [h08_configured_shop_rules.py](../../v5_server/business/h08_configured_shop_rules.py)。矩阵覆盖 shop IDs 6、10、11、12、13、14、15，共 410 行；shop 99 继续走原有 ledger/projector，不计入这张新矩阵。每次购买依据运行时绑定的 `20009` 当前行、客户端完整报价和当时条件做单次 CAS；静态目录或官服独有行不会被注入玩家库存。

| Shop | 配置目录 | 官服 2026-10-25 样本 | 批准 seed / 本地绑定投影 |
|---:|---:|---:|---:|
| 6 | 3 | 3 | 3 |
| 10 | 14 | 14 | 14 |
| 11 | 94 | 94 | 94 |
| 12 | 128 | 18 | 19 |
| 13 | 10 | 10 | 10 |
| 14 | 53 | 3 | 3 |
| 15 | 108 | 108 | 108 |
| **合计** | **410** | **250** | **251** |

Shop 11 的 94 行全部出现在官方样本、批准 seed 和绑定本地投影中。shop 12 有 109 行只存在于冻结目录而不在绑定库存；shop 14 有 50 行同样只存在于冻结目录。官服快照、批准 seed 与本地绑定投影是三个独立快照，不能以官服或静态目录中的存在推断当前玩家能购买该行。

按矩阵 `by_support_status` 统计，410 行中 238 行标记为“当前行未持有且有足够余额时可实施”；159 行不在绑定 seed 库存；另有 13 行虽有当前 seed 行，但在批准 seed 时钟下不合格。238 行仍需逐笔通过运行时校验：当前 `20009` 有该 SKU、限购与开放时间有效、shop 12 的活动行有效、奖励门槛满足、钱包足额，以及永久 skin/scene 尚未拥有。矩阵中的“238”是满足这些前置条件后可实施的目录数量，不表示这些 SKU 同时存在于当前绑定库存。type 4 等级条件需目标角色已解锁；type 6 没有 `IsGoodUnlock` 分支，按上游分支跳过。购买 servant 类奖励还必须由服务端生成恰好数量的 UID。

冻结 `ShopTools` 控制流已确认样本时钟内折扣行按 `cheap_cost_id` 与 `cheap_cost` 计价，不能把 `cost=0` 当免费；活动 9 需精确的 `11001` 活动状态。细项和 trace 指纹见 SKU 矩阵。

## 日商店 Shop2：保留旧选择并扩展 13 个位置

[日商店处理](../../v5_server/business/h08_daily_shop.py)与[候选规则](../../v5_server/business/h08_daily_shop_rules.py)使用冻结 ShopCfg2/ShopTools 数据，开放位置为 1–9、11–14，共 13 槽。候选池共 1,975 条：旧 59 条 type 6 选择及其历史顺序/hash 保持兼容；新增 1,916 条无 `available_limit` 资产，包括 92 个 type 3 碎片与 1,824 件四星装备。位置 10 没有安全候选；另有 1,824 条带条件的五星装备行保留在排除清单，不进入随机池。

20 档刷新价格、每日 05:00 边界和旧 5 槽选择行为保持原样。新资产购买以一笔 `daily_shop_assets_buy` 事务完成，合并钱包/资产更新、任务进度和冷重放；旧 `daily_shop_buy` / `daily_shop_refresh` 仅重放旧 stock 语义，不回填金币任务进度。多 chunk 章节进度先经 `with_chapter_progress` 合并，避免历史任务重放丢失后续 chunk。日商店本轮 20 项局部测试通过；13 槽真实历史副本回归另见专项记录。

## 礼包：31 个静态确定包与选择入口

[道具使用入口](../../v5_server/business/h08_item_use.py)、[共享奖励路由](../../v5_server/business/h08_item_grants.py)与[奖励规则](../../v5_server/business/h08_item_grant_rules.py)当前显式配置 31 个包：15 个固定包（22001–22004、30032、30057、30061–30069）与 16 个自选包（30024、30053、30056、30058、30059、30078–30080、30091–30097、30201）。122 个候选中，4/401 的 16 个（20001–20003、20007–20012、20022–20028）和 4/403 的 3 个（20004–20006）是直接体力消耗品，不是新增礼包：它们都在既有 `POTION_RULES` 中，经 `17012` 走 `h07_local_resources.py` 的 `stamina_item` 路由。4/403 现有路径只接受 `time_valid` 缺省或为 0 的请求，非零值会被拒绝。各 subtype 的完整统计列在残余证据矩阵。

冻结 bundle 的 `StoreItemInfo` / `JumpTools` 静态 trace 已证明 subtype 504 有独立跳转到 `optionalItemSelect` 的入口；选择序号通过普通 `17012` `use_list` 传入，序号从 1 开始。已接 9 个 subtype 504 包，`30056` 与 `30201` 的 `[1]`、`[2]` 分别对应 `38×10` 与 `41201×30`。分析仅对冻结字节码做静态解析，没有执行 Lua。

固定多奖励按完整 `ItemCfg` / `ItemCfg2` 参数和 provider 路由展开：`30057` 的贴纸走 type 20 → material provider；家具包 `30064`、`30065–30069` 走 type 15 → `58001.furnitures`。subtype 518 使用普通道具页的空 `use_list` 固定使用路径，并无 subtype 专属选择协议。带试用皮肤语义的 `30054` 仍阻断；随机、时限、自选资产但无通用 catalog/provider 合同的包也不靠参数形状开放。未知抽取概率或礼包产品周期未推测。

## 成就：109 / 110 只使用本地权威 owned state

[成就观察与推进](../../v5_server/business/h08_achievement.py)及[规则](../../v5_server/business/h08_achievement_rules.py)从既有 seed 与 accepted replay 推导：

- **109**：按 canonical archive ID 去重，从 owned `14009.archives[].exp` 经 `h07_archive_texts.MINIMUM_EXP` 推导档案好感/等级档；不以 `trust.level` 代替，alternate form 不重复计数。
- **110**：只读取 owned hero row 顶层 `14009.hero_info_list[].clear_times` 并按已配置阈值计数；不以 `hero_base_info`、章节通关次数或信赖字段代替。

两项都保留 seed 下界、已领取状态和稳定 `achieve_time`；缺字段保留已有下界，畸形相关字段明确失败。favor-gift 的现有 observer 接入成就通知。主线 `condition=100004` 上游要求 `[stage_id, die_count=0]`，当前章节 provider 没有零死亡字段；冻结规则与现有 provider 也没有权威累计消费金额。因此这两类条件仍不从通关次数、当前余额或单笔交易推导。

## Capture 语义与明确未实现部分

残余矩阵逐段覆盖 22 个 marker 和全部 21 个唯一 C2S 命令；另有一个 marker 外的 `32054` 触摸事件。三项容易被“result=0”误判的请求已经对照冻结上游处理语义：

- `18034` 的阶段一缺项判断已在阶段二纠正：canonical seed含18001及当前活动状态，现已接入只清除当前活动is_new的持久事务和18035结果回包，并完成原生入口检查。详见[阶段二说明](h08-remaining-catalog.md)；本页其余阶段一验证记录保持当时口径。
- `32054` 是空请求的看板娘触摸；本地接受事件、写 role ledger 并推进现有 task 6013 一次，但没有上游总/日触摸计数和 Oath 410000 广播。
- `69002` 是只读 MYTHIC 排行查询；本地仅回 rank 1 的未排名 sentinel，不导入排行榜，不保存查询结果。

`16012` 抽卡记录/SSR 计数是只读查询，当前没有实现抽取 RNG 或任何概率。story-reading 没有 C2S 请求；两个 Mimir 阶段在样本中明确 skipped。虽然本地已有 67002 技能升级、67010 解锁处理器，但本批 marker 未触发，不能据此宣称样本验证了 payload、成本、限制或周期。

## 自动化验证及原生验证状态

[全套测试摘要](../../qa/h08-sample-completion-20261026/tests.json)记录 **770 tests / 52 suites 通过**，`source_unchanged=true`。覆盖既有业务与本轮商店、礼包、成就等测试。

[集成摘要](../../qa/h08-sample-completion-20261026/integration.json)为 `passed=true`、`formal_unchanged=true`、`native_gameplay=false`，并将两类自动化证据分开：

- **Actual-copy**：使用精确 formal revision 535 / 446 条历史副本，没有补造余额或进度。8 笔可满足账户条件的 configured-shop 购买通过；shop 11 的一条碎片购买因角色等级锁与余额不足未测。8 项坏报价均保持无写入和连接 heartbeat。实际账户没有礼包源道具，因此 9 个指定礼包实际副本用例标记为未测试。13 槽日商店混合购买返回 `[17023, 28007, 20013]`；保留原 446 条历史前缀，副本结束为 revision 544 / 455 条事务，当前与冷启动均校验 196 个编码。
- **Synthetic packages**：全新隔离 seed 显式放入礼包库存，31 个包均通过；验证永久 skin 锁定可持久化、重复 skin 被拒绝且不扣除礼包，并通过当前/冷启动 196 编码检查。该结果不代表礼包已在真实玩家账户中实际消费。
- **Native gameplay**：主代理随后使用 computer-use 技能实际运行了两轮客户端，详见下节；自动化证据中的 `native_gameplay=false` 仍准确描述该文件自己的测试方法。

## 集中原生验证：实际购买与完整冷启动

2026-10-27（UTC+8），在现有打包管理器中启动服务与 AGLocalLab 隔离客户端，两次均由 Windows 凭据管理器自动取用凭据，没有系统凭据弹窗。业务绑定为97模块、144处理器、196初始化provider，客户端模板仍为v34；只更新审核后的源码绑定与外置runtime，EXE/ASAR不变。

第一轮通过游戏界面正常购买五项：

| 商品 | 数量 | 实际价格与界面结果 |
|---|---:|---|
| 每日采购：寒霜之牙情报2014006 | 1 | 金币10000；限购3/3→2/3。 |
| 每日采购：自奏的竖琴I 2004037 | 1 | 7.5折金币12000（原价16000）；四星、初始等级1，随后本日售罄。 |
| 合作商店：重构秘仪11000006 | 1 | 对应合约凭证4；余额510→506，限购40/40→39/40。 |
| 换装商店：兔兔奇遇15000053 | 1 | 换装券98，固定返还10；获取动画、皮肤与返券汇总、已拥有状态正常，余额568→480。 |
| 换装商店：仅予你的魔法15010040 | 1 | 换装券49；场景资产显示已拥有，余额480→431。 |

购买“特别看护”前，客户端提示缺少其依赖的“护理时间”换装，已取消，没有提交购买。皮肤获取展示页需要点击中央空白区域继续；底部空白、Escape和Return没有关闭，中央点按后正常进入奖励汇总，未发现对应Lua异常。

第一轮正常退出游戏，管理器确认客户端已关闭后正常停服；再启动全新服务实例及游戏。冷启动实际界面确认：寒霜之牙情报持有8（原7）、剩余2/3；竖琴仍本日售罄；换装券仍431；“已购买皮肤”首项为兔兔奇遇，“已购买额外内容”首项为仅予你的魔法，两者仍售罄。第二轮没有再次购买，登录后正式存档与重启前逐字节相等。

本账号未拥有“星仪”，客户端已明确提示后允许先购买换装；本轮没有解锁该角色，也没有将购买等同可装备。附加场景资源尚未下载，获取时的影片已跳过，不能宣称场景影片播放或角色换装装备已实测。钥从原生购买、全部目录逐项购买、31礼包实际使用与成就109/110跨门槛也未标成原生通过，分别保留认证副本、合成fixture或专用回归的验证口径。

正式存档由r535/446条事务正常推进至 **r540/451条**，新增恰好五笔购买；原446条前缀保留，没有人工编辑存档、注入奖励或回档。最终SHA256为 `4320e3be2f448125db01f80344dc09eb71f62d69754aae5827ad02ebe62837d9`。两轮都正常退出客户端后停止服务，私有阶段快照与界面事实记录见 `qa/h08-sample-completion-20261026/native-stages` 和 `native-notes.json`。

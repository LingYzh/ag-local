# H08 剩余商店目录：实现边界与验证

本文记录 2026-10-27 阶段二的配置商店扩展、价格与奖励合同、明确阻塞项及自动化验证。它描述本地可重放规则和指定样本时钟下的目录，不代表所有目录行都在当前账号库存中，也不替代原生客户端验收。

## 目录覆盖

冻结的官方 `20007` 配置全目录共有 742 个商品行：shop 3/4/5/15/17/220/308 分别为 526/60/8/108/26/5/9。shop 15 的 108 行已包含在旧规则中；本轮新增其余 634 条动态 SKU 规则，并从当前 `20009` 货架及冻结 `ShopCfg3` 补入 shop 308 的静态商品 `200010000`。新增共 635 条规则。旧 410 条规则保持原值，因此当前 configured-shop 规则合计 1,045 条、覆盖 13 个 shop：3/4/5/6/10/11/12/13/14/15/17/220/308。机器证据记录旧规则保留及目录行指纹。

| 新目录分类 | 数量 | 当前处理 |
|---|---:|---|
| 奖励和路由可闭环 | 560 | 仅在 SKU 仍存在于当前 `20009` 库存、价格、时间、等级、活动、限购、前置商品和资产归属检查通过时购买。 |
| RMB 支付 | 30 | 明确拒绝；本地未实现商品支付及支付订单合同。不能转换成虚拟货币扣款。 |
| 周期礼包履约 | 42 | 明确拒绝；购买后逐日发放、重置、漏领补发及去重状态未形成经官服采样确认的完整合同。不得把周期奖励提前一次性发放。 |
| subtype 513 福袋 | 3 | 明确拒绝；需福袋专属状态和选择/履约合同，不能只按固定 `param` 发奖。 |

在官方样本时钟下，560 条可闭环规则中 101 条位于开放时间，全部由隔离 synthetic fixture 实际购买并通过冷启动检查；其余 459 条在该样本时钟下处于配置时间窗之外。集成 JSON 的 `closed_or_blocked.null=459` 指这些已识别规则当前不开放，不能解释为奖励映射缺失或未知规则。时间窗随运行时配置和时钟变化，不能据此把其余 SKU 注入玩家当前货架。

## 奖励、礼包与价格

奖励优先按冻结 `ShopAction` proto14 选择 `RechargeShopDescriptionCfg`，再根据 subtype 和完整 `param` 展开；不能仅因 `ItemCfg` 有同 ID 就覆盖描述表。Shop4/5 专项核对 68 行，其中 65 个 subtype 501 固定包展开成 261 条子奖励记录，3 个 subtype 505 周期包保留为阻塞项。固定包子奖励再按 `ItemCfg` / `ItemCfg2` 的类型走既有 grant/provider 路由。shop 308 的额外静态货架行使用冻结 `ShopCfg3` 的直接 `give_id` 配置。完整交叉表见机器证据索引。

零价只对明确标记且有冻结规则依据的 SKU 开放。客户端通用购买分支仍在 `20012` 请求中发送 `cost_items=[{id, num:0}]`；本地保留该零值行，但不扣钱包。`num` 是必填字段，本地 codec 的合成 round-trip 验证能保留显式零值；现有证据没有一条官服捕获的零价请求字节，因此不把 codec 探针说成官服样本。

shop 17 的 26 行 `cost_type=2` 使用混合报价。客户端按每个商品行的请求前余额分别生成报价；本地结算会先聚合整批成本，再只分配一次货币 1 余额，余款计入货币 32。当前本地兼容策略按货币 32 余额优先扣减，剩余部分扣货币 31。两行测试在每行均报价货币 1 为 100 的情况下，总扣款仍只使用货币 1 为 100；另一混合测试得出货币 1/32/31 扣款 20/10/950。32→31 是本地结算策略，现有证据不能证明官服在 30 与 31 之间的平台币选择顺序。

整批成本先用购买前权威钱包验证，再应用同笔交易奖励；该笔 SKU 或同批其他 SKU 的奖励不能垫付当次成本。低余额、错误报价或失败投影都保持无写入。购买门槛 type 1 读取 `12009.user_level`，等级等于阈值时开放；RPC 预览也会将已接受历史任务/成长投影出的当前等级用于判断。缺少权威等级字段时失败关闭。仍须同时满足当前 `20009` 库存、时间窗与其他商品条件。

资产兼容性修复覆盖已有英雄行缺少重复字段 `unlocked_skin` 的情况：把缺省视为空列表并为已有英雄追加皮肤，同时保留行内其他元数据。相关测试用真实 seed 行形状验证了 grant 输出及输入对象不被原地改写。

## 18034 红点与自动化结果

此前残余结论把 `18034` 误记为缺少本地权威 provider；阶段二核对完整 canonical seed 后已纠正。seed 含 `18001` 及当前 `activity_id`、`is_new` 等状态，所以本地只接入新赛季红点已读操作：空请求 `cs_18034` 以结果消息 `sc_18035` 返回；目标锁定当前活动，只将匹配行的 `is_new=1` 清为 `0`，保留完整 provider 的其他字段。它不改角色 own、钱包或任务，不推送 18001。重复已读是成功无操作，不增加账本或 revision。

自动化证据如下：

- [tests.json](../../qa/h08-remaining-catalog-20261027/tests.json)：788 tests、54 suites 全部通过，源码摘要未变。
- [integration.json](../../qa/h08-remaining-catalog-20261027/integration.json)：从精确 formal r540/451 副本开始，不补造余额或进度；五笔购买只写入临时副本，保留原 451 条前缀，副本结束为 r545/456。synthetic fixture 隔离运行，明确资助且设定所需等级/活动，完成样本时钟下 101 条开放的确定性 SKU；结束为 101 笔 fixture 事务。两项均通过冷启动检查，formal unchanged 为 true。
- [mixed-integration.json](../../qa/h08-remaining-catalog-20261027/mixed-integration.json)：两种隔离账户批量/混合支付用例通过，每项单次 CAS；formal unchanged 为 true。
- [phase2poly-integration.json](../../qa/h08-remaining-catalog-20261027/phase2poly-integration.json)：18034 的 7 项测试通过，涵盖真实 codec、持久提交、冷重放、重复无操作、坏索引拒绝及完整 provider 字段保留。
- [binding.json](../../qa/h08-remaining-catalog-20261027/binding.json)：绑定为 98 modules / 145 handlers，正式存档保持 r540；EXE 与 ASAR 未变，外置 runtime/profile 更新。新 profile SHA-256 为 `7ae981fa542cfb93302833e4af0d93fc91600b3567bd881da42024dac7317cce`。

以上集成 JSON 明确记录 `native_gameplay=false`。临时副本和 synthetic fixture 验证不等于真实客户端操作，也没有向正式档补造状态。

## 原生验证

两轮均通过打包管理器及 AGLocalLab 隔离账户免输入启动，使用 Computer Use 操作实际游戏。第一轮正常购买五项：shop3 朝夕相伴精确特惠包（32×150）、shop4 每日应急冷却包（免费）、shop5 新手养成补给包（32×100）、shop17“与你同在的每一日”皮肤128403（1×980）、其附赠场景6059“雨夜之约”（免费）。奖励、库存/售罄、限购及资产入账由界面和原生请求/持久账本交叉核对；皮肤装备/助理提示选择取消，原资料设置保留。已有英雄1284保持解锁状态，确实覆盖了旧英雄行缺少 unlocked_skin 字段的兼容修复。

随后正常进入多维挑战入口，18034 仅清除当前4407301活动的新赛季标记；返回挑战页“新”标记消失。共五笔购买与一笔已读，正式档从 r540/451 推进到 **r546/457**；原451条账本前缀完整保留，没有人工改档、资助、补造或回滚。

完整停止并重启服务和游戏后，保存原字节一致；原生复查大厅余额3246/3837、shop3剩余1/2、shop4免费卡与首屏红点消失、shop5售罄，以及已购换装列表。第二轮没有再次购买。多维标记的冷重开结果由完整provider重放审计验证，第二轮没有再次目视挑战页。

最终 [native-audit.json](../../qa/h08-remaining-catalog-20261027/native-audit.json) 通过：逐阶段196项provider编码、六笔事务的成本/奖励/资产核算、两组桌面启动/退出凭据、两层运行绑定及监听释放均通过。正式档SHA-256为 `2752835f8c34d29f46b5867a717dd1c9298e38498130309057b3a6aed02e0ca5`。两轮游戏和服务均正常退出/停止。

## 资源下载后续与未验部分

用户允许资源下载后，仅扩展已固定 Windows 索引的 `/pc/resources/<md5>.ys`：服务按需从采样中出现的两个官方 HTTPS CDN 获取，流式写入并严格校验大小/MD5后原子发布缓存，支持Range；不放开任意地址、重定向或客户端认证信息。语音包下载仍未接。824项回归、四组PowerShell启动检查通过；外置profile/runtime更新为98模块/145处理器，当前profile为 `a4a1fb535bc49916e28db0ee82ed8ce498baf3edb16b7a3ddf63468d1e9becb4`，EXE/ASAR未改。

已购场景视频 `128403_login.usm` 由实际服务HTTP探针成功下载45,513,216字节并完整校验，两次Range均206、缓存可复用。该探针是Python请求，不是原生播放。已购列表卡片禁用，未能从该入口重新打开已购场景，因此“雨夜之约”的游戏内视频播放保留未验；第二轮看到的“悠闲盛夏”为另一已有场景，不作其下载成功依据。其余SKU的广覆盖来自明确标注的临时副本/fixture，不宣称逐个完成原生操作。

资源全量差额与56项未下载清单见[资源收工清单](h08-resource-download-status-20261027.md)，最终绑定/验证摘要见[证据69](validation/h08/remaining-catalog-resources-69.json)。

## 机器证据索引

| 证据 | 内容 |
|---|---|
| [remote-shop-catalog-evidence.json](../../qa/h08-remaining-catalog-20261027/catalog/remote-shop-catalog-evidence.json) / [说明](../../qa/h08-remaining-catalog-20261027/catalog/remote-shop-catalog-evidence.md) | 742 行官方 `20007` 配置、634 条新增动态 SKU、静态货架补项、规则分类和冻结源指纹。 |
| [旧 410 行矩阵](../../qa/h08-sample-completion-20261026/shop-evidence/final-sku-matrix.json) | 原配置商店规则和逐行奖励/库存依据；需与新目录证据合读。 |
| [shop4/5 固定礼包证据](../../qa/h08-remaining-catalog-20261027/shop4-5-fixed-package-evidence-20261027.json) / [说明](../../qa/h08-remaining-catalog-20261027/shop4-5-fixed-package-evidence-20261027.md) | 65 固定包、3 周期包、完整子奖励和类型路由。 |
| [周期礼包后续调查](../../qa/h08-remaining-catalog-20261027/periodic505-mail-followup-20261027.md) | 历史上游周期邮件服务参考及仍未证实的当前履约边界。 |
| [配置商店实现](../../v5_server/business/h08_configured_shop.py) / [规则](../../v5_server/business/h08_configured_shop_rules.py) | 动态 SKU、报价、等级和批次钱包结算。 |
| [unlocked_skin 回归测试](../../tests/network/test_h08_remaining_shop.py) / [18034 回归测试](../../tests/network/test_h08_polyhedron_redpoint.py) | 资产重复字段缺省兼容与红点事务边界。 |

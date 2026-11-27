# 多维纯引擎合同（2026-11-11，未接生产）

该族仅为本地兼容实现，未连接游戏、正式存档、SQLite 写入器或 RPC；既有唯一角色 CAS 提交器负责消费 effects。配置来自冻结 APC 的 `polyhedron_contract.json`、`polyhedron_cfg.json`、`polyhedron_catalog.json`、`trial_system_data.json`，原始 SHA 分别为 `2b5a91ac6cf8e04bebc35feec34dbc67a1dee57a3395e308dc7ee63a1ba187b5`、`37e84c4b843debce3dc31febc4730149c7de9be29adbcb61c4d630402c396ab4`、`47c3ac0beaced23f7f3b57a4e9f14bb17e41d923f1bf6e63c97f7e4c02dff4ba`、`28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e`。静态数据不从运行时 QA 目录读取；不导入执行 APC 代码。

当前 DTO 为基本类型：save UUID4、递增 revision、单调 next_run、当前局与必要待办、终端/信标/可用角色/图鉴、周水位及已领集合、必要终局结果和可证明累计。结束的局内每一步不保留在当前 DTO。`fresh_state` 仅用于确有新档事实；`from_legacy` 接受真实 18001 与可信 45/46 余额，旧局未知时保留原 provider、禁止消费/补奖；旧终局只能 `clear_legacy` 返回大厅且无任何奖励。旧周领奖历史不能证明完整时，本周领取拒绝，下个真实跨周才创建确定的空资格。

`prepare_intent(state, action, body, now, rng=...)` 复制当前态并产生事件、候选、effects；随机仅在此构造阶段从传入 RNG 取值，事件存有每次选择的边界与结果。`apply_intent(state, event)` 校验 save UUID、revision、当前态 SHA、请求及完整随机 tape 后，纯确定性重算候选与 effects，不调用 RNG；coordinator 必须把该事件视为仅服务端生成的受信 intent，不能允许客户端自选 tape、单独伪造 event 或作为身份证明提交 SHA。普通状态渲染 `render` 和 `initialization_notifications` 无随机/历史读取。已结算局再次 `abandon` 返回同一 18005/18001，候选与前态相同、effects 无资产或凭证；接入方不得为此追加事实或写入。

事件动作：start、battle_enter、battle_result、gate、reward、reroll、recruit、shop_buy/shop_refresh/shop_heal、team、abandon、reset、terminal、terminal_reset、astrolabe、beacon、unlock_hero、combo、clear_redpoint、claim、period；`RPC_ACTIONS` 给出 p18/p66 对应，`response_for` 产生 ACK。`unlock_hero` 的 owned_heroes/mapping_items 是 coordinator 从已确认账号抽取的证据，绝不能当作 wire 字段；付费物品扣除和其余 effects 全由共享余额/首获系统审验。战斗 enter/result 必须匹配 mode save UUID、run、node、stage、单调 attempt 和已发布 bid，type52，角色使用固定 standard_id 的本模式临时 type2 模板，不授账号英雄、不套主线限制。逐角色 HP 报告必须精确匹配当前队伍，否则拒绝；缺报告保留既有 HP；未提供可验字段不推断承伤或健康通关。断线后必须发布新 attempt；旧 attempt 不可消费。

本地 APC 兼容政策保留初始 10000 HP、600 局内币、关卡门及稀有度抽样、局内部分终端/信标效果、经验/积分公式和20阶周奖；这些不是官服实测。精确 route 1001–1007、2001–2008、3001–3010，首战、招募、商店、奖励、首领及终局均可从自然路径进入。战斗/招募/奖励待办不可用其他类别的操作跳过。周水位为 UTC+8 周一05，必须先提交 period maintenance 才能处理跨周后业务；仅 45 和当周领奖集合清零、终端重置次数恢复1，46及永久解锁保留。effects 的 `set_items`、`items`、`costs`、`receipts`、必要 18001/18005 和 ACK 由现有唯一 CAS 在全部帧预编码后一起提交；领奖 receipt 身份是 `[polyhedron_week, period_start, level]`，结局是 `[polyhedron_run, run_id]`，尚需共享 receipt 引擎做 typed proof 和永久键约束。随机状态本身、纯引擎输出和客户端请求不构成持久成功。

上游明确 partial：试炼招募类型1未实现；某些终端、珍宝效果及复活次数未完全重建，地图/事件与结果公式仍属本地兼容；无 nonce 无法完美区分跨节点同内容的迟到选择。不得从旧余额重建历史战斗次数、教学、付费、成就或血量；`POLYHEDRON_PASS` 如需任务消费须由验证通过的真实终局事实产生，不能冒充其他玩法成就。冷登录必须先预编码精确当前 18001，已完成有可证结果时再推 18005，不得退回别局抓包。后续仍须真实角色 CAS/永久 receipt/codec 帧/SQL 失败、冷恢复、ACK、客户端及用户实战验收；目前仅为合成纯引擎测试。

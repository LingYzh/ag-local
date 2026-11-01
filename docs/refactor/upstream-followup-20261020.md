# 上游后续业务参考（2026-10-20）

## 查验基线

本次只读 GitHub REST API、固定 commit 的 raw 源码与当前 321 schema/已有研究记录；没有下载到工作树、运行上游代码、启动客户端或读取正式账号存档。

- 最新 `main`：[`b5cdab1477dca8731ef09864f3f22dd9349fa82e`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/commit/b5cdab1477dca8731ef09864f3f22dd9349fa82e)，提交于 2026-10-20 10:00:34 UTC；tree `fc85e1309dabc82fa3668459ae2cc50a71eda966`。
- 最新 tag 仍为 `v5.0.1`：[`041738120e53eed7228c7500e6be4c94060e8325`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/tree/041738120e53eed7228c7500e6be4c94060e8325)；另一个 tag 是 `v5.0.0`（`b9be07a8b8a28a67edf7480580e7bb7eef10941f`）。
- [`v5.0.1...main compare`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/compare/041738120e53eed7228c7500e6be4c94060e8325...b5cdab1477dca8731ef09864f3f22dd9349fa82e) 显示 main 仅领先 4 个提交，变更文件只有 `README.md` 与 `README_EN.md`。**自 v5.0.1 后没有新增业务源码或配置。**
- [`v5.0.0...v5.0.1 compare`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/compare/b9be07a8b8a28a67edf7480580e7bb7eef10941f...041738120e53eed7228c7500e6be4c94060e8325) 中，任务、商店、库存与账号存储相关变更集中在 `operations.py`、`task_listener.py`、`shop_service.py`、`inventory_service.py`、`account_db.py`。`admin_cat_explore_service.py` 在 v5.0.0 已存在，且 v5.0.1 没有改它；其文件对象 hash 为 `e7abca5e014e386c59831bbd77be23a7f404cb45`。

因此后续只能把 v5.0.1 当作既有静态参考，main 的新提交不提供可移植业务增量。

## 业务对照

| 领域 | 当前 321 与本地状态 | 上游可借鉴点 | 冲突、限制与所需证据 |
|---|---|---|---|
| 弥弥观测站状态/入口 | 当前 p67 schema 有六组请求；本地已接入 `67012→67013` 周首次进入标记与 `67001` 状态推送。用户已确认两轮体力三路径、观测站入口与重启持久化。 | 上游 `67012` 仅置 `weekly_scene_open`；`67001` 是完整状态推送。可对照字段与状态存储，不需新做入口。见 [`admin_cat_explore_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/admin_cat_explore_service.py#L148-L224)、[`67012` operation](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L9507-L9520)。 | 用户最后所称“观测站领奖”不能仅凭按钮名判断是 `67006` 派遣结算还是 `67008` 周奖励。应先在最新一轮捕获中识别命令、配对响应与资产推送。已有细项见[站点契约审查](station-contract-research.md)。 |
| 观测站派遣、技能、解锁、奖励 | 本地只支持状态显示/周首次进入；当前 schema 形状已知：`67002` 技能升级、`67004` 派遣、`67006` 结算、`67008` 周奖、`67010` 解锁。 | 上游的状态模型包含队列、技能级、累计派遣与每周标记；协议 handler 在 [`operations.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L9362-L9520)。 | 不能移植其成功逻辑：`67006` handler 硬传 `force_finish=True`，绕过未到期保护；结算把不同效果百分比统一放大区域奖励，而当前 321 技能/奇遇效果分属代币与经验，推荐区域天赋是 30% 而上游固定写 10%；`67008` 使用自定义 `WEEKLY_RATE_MAP`，当前客户端的奖励倍率来源还未恢复。需捕获用户刚点的领奖动作；若未覆盖成功路径，再采一段真实可领流程，保存操作前后 `67001`、`67007/67009`、`17023` 及重启后状态。不可用强制提前结算替代等待。 |
| 普通/周常任务领奖与 XP/活跃点 | 本地已有 `28010/28014/28016` 白名单领奖、每日/周常重置、ID 12 管理员经验、ID 22/35 活跃点及已确认事件联动；不猜测未发生的任务进度。见[领奖契约](h07-task-claim-extension.md)和[每日任务采样说明](daily-task-reward-sampling.md)。 | v5.0.1 `operations.py` 有单领/批领与奖品合并，`task_listener.py` 加强条件参数解析、按任务类型过滤及 stage condition 401 的精确关卡匹配。可借鉴“空参数不得当通配符、任务类型/活动范围显式过滤”这一防错原则。见 [`TaskSubmitOp`/`TaskOneKeySubmitOp`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L830-L1153)、[`on_stage_pass`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/task_listener.py#L208-L310)。 | 上游的 DB task 表、旧条件和事件总线不是本地 role transaction 账本。其 `on_dispatch_finish` 虽会推进 condition 10/1014，但 p67 的 `67006` handler 只结算和发状态，没有调用该事件；不能推定派遣会推进本地任务。批量采样应针对一个实际完成的游戏事件，记录任务行前后值、事件 RPC 和 `28007`。 |
| 通行证每日任务/单领奖励 | 当前 schema 已有 p34 的 `34030/34031`、`34032/34033`、`34034/34035`、`34036/34037`；本地任务领奖未开放 type 7，`71001` 示例奖励 ID 14 是合约经验，不是普通库存。 | 上游提供查询、单领、一键领取与购买等级流程，字段形状可作导航参考；见 [`Passport` operations](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L2641-L2805)。 | 这是可控的下一项候选，但必须先证明当前赛季/任务行/ID 14 状态来源及回包顺序。建议只采 `34030` 状态查询 + 一个已达成且免费的 `34032` 单领，并记录 `34031`、`34033`、资产/任务通知及重启恢复；先不采 `34034` 一键和 `34036` 购买等级。 |
| 普通英雄技能升级/一般解锁 | 当前 schema 有 `14030→14031`；本地 progression 已支持有门槛的剧情、信赖与关系网解锁，但没有通用 `14030` 技能升级。 | v5.0.1 `SkillUpOp` 明确注释客户端收到 `14031` 后本地加等级，角色刷新 `14007` 应在 ACK 后发送；严格预编码与刷新次序可供验证。见 [`SkillUpOp`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L2928-L2971)。 | 不能把旧 `HeroService` 的成本、授权角色、升级批数或响应顺序直接当 321 证据。需一次合法单级升级样本和一次资源不足拒绝样本，对照当前技能配置、`17023` 和 `14007`；暂不纳入同一批商店/抽卡。 |
| 商店购买与一般物品使用 | schema 有 `20012→20013`、`20014→20015` 等商店消息；本地没有通用商店 handler。`17012→17013` 当前仅限已证实的体力恢复物品子集。 | v5.0.1 `ShopService.buy_goods` 展示费用/赠品/限购/履约同事务及通知回滚；`UseItemOp` 委托库存服务。见 [`shop_service.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/shop_service.py#L624-L662)、[`ShopBuyOp`/`UseItemOp`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/041738120e53eed7228c7500e6be4c94060e8325/v5_server/operations.py#L1669-L1894)。 | 上游商店带有周期礼包、皮肤/场景、限购和旧 DB 状态，不能作为普通商品的通用规则。下轮若要扩大物品消费或商店，应只选一个当前 321 普通商品/一个明确物品类别，核实扣费、限购计数、道具类型化效果、奖励推送与任务联动；排除充值、周期礼包、随机商品和未采样副作用。 |

## 建议下一步

本轮日志已闭合按钮映射：`3af7d3bc-0300-4413-9102-01fb9977e9cf` 的领奖是 **67006 派遣结算**，没有成功响应，67008 未出现。无需再让用户仅为区分两条命令重复启动。下面的判断分支已经走到“需要官方成功采样”，已提供[九步集中采样](station-business-sampling.md)。

1. 优先把用户最后点击的站点领奖动作映射到 `67006` 或 `67008`。如果捕获已包含成功响应，就围绕该条路径而不是整个 p67 做小范围实现；若只看到了按钮或失败请求，不把它记为领奖契约。
2. 站点路径闭合后，低成本的独立候选是通行证“查询 + 一个免费单领” (`34030`、`34032`)。本地任务账本/奖励原子提交可复用；需要以实际样本补齐 ID 14 合约经验投影，不顺带做一键、付费等级或商城。
3. 将英雄技能升级或普通商店作为后续单项样本。对当前 321 来说，上游适合作为字段与事务边界地图，不是成功流量替代品。不要将 `task_listener.py` 的派遣监听误当作 p67 operation 已连接的证据。

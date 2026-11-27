# 弹珠接入当前 SQLite 的合同与验收

本轮继续 W10 的固定客户端 PC 单机核心，不代表完整交付或原生实测。依据固定客户端 307/321、冻结 APC 5.0.3 `f8e56eb27768301629401216d0a809ead22de594`，以及 `qa/resume-20261113/pinball-performance-identity.md`。不执行上游存档、服务或 Lua。

## 当前状态与提交

`h09_pinball` 保留 13 个阶段、28 个技能及有界累计统计；`h09_pinball_projector` 以当前 DTO 保存状态，不遍历 HistoryView。`h09_pinball_adapter` 只准备候选和通知，由已有连接完成所有必要 body、外层帧编码后，把当前 DTO、角色事实、任务状态和永久凭证交给同一个 CAS。普通结算不直接发货币或物品。

89402 仅接受 `stage_id/score/harm`；普通阶段按 harm 累计，挑战阶段保持最佳 score 并累计每次实际报告 score。Boss 40605/5300105 经过真实 54030/54032 会话与 ModeReport，不能从 89402 绕过。固定 Reserve caller 锁定首槽标准试用235、后两槽为空，使用六件实际配置装备；不允许用自有1194替换，不授永久角色。89404 仅装备已经解锁的主动技能，最多两个、保持选择次序，不能把被动技能或缺失技能当作主动技能。

89401 不包含累计统计；当重复表演只改变服务端累计值、没有改变客户端 provider 时，不重复发送相同 89401。共享任务有变化时仍发 28007，然后才发 ACK。累计统计和角色事实一起提交，冷恢复不重新执行已接受表演。

## 请求身份边界

固定客户端普通表演没有开始 RPC 或局次 nonce；89402 仅有上述三个字段，传输 idx 是连接内请求序号。相同连接重复 idx 按现有传输合同拒绝，不能再次记账；新的合法 idx 是新报告。重连后无法凭相同 body 证明是旧表演重传，因此采用 APC 的每次接受报告累计语义，不按相同分数永久去重，也不把服务端 `performance_sequence` 冒充客户端身份。Boss 使用真实 battle_id 的会话租约另行防重。

## 旧档与初始化

继承 89401 构造时保持原样；仅在实际修改准备时把 protobuf 缺失的 repeated 字段归一为空数组。关卡、等级和解锁技能必须相符，未知旧状态可原样读取，不能用猜测补出关卡或技能。旧累计统计只从已有任务得到同条件的最大下界，不累加各档任务进度，也不从最高分猜累计；`statistics_known=false` 保留未知含义。

新 policy10 若无 89401，仅用明确的新档标记生成零初态；运行时初始化在 10201 前发送该 provider，冷态恢复改用已提交 DTO。不可改写历史捕获或不可变 seed，以制造缺失 provider。

11001 只开放弹珠根3840801及其5个子活动，保留实际 template/theme/sub_activity_id_list，不把整个历史theme38一并开放。`ActivityDataTemplate` 的0是 no-expiry sentinel，但 Hella 首页返回回调会直接比较 `serverTime>stopTime`，不处理0。因而这6个本地开放行按冻结APC兼容做法使用明确未来的 wire 截止（uint32最大值4294967295），避免回调提前返回；这是有期限字段的本地可用性政策，不是官方运营日期或进度。不可变 seed 不随此 wire overlay 改写。

## 任务与领奖

任务只有共享 `h07 TaskProjector` 一个所有者；弹珠纯引擎自动生成的任务列表不写入另一个任务 map。`h09_pinball_task_rules` 固定当前 35 条白名单，排除 3820001 的 3 条和 3800407 的 1 条历史异族任务。奖励 item/source 使用固定物品类型映射。

经验证的新 policy10 在当前任务 DTO 补有限的 35 条零进度行。继承档只更新已经存在、未领取且未过期的真实任务行；缺失行不证明未领奖，因此不补出历史奖励资格。装备技能不回填旧表演进度。每次任务变化必须验证同一已接受弹珠事实的完整 before/after typed proof，不能仅凭调用 handler 或原始 kind 增加任务。

不可变 policy10 的初始化规则 pin 与运行时扩展明确分开：`FRESH_INITIALIZATION_RULES_SHA256=1623933ba2c3f6650ad97210a943def03463c6219aad4a31f195e897ccf87270` 及其基准表保留原语义；完整运行时 `RULES_SHA256` 覆盖新增任务、物品源和规则。后续扩展不能把改变后的整张表伪称为旧初始化 hash。

这些常驻任务沿用现有永久 task receipt，不以登录日、周次或资源版本重置。必要资产通知、ACK 或 SQL 提交失败均须零写入；单领、批领最后一项失败、重复领取、冷恢复和 confirmed reconstruction 是经济接线的必验项。

## 验收边界

`tests/network/test_h09_pinball.py` 的 8 项纯规则、`test_h09_pinball_projector.py` 的 6 项有限投影、`test_h09_pinball_task_progress.py` 的 3 项 typed 任务、`test_h09_pinball_battle.py` 的 8 项桥接检查已通过。`test_h09_pinball_sql.py` 的 5 项真实 SQL 检查已分别通过，覆盖普通结算、装备、连接序号拒绝、单领/批领及末项失败、type211 与 type3002 两族任务、必要 provider/资产/ACK/SQL 失败、冷恢复永久防重和确认态重建。新档任务领奖只增加固定 35 个精确 target，不开放任意任务。Boss 实际会话的入场无扣费、冷开旧bid拒绝、失败无推进、合成胜利与重复回执、推进后旧回执拒绝、全部12关再两次挑战的自然协议路线已过；胜利战报是合成，不是原生战斗。没有启动原生客户端、发布工厂包、写正式档或切换正式绑定。

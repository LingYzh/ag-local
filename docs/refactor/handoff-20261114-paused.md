# 2026-11-14 收尾与暂停续接

用户要求：本轮收尾后暂停，下次继续。范围仍是现有 Windows PC 单机 W01–W11；AI、多端资源、远程 Web 管理和 Linux 不在本轮范围。本轮最终回归已通过并封存，现已暂停；不开展新业务包。

## 已完成的本轮增量

- 虚构推演配置局 B1/B2 纯规则已验收：28 科技实际前置与总成本 204，10399 的前两次胜利追加程序窗，10699 的两次普通/精英免战，真实关卡保留与 wire `param=0` 的待办期遮罩，4+4 商店与 11103 的第五房间升级。免战不制造战报、bid 或胜利租约。
- C1/C3 纯规则：`force_configured=True` 让空科技新档也进入配置局；新局单次战术击杀最大值从 0 开始，历史最大值保留。显式放弃/失败结算不制造通关或难度解锁，未领取候选不补发。开局零完成房间的放弃得分为 0；报告 key100 为基础分、101 为倍率后分。Root 复现并修复了跨楼层租约仍能放弃结算的问题，补齐精确身份、待办代际、最新 attempt 和队伍检查。
- 随机准备层：`h09_rogueteam_preparation` 增加全部 55 正面圣物嵌套计划、房间完成效果先后顺序及配置掉落准备。完整合法未拥有域无放回抽取是明确本地兼容规则，保留 1310008/1320005 的实际稀有度偏置；所有随机结果由有界 Tape 记录，冷态只消费原结果。
- `h09_rogueteam_task_rules`：77 任务与有可信来源的 17 成就计算、双阵营程序、阶段元任务不要求先领奖、真实 clear 与 unlock 分开；旧快照只采用可证明的累计下界。通用旧战术次数保留在 `tactics_total`，不补造具体流派。六个 300011 被动击杀成就仍无可信 producer/mapping，不借用总击杀或 record88。
- 只读取证已收齐：原生 Rogue GetType=78；Controller 请求 activity_id 在 falsey 时回退 0，不能假定 1100；GetDest=nodeID 的后半链已证，工厂调用输入到 nodeID 形参的完整来源尚未证。Warchess 修正 missing/tag0→False、非零 tag→True，SEAL 扫描 secondary pool；EventsEnd 的 INTERACT 只控制清理，任意非 nil timing 可触发 global。未证明 native 每步调用时机，因此没有开放 global5/6/7/9/10。

当前纯核心规则 SHA256：`3f55883f604e1238e6224bb6391c885b978c9417436ececa94a894cde1dc77e8`。
随机准备规则：`4e3d5eb08b8a861a1856dd24f1d27d1d8cbd0ad5db9ef72919b7d8d8738f93b1`。
任务进度规则：`2e9697bf556837eb6ce66981e4a4c6e27511e1a891e527dbfca8382ef631b7ca`。

## 持久化与正式档边界

当前已注册的是虚构推演外围 88300 科技与 60054 的 1101 积分档位，仍由原有唯一角色协调器、真实钱包/资料投影、Codec 预编码和 SQLite CAS 提交。60 个固定领奖键逐键查询，不扫描历史；登录只读当前有限 provider，不写采用事件。此前合成 SQLite 全 60 档、防重、冷状态和 confirmed reconstruction 已通过。

候选模块合同仍是 221 模块 / 266 handlers，保留历史 151/161/162 +205 合同。完整 p88 局内 RPC、run settlement、战斗 type78 bridge、任务/成就同事务接线尚未注册；纯配置路线和测试夹具不等于客户端已可玩。外围 intent 当前仍严格只有 `technology` / `point_claim`，metadata 仍是初始无 active run 形状。

checkpoint schema3 当前摘要 `312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1`，历史 v2/v1 保持各自闭合契约；生产 `COMPATIBLE_RULESET_EDGES` 仍为空。最终规则升级、包与正式档迁移尚未完成。

本轮未启动游戏客户端或服务，未修改或切换正式档，未提交/暂存。已知正式基线仍是 r677 / commit `653f6e21ab55fa117342c97e752fdf89` / 194 个永久凭据；这只是上次核实的基线，下次应重新备份与检查最新正式档，不能用旧 QA 副本覆盖期间新进度。

## 下次按此顺序继续

1. 继续统一局内意图与当前 Projector，沿用同一 SQLite writer/revision/钱包，不能新增模式数据库。先定义严格、有界 active run / 最近报告 / 累计统计的版本合同，保留旧外围 DTO 读取；完整状态校验、战术 item 入局内 bag、进程失主 attempt 的只读恢复仍需实现。本轮明确延期了原 C2/C4，未写半成品。
2. 接齐 node/event/recruit/reward/shop/reroll/replace/discard/floor/plot/settle 和 type78 的当前会话 bridge。新档 start 必须显式 `force_configured=True`。原生 ModeReport 的 `stat_ids/stat_values` 已保留 wire14/15，应桥接到纯 helper 的 `record_data_ids/record_data_numbers`，不能声称字段不存在。HP 缺失保持原值，普通 owned 与四个精确 trial 身份严格分开。
3. 随机准备必须在真实候选边界取得精确域，再记录 Tape；不要为了准备完整动作而复制第二套状态逻辑。37 根事件的入房不重复分配还未接；初始各楼层 room params 与运行中全池事件需要分别校验。商店/候选池耗尽及 discard/replace 的真实待办 producer 也需完整检查，不能只注册一个拒绝分支的入口。
4. 每局永久结算键绑定 save UUID 与单调 run ID，重复 88306 只返回已提交报告，最近报告替换后仍不得再发 70/71、积分或任务。采用独立 Rogue 命名空间避免与其他模式键碰撞，只查当前/最近/下一 run 的有界精确键。零分效果中的零数量条目不得直接送入只接受正奖励的 grant helper。旧 opaque active 不可静默清空；显式放弃兼容策略应保留所有旧事实且不补造旧收益。
5. 将真实取得、战术激活、真实损失/退出报告中的单次最大值、以及已证通关放入同一事务，使用现有唯一 TaskProjector/achievement owner。永久证明需核对实际发布的任务/成就及钱包/资料后态，不能只核对模式 DTO。旧档已领奖 flags/永久凭据必须保留，阶段任务完成状态不能冒充领奖状态。
6. 跑真实 Codec/SQLite 自然路线、ACK/body/SQL 失败原子性、同局重复结算、冷态、confirmed reconstruction；再使用最新正式档副本联验旧凭据、原始 seed、各业务进度。最后完成包、两种工厂、data-only restore、集中原生验收，重新备份最新正式档后才切换。玩家完成战斗胜利；代理只做准备、非战斗操作和结算观察。

Warchess 其余状态机、剩余小游戏家族、W04 运营周期缺口及 W11 最终桌面/干净设备验收继续以 `validation/core-work-ledger-20261110.json` 为准，不能把本轮纯 Rogue 补齐说成 W01–W11 已完成。

## 验证与工具状态

Root 已独立验证本轮 B2 相关 50 项、任务与随机准备 36 项；C1/C3 的根审发现另补了租约回归。最后完整运行 `test_h09_rogueteam*.py`：**200 项通过，28.179 秒**；模块合同/检查点/永久凭据相关 **42 项通过，3.410 秒**。Python AST 与台账 JSON 校验通过，`git diff --check` 无空白错误，暂存区为空。上述数量有不同阶段的重复回归，不相加冒充新增测试数；自动化不等于原生验收。

统一解释器：`D:/ag-local/qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe`，运行 `-B -X utf8 -m unittest`，不使用 pytest。原生入口证据最终 JSON SHA256：`04a0269173922124219066a1012126ffe053f5e2337bf30cec47140c0ce23ecb`；Markdown：`ba9bf4210946df274b5ee5f9e7d83f6582bd09e0d02748c5f028ace3047bbf42`。

H 的 B1/B2/C1+C3 相关 ACP 会话 `3a20a104-ea03-46db-b810-24a4bb9df44f` 已关闭；相关 Luna 均已完成，无需续用或重新投递旧任务。下次新关键任务使用 H xhigh、辅助 Luna max，实操验证使用 6.1 Terra；只为相关返工保留必要上下文。

主要合同：`rogueteam-configured-run-contract-20261114.md`、`rogueteam-random-preparation-contract-20261114.md`、`rogueteam-task-progress-contract-20261114.md`、`rogueteam-sql-integration-contract-20261114.md`。只读原始证据在忽略的 `qa/resume-20261113` 与 `qa/h07`，不强行暂存 qa 或改忽略规则。

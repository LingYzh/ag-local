# 普通 Core Verification 引擎约束：静态证据（2026-11-18）

## 范围和来源

本审计只补普通 Core 的 native/frozen 规则证据，不实现引擎或接线。固定客户端 bundle SHA-256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。只读取现成 LuaJIT 原始字节、惰性 literal 表和已有 traces；没有执行 Lua、游戏、客户端或服务。

详细源文件与 SHA、关键 proto/pc、closure 捕获描述和奖励条件原始行见：

- [`core-normal-entry-traces-20261118.json`](../../qa/resume-20261117/core-normal-entry-traces-20261118.json)
- [`core-normal-entry-condition-closure-20261118.json`](../../qa/resume-20261117/core-normal-entry-condition-closure-20261118.json)

静态目录 DATA/RULES SHA 为 `409f2c13bf87412d153df5a7d3fc1a121eb111ec3c9ecac61424f250b574153e` / `e8156bde7848fb13ce82a355fe6e69f634914b5c4270912b7667bf2de5363bb4`。本文的 native 客户端证据不等于官服资格或持久化契约；frozen 只代表 `qa/upstream-20261109/v5_server` 快照。

## diff8 入口：当前 native 配置没有挑战前置

`CoreVerificationData.lua.bytes` SHA `050511ba2eb501ed48127f4dcba259d7d4e14901abc065c8aa3b5b08e9caf8a5` 的 Data Proto42 在 pc17 将 parent r15 初始化为 8；pc91 FNEW、pc92 同寄存器 TSETS 将 child Proto37 绑定为 `IsOpenChallge`。该闭包捕获 parent r15，分别查询 Alpha/Beta 的难度 `8−1=7`，只有两条记录的 `passState` 都真才返回真（Proto37 pc1–20）。这描述闭包本身，不证明普通 diff8 实际调用它。

实际调用先经过 `GetMaxUnlockByBossType` child Proto12：先按 `CoreVerificationInfoCfg.unlock_level` 与玩家 `userLevel` 筛选；再调用 `IsChallengeType`（pc24–26），仅真时才调用 `IsOpenChallge`（pc30–31）。`IsChallengeType` child Proto28（Data Proto42 pc73 FNEW→pc74 TSETS）读取 Info 的 `stage_type`，并比较数值 1（Proto28 pc6–8）。native literal `CoreVerificationInfoCfg` 的 256 条普通行中，`stage_type` 全为 0；已审计的 Core Verification traces 对此字段只有读取，没有写入点。因此当前普通 Info 没有 `stage_type=1` 的原生配置，不能据此认定 diff8 必须先通关 Alpha、Beta 难度7。未发现其他已审计模块动态补写该字段；这不是对未提取代码路径的全局证明。这里的 Info `stage_type` 不与任何 BattleConst 枚举互换解释。

当前可证的普通账号等级门槛来自同一 Proto12 与 literal：难度1–2需等级60，难度3–8需等级80（每难度32条）。Alpha/Beta先通难度7只能作为冻结兼容策略候选；native 普通入口规则仍缺证。

## cs75010 重置：native 与 frozen 分开

Native Action Proto10 以 child Proto2 构造 `cs75010 {type}`、绑定 child Proto3 `OnResetChallengeCallBack`。callback 在成功响应后按请求 `type` 分支：`type==0` 调 Data `ResetStage`（pc5–11）；所有 `type!=0` 调 `ResetHeroInfo`（pc28–31）。当前已找到的 UI 调用仅为：MainView 的两个 `OkCallback` 分别传0和1（parent Proto8 child7、Proto10 child9），InfoView 的 `OkCallback` 传0（parent Proto12 child11）；没有 native 调用其他非零数，但 callback 对任何非零值走同一分支。

Data Proto1/Proto2 的方法归属按父 Proto42 中同寄存器 `FNEW → TSETS` 配对，closure child id 与捕获描述已写入 QA。reset的直接 native 局部效果为：

- `ResetStage`（Proto1）重建 parent r7 的两个英雄锁列表；将 parent r6 当前阶段记录的 `passState` 设为 false；扫描 parent r8 的已领奖励状态，对 reward_type 4 写 `CoreVerificationRewardCfg[id]=true`，随后把 r8 换成 literal 表。这个配置名表写入和状态替换表达了客户端本地标记行为，不能据此证明服务器 claim 历史或重置后的持久化语义。
- `ResetHeroInfo`（Proto2）同样重建两个锁列表，并将 `GetMaxPassByBossType` 使用的 parent r9 表重建为键1、2的值均为 `8−1=7`。它只在 `IsChallengeType(info_id)` 为真时替换对应 r6 阶段状态；本周期普通 Info 的 `stage_type=0`，此分支不成立。该闭包没有访问 parent r13 的 score 表，也没有读写 r8 reward-state。
- 两个 callback 分支随后更新奖励/挑战红点、发出 `CORE_VERIFICATION_CYCLE_UPDATE` 通知并显示相应提示。reset callback 没有发领奖或 grant 请求。Data 的 `UpdateSuperScore` child Proto35 使用 parent r13；reset闭包未捕获该寄存器，所以没有直接清 score 表的证据。

冻结服务另有可直接确认的 SQL 行为：`account_db.py:6412–6420` 中 type0 删除当前 cycle 的 stage records 与 hero locks；非零只删除 hero locks。该 frozen 函数没有删除 claims、super scores 或 affix 选择。这是 frozen DB 实现，不能反推 native Data 闭包的本地状态语义。

## 英雄锁与队伍筛选

Data Proto10 `GetLockHeroByInfoID(self, info_id, optional)` 通过 Info 的 `boss_type` 取锁表。第三参 truthy 时返回该 boss 的锁；省略/false 时反向取锁：boss1 返回 `locks[2]`，boss2 返回 `locks[1]`（Proto10 pc3–22，常量1、2）。

普通 Reserve 子类的 `GetLockHero`（`ReserveCoreVerificationTemplate.lua` Proto0，parent Proto1 child0）读取 `customData.activityID` 作为 Info ID，在 pc2–6 调 `GetLockHeroByInfoID`，没有传第三参；然后把返回 IDs 追加到 `customData.lockHeroList`。InfoView 为当前 boss 显示锁则直接调用 `GetLockHeroByBossType(bossType_)`（Proto24 pc76–81）。普通战斗模板的 `GetHeroTeam` 返回 `heroList_` 与 `heroTrialList_` 两项（Battle template child Proto8）。Reserve 基类执行筛选的细节未包含在本次 evidence；这些 trace 不能证明 owned-only 或 trial 限制，也没有表明锁列表本身做所有权验证。

## 普通自选词缀与分数

所有256条普通 Info 的 `affix_pool` 都是空字符串。Data `GetSuffixList`（child Proto30）在空字符串时返回空表，否则原样返回字段。`GetAffixByTypeAndDiff`（child Proto15）读取的是另一字段 `affix_type`，是关卡配置词缀，不是玩家自选池。

Action `SelectSuffix`（child Proto8）发送 `cs75012 {id, affix_list}`；成功的 `sc75013` 由 `OnSelectSuffix` callback 交给 Data `OnSaveSuffix`（child Proto40），后者缓存 `response.affix_info.affix_list`。`GetSelectSuffix`（child Proto41）仅返回缓存列表或空表。这些方法不定义最多选几个、重复/互斥、升级、适用资格或积分规则。虽然独立 `ActivityAffixPoolCfg` 有 `point`、`multiple` 字段，但本周期普通 `affix_pool` 均空，审计到的普通选择路径没有把这些字段接入该池；不能将其解释成普通词缀上限、加成或升级机制。

native `sc75015` 只把 `id/score` 通知交给 Data `UpdateSuperScore` 保存，没有找到 native 计分公式。frozen `weekly_challenge_service.py:621–631` 的 diff8 公式为 `10000 + 800×affix_count + max(0, 3000−20×time_sec)`，其中 `time_sec=battle_time_ms/1000` 当输入大于1000，否则直接当秒。这个分支是 frozen 兼容行为，不是 native 规则。本地引擎应使用明确单位的 `elapsed_ms`，不能把 `<=1000` 的输入当秒沿用。

## 普通奖励条件与 claim 身份

惰性 literal 闭合到普通 `CoreVerificationRewardCfg` 的288行、48个非零 ConditionCfg ID，全部命中本次 `ConditionCfg.lua.bytes`（SHA `22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580`）：条件类型分布为11300×16、11301×8、11302×8、11303×16；详细 raw `desc/params/progress_show/type/id` 与每行 reward 引用见 condition closure QA。描述/参数表达 Alpha/Beta各难度通关、两Boss难度共同完成，以及 Alpha 或 Beta 的首通定义。它们是 native 定义，不等于本地已实现 predicate。

奖励身份需区别配置定义与领取周期。native reward_type 3 的1001–1008和 reward_type 4 的2001–2008、2011–2018、2021–2028静态 `cycle` 都为0；因此 `cycle=0` 本身不能决定是否永久一次。冻结 `operations.py:6826–6931` 将 type3 按当前 cycle 查重并以当前 cycle 记领，将 type4 按 cycle0 查重并以cycle0记领。冻结 `account_db.py:6298–6307` 的领取列表查询在当前 cycle>0 时返回 `cycle=0 OR cycle=current_cycle`。root需另行决定本地的绝对周期身份和永久奖励历史下界；native表没有周期 claim key 政策。

## Root 后续决策所需缺口

1. diff8 的 Alpha/Beta难度7前置在当前普通 Info 配置下没有触发证据；不要将 dormant 闭包视为已证实门槛。
2. 决定本地 type0/非零重置对记录、锁、score与claim历史的持久化语义；native trace 和 frozen DB行为并不完全相同。
3. 普通 affix pool 当前全部为空，普通自选项数量、互斥/升级/资格与本地score规则需要本地明确定义，不能从 `point/multiple` 推断。
4. 对普通reward type3周期领取与type4永久领取采用稳定的本地键策略；native `cycle=0` 对二者相同。
5. 决定是否将Reserve基类未审计的owned/trial约束纳入本地接线；当前证据只闭合锁列表选择与模板队伍字段。
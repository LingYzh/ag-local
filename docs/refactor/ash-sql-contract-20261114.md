# Ash 射击（3639701 / Type 89）SQLite 自然 RPC 集成合同

日期：2026-11-14  
测试：`tests/network/test_h09_ash_sql.py`

## 范围与证据边界

测试组合 `tests.network.test_h09_rogueteam_run_sql._borrow_policy10_fixture`，复用生成式 policy10 账号的真实认证、初始化、protobuf Codec、TCP 外层帧、role transaction CAS、SQLite receipt 和冷恢复。测试通过真实 `54030` / `54032` RPC 进入及结算 Ash；UDP 部分在进程内调用真实 `BattleEndpoint._application`，提交合成 opcode `130` ready 与 opcode `132` `ModeReport`。不继承或导入 fixture 的 `TestCase`，也不直接调用 Ash reducer 来代替自然 RPC。

战斗结果是合成协议输入，不代表原生客户端战斗、原生 UDP socket 或原生胜利。测试不启动服务或客户端，不访问正式档，不写 GM、手工进度、库存、provider 或 capture。

## 自然通关与结算

- 按 `h09_ash_data` 的真实 `front_unlock_id` 顺序完成全部 12 个 normal stage。每场通过 `54030` 的 type 89 battle body、真实试用角色引用 `hero_type=2 / hero_id=614201`、owner 与 battle lease 检查，再由 `BattleEndpoint._application` 校验合成 opcode `130/132`，最后通过 `54032` 与唯一 SQLite CAS 持久化。
- 每个 normal 首胜写入逻辑 stage 和一条 typed `ash_first` 永久 receipt，发出实际 `68183` point 0 通知，并只按 stage 配置给影片道具 79。12 个 stage 的新增影片合计 100；冷恢复后重打首关不再发 `68183` 或重复发影片。全程不运行通用战斗经验、体力或角色入库奖励。
- 所有 normal stage 完成后自然进入 flower stage。以合成 enemy 数分别提交 20、40、10、5，并覆盖一次 loss；通知反映每局实际分数 2000、4000、1000、500，持久最高分维持 4000，loss 不产生 normal first-clear receipt 或影片。
- 在影片 30 / 60 门槛附近走 `12120` 实际 notice RPC：未达门槛与未知 notice 被拒；达标确认成功；重复读取不新增 SQLite revision 或写入。
- 所有 stage 结算后以 `60201` 实际影片点数 100 领取一个合格 `60054` tier。核对 point provider 保留原 `reward_list`，影片道具 79 不消耗；冷恢复后再次领取被拒，receipt 与钱包不重复变化。
- 比较真实账号 owned hero 投影、40102 经验道具和 currency 4 体力。战斗试用角色对应的永久角色 ID 在玩家 owned 列表中始终不存在；战斗中的试用英雄不成为永久角色。
- Ash 任务由两个 task owner 自然投影并逐场比较，要求 Ash task rows 与等级相同。限时活动按账号实际 11001 父活动状态判断；默认关闭时不补建限时任务。常驻任务仅在任务 owner 的实际等级达到 native level gate 时允许新增，fresh 低等级账号不通过人工 seed 获取任务。

## 拒绝与崩溃原子性

- 入口拒绝未满足的 stage 前置条件、错误 battle type / activity、外部 trial standard / owner，以及未达到影片门槛的配置技能选项；每次比较 SQL revision、commit/head、Ash state、钱包、receipt 和双 owner task rows，确认零持久变化。
- 入口还验证过期 TCP ACK、错误 battle ID、另一条 owner connection、foreign UDP peer 和冷恢复后旧 battle report。冷恢复保留 orphan `pending`；新的合法 begin 使用新 bid 和递增 attempt 替换 orphan。合成 loss 清除 pending，但不记录 clear、影片、receipt 或伪造 dialogue progress。
- 在成功候选进入和 settlement 时分别注入 response body Codec、outer frame encoding、SQLite commit 三类故障。确认 entry 失败会取消未提交 session；settlement 失败不会标为 settled、不保存候选；去掉故障后同一已验证报告可重试并只提交一次。
- 成功 settle 后冷恢复时，禁止遍历 `HistoryView` 或对其物化前缀做指纹；所有 `read_history` 仅允许从 login / role head 读取最后一条。检查冷恢复无写入，历史读取行数受限，旧内存 battle lease 不能重复结算。

## 验证

使用仓库固定解释器运行：

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_ash_sql
```

2026-11-14 本地结果：`Ran 3 tests in 55.785s — OK`。

此合同只记录 disposable SQLite / 自然 RPC / 合成战报覆盖范围；原生客户端验证仍由 root 在完整验收中单独完成。

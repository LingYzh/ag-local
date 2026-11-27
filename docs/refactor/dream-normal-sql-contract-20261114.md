# 普通 Dream 3/4 SQLite 自然 RPC 验收

日期：2026-11-14

## 范围

新增集成测试：`tests/network/test_h09_dream_normal_sql.py`。

测试组合现有 policy10 disposable SQLite fixture，通过真实认证、Codec、TCP 外层帧、weekly RPC dispatcher、`BattleEndpoint`、owner/battle ID/UDP peer 校验和 SQLite 持久化验收普通 Dream 3/4。所有验证均由 fixture 自然初始化、普通 RPC 和合成战报驱动；不手工插入 `45001`/`45201`、模式、角色、星级、钱包或任务，不 mock `build_player`，不跳过 `54032`。

战斗结果是测试构造的 UDP132 protobuf `PrologueReport`，只代表 SQL/RPC 合成协议验收，不代表原生客户端战斗或胜利已通过。

## 验收路径

- 新账号自然初始化 `45201.mode=0`，读取菜单 `difficulty_list=[3,4,101,102]`；以 `45202` 自然选择 3/4，核对 `45201.mode=1`、正确 `45001.area_id` 和本期 roster 的 2/3 个合法 group。
- 以当前账号真实 `unlock=1` 的角色组成 type-1 `hero_list`。真实调用 `45110` 保存预设，并拒绝未拥有或已被同区域其他 group 锁定的角色。
- 在自然保存 `45110` 后，依据静态 `schema.json` 的 `p14_pb.cs_14014`（field 1 `id:uint32`、field 2 repeated `item_list:item_net_rec`）用现有库存中的 1 个 `40102` 对一个真实拥有角色执行 `14014`。断言 RPC 成功、库存实扣，完整 owned 投影、冷恢复和随后 type-10 的 `54003` 均保留该角色当前 level/exp。
- 普通 Dream 入口使用 `type=10`、当前 group 合法 stage、`index=0`、`activity_id=0`、`battle_times=1`。entry 返回 `54031`、`54003`、`54007`；合成 UDP130/132 与真实 `54032` 结算。验证失败/退出不计入 `use_times` 或加锁；成功只把实际三颗星写入 `45001.star_info.star_list`，`54033.battle_result.star_list` 保持三个独立 progress row。
- 验证 `45006` 领取前 reset 清空组进度但不返挑战次数；领取后 reset 被拒。`45004` 未达阈值、重复领奖、冷恢复后重复领奖及 area3/4 共享星档重复领取均被拒；area3 第3星的配置物品（41、37）准确入账，永久 receipt key 精确为 `["weekly_dream_normal_claim", 3, period_id]`，不含 area。
- 验证普通 area3 ↔ area4 ↔ `101` ↔ `102` ↔ area3 保持本期两区 roster、进度、共享领奖和挑战次数，不重新抽取 roster；冷恢复后 state、wallet 和 receipt 一致。
- 日05:00只清 `use_times`；跨周的旧战报被拒绝，刷新只清普通 Dream 进度/领奖并准备新 roster，旧周永久领奖 receipt 保留。跨周结算请求可同时触发框架本身合法的周期前推；验收检查旧 battle id 没有 `weekly_dream_normal_complete` 事实、没有新战斗奖励或领奖收据。
- 对 entry 和 claim 的响应 body 编码、外层 frame 编码、SQLite commit 注入故障，核对 SQL state、钱包、receipt 和 head/revision 无部分提交，移除注入后同一有效请求可正常提交。
- 另拒绝错误 mode、area 外 stage、非法 activity、未拥有 hero、错误 bid 和 foreign UDP peer。

## 时钟回拨语义

在新周 state 已提交后把测试时钟回拨，SQLite `ReplayCheckpoint` 按 fail-closed 规则拒绝旧时钟 RPC，并精确抛出 `InitializationError("sqlite-checkpoint-future")`。测试在该异常前后直接比较已提交 normal state、持久钱包余额/来源、SQLite commit id、各 stream frontier、settings revision/commit/head counts 和领奖 receipts，确认均未回退或新增。该结果只证明回拨不会回写或回退已提交水位及永久收据；回拨时钟下的 RPC 不成功。

## 运行与证据

使用仓库指定解释器运行：

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_dream_normal_sql
```

2026-11-14 本地结果：`Ran 3 tests in 45.008s — OK`。该测试不启动服务或游戏，不写正式档，不是原生游戏验收。

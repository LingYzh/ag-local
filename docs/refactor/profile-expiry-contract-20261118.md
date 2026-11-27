# 限时头像与头像框到期维护契约

## 范围

`h09_profile_expiry.py` 为 provider `32009` 中当前选中的 `icon`、`icon_frame` 生成本地到期修正。现有 `h08_profile.Projector` 仍是选择状态的所有者，SQLite 使用原事务与检查点格式。维护保留全部所有权记录，账本将它分类为无奖励状态变更。

限时头像框 getter 的静态路径已显示：客户端被调用时会检查当前框到期并尝试走默认框选择 RPC `32034`。静态材料没有证明存在到期定时器，也没有证明 RPC 会被服务端接受。当前头像没有观察到同类客户端回退路径；因此服务端对头像的回退是**本地兼容补充**，不宣称官服或 native 客户端已有此行为。证据及 SHA pins 见 [`profile-expiry-native-evidence-20261118.md`](profile-expiry-native-evidence-20261118.md)。

## 到期与 fallback 规则

- 只把 `32009.icon` / `icon_frame` 的当前值与各自 present list 中同 ID 的 ownership row 关联。仅当该 row 的 `lasted_time > 0` 且 `lasted_time <= now` 时，才认定当前选择可证已过期。`lasted_time=0` 是永久 ownership；`lasted_time>now` 尚有效。
- 缺少选择字段、列表字段或对应 ownership row 表示未知，不推断过期，也不生成变更。若列表字段存在，则整张列表都必须有效：容器和行类型正确，ID 为正 `uint32` 且不重复，`obtain_time` / `lasted_time` 为 `uint32`，`obtain_time <= now`。布尔值因 Python 中 `bool` 是 `int` 的子类而显式拒绝；超界和未来获得时间拒绝。
- 限时头像过期后，只有当默认头像 `2110841` 在原 `icon_list` 中有 `lasted_time=0` 的永久 ownership row 时才选择它；否则选择当前实际拥有的最小永久头像 ID。没有永久头像时 fail closed 并报 `profile-expiry-no-permanent-icon-fallback`。
- 限时头像框过期后，只有当默认框 `2001` 在原 `icon_frame_list` 中有永久 row 才选择它；否则清为 `0`。即使列表中有其他永久框，也不替换为其他框。
- 默认身份来自 pinned native `GameSetting.lua` literal：`profile_avatar_default.value[1] = 2110841`、`profile_avatar_frame_default.value[1] = 2001`。配置值本身不授予所有权。所有修改只改选择字段，不删除、重写或合并任何 ownership row。
- 变更按 `icon`、`icon_frame` 顺序返回，每项严格为 `{field, from, to, expires}`。没有到期变更时 `make_transaction` 返回 `None`。

## API 与 intent

```python
plan(provider, now) -> list[dict]
make_transaction(provider, now, save_id) -> dict | None
validate_intent(tx) -> None
preview(projector, tx, own, values, shared=False) -> (next_projector, next_own, {}, {})
apply(projector, tx, own, values, balances, sources) -> []
```

`now` 必须是正的 `uint32` Unix 秒。`save_id` 必须是 RFC 4122 variant、canonical lowercase 的 UUID4。生成的 transaction 外层字段精确为 `kind`, `target_id`, `items`, `timestamp`, `request`；`kind=profile_timed_expire_v1`、`target_id=1`、`items=[]`。`request` 精确为 `save_id`, `before_sha256`, `after_sha256`, `changes`, `rules_sha256`。不含完整 profile、own、balance、history 或其他快照。

profile state hash 只覆盖 `icon`、`icon_list`、`icon_frame`、`icon_frame_list`，并包含字段是否存在的标记。列表按 ID canonical 排序；列表行的完整记录参与 hash，行中必需的三个 ownership 数值字段先严格校验。这样，任一 ownership row 变化都会使 intent 过期；其它 profile 字段不影响此 intent。

`validate_intent` 只接受闭合结构和类型，不把调用方提供的 changes 当成事实。`preview` 要求 `type(projector) is h08_profile.Projector`，优先读取 projector 当前 `_provider`，仅当其为 `None` 时读取 `values[32009]`。同时要求 `values[-78]` 严格等于形状 `{"version": 1, "save_id": <canonical UUID4>}`，并与 intent save ID 相同。它按 intent timestamp 重新计算当前计划、两侧 hash、changes 与 rules SHA；过期已续期、选中值或 ownership rows 变化、跨档、伪造 hash 或伪造 change 都拒绝。

成功时 `preview` 返回原始 H08 projector 类型的 detached 副本，仅更新副本内 `icon` / `icon_frame`；所有 rights rows 和其余 profile 字段保留。`own` 默认深拷贝，`shared=True` 时返回原对象；后两项效果映射是空 dict。`apply` 完整验证后才把候选 `_provider` 和 `{"result": 0}` response 写回原 H08 projector，返回 `[]`；不改 `own`、`balances`、`sources` 或 values。失败路径在发布前报错，调用方输入保持不变。

## SQLite 接线

认证初始化和正常账户请求共用现有维护事务。维护先在当前 `32009` 中查找可能到期的选择，有候选时才构造和校验带存档身份的事务。时钟回退时保持只读。如果旧档的身份、权益数据或可用备用头像不足以证明变更，保持当前选择和正常访问。

正常请求在提交前预编码 `32009` 更新与响应帧。限时物品维护和选择到期同时发生时合用一个 `32009` 更新。初始化直接输出维护候选中的当前头像和头像框。成功提交后恢复出的选择来自原 Profile 状态，奖励凭证数量不受影响。

## Rules SHA 与证据 pin

`RULES_SHA256` 固定上述本地回退规则、absolute `uint32` deadline 语义、native 默认 key/value 和关键 native 源文件 pin。当前值为：

`118bdda132edf60e7af865d4a69fe5ce460363c4c014cfa4ac6ad4716caec19d`

固定 bundle SHA-256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。Native 默认 literal 来自 `GameSetting.lua.bytes` SHA-256 `42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81`；回退与 RPC 路径使用的 `PlayerData.lua.bytes`、`PlayerAction.lua.bytes`、`HeadIconChangeView.lua.bytes` pins 见 module 中 `RULES_DOCUMENT["native_evidence_pins"]`。所有内容是本地静态/兼容规则，不是 SQL 或官服运行时事实。

## 验证

在固定环境执行：

```powershell
& 'qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe' -B -X utf8 -m unittest tests.network.test_h09_profile_expiry -v
```

先运行一例最小头像/框同时到期 preview，PASS；随后扩展纯合成覆盖，最终运行结果为 **18 tests, PASS (0.006s)**。用例验证 H08 `_owned_asset` 在 deadline 前、刚好到期和到期后的判词、永久/未知 ownership、fallback 与 fail-closed、完整 row/hash、invalid input 无变更、stale/跨档/篡改拒绝、detached/shared 语义以及 apply 原子性。fixtures 是合成数据；测试没有启动服务或客户端，不称 SQL、native 或官服实测。

接线后的头像、收据、SQLite、检查点及准入回归共 117 项通过。独立 SQLite 用例在临时档的内存状态注入合成到期权益，随后通过真实账户请求和 SQLite 提交验证到期前零写入、到期时保留权益并推送选择、推送预检失败零提交，以及重新打开数据库后维持选择且不重复写入。3 项通过，42.848 秒。

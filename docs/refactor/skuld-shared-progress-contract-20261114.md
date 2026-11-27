# Skuld 共享任务进度契约（2026-11-14）

## 范围与依赖

`v5_server.business.h09_skuld_shared_progress` 是纯 Skuld 活动任务 helper，提供限时活动窗口判断、任务行过滤、领取 gate 和任务进度投影。它只返回 detached 数据，不接管任务 owner、存储、provider、seed 或数据库。

规则绑定以下两个摘要：

- `v5_server.business.h09_skuld_data.DATA_SHA`：固定的 Skuld 节点、原生 AssignmentCfg 任务行和活动契约数据。
- `v5_server.business.h09_skuld.RULES_SHA256`：Skuld 当前状态 reducer 的规则摘要。

helper 的 `RULES_DOCUMENT` 包含这两个摘要、任务 ID 集、任务原生 condition/need/参数/等级门槛及本文行为；`RULES_SHA256` 是对 `json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` 的 UTF-8 字节计算 SHA-256。

Skuld 状态必须由 `h09_skuld.validate` 校验。其 `missions` 是 `{str(logical_node_id): positive_uint32_times}`，合法 origin 为 `fresh`、`captured` 和 `missing_legacy`。任务进度只从这份已验证的当前状态派生，不读取任务历史或数据库。

## 原生任务集合

helper 通过 `h09_skuld_data.LIMITED_TASK_IDS` 限定任务归属，共 25 个任务；`RESIDENT_TASK_IDS` 为空。集合含 21 个 condition `329001` 节点任务和 4 个 condition `501` 汇总任务。归属由任务 ID 决定，不用任务行的 `activity_id` 代替：例如 40005003 的原生 `activity_id` 是 320048，但仍是这 25 个限时任务之一。

21 个基础任务的原生 `additional_parameter` 各指向一个逻辑节点，`need` 均为 1。条件 `329001` 的派生进度是 `int(str(node_id) in state["missions"])`，不使用通关次数大小。4 个 condition `501` 任务分别以 5、10、15、20 为 `need`，原生参数指向 20 个基础任务 ID。

## API

### `limited_context(activities, now) -> bool`

`activities` 是活动 provider 字典，至少含 `activity_list` 列表；`now` 是严格 uint32，布尔值不算整数。只检查 `h09_skuld_data.CONTRACT["parent_activity"]`（321001）对应的唯一父活动：父活动缺失返回 `False`；重复父活动、错误类型或无效时间拒绝；仅在 `state == 1` 且 `start_time <= now < stop_time` 时返回 `True`。

遍历 provider 时，只检查每个活动行为字典且其 `activity_id` 为严格整数，以定位父活动。其他活动的 `state`、`start_time` 和 `stop_time` 不参与判定。helper 不会根据父活动的 `sub_activity_list` 自动开启任何活动。

### `visible_rows(rows, activities, now) -> detached list`

父活动窗口关闭时过滤 `LIMITED_TASK_IDS` 中的 25 个任务，其他 family 的行保留。任务归属按行的 `task_id` 字段（若无则按 `id` 字段）与限时任务 ID 集匹配。窗口打开时所有行保留。返回列表及其内容均与输入分离；不修改任务行或活动 provider。

### `claimable(task_id, activities, now) -> bool`

常驻集合当前为空；25 个 Skuld 限时任务只在 `limited_context` 为真时可领取。未知严格整数 ID 返回 `False`，非严格整数拒绝。此函数只提供 claim gate，不执行领取、奖励或 claim ledger 写入。

### `project_tasks(state, rows, now, *, fresh=False, limited=False, user_level=1, limited_stop_time=0) -> sorted list`

- `state` 必须通过 `h09_skuld.validate`；节点 clear 只根据验证后 `state["missions"]` 是否含对应逻辑节点判断。
- `rows` 是本 family 任务 DTO 列表，只接受准确字段 `{id, progress, complete_flag, expired_timestamp}`。ID 必须是唯一的 25 个 Skuld 任务之一；所有字段值都必须是严格整数；`complete_flag` 只能是 0 或 1，`expired_timestamp` 是 uint32（0 表示无 expiry）。缺字段、多字段、未知 ID、重复 ID 和布尔值均拒绝。
- `fresh`、`limited` 必须为严格 bool；等级必须为严格整数 `[1,100]`。只有 `fresh=True` 且 state 的 `origin == "fresh"` 才能考虑补建行；每个任务还必须满足原生 `unlock_condition` 的闭区间。
- 25 个任务全部是限时任务。`limited=True` 由 owner 在 `limited_context` 成立后传入，并要求 `limited_stop_time` 是严格 uint32 且大于 `now`。此时新建行的 expiry 取该 stop time。`limited=False` 时不更新、不删除已有行，也不创建行；helper 不会自行打开父活动。
- `captured` 与 `missing_legacy` 状态只维护已存在的行，不能补建缺失行。非 fresh state 若以 `fresh=True` 调用则拒绝。
- 先投影 21 个基础任务，再投影 4 个 condition `501` 任务。Meta 统计其配置所指向的基础任务候选行：候选 `progress >= native need` 或 `complete_flag == 1` 均计数；缺失行不计数。就绪进度无需先领取。
- 仅更新 `complete_flag == 0` 且未过期的行：expiry 为 0 或大于 `now` 时才可更新。进度为 `max(old_progress, min(native_need, derived_value))`。不回退旧进度，不改 complete flag 或 expiry；已领取、过期及超过 native need 的旧进度均保留。
- 输出只包含已有行或符合 fresh 创建条件的新行，按 task ID 排序。所有输入保持不变，输出 detached。

## 纯度边界与验证

模块只依赖 `h09_skuld` 与 `h09_skuld_data` 的内存 API；不读 SQL、文件、时钟、RNG、history 或奖励记录，不消费 point/wallet，不发奖励、不改 claim 状态、不写入 provider，也不新增任务副 writer。

测试中的 captured mission provider 是明确标注的纯投影 fixture，用于覆盖节点到任务的派生，不代表新捕获的原生 RPC。

聚焦验证命令：

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_skuld_shared_progress
```

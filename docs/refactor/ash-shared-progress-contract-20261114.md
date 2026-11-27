# Ash 共享任务进度契约（2026-11-14）

## 范围与依赖

`v5_server.business.h09_ash_shared_progress` 是 Ash 射击活动任务的纯 helper。它给现有 TaskProjector 提供活动窗口判断、任务列表过滤、领取 gate 和任务进度投影；不接管任务 owner、存储、seed 或数据库。

规则依赖：

- 静态任务与活动配置来自 `v5_server.business.h09_ash_data`，其 `DATA_SHA256` 为 `571373388633aacd2c2d01bdd6ab9f3f4f9d731457c33c323469e910c31298a7`。
- 射击状态由 `v5_server.business.h09_ash.validate` 校验；helper 的规则文档绑定 `h09_ash.RULES_SHA256`。
- 任务源配置确认四个常驻任务 `60517–60520` 的 native `unlock_condition=[30,100]`，24 个限时任务 `40401001–40401024` 的 native `unlock_condition=[1,100]`。新建任务时按该闭区间检查等级，不复制或改写源配置。

`RULES_DOCUMENT` 包含上述两个摘要、任务 ID 集、native 等级门槛及本页列出的行为。`RULES_SHA256` 是对 `json.dumps(RULES_DOCUMENT, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` 的 UTF-8 字节计算 SHA-256。

## API

### `limited_context(activities, now) -> bool`

`activities` 是 11001 provider，至少含 `activity_list` 列表；`now` 和目标活动的 `start_time`、`stop_time` 均为严格 uint32（布尔值不算整数）。只检查 `h09_ash_data.CONTRACT["parent_activity"]` 对应的唯一父活动：父活动缺失返回 `False`；重复父活动、错误类型或无效时间拒绝；仅在 `state == 1` 且 `start_time <= now < stop_time` 时返回 `True`。其他活动的状态和时间不参与 Ash 决策。

### `visible_rows(rows, activities, now) -> detached list`

活动窗口关闭时过滤 `h09_ash_data.LIMITED_TASK_IDS` 中的 24 个任务；常驻任务和其他 family 的行原样保留。窗口打开时所有行保留。返回列表及其中对象均与输入分离，不修改调用者的行或活动 provider。

### `claimable(task_id, activities, now) -> bool`

四个 native 常驻任务可领取；24 个 native 限时任务仅在 `limited_context` 为真时可领取；未知整数 ID 返回 `False`，非严格整数拒绝。该函数只提供 claim gate，不执行领取、奖励或 claim ledger 写入。

### `project_tasks(state, film, rows, now, *, fresh=False, limited=False, user_level=1, limited_stop_time=0)`

- `state` 必须通过 `h09_ash.validate`；stage clear 和 flower 分数只从该状态读取。`film` 是实际 item 79 余额，必须为严格 `int` 且位于 `[0, 2^31-1]`。
- `fresh`、`limited` 必须是严格 bool；等级必须为严格整数 `[1,100]`。只有 `fresh=True` 且 engine state 的 `origin == "fresh"` 时允许补建行。每行是否创建由 `h09_ash_data` 对应任务的 native `unlock_condition` 闭区间决定。
- `limited=True` 表示 owner 已确认当前活动窗口开放；此时 `limited_stop_time` 必须为严格 uint32 且大于 `now`。它只作为新建限时行的 `expired_timestamp`。helper 不推测截止时间。`limited=False` 时不创建限时行，也不更新已有的限时行。
- `rows` 是 Ash 家族任务 DTO 列表，且只接受准确字段 `{id, progress, complete_flag, expired_timestamp}`。ID 必须是唯一的 28 个 Ash 任务之一；值必须是严格整数；`complete_flag` 只能为 0 或 1，`expired_timestamp` 是 uint32（0 表示无 expiry）。
- 先从 native data 派生 18 个基础任务，再派生 6 个 condition 501 meta 任务。Condition 300 读取 item 79 实际余额；380001 检查配置的逻辑关卡是否存在于 state；380002 检查配置的影片花絮关卡记录及其实际最高分；501 按配置中的 18 个基础任务 ID，统计当前行或本次候选进度达到 native `need`、或 `complete_flag == 1` 的行。缺失行不计为完成。
- 仅更新 `complete_flag == 0` 且未过期的现有或本次新建行，进度为 `max(old_progress, min(native_need, derived_value))`。过期判定为非零 expiry 且 `expired_timestamp <= now`。不回退进度，不改 complete flag 或 expiry；输出只含本 family 已存在或符合 fresh 创建条件的行，并按 ID 排序。
- `fresh=False` 时（包括 `captured` 和 `missing_legacy` 状态）只维护现有行，绝不从缺失行推断 claim 历史或补造任务。`fresh=True` 与非 fresh engine origin 不一致时拒绝。

## 纯度边界

模块只依赖 `h09_ash` 和 `h09_ash_data` 的内存 API；不读取 SQL、文件、时钟或 RNG，不消费影片、不发奖励、不执行历史、不过问其他 family 的任务行，也不改变任务 owner 的 complete flag、expiry 或 claim 状态。输入保持不变；返回值为 detached DTO。

聚焦验证命令：

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_ash_shared_progress
```

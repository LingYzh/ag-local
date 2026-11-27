# Ash 3639701 积分 owner contract

本文件记录 `h08_activity_point_rewards.py` 对活动 3639701 的 60201 积分 provider 所有权边界。60054 仍只支持 Ash 3639701；其他活动的 60201 provider 不由此 owner 解释或重建。

- 运行规则摘要：`RULES_SHA256=e92a82fb915a82dcbac48468053f639eef20ff48a2c8334c6e382a607265f1e7`
- 源配置 pin 与静态奖励证据保持不变。

## Seed 选择

`select_seed_provider(records)` 只从 `command=60201` 的记录中查看 `values.activity_id=3639701`。其他活动行原样忽略；找不到 Ash 行时返回 `None`。若有多条 Ash 行则报错，不采用顺序优先或 last-wins。选中的 values 通过 `_read_activity_provider` 的严格 schema 校验，并以深拷贝返回；输入 seed 不被修改。

## 积分同步

`Projector.observe_ash_balance(point, fresh=False)` 接受来自实际物品 79 余额的严格 Python `int`，范围为 `0..INT32_MAX`，不接受 bool。现有 Ash provider 先经 `_read_activity_provider` 校验，再只更新 `point`；`reward_list` 与其他现有字段都保留。同步采用候选副本，校验失败时不修改 projector。

provider 缺失且 `fresh=False` 时返回 `False`，不会推断或补造历史领奖记录。只有显式 `fresh=True` 才创建 `{"activity_id": 3639701, "point": point, "reward_list": []}`。构造 projector 时，其他活动的 60201 值不被认作 Ash provider；标识为 Ash 但 schema 错误的值会直接失败。

`allowed_targets` 仍要求合法的 Ash 60201 provider 和合法 11001 活动行，最多暴露静态配置的十个奖励 ID。未知 legacy 不自动放开；fresh owner 应先派生并提供 Ash provider。活动资格时间判断与领取规则保持原有语义。

## 验证范围

新增 `tests/network/test_h09_ash_point_owner.py` 覆盖多活动 seed 顺序、重复拒绝、严格 provider 校验、领取记录保留、fresh/legacy 缺失策略及 int32 边界和原子失败。相关原有活动奖励测试为 `tests/network/test_h08_activity_point_rewards.py`。

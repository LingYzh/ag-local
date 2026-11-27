# Tower state、能力与现代任务契约（2026-11-17）

本契约固定 Tower guard 的可验证边界。新增验证均使用合成 captured fixture；不声称完成自然实机资格验证。新增文件仅为测试、契约和 QA 记录。

## Schema 10 冷状态

- 当前 schema version 为 `10`，fingerprint 为 `f05707bc81b1fa5442af40bcd8bab8c9a454baef5edb2d4087c28259f2bdf571`。
- Tower `Projector` 的唯一持久字段为 `_provider`、`_fresh`、`_state`、`_effects`、`_changed`。设备库存、own 副本和其他完整 owner 值不得进入 Tower DTO。
- `_provider_updates` 是短期完整 secondary-provider carrier。只要属性存在（包括 `{}`），checkpoint encode 必须拒绝。经 gear owner 接受并发布、或显式 discard 后，Projector 才可编码；已发布的完整设备 provider 由原 owner 持有。
- Schema 9 fingerprint 固定为 `4a1b585d65e9f56da499f5265c5d7cf933ae6f00341cfdd7787acf9611823f73`。Schema 1–9 的冻结 reader 不包含 Tower。V9 仍须读取既有 Hodur DTO，Tower DTO 只允许使用精确的 schema-10 header。
- 编解码拒绝坏字段类型、未知字段及 version/fingerprint 交叉组合。

## Role capability

- `tower_v1` 能力只从 `h09_tower_projector` 产生并通过自身 intent 校验的事件扩展。没有 UID allocation 的 begin/loss 不要求 indexed high-water；带任一 UID allocation 的事件要求 servant 与 equipment 两项 indexed high-water。
- Equipment UID 是 uint32，servant UID 是 uint64。布尔值、跳号、重复、越界和已消费 UID 重用均拒绝。Equipment 高水位 `7001 -> 7002` 后，即使完整实例已消费，后续分配也只能是 `7003`。
- Tower 首次奖励英雄 `1139` 时，能力集合必须等于 `hero_targets(1139, allow_choice_templates=True)`。重复奖励转为 `11139` 碎片时不新增英雄能力。

## Modern stock 与 Task owner

- `h09_newbie_v3_facts` 的库存事实表为 161 行、15 种条件；其中 Tower 440/442 共 27 行。`h09_tower_tasks` 的 native 表为 58 行。Tower 440 按各 area 的已验证前沿长度求和，442 按 native area/stage 精确匹配。
- 缺少 41001 表示未知，不能推断完成；明确空 provider 或 stage 0 表示确定的 0。只累计每个 area 自身的连续前缀，不从其他 area、布尔值或伪造前沿推断通关。
- 原 `TaskProjector` 通过 `observe_tower_transition` 和 `ensure_modern_newbie` 消费有效 Tower 过渡。只基于有效 Tower 前沿更新现代活动仍 active 的当前任务行；缺行时仅可按可信 fresh provenance 分配当前 catalog/eligibility 允许的行。不得从未知历史补造任务或奖励，也不生成 ledger 事件。
- QA 使用明确合成 captured 进度检查跨 facts/Task owner 的边界。自然游戏资格仍由实机流程另行确认。

## 验证入口

使用固定解释器：

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_tower_state_codec tests.network.test_h09_tower_capabilities tests.network.test_h09_tower_newbie_facts
```

实际输出及相关业务源码 SHA-256 前后边界记录在 `qa/resume-20261117/tower-guards-test-results.txt` 与 `qa/resume-20261117/tower-guards-source-hashes.json`。

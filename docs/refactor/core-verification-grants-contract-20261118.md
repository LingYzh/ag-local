# Core Verification 限时奖励桥接契约（2026-11-18）

## 目标与边界

`v5_server.business.h09_core_verification_grants.grant_rewards(own, values, rewards, timestamp)` 将 Core 配置奖励路由到现有 provider。头像和头像框走 `32009.icon_list` / `32009.icon_frame_list`，其余奖励交给 `h08_item_grants.grant_rewards`。

输入必须是 `h09_core_verification_data` 普通奖励、native CL 奖励和 mode4 profile 奖励的实际物品 ID 闭合集（当前 19 个 ID）中的 `{id, num}` 列表。helper 不判断领取资格，不读取 receipt，不发 RPC，也不写数据库、mode 状态或额外库存账本。调用方继续负责持久化和发布完整二级结果。

返回 `h08_item_grants.GrantResult`，包含 `own`、`provider_updates`、`wallet_rewards`、`wallet_sources`、`notifications` 五个字段。`own`、`values` 和 `rewards` 均不原地修改；任何拒绝路径都不改变输入。

## 原生期限证据与 source pins

下列期限来自已 pin 的 ItemCfg / ItemCfg2 literal 参数和描述，不是从 type 或 ID 推断：

| 目标 | 物品 ID | 原生配置期限 |
| --- | --- | ---: |
| 头像（type 11，`icon_list`） | `2200008`, `2200009`, `2200010` | 56 天 |
| 头像（type 11，`icon_list`） | `2200116`, `2200117`, `2200118` | 28 天 |
| 头像框（type 12，`icon_frame_list`） | `2946`, `2947`, `2948` | 56 天 |
| 头像框（type 12，`icon_frame_list`） | `2951`, `2952`, `2953` | 28 天 |

核对过的证据文件及 SHA-256：

- `qa/h08-offline-completion-20261028/economy/bundle-assets/ItemCfg.lua.bytes`：`dcf532198f7eea7f33a5f0d6d5663e1fca9c6efcdfe6350feb9cea3f547f1c09`。六个头像框均为 type 12 / subtype 1204；`param` 第二项分别为 56 或 28，`desc` 也写明领取后对应天数。
- `qa/h07/core-item-closure-static-20261117/ItemCfg2.lua.bytes`：`a3457eb6d2084db2d16c132ce895a917136b9e63ec23d1aaee1c0d4258f8bba6`。六个头像均为 type 11 / subtype 1；`param` 第二项和 `desc` 分别确认 56 天或 28 天。
- `qa/h07/core-item-closure-static-20261117/ProfileDecorateItemCfg.lua.bytes`：`ce00ec31fa1401d3e83150aa073d2923edacc72207e8def4e858c3c5cfbbe20f`，确认头像与头像框对应到 profile 装饰类别。
- `qa/resume-20261117/ItemCfg2-literal.json`：`3a6d3852ed79a818f44aabf2e5eafd30c64b750c14d23fda49463cfb01ab6e34`；这是静态提取的 literal JSON，不是 Lua 执行结果。
- `qa/resume-20261117/ProfileDecorateItemCfg-literal.json`：`76bef7f1997c74e26d85eb6885ece1ad547879506f61e74a0d974758b4709fbc`。
- 审计闭合文件 `qa/resume-20261117/core-verification-runtime-item-closure.json`：`917240023ab8c46e08fba84d4b0bfbdfb6625d1797d40d1cb2f1358ca67d5e5b`。其中列出上述 raw evidence 路径与哈希，并记录当前 generic grant 将期限物品写成永久的缺口。

运行时物品 ID 闭合从 `h09_core_verification_data` 的 normal cycle、challenge reward 和 mode4 profile getters 生成，并在导入时核对当前 19 项集合。运行时代码不读取 QA 文件，不执行 Lua。

Core 数据模块当前的嵌入数据 SHA-256 为 `DATA_SHA256=409f2c13bf87412d153df5a7d3fc1a121eb111ec3c9ecac61424f250b574153e`、`RULES_SHA256=e8156bde7848fb13ce82a355fe6e69f634914b5c4270912b7667bf2de5363bb4`，来源 bundle SHA-256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。现有 generic 路由、rules 与 profile predicate 的 source SHA-256 分别为 `c63de9326629b6f06b9c89cbda6dfd66142f78d89f0a17317f614131116215ca`、`4dcd860c9f2f1f18bc1493fa1269fdbe25b3348479573e2f8479c2f50e0610e0`、`e5052c002605c13ee8827b7679750549962b4d8ec5d0369908e0e4b0f186c2a0`。

## 本地续期规则

以下行为是本地兼容规则，**不是官服运行时实测结论**。包含逐 ID 期限、profile 路由、到期字段与通知格式的 canonical JSON SHA-256 为 `833b1baf548dba28515bdc85aa898a8f8cf419a2cc212ef8cab5cbe1c25c70b5`；实现暴露为 `POLICY_SHA256`，测试锁定此 hash。

- `lasted_time` 保存 Unix 秒绝对到期时间，必须在 uint32 范围内。
- 首次获得或已有临时项已到期：`timestamp + days * 86400 * num`。
- 当前临时项仍有效：`max(timestamp, old_expiry) + days * 86400 * num`。
- `num` 按完整配置数量累计，不 clamp。重复奖励行会按 ID 聚合后计算期限。
- `lasted_time == 0` 表示永久项；重复授予保持不变，不降级、不延长，也不生成新的 17023 获得通知。
- 期限溢出、错误 profile 类型/行、未来 `obtain_time` 或目标 ownership list 中的重复 ID 会拒绝整次调用。
- 只更新被授予的项；保留其它已存在的合法资产行和其它 profile 资产字段。续期时更新该行的 `obtain_time` 为本次 `timestamp`。
- 新增或续期项的 `17023 p17_pb.sc_17023.normal_items` 使用 `{id, num: 1, time_valid: deadline}`，其中 `time_valid` 是实际绝对期限。

## 验收范围

`tests/network/test_h09_core_verification_grants.py` 验证 19 项配置闭合、12 个期限 ID、首次/续期/到期/永久幂等、多份数量累加、溢出和坏输入原子拒绝、其它 profile 行保留、generic wallet 路由不变，以及真实静态 `17023` / `32009` schema codec 可编码。空 repeated 字段在 protobuf 编码中省略。

使用固定 Python 环境运行：

```powershell
& 'qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_core_verification_grants.py -v
```

这是 detached helper 的合成状态和 schema codec 检查；不代表官服 SQL 期限授予或真实客户端领奖行为已实测。验证记录保存在 `qa/resume-20261117/core-timed-grants-validation-20261118.json`。

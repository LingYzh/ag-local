# RogueTeam 积分奖励预览合同

日期：2026-11-14。此合同定义活动 1101 的有限 point-claim preview 规则，供统一 facade 绑定；它本身不注册业务 handler，也不发奖。

## 冻结数据

- 固定客户端 bundle SHA-256：`d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。
- 原生 `ActivityPointRewardCfg.lua` SHA-256：`478189b1af1ba395d0de7306705a78f894cac934bfcb5bcec548cd2b6d9139cc`。
- APC `activity_point_reward_cfg.json` SHA-256：`4ece54ce1cff39a713f8c141dbea1d00815b40c3276bf14c559f1b3d498e33bf`。
- APC consumer `minigame_point_service.py` SHA-256：`efb72433f381c5e11a3a053effff9f3cbd420422cd2fd2c28c8c7452ebad4490`。
- `rogueteam_cfg.json` SHA-256：`2d2a8c417356bef029e54c9b441360c6d7acd0f7847c3d8614cbe399ef004f5a`；抽取 manifest SHA-256：`9b58caad6b6132646f613f9dafba5e79175a32aaaf3a01388b1f537ad41f40b1`；受限表解析器 SHA-256：`d1bf24a02a714c84337c5b43d05cae107ae65a0e440ea80f6f3f871bafa56320`。
- 本地 `h08_item_grant_rules.py` SHA-256：`0141a224ae77123248e9a9b8c56c79bc2b59006db12d2f64936a9d9c997e73d3`；`h08_item_grants.py` SHA-256：`d5ae58a07aae8afacba1b8aa3a634fda0534a648851b5db2f4d03addbab21e31`。精确奖励目录来自 `ITEM_RULES`，路由由现有 `h08_item_grants` 提供。
- 活动有 60 档 `110101..110160`，门槛为 35 到 2100、每档加 35。原生 `need_item_id=0`；APC 对 1101 明确覆盖为 `rogueteam_cfg.main.point_item=70`。

## 哈希的含义

三个 SHA-256 是不同标识，不能互换：

| 标识 | 覆盖内容 | 当前值 |
|---|---|---|
| 规则模块文件 SHA-256 | `h09_rogueteam_point_rules.py` 原始文件字节 | `2e56cc2ba5637fd5ff68aeeb848208d6672ddcdd1db4665360a3b1aff3714667` |
| `DATA_SHA256` | 完整 `POINT_REWARDS` 与 `REWARD_ROUTES` 目录 | `71de983426e387599dda83d2f9dd1e2ef09dcd950f87263962d4df005d72a7bd` |
| `RULES_SHA256` | `RULES_DOCUMENT` 的规则语义及数据/来源绑定 | `d102446b1c550c261457aec7f387d2d3f6dfb6603afae16d2b8d57eff8fae274` |

内容哈希使用相同的规范序列化：`json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")`，再计算 SHA-256。`DATA_SHA256` 覆盖 60 个完整档位的 `need/reward` 和 11 种物品的目录/路由；`RULES_SHA256` 覆盖所有 `SOURCE_SHA256` pins、`DATA_SHA256`、资格门槛、永久身份、旧旗标并集、批次拒绝语义及返回形状。

生成器把运行规则、QA 小合同与模块文件分别核对；QA 小合同是 `qa/resume-20261113/rogue-rewards-point-contract.json`。

## 资格、永久身份与重复检查

- 对每个请求档位，以当前持有的 item 70 余额独立比较该行 `need`。不扣 item 70，不使用 `rogueteam_user.point` 或 `sc_88309.point` 代替物品余额。ItemCfg type 1 的 70 和科技节点支出项 71 都走 canonical 15009；本 point preview 只检查 70，不复制 71 的扣款行为。
- 本地未来永久键为 `(save_uuid, activity_id, reward_id)`，本模式 `activity_id=1101`，reward ID 使用完整原生值 `110101..110160`。APC 的 `(uid, activity_id, reward_id)` 只作为上游实现证据；新本地合同不引入 `uid`。
- 旧存档已有的前九个领取 flag 是完整 reward ID `110101..110109`，不是整数 `9` 或档位序号。调用方传入 `claimed_ids`（旧 flags）和 `indexed_ids`（永久索引）时按集合并集处理；任何请求 ID 已存在于任一来源，整批拒绝。预览不自动给任何调用方注入这些旧 flags。
- `claimed_ids` 与 `indexed_ids` 每个目录最多 60 个、严格非 bool 整数、唯一且均须为真实 Rogue reward ID。请求为 1–60 个唯一真实 ID；9、1、60、Ash ID、未知 ID、重复 ID 均拒绝。任一档余额不足或任一输入非法，整批拒绝，不返回部分结果。

## 预览返回形状

`preview_claim(claimed_ids, reward_ids, item70_balance, indexed_ids=())` 保持当前 API 和返回 shape：

- `claimed_ids`：旧 flags、索引和本批 ID 的完整有序并集。
- `permanent_ids`：本批新完整 reward ID 的有序列表，供 facade 未来绑定 save UUID 生成永久键。
- `reward_list`：本批真实奖励按物品 ID 聚合并排序。预览不把头像、头像框、名片背景或聊天气泡伪装成钱包材料，也不执行 grant。

该函数没有 wallet/profile 写入、clock、SQL 或引擎 handler 依赖；成功值独立复制，失败时不修改任何输入。`tests/network/test_h09_rogueteam_point_rules.py` 覆盖门槛、整批拒绝、旧 flag 无索引防重、返回副本、11 种发奖路由和 32009 Codec 形状。

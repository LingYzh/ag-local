# RogueTeam 本地兼容规则（APC 5.0.3）

## 冻结数据与依据

`v5_server/business/h09_rogueteam_event_data.py` 保持不变。其文件 SHA-256 为 `67eff9bb12c82f2e8b20edecc65940d56e2d1c5387cafb2b8781302df3cd8a8e`；原始 `missing_effect_ids`、选项 effect 引用、预览和孤儿 effect 仍保留。

兼容依据是冻结 APC 5.0.3 `qa/upstream-20261109/v5_server/rogueteam_service.py`（SHA-256 `02aeee2a721b731d422c1e12b1429c70d51f4bda55d1365c4f94b4bd37511be1`）：`_execute_event_effects` 先从 `_build_option_entry(...).item_id_list` 发放已绑定物品，之后查找 effect；不存在的 effect 会被跳过。这个行为支持以下明确的本地物品绑定，但不能证明缺失 effect 的未知官方效果只有发物品。本规则不补造 EFFECT 行，也不推断其他 preview 的发放意图。

## 明确绑定

| 选项 | 原缺失 effect | 本地发放物品 |
| ---: | ---: | ---: |
| 100901 | 307101 | 1310023 |
| 100902 | 308101 | 1310028 |
| 100911 | 308101 | 1310028 |
| 100921 | 307101 | 1310023 |
| 100932 | 305201 | 1310021 |
| 101001 | 310101 | 1310027 |
| 101101 | 311101 | 1310005 |
| 101401 | 315101 | 1310056 |
| 101501 | 316101 | 1310025 |
| 311001 | 317101 | 1310021 |
| 311011 | 317101 | 1310021 |
| 600211 | 312101 | 1330001 |

`validate_option_semantics`、`build_event_intent` 和 `execute_option_effects` 共用一个有效 option 视图。该视图按原 effect 列表的位置，将每个白名单缺失 effect 槽替换成一次明确 relic grant；已知 effect 的相对顺序不变。白名单外的缺失 effect、缺失 jump继续拒绝。默认event API拒绝剧情专用action 6/19/20/21/22；仅新story API在精确拥有者、房间、floor/map及option上下文中开放对应action。

pool301 绑定通过 `apply_any_relic_acquisition` 执行，使用真实 relic 被动、effect metadata、collection adds 和 operate rows。发放前准备所需随机 selection 写入 `event_intent.relic_intent`；执行、通知和 JSON 冷重放不消耗 RNG。局内已持有的绑定物品不再发放，也不重触发其获取效果。

## 600211 的 pool303 兼容链

原选项 600211 仍引用缺失的 `312101`；孤儿 `6002111` 仍是 action 6，参数 `[1330001]`。本地将 600211 绑定到预览物品 1330001，并依据 pool303 中真实的 `13300012` action 1006、参数 `[1330002]`，在 1330001 首次取得时追加取得 1330002，且只执行一次。该子 effect 的原始 `moment=3` 保持不变；APC 本地规则按 action 6 分支在取得时执行它，这是此处明确记录的本地时机差异。

1330001 的 pool303 `13300011` action 1004、参数 `[312, 1, 3]` metadata 保留并投影给客户端。1330003 可直接取得，不连锁；本补丁不创造战斗属性加成，不启用其他 unsupported action。

## 缺失 jump 选项

下列选项的目标 event 仍不存在。事件解析会在原条件过滤后隐藏这些选项，语义校验仍以 `rogue-event-jump-missing` 拒绝直接调用；旧 pending 或伪造 pending 中的点击也不能成功：

- 200613 → 20064
- 200713 → 20074
- 200803 → 20083
- 201103 → 20113
- 300111 → 30012
- 300151 → 30016
- 300222 → 30025
- 400402 → 40042

30015 只有选项 300151。若直接解析该 unsupported event，本地会拒绝，而不会生成可通过关闭完成的空选项 pending。冻结 event data 中的八个缺失目标及其来源选项不删除。

`open_story_event`、`choose_story_event`、`switch_story_map` 为纯状态层显式支持第2层守望/中继岛；`finish_story_final_boss`、`confirm_story_ending_plot`、`prepare_story_settlement` 支持结局1/2/3/6。wire主/中继图身份固定为1/2，私有 `map_id` 逐次切换/换层递增；仅结局room完成、pending queue和threshold都结清并匹配owner后接受sign2/3。剧情房间保留1200002，下一间合法node_type=7选择房才消费并处理一次预选extra event，剧情房不会附赠额外事件。

默认API仍只接受Ending1。本地story结算目前限定difficulty1与已有score100；可信collection由调用方提供，API仅返回报告/业务effect，不写SQLite或直接发资产。失败/放弃通用结算、难度/科技运行时消费者、SQL receipt与原生客户端验收仍未接入。

本地 `RULES_SHA256`：`79389795b3b08e858af185574295d2d690283e150799846e38b99d4acf5848fb`。

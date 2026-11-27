# Core CL 计分、队伍与资格 native 审计（部分暂停）

## 状态与范围

本文是被暂停时的部分交接记录，**不可作为最终规则结论**。本轮只按标准惰性提取器从固定客户端 bundle 提取了候选 LuaJIT 资产，并对 `CoreVerificationChallengeTools` 的少数方法绑定做了可靠性抽查。没有运行 Lua、游戏、服务或测试，没有改运行时、catalog 或现有文件。

固定 bundle：`D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys`，SHA256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。使用 `tools/research/extract_current_client_assets.py`（SHA256 `099dccda71fd0861378232d8f9f771233e56c9ff5d2e2c1efdc36d2e4319077d`）惰性提取。输出和原始 bytes/traces 在 [`core-cl-score-team-static-20261118`](../../qa/h07/core-cl-score-team-static-20261118/)；抽取 manifest SHA256 为 `90a7645749ea7e87cea6edd8df3dc73072dbb50b72ddaf15b33bf804a78751eb`。manifest 记录 `lua_executed=false`、`client_started=false`。

共请求 27 个名称，26 个找到并写出 `.bytes` / `.traces.json`；`CoreVerificationChallengeMode4Cfg.lua` 未找到，是本轮请求的名字不匹配，不代表资产缺失。先前 Core 静态目录中已有 `CoreVerificationClMode4Cfg.lua`；本轮没有继续补提取。逐文件原始哈希、trace 哈希及资产定位见新目录 `manifest.json`。

## 已有的有限观察

只验证了以下 `CoreVerificationChallengeTools.lua.traces.json` 方法绑定，规则是同一个 parent proto 中 `FNEW` 紧邻其后的 `TSETS`，并且 `A` 寄存器相同；child index 读取 `FNEW.child_prototype_index`：

| 方法 | parent proto | FNEW → TSETS pc | child proto |
| --- | ---: | ---: | ---: |
| `GetBattleStageType` | 49 | 27 → 28 | 15 |
| `GetBattleClCfg` | 49 | 35 → 36 | 19 |
| `CheckCanStartBattle` | 49 | 88 → 89 | 48 |

这些只是便于继续审阅的入口绑定，**尚未检查这些 child 的闭包体**，不能据此断言 battle type、队伍筛选、锁定或资格行为。

既有资料可作为上下文，但不属于本次完成的事实审计：[`core-verification-runtime-evidence-20261117.md`](core-verification-runtime-evidence-20261117.md) 对 native 消息/战斗身份及 frozen 兼容实现作了分层；[`core-verification-conditions-contract-20261118.md`](core-verification-conditions-contract-20261118.md) 证明 11305/11306/11307 的原始 ConditionCfg 参数形状和静态引用闭合，不证明 predicate。关于 frozen 计分，仅按既有文档中的明确兼容参考阅读，不能反推 native 规则。

## 暂未核实的问题

- native CL challenge score 是由固定战报 stat IDs 计算，还是走 Data/Tool 的纯公式；11305 中 frozen 的 10000 + time bonus 最高 13000 不能解释 18000 阈值。
- mode4 `stage_team=3/5` 的真实队伍 index（0/1 基）、队伍锁定语义、总分/最高分聚合方式，以及 reset team/stage 分别清除哪些 native 状态。
- 11307 是否要求同一 attempt 的真实 team score；不能用历史 max score 拼出该资格。
- 11306 在选词缀后 clear 的资格谓词，以及 buff unlock、`cost_limit`、升级规则的 native 闭包和数据来源。
- CL battle 的 owned/trial/NPC 身份或真实选择路径。不能从 `monster_level` 推断 NPC 或 ownership。

## 继续审计入口

先从新目录现成的 `CoreVerificationChallengeTools` proto49 child15/19/48 及其直接调用/数据闭包开始；再审 `CoreVerificationChallengeMode4Action/Data` 与 mode4 stage/enter-stage/reserve 入口。按需从固定 bundle 惰性提取缺失的精确资产名，并把新的原始 hash 和可靠方法绑定写入 `qa/resume-20261117/core-cl-score-team-*`。不要根据方法名或显示文案下规则结论；若证据不在资产或 LuaJIT 绑定不可靠，应保持未知并回报。

暂停状态和资产清单的机器可读记录见 [`core-cl-score-team-handoff-20261118.json`](../../qa/resume-20261117/core-cl-score-team-handoff-20261118.json)。

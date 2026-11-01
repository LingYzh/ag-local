# 七日签到完成态静态核对（321）

范围：只读核对已有惰性 LuaJIT trace、当前321 schema及静态配置；未执行 Lua，未启动服务/游戏，未写业务、测试、runtime 或 store。

## 结论

活动 `4400101` 的当前配置明确 `repeated=1` 且奖励索引列表只有七项 `[30001,30002,30003,30004,30005,30006,30007]`。这表示配置允许重复周期；不能将累计 `sign_count=7` 判定为整个活动永久完成。客户端签到领取页明确循环展示七项奖励：`SevenDaySignPage.OnSign` 成功回调将待领取索引规范化为 `(index-1)%7+1`，并用这个索引读取配置奖励，因此累计第8/14/15次映射到第1/7/1项。自动入口仍按累计索引决定是否可领；count=7次日的索引8是合理的下一轮领取，不应作为完成后错误弹窗。与之相反，固定上游 `generator.seven_day_reward` 只查 `lst[nth-1]` 且越界返回 `None`，没有周期映射；这解释了服务端拒绝第8次，表明服务实现没有匹配客户端/当前 `repeated=1` 配置。

未发现 `sign_count` 达7后从 `sc_11015` 隐藏活动、清零计数或把时间改为今日的客户端规则。页面和配置支持按七项循环签到；count 应累计，不是达到7永久封顶。不能伪造第8项奖励或将真实 `last_sign_time` 改成今日来规避实现缺口。

## 证据

- 当前静态配置来自 `qa/h07/current-daily-sign-20261018-root/ActivityCumulativeSignCfg.lua.bytes`，SHA256 `1a19292437045a29390548201bd811f3ad8a0444ea09cd9fe61fbb4b4df0b313`。惰性解析 row `4400101` 得到 `repeated=1`、`config_list=[30001,30002,30003,30004,30005,30006,30007]`、`ui_path=Widget/System/ActivitySign/SevenDaySignUI`。
- 当前 `SignTools.lua.bytes` SHA256 `6ab4d780aca4f85ef0279edd34e5f93b71e45ab5c71378a8b6bdd69121e889d0`，trace 为 `qa/h07/current-assets-20261017-r-reward-sign-verify/SignTools.lua.traces.json`。
  - 原型 p2（`GetSevenDaySignIndex`，由 p6 pc5-6 绑定）：pc30-35 通过活动 id 取配置；pc49 比较 `#config_list > signCount`，成立时直接进入时间判断，否则检查 `repeated != 0`。因此达到七项后只有不可重复的活动返回 0；当前活动仍在次日返回 `signCount+1`。root 通过有界字节码解析读取 p2 数字常量池 `[0,1]`，并核对比较成立时跳至紧随 JMP 的目标，没有执行 Lua。
  - p5（`GetSevenDaySignState2`，p6 pc11-12 绑定）pc0-9 将该索引与第二个参数（页面项目的序号）比较，相等则返回 `CAN_GET`；后续与已签累计次数比较可返回 `GETTED`。这里不是“索引非零即 CAN_GET”，也没有七项上限或取模；循环映射在页面处理。
  - p0（`IsCanSign`，p6 pc1-2 绑定）在常规活动/红点等条件后，读取 `ActivityCfg.get_id_list_by_activity_template(SEVEN_SIGN)` 并迭代其活动 id，调用 `GetSevenDaySignIndex`；索引结果参与自动展示布尔分支。count7次日得到8与下一轮领第1项一致。
- 当前 UI 页面来自新建惰性提取目录 `qa/h07/current-seven-day-page-20261020-a/`；manifest 标记 `lua_executed=false, client_started=false`。`SevenDaySignPage.lua.bytes` SHA256 `6f787484455ff4a23123552056883a37b753417f0d206d2c430f2991a92808d7`。
  - 原型 p16（`OnSign`，p18 pc30-31绑定）在成功响应后 pc5-14 依次执行 `signIndex-1`、`% 7`、`+1` 并写回索引；pc16-18 调 `GetItem(signIndex_)`。故累计索引8/14/15映射到奖励配置1/7/1。pc28-40读取当前活动`repeated`，非零走`RefreshSignRepeatedItem`。p6（`indexItem`，p18 pc20-21绑定）pc16-29 对`signCount%7`定位可见列表，7→0、8→1。该页面同时有 7 项列表长度证据：`OnShow` 原型p13 pc23-34获取`config_list`长度并与7比较。
- 固定上游文件下载自 `Mint-ARK/Alpha-Persei-Cluster@041738120e53eed7228c7500e6be4c94060e8325/v5_server/generator.py`，保存为 `qa/h07/current-seven-day-page-20261020-a/pinned-generator.py`，SHA256 `943f4095a1242e05c5e28d060f04fd77d43bf718a7be414c6785d66f74b30be1`。`seven_day_reward` 第427-443行返回`lst[nth-1]`，只有 `1 <= nth <= len(lst)` 时有效，越界为None；上游这一实现没有repeat回卷。它是当前第8次拒绝的上游静态依据，不代表321客户端规则。
- 当前 `SignAction.lua.bytes` SHA256 `b09a26d8a604f3059f7e647bca32bcf58c418d447d51c2efd97561ee5745417a`，trace 同目录 `SignAction.lua.traces.json`。
  - p6 pc11-14 绑定 11015 到初始化回调；p4 pc5-11 发 `cs_11010(activity_id)`，期望 `sc_11011`。
  - p5 pc0-4 检查 `response.result`；成功分支 pc5-15 调 `SignData.UpdateSevenDaySign(response, activity_id)`，pc16-27 更新红点并通知 `SIGN`；失败分支返回，没有客户端自动重试处理。
- 当前 `SignData.lua.bytes` SHA256 `38421ad3cec428cfc4dc23082303143dac4ace0cc98a1c41dc2048019a797cf2`，trace 同目录 `SignData.lua.traces.json`。p2 pc0-9 把 11015 的 `activity_id/sign_count/last_sign_time` 保存为 `id/signCount/lastSignTime`；p4 更新只对服务器返回的计数及时间赋值。该层没有隐藏、封顶或重置。
- `v5_server/artifacts/app307-resource321-static/schema.json` 的结构描述：`cs_11010` 只有 `activity_id#1 uint32`；`sc_11011` 有 `result#1 uint32` 与 `item_list#2 item_net_rec`；`sc_11015` 为 `activity_id#1 uint32, sign_count#2 uint32, last_sign_time#3 uint32`。这是 schema 结构证据，不等于运行时成功包。
- 上游 root 报告当前实测 321 服务对 count=7、lasttime 非当天的下一次 `11010(activity_id=4400101)` 返回 `seven-day-sign-reward-unavailable` 并断开；这是运行证据由 root 提供。它与配置`repeated=1`和客户端回卷规则冲突。

## 建议给实现者

保持真实 `sign_count/last_sign_time`；对 `repeated=1` 的活动，服务端应延续累计计数，并用 `(nth-1)%len(config_list)` 选择七项中的下一项（8→1、14→7、15→1），与客户端页面一致，而不是把第8次当越界。奖励仍从既有配置项读取，不创建新奖励。确认此处修复后，若达到当前周期逻辑的真实边界或活动关闭，再据活动状态返回完成结果；不要把固定上游的不重复实现照搬到当前321。

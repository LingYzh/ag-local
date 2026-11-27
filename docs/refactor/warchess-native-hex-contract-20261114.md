# Warchess native HexCfg 辅助契约

## 范围

`v5_server/business/h09_warchess_hex_rules.py` 冻结当前客户端 `WarchessHexCfg.lua` 的 141 个数字键行，只提供纯表查询。root已将 `h09_warchess.Projector._hex` 接到该表；事件、global、船炮和二级交互仍保留原有拒绝策略。本文件和测试不表示40张地图路线已通过。

没有改写旧 APC `DATA`：新表放在独立模块。原嵌入表与两份地图表、永久宝箱身份和policy10不可变初始化内容保持原状。固定旧 source pin仍为 `903cfd1a28a11c7ca962561238ee93be078adaaa5f918773b2699e2de647420f`。原policy10规则摘要 `c957aae203246085559c1afaebccc62e6767a51c106adf77d550cdde65a79e87` 单独冻结为 `SEED_RULES_SHA256`，新档生成仅用它校验原零进度provider。

运行规则改为版本2，绑定真实Hex规则与下述三条native动作，当前摘要为 `81c1a722be6d35495f796960248678f04db13b87f69fea6df3f3f4cf9fa4bd6b`（最初仅Hex接入的检查点为 `082efae28eb893c07b021a4f8b77691ebd25714c105e3fb8453517bcffdb2602`）。这些变化进入后续role迁移指纹，不能把新运行规则伪称为旧指纹。当前未发布CORE闭包新增一个模块，208模块/265命令；已发布151/161/162模块及205命令契约保持原状。尚未生成最终包或修改生产兼容边，也未切换正式档。

## 来源和冻结摘要

- Bundle SHA-256：`d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`
- Asset：`WarchessHexCfg.lua`
- Asset SHA-256：`2193a916f890046ab4c90ea61b2b85fb2ae20f6512bdd5f34304e0177a9fe1e6`
- Native 数字行：141；每行保留 `explode/name/stonecaninteract/interact/id/unchanged_hex/stonecanmove/move` 八个原字段。
- `DATA_SHA256`：`fa915191b03a6887b841602b8f4f49272d327d8a897ae5daa14074c04f877ba0`
- `RULES_SHA256`：`86e46138f5f08933b49cad852df2b11386955ba783d08e565c79dde8ade70e7a`

与旧嵌入表相比，141 个 native ID 中有 62 个此前缺失；79 个共享 ID 中，除 `20305` 外的 78 行逐值相同。`20305` 使用 native 行修正。全量 native 表仍保留在独立模块 `DATA` 中，旧表保持原样。

旧 map table 中 `20305` 出现在 `4040401/4040402/4040403`，分别 8/15/18 格。这三图现有 global 5/6/7/9/10 硬拒绝仍生效；HexCfg 行修复不会解除该门槛。

## 查询约定

`lookup_hex(type_id, status)` 只接收精确的 Python `int`，且每个值须在无符号 32 位范围内；`bool`、浮点数、字符串、负数和越界值均拒绝。`status > 0` 时先查十进制字符串键 `type_id * 10 + status`，没有状态变体时回退到基础 `type_id`。基础行也不存在时抛出 `ValueError("tile-config")`。返回字典是深拷贝，且模块中的表和行是只读映射。

此顺序沿用原本地 `_hex` 的选择行为；原表中损坏的20305和62个缺行由真实native数据替代。

## 静态覆盖检查和证据边界

新测试直接遍历本地 40 张冻结地图的 tile cells，比较旧表解析不到的类型，并要求新表能解析全部这些静态格子。当前测试识别到 34 种旧表未覆盖的地图 tile type，均能由 native 表提供配置。测试不读取取证报告 JSON，不访问真实账号或服务。

该检查只证明配置行可查询。它没有验证global 5/6/7/9/10、船、炮、二级事件、10207多队状态或逐图运行；reducer仍保持这些既有拒绝边界。原生战斗继续由用户实际执行。本改动不是全部地图可玩性或路线完成证据。

## 三条有确切原生消费者的动作

root另直接审读当前 `ChessEventConfig.lua` 的P119/P120/P121，字节SHA为 `7d170f15af76820c4b86bfe5367ff1eeea76552d0a2ffdac657a99d2cda06aae`；`WarchessEventCfg` 明确参数数量1/3/0。

- 10310：使用正在执行格子的x/z与指定extend索引，`ChangeGridByIndexWithOutLook` 的持久状态效果与10301一致；视角表现不增加服务器状态。
- 10311：使用显式x/z/extend索引，同时更新bridge和`WarChessData.ChangeGridLua`，持久格子变更与10302一致。
- 10405：执行`StopMove`后继续`DoNextEvent`。停止剩余移动路径，继续本条事件队列；不凭此推断战斗、通关或奖励。

3条均校验精确参数数量，沿用现有受范围约束的格子修改。未处理action从29减为26。10801是tile type，当前静态地图没有event10801引用；15001仍没有定位到native数值键callback，不能作为no-op放行。原取证矩阵保存变更前快照，不覆盖其原始hash。

## 验证

使用受控 Python 环境运行：

```text
python -B -X utf8 -m unittest tests.network.test_h09_warchess_hex_rules tests.network.test_h09_warchess -v
```

初始独立表19项通过；接入后root独立逐值对比全部141行，并运行Hex、原路线、adapter和fresh conditions共33项通过。新增接入测试确认原seed摘要保持、运行摘要变化、只读查询不改DTO和原嵌入表。原Warchess路线测试仍只有已有首图synthetic route证据；SQL与运行闭包另行复核。

随后三条动作及既有Hex/route/adapter/fresh共36项通过（5.423秒）；最新运行规则下，首图真实SQLite/Codec冷attempt与永久宝箱流程单项通过（86.875秒，战报为synthetic）。初始Hex接入检查点的SQL战斗/任务5项通过、service/portable/initialization70项通过。均未替代最终frozen bundle、正式档副本和native验收。

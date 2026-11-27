# Warchess Type-10 CHECK 全局条件与五条确定性动作内部实施契约

## 范围与文件边界

本批为内部实施子批（非最终交付），仅修改或新增以下四个文件：

- 修改：[h09_warchess.py](file:///D:/ag-local/v5_server/business/h09_warchess.py)
- 修改：[h09_warchess_rules.py](file:///D:/ag-local/v5_server/business/h09_warchess_rules.py)
- 新增：[test_h09_warchess_check_globals.py](file:///D:/ag-local/tests/network/test_h09_warchess_check_globals.py)
- 新增：[warchess-check-globals-contract-20261114.md](file:///D:/ag-local/docs/refactor/warchess-check-globals-contract-20261114.md)

不修改 `h09_warchess_data_rules.py`、`h09_warchess_data_maps_a.py`、`h09_warchess_data_maps_b.py`、`h09_warchess_hex_rules.py`、`h09_warchess_adapter.py`、CORE 模块/命令闭包、protobuf schema、已有测试文件或正式档。

保留不变的基线摘要与运行版本：

- `SOURCE_SHA256`：`903cfd1a28a11c7ca962561238ee93be078adaaa5f918773b2699e2de647420f`
- `SEED_RULES_SHA256`：`c957aae203246085559c1afaebccc62e6767a51c106adf77d550cdde65a79e87`
- `h09_warchess_hex_rules.RULES_SHA256`：`86e46138f5f08933b49cad852df2b11386955ba783d08e565c79dde8ade70e7a`
- 运行规则 `RULES_DOCUMENT['version']` 升至 `3`，`RULES_SHA256` 为 `d1bde0d6417c1e591762c34afdc2c70e9dcb76f81789a68912f784bdf3836b57`
- `Projector` 持久化字段与 active run `version=1` schema 不变；`run['map']['event_list']` 的现存条目即全局事件 one-shot 持久化记录。

## 原生字节码证据钉扎

直接核验取证与原始 LuaJIT 字节码原型（SHA-256 与方法归属）：

| 模块/配置 | Raw SHA-256 | 关键原型与结论 |
| --- | --- | --- |
| `ChessMain` | `316b73b66fb909fdd62350fdc91805a0328dd7551cc96656d6739aca32cf1221` | `PlayGridAnimation`（P36–P39）：遮罩/镜头/桥面格子动画后回调 `DoNextEvent`，无持久状态变更 |
| `ChessGlobalEventManager` | `4349f365e88d8fbdf8d2e73b0b5017fce61f6e052e8ed471d4180b77fae8c193` | `ClearGlobalEventByType` 仅从活跃集合与 `WarChessData` 清行，不触发 `ExecutePhase`/`Dispose` |
| `ChessGlobalCheckModel` | `0ff5f33941fa343fa7db0d588f56db2b12a5d5a854c454f4ea5772cb98ecba95` | `type == 10`（CHECK）：先匹配当前执行坐标在配置坐标集合中，再要求配置内所有坐标均满足 `GetGridIsChanged` |
| `WarChessData` | `b764e6177b3c2177a360591ddeaa938d66f92520d21dde90a35e88c26da77b9a` | `GetGridIsChanged`（P84）：仅检查 `mapChangeInfo[index]` 存在且 `tag ~= 0`，不读 `status` |
| `ChessEventConfig` | `7d170f15af76820c4b86bfe5367ff1eeea76552d0a2ffdac657a99d2cda06aae` | P97=`12001`、P98=`12002`、P108=`13005`、P117=`15002`、P144=`16007`（子闭包 P143 `DoNextEvent`） |

## 契约设计与调用点协调

### 1. Type-10 `CHECK` 判定与持久语义

- `_grid_is_changed(coord)` 仅检查 `run['overlay'].get(f'{coord[0]},{coord[1]}')` 是否存在且 `tag` 为正整数（`uint(row.get('tag'), True)`）。不回退 `_grid(coord)`，不看 `status`/`state`/`rotation`，`tag == 0` 视作未变更。
- `_globals(start=False, executing_coord=None)` 保留现有 `1/2/3/4/8` 语义并接入 `10`：
  - `executing_coord` 若非 `None`，严格校验为两个 int32 `int`（拒绝 `bool` 等非法值，否则抛 `warchess-position`）；
  - `type == 10` 校验 `cfg['params']` 为非空 `[int, int]` 对列表（否则抛 `warchess-global-config`），仅当 `executing_coord` 非 `None`、与 `params` 中任一坐标精确相等（ANY match），且 `params` 中每个坐标都满足 `_grid_is_changed`（ALL nonzero tag）时触发；
  - `start=True` 不传 `executing_coord`，因此初始化时 `type == 10` 恒为 `False`；
  - 触发前立即从 `run['map']['event_list']` 移除该条目（one-shot consume），且循环每轮先检查该 `id` 仍在 `run['map']['event_list']` 中，避免同次分发内被 `12001/12002/15002` 清除的后续行继续触发；
  - 执行 `self._queue(cfg['event_list'] or [], position(run['map']['pos']), None, [])`，仍保留 `if run['pending']: fail('global-pending-unsupported')` 硬门槛。

### 2. 协调调用点（`_enter` / `_move` / `_interact` / `_battle_result`）

- `_enter`：放行地图 global 类型集合 `(1, 2, 3, 4, 8, 10)`，`5/6/7/9` 维持拒绝；首次进入调用 `_globals(start=True)`；冷恢复重进（`self._run is not None`）只构造 `_map_wire()` 与未完神器提示，不调用 `_globals`。
- `_move`：仍先完整校验整条请求路径；对每个实际接受的非重复步（跳过 `index == 0 and target == current`），若 `interact == 2` 则先执行 `_queue`；之后只要 `self._run['pending'] is None`，均调用 `self._globals(executing_coord=target)`（包含没有自动 primary 事件的普通可行走步）；随后若 `stop` 或 `pending` 为真则 `break`，未执行到的后续路径不触发移动、事件或 CHECK。失败路径不变更状态且不触发 CHECK。
- `_interact`：仅在 `pending` 彻底解算或主交互 `_queue` 完毕且 `self._run['pending'] is None` 时调用 `self._globals(executing_coord=coord)`，使用交互目标格 `coord`（支持相邻格交互，不误用 `map['pos']`）；`param == 0` 轮询 pending 时早退，不触发 CHECK。
- `_battle_result`：仅当 `request['result'] == 1`（胜利）解算 `pending['rest']` 且完毕后 `run['pending'] is None` 时，调用 `self._globals(executing_coord=coord)`（`coord = tuple(pending['pos'])`）；若 `rest` 中又产生新 `pending`（如二阶段 `10202`）或战败/撤退（`result in (2, 3)`）或 `warchess_quit`，均不触发 CHECK。

### 3. 五条新增确定性动作

- `12001`（P97）：严格 0 参数，仅从 `run['map']['event_list']` 删除所有 `CFG['globals'][str(id)]['type'] == 6` 的行并继续队列；不执行被删行的 `event_list`。
- `12002`（P98）：严格 0 参数，仅从 `run['map']['event_list']` 删除所有 `cfg['type'] == 7` 的行并继续队列；不执行被删行的 `event_list`。
- `15002`（P117）：严格 1 个 `uint32` `type` 参数（拒绝 `bool`、负数、浮点、越界与多参），仅从 `run['map']['event_list']` 删除所有 `cfg['type'] == p[0]` 的行并继续队列；`15001` 继续拒绝。
- `13005`（P108）：严格 0 参数，与 `10405` 一致置 `run['stop'] = True` 并继续当前 `_queue` 剩余事件，外层 `_move` 在本步结束后停止剩余路径。
- `16007`（P144）：严格 3 参数 `(x, z, animation)`（`x/z` 为 int32 strict `int` 且经 `_grid((x, z))` 校验属于当前地图实格，`animation` 为 strict `uint32`），按 `PlayGridAnimation` 纯表现执行 `DoNextEvent`——除计入 `event_counts['16007']` 外不产生服务器持久状态/奖励/通关变更，按真实队列继续。客户端动画表现本身待真机/客户端实测，本文档不声称客户端已播放过该动画。

## 32 条真实 Type-10 配置静态核验与剩余缺口

- 32 条真实 `type == 10` 配置全部位于 `4040601..4040605`，`sub_type == 1001`、`event_list2 == ''`，每张地图内配置的触发坐标互不重复，且 `event_list` 仅包含 `16007` 与 `10311`（不含 `pending` 动作，不触发 `global-pending-unsupported`）。相关坐标全部位于对应地图 `tiles` 内，`10311` 索引均在 `extend` 范围内。
- 全局门槛：`global 5/6/7/9`（共 15 张地图）与 `kind != 1` 二级交互（`secondary-interaction-unsupported`）仍关闭。
- 未接动作准确集合（原 `26` 条扣除本批已接 `5` 条 `12001/12002/13005/15002/16007`，剩余 **21** 条）：
  `10207, 11003, 11004, 11005, 11006, 12003, 13001, 13002, 13003, 13004, 13006, 13007, 13009, 13010, 15001, 16001, 16002, 16003, 16004, 16005, 16006`。
- `4040601..4040605` 地图实体缺口：虽然入图门与全部 32 条 CHECK 全局事件已接通且静态可解析，但其主队列仍含 `12003/16001/16004/16006`，次级队列仍含 `16002/16003/16005`，因此**不能**声称 5 张新图整图路线已可通关。

## 验证命令与当前状态边界

使用受控解释器在 `D:\ag-local` 执行验证：

```text
qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe -B -X utf8 -m unittest tests.network.test_h09_warchess_check_globals tests.network.test_h09_warchess_hex_rules tests.network.test_h09_warchess_adapter -v
qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe -B -X utf8 -m unittest tests.network.test_h09_warchess -v
```

- 新增 `test_h09_warchess_check_globals`（11 项）、`test_h09_warchess_hex_rules`（6 项）、`test_h09_warchess_adapter`（8 项）共 25 项全部通过（确定性、输入不变、禁 RNG/clock/SQL 下 prepare/cold replay 一致、32 条真实配置静态检验）。
- 未修改旧测试 `test_h09_warchess`（14 项）：13 项通过；仅 `test_every_high_global_map_is_rejected_before_enter` 失败，原因是该旧测试仍断言 `type in (5,6,7,9,10)` 全部在 `warchess_enter` 处被拒绝，而 `4040601` 现按本批契约正确放行。未修改任何旧测试以掩盖该契约变更。

随后 root 按已实现的 CHECK 合同更新旧拒绝集合：仅15张仍含5/6/7/9的地图保持拒绝，native-actions中的12001/12002也不再列为未知动作。新旧五组纯规则/adapter测试共42项独立通过（2.790s）；原真实Codec/SQLite Warchess battle测试2项亦通过（87.942s，战报仍为synthetic）。5张CHECK图的完整石块等流程与原生动画没有据此宣布通过。

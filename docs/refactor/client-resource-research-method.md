# 客户端资源定位与关卡流程恢复方法

记录日期：2026-10-23。来源是介质攫取算分恢复；适用资源基线为冻结的 **5.3.1 / app307 / resource321**。本方法用于只读取证，不修改客户端、不执行游戏 Lua、不启动游戏。先形成可核对的行为证据，再决定服务端实现。

## 一、可复用的工作顺序

1. **固定版本和输入**：记录客户端元组、引擎版本、完整资源索引的 buildCode、大小、SHA-256，以及相关配置和 schema 的 SHA-256。后续更新客户端时重新建基线，不沿用旧文件指纹。
2. **从业务定位配置**：用界面功能、请求的类型／关卡 ID、Lua Action/Data/Cfg 中的资源引用缩小范围。查消费端代码确认字段用途；查定义和生产路径确认来源。
3. **通过完整索引定位 bundle**：逻辑路径可能是功能集合名称，不含关卡 ID；先找到集合 bundle，再枚举其容器。
4. **恢复对象之间的引用**：从目标地图／配置对象读触发器、黑板和脚本路径，沿明确引用打开必要 bundle。不要先全量解包所有图片、模型或音频。
5. **恢复节点与连线**：同时核对 JSON 与二进制序列化图；区分条件、事件触发、数值写入和显示逻辑。
6. **与实际协议关联**：按战斗或业务身份、时间顺序配对请求、报告、结算和状态更新，结合用户可见结果验证。
7. **限定推广范围**：逐项写明直接观察、静态引用、跨样本推断和未知部分。相同脚本引用是复用依据，但不能代替每张地图的完整行为证明。
8. **固化证据**：保存源文件指纹、对象容器路径/path_id、字段与连接摘要、解析工具版本及复核脚本；将私有抓包、账号值和完整资源正文留在本机。

### 同版本按需下载也需要重新核对

第一章原生试跑发现：三份资源索引完全一致，但官方采样过程中新增下载了五个背景，隔离副本仍缺文件，导致资源404、界面40001和跳过剧情后结算。因此，采样后还需按请求哈希与索引核对文件是否存在，使用已校验的同步工具复制新增bundle；不能仅凭索引版本相同、业务结算成功或存档持久化正常判断剧情播放通过。详见[第一章背景资源修复](h08-story-background-resources.md)。

## 二、从完整索引找到真实文件

本次使用冻结客户端的 `AetherGazer_Data/StreamingAssets/Windows/AssetHash_Info.bytes`。这是 JSON 索引，`assetHashList` 条目形如：

```text
逻辑路径|资源哈希|文件字节数
```

本次索引：buildCode=321，65,494 条目，7,341,633 字节，SHA-256：

```text
35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda
```

该版本文件的磁盘映射为：

```text
Windows/<hash[0]>/<hash[1]>/<hash>.ys
```

例如 `combattle/map/seize.ys` 映射到 `9/8/9851b701ba60193e2570d6c476d068a5.ys`。先核对索引大小，再计算原文件 SHA-256。索引的资源哈希用于寻址，不与取证用 SHA-256 混淆。

| 本次逻辑路径 | 哈希文件名主体 | 字节数 |
| --- | --- | ---: |
| `combattle/map/seize.ys` | `9851b701ba60193e2570d6c476d068a5` | 557,895 |
| `combattle/flowscript/battleflow.ys` | `e75529313b6d5861613ed56cf992ea6c` | 2,545,976 |
| `combattle/flowscript/matrix.ys` | `297f958117aaf863c596a5ead6be0991` | 41,360 |

**排坑：**旧 `TestAsset.txt` 对应 build100，缺少目标路径不能说明 resource321 没有该资源。也不能只搜索磁盘文件名中的关卡编号——磁盘文件是哈希名称，编号出现在 bundle 容器内部。

## 三、正确读取 Unity bundle

本次工具环境为 UnityPy **1.25.2**、lz4 **4.4.5**，已有[依赖清单](../../tools/python/requirements.in)和[Windows 锁定文件](../../tools/python/requirements-win-cp314-x64.lock)。不依赖此前 QA 目录临时安装的 `.deps`。

### 1. 识别前缀，不修改原文件

在文件前 64 字节内寻找 `UnityFS`，确认其前方全部为零字节，再将 `raw[offset:]` 交给解析器。记录 offset、原文件大小和 SHA-256。找不到标记、前缀非零或大小不符时停止，不任意删除数据以强行解析。

本次三个 bundle 的前缀分别为 **7、3、15 字节**；不能照搬 Lua bundle 提取器中的固定 10 字节前缀规则。去除前缀仅发生在内存切片，原件和实验客户端均不改写。

### 2. 使用实际引擎版本

本次确认的引擎版本为：

```python
UnityPy.config.FALLBACK_UNITY_VERSION = '2022.3.62f3c1 (1623fc0bbb97)'
```

只有 bundle 自带版本缺失／无效时才使用该 fallback；以后其他客户端需重新确认实际版本。UnityPy 依据版本选择 archive flag 语义，错误的旧版本 fallback 会把本应按新格式处理的标志解释成加密相关标志。遇到“加密”异常，先核对版本、前缀、索引和头结构，再判断是否真的加密；不要通过清除标志位绕过。

### 3. 通过容器和 typetree 读取对象

使用 `env.container` 定位完整资源路径，读取匹配对象的 `read_typetree()`，记录容器路径、类型和 `path_id`。`m_Name` 用来辅助定位，跨 bundle 同名对象仍需完整路径区分。

本次目标是：

```text
Assets/ComBattle/ABResources/Map/Seize/3070120_Trigger.asset
Assets/ComBattle/ABResources/Map/Seize/3070120_Trigger_mapBlackboard.bytes
```

从 `entityDatas` 保留实体 `id/name/prefab`、`blackboard`、`flowScript`。黑板可能还是 JSON 字符串，解析后读取 `_variables` 中的 `_name/_value`。特别关注 `TRIGGER_ENABLE/TRIGGER_DISABLE`、触发次数、敌人数、计时、计数器和脚本引用。

`flowScript.enable` 的 0/1 先保留原值，未确认运行时含义前不直接翻译成“脚本启用／禁用”。

## 四、恢复 FlowCanvas 节点与连接

本次目标 MonoBehaviour 同时包含：

- `_serializedGraph`：JSON，提供节点类型、输入值、部分标签和版本信息。
- `_serializedBinGraph`：二进制 token 流，包含补充节点数据与连接记录。

JSON 的 `connections=[]` **不代表没有连线**。本次实际连接保存在二进制图中。

参考工具按观察到的 MessagePack 风格 token 子集静态解析整数、布尔、浮点、字符串、二进制、数组和映射；读取有边界及深度检查，不运行节点代码。解析后必须完整消费输入，未知 token、截断或无法唯一定位连接区都报错。

当前图格式的连接区为计数后连续的六字段记录：

```text
connection_code, source_ordinal, target_ordinal, flag, source_port, target_port
```

记录可能以一个 null 收尾。节点序号与 JSON 节点的 `$id/$type` 配对；检查节点计数与节点起始标记数量一致，并检查连接端点是否有效。本次扫描得到：

| 图 | 节点 | 边 |
| --- | ---: | ---: |
| SeizeGetRender | 2 | 2 |
| SeizeGet | 36 | 59 |
| SeizeSetRender | 18 | 22 |
| SeizeSet | 21 | 30 |
| SeizureStage | 3 | 4 |

**复用边界：**节点起始特征、六字段连接区、`values[6]` 的计数位置都是本次图格式的观察结论，不是所有 FlowCanvas 版本的公开通用规范。参考解析器只实现已遇到的 token 子集，字符串还采用替换解码；新图若字段乱码、计数不符或出现未知结构，应补格式证据，不能把“读出了部分文字”当作恢复成功。

## 五、本次怎样从图追到积分

1. 地图入场触发器 `#19` 激活初始刷怪 `#10` 和记录触发器 `#27`。
2. `#22/#23/#24` 分别处理单敌人或五敌人的阈值，达到阈值后激活下一波 `#25` 和记录 `#27`。
3. `#27` 引用 `FlowScript/Matrix/SeizureStage.asset`，其节点调用 `RecordBattleData(ID=42, 数量=1)`。
4. `SeizeSetRender` 更新黑板“波数量”并显示下一波提示。因首波已记录一次，42 更符合“当前已进入的波次”，包括尚未完成的当前波。
5. TCP `54030/54007`、UDP 132 和 TCP `54032/35013/54033` 按同一战斗身份关联。不能只靠采样步骤名称配对：一个步骤可能混入多场战斗。
6. UDP 132 嵌套字段 14、15 分别为 **packed uint32 varint 编号数组和值数组**。两者等长、编号唯一后按索引配对，查找编号42。这里的 zip 指数组配对，**不是 ZIP 解压，也不是 LZ4 解压**。
7. 五场数据得到 `19/18/14/8/17`，官方分数对应 `5700/5400/4200/2400/5100`，全部满足 `分数=当前波次×300`。用户可见波次与其中三场独立对上。

静态图证明记录调用及触发路径；**300 分系数来自多场官方结果，不是地图中找到的配置常量**。图也未直接恢复 `RecordBattleData` 原生实现。普通敌人与精英组数量不同，不能用总击杀数除以某个常数猜波次；其他战斗报告没有42时不套用介质公式。

同一个地图 bundle 的26张地图都引用同一记录图，支持有明确边界的推广；但不证明所有地图的敌人、触发细节、倍率或奖励都相同。本次周末倍率来自冻结配置和提示文本，尚无周末实采。

## 六、复核入口与后续复用

已把原先位于忽略目录 `qa/` 中的复核代码保全为[固定版本参考工具](../../tools/research/verify_seizure_stage_flow.py)。这是一个可执行案例，不冒称通用关卡恢复器。它强校验当前索引、目标 bundle 名称和26张地图，输入只读，输出必须是仓库 `qa/` 内的新目录。

```powershell
$researchPython = 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe'
$researchOutput = Join-Path 'D:\ag-local\qa' ('stage-flow-review-' + [guid]::NewGuid().ToString('N'))
& $researchPython -B 'D:\ag-local\tools\research\verify_seizure_stage_flow.py' `
    --client-root 'D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Windows' `
    --output $researchOutput
```

工具写出 `static-flow-evidence.json`，包含输入指纹、容器/path_id、目标实体、五个图的节点与连接、同 bundle 地图引用关系。本轮保全后重新运行，结果与原研究 JSON 完全一致；见[方法与原生验收记录37](validation/h08/seizure-native-resource-method-37.json)。

已有 Lua 方向工具可继续配合使用：[选择性 TextAsset 提取](../../tools/research/extract_current_client_assets.py)、[LuaJIT 静态常量与调用线索](../../tools/research/current_client_static.py)。它们有各自的固定脚本哈希、资源名和输出目录约束，不能把任意关卡 bundle 直接塞给 Lua 提取器。

| 后续功能 | 优先追踪的证据 | 仍需补足的内容 |
| --- | --- | --- |
| 普通战斗、固定编队、演出关卡 | 地图触发图、胜负条件、角色引用、时间与退出分支 | 战斗服务合同、体力消耗、结算与掉落 |
| 资源／刻印关卡 | 关卡配置、目标套装、共享触发图、客户端奖励消费路径 | 服务端随机掉落及扫荡公式 |
| 剧情、角色档案、解锁条件 | Lua Action/Data/Cfg、条件图、黑板与完成标记 | 账号状态、服务端条件及一次性奖励 |
| 模型、场景或音频缺失 | 完整索引、容器路径、依赖引用、客户端加载错误 | 实际加载路径和运行时可见性 |

下次研究按“功能配置 → 精确资源引用 → 静态行为 → 最小补采”推进。没有客户端证据的服务端随机公式、经济规则、宿舍加成和隐藏条件仍需独立取证，不能从展示资源直接补成业务规则。

## 七、首次复用记录

后续普通战斗研究已按此顺序定位 `dailyresources.ys` 内的32001/32002地图与 `plotnormal.ys` 内的1010001地图，并保留实体、黑板和脚本引用。另从纯剧情配置及其独立入口确认已通关回看的零费用合同，接入117个同条件节点的动态进度保存。资源流程图没有提供掉落池的随机算法，因此该缺口独立保留，没有套用介质积分公式或重放样本奖励。详见[主线回看与掉落研究](h08-main-story-replay-and-drop-research.md)。

## 八、同名与改版节点的定位补充

2026-10-23：定位用户描述的章节时，先以 `ChapterClientCfg.name/desc` 对齐界面，再经 `ChapterCfg.section_id_list` 找阶段；不要只按历史编号猜“序章”。本次旧10100《源世界》和新版10300《源·世界》同时存在，后者 `desc=序章`，官方样本中的1030001／1030002恰为新版首通。剧情54034和战斗54030也必须一起盘点，不能由某一种入口未命中推断整份采样缺失。

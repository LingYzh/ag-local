# 正常 SDK 缓存结构参考

2026-10-14。用户已选择使用正常 profile 的一次只读结构参考，Inspect 已完成。原值仅在工具内存中作结构解析；没有保存或复制正式身份值。

隔离用户的只读盘点已成功，见 [脱敏结果](validation/h04-h06/local-sdk-profile-observation-01.json)。当前资料只确认一个 60 字节、两项未知属性的 SDK prefs 候选；原生 metadata 混淆，已检查的当前静态文件未提供可用的加载/写入规则。要生成客户端能读取的首份本地身份，需要知道缓存结构，不能通过猜测键名或直接导入正常用户缓存推进。

本次只提取字段名、类型、长度和容器结构，随后所有实验身份及 token 仍由本地生成。

## 读取与输出范围

拟用工具 `D:\ag-local\tools\evidence\inspect_official_sdk_cache_shape.ps1`，默认 Preview，只有 Inspect 才读取 SDK 候选。它在实际 AnnaC token 下核验 SID 对应的 ProfileList 和 LocalLow Known Folder，并要求原客户端和副本均已关闭。

- 文件：仅 `C:\Users\AnnaC\AppData\LocalLow\yongshi\AetherGazer` 的顶层 `ys_*prefs*.json` 候选，不递归遍历其他个人目录。目录项、候选文件数和每份正文大小均有限制；打开同一文件句柄核验长度与普通路径。
- 注册表：仅 `HKCU\Software\yongshi\AetherGazer` 的直接值，按 SDK、认证、账号、缓存或登录名称筛选，排除已知游戏设置。先查询类型和大小，再进行有界读取。
- 结构：JSON 字段名经静态标识符筛选；电话、长数字、UUID、长不透明串等作为键时不导出。字符串只保留类型/长度；即使字符串内嵌 JSON，也只递归提取结构。数字和布尔值只记录类型，数组、节点、深度均有限制。格式无法解释时记录 opaque，不解密或猜测。
- 输出：仅新建 `C:\Users\AnnaC\AppData\Local\AGLocal\sdk-cache-shape\UUID`，权限只给当前用户、SYSTEM 和 Administrators。只有这份新输出目录设置 ACL；不修改原 profile 文件或注册表。

不输出 token、账号、密码、姓名、证件、设备值或 SID，不计算缓存内容/凭据哈希，不导出缓存原文，不将原值转入 AGLocalLab。工具不登录、不启动或停止客户端，不开放服务监听，不修改证书、防火墙、hosts、系统代理或全机设置。

输出结构本身只能提供序列化参考。它不能单独证明 SDK 读取入口或本地身份接受；后续仍需要用本地生成数据，在实验用户下观察实际 Token 恢复请求和 SDK 回调，并逐阶段通过 H06。

## 验证与执行状态

Windows PowerShell 5.1.26100.9168 和 PowerShell 7.6.6 的 Preview、14 项合成/AST/公开 OS 注册表接口 smoke 均通过。root 独立验证运行前后源码哈希一致；[准备记录](validation/h04-h06/sdk-cache-shape-reference-preparation-01.json)保留执行前的历史状态，绑定工具和测试源码。测试数据包括带密码/token哨兵的嵌套与内嵌 JSON、动态字段名、NUL 终止字符串、异常编码及读取/深度/数量上限；合成测试不读取实际 SDK 缓存。

实际结构参考 run `c87bc98a-4f71-4ddc-9bae-2eda8ffe435b` 完成身份和 Known Folder 核验；读取两份限定 prefs 文件，检查 138 个注册表直接值，筛出 11 个候选，无截断。root 核验了新输出目录的受保护 ACL：仅当前用户、SYSTEM、Administrators。脱敏输出及源码绑定见 [实际参考记录](validation/h04-h06/sdk-cache-shape-reference-observation-01.json)，没有计算原始缓存内容哈希。

文件目录元数据定位到 `ys_prefs.json` 和独立的 `ys_mix_prefs.json`。SDK prefs 的外层恰有两个字符串键：`YS_SDK_TOKEN_KEY`、`YS_SDK_ACCOUNT`。后者内嵌一个 JSON 数组，观测到的一项包含以下字段：

| 字段 | 观测类型 | 仅作为结构的长度 |
| --- | --- | --- |
| areaCode | integer | — |
| phone | string | 11 |
| password | string | 8 |
| lastLoginTime | integer | — |
| token | string | 51 |
| isTimeout | boolean | — |

独立 Mix prefs 有五个字符串键：`MIX_TOKEN`、`MIX_SUB_ID`、`PRIVACY_UPDATE_ID`、`MIX_FIRST_INSTALL`、`UPDATE_APK_TIME`。此次不初始化或修改这份文件。注册表的部分 Binary 字符串采用一个终止 NUL；工具只识别该边界，不解密内容。

上述证据确认序列化结构，不证明客户端会读取新建缓存，也不确定 token 的内部格式、缓存选择顺序、时间单位或超时标志语义。后续以全新本地值作明确标注的恢复请求试验，不能把字段长度当成身份接受证明。

原目录与副本的 [静态字面量复核](validation/h04-h06/sdk-cache-static-literal-check-01.json)证明本次检查的字节身份和匹配计数；字面量不存在不代表客户端没有缓存加载器。

本次获批读取已结束，不需要再次登录游戏或重复读取正常缓存。后续操作仅针对实验用户和本地生成制品。

本次按 [grilling 执行前澄清](C:/Users/AnnaC/.codex/skills/grilling/SKILL.md) 处理新增的数据读取范围。其指令为：“Ask only the unresolved material decisions needed to make the requested task safe to proceed.” 这不是要求重复批准已有只读检查；原先补证范围是正常启动日志和用户提供的抓包，现在拟加入正常 profile 的缓存结构参考，需要用户决定是否采用。正常值仍不作为实验身份来源。

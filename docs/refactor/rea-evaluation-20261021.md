# REA 对 Masurca Regulus 的适用性评估

评估时间：2026-10-21（香港时间）  
核对对象：`morluto/rea` 主仓库 `main`，GitHub API / `git ls-remote` 指向 `bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5`；该提交的 package.json 标示版本 6.7.0，npm 官方页面也显示 6.7.0。未克隆仓库、安装或运行 REA，也未改动 MCP 或用户配置。来源链接均指向官方仓库、官方 npm 页面或 GitHub API。

## 结论

建议把 REA 视为后续原生分析的可选工具箱，当前不纳入服务运行链。它支持 IL2CPP 元数据、原生 DLL 和 Electron/JavaScript 静态分析，但当前工程有两个实际限制：冻结客户端的原始 metadata 文件头并非标准 IL2CPP 格式；REA 的离线 TShark 集成当前只支持 Linux。因此不能把它描述成装上就能接管我们现有 Windows 抓包或 metadata 解析的工具。

对当前协议与任务语义，未找到 REA 已有的本游戏私有帧、LuaJIT、Protobuf schema 或任务／奖励映射实现。现有 PCAP matcher、321 配置、真实存档副本与运行绑定继续作为主线。以后遇到 SDK 缓存、原生文件访问或调用链问题时，可考虑用 REA + Ghidra 对某个函数做只读对照；Electron 自有源码已完整，静态 inventory 的增量价值较小。单独 metadata 解析不要求 Ghidra，但本项目需先恢复标准输入格式。

## 本机资产核对

主代理只读取冻结副本 `AetherGazer_Data/il2cpp_data/Metadata/global-metadata.dat` 的前 8 字节：第一项 little-endian uint32 为 **0x1357FEDA**，不是 REA 文档所用的标准 **0xFAB11BAF**。根据 REA 的 [header prefix 判断](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/src/domain/il2cpp/il2cppMetadataHeaderPrefix.ts) 和 [unrecognized-magic 分类](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/src/il2cpp/Il2cppMetadataFormat.ts)，推断当前原文件不能直接经其标准 metadata 路径解析；本次没有实际运行 REA 验证，也不据此断言加密算法。原生 DLL 的 Ghidra 分析仍是另一条路径。

当前 Node 为 v24.19.0，满足 REA 声明的 24.11+ 范围。未把 Ghidra/JDK 的安装状态假定为已满足；如选择该路径，需另行核对版本及本地文件系统条件。

## 能力与项目匹配

| 能力 | REA 已实现的工作 | 对本项目的价值与边界 |
|---|---|---|
| Unity IL2CPP | `inspect_il2cpp_metadata` 静态读取 Unity `global-metadata.dat`，输出 image、type、method、named members、managed string literals 等索引化信息；文档声明支持 metadata 版本 24、27、29、31、39。传入匹配的原生二进制后，可解析并关联方法代码地址；部分关联会明确标为 inferred。 | 可与当前 `GameAssembly.dll`、`global-metadata.dat` 提取结果交叉核对，并生成 Ghidra seed 文件。不能恢复 canonical CIL 或 source-equivalent C#；地址映射也不等于行为语义。版本不在支持集合、布局不匹配或静态注册表未解析时会拒绝或保留未知。参见[IL2CPP 元数据指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/il2cpp-metadata.md)。 |
| Electron / JavaScript | 对解包目录或 ASAR 做静态模块、imports、source maps、routes、IPC 和 native add-on 关系分析；官方 README 明确该路径读取给定文件，不执行应用代码。 | 可补充桌面 TS 客户端的静态依赖和 IPC 路径梳理。不能替代当前 307/321 本地服务端及其业务层 RPC、状态迁移、奖励/任务规则的实现和真实存档验证。静态结果只描述文件中能观察到的结构。参见[官方 README](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/README.md)与[Electron 观察指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/electron-observation.md)。 |
| 离线网络抓包 | TShark provider 可读取已有 capture，输出选定字段、重复值、过滤结果和显式 decode-as；另有 PCAP summary provider 统计 endpoints、DNS、TLS SNI、协议分布、HTTP URI。不会采集接口流量或控制设备。 | 可作为 Wireshark/TShark 的证据导出层，与现有 PCAP matcher 相互检查。所选字段和 dissector 输出不等于独立确认的协议语义；decode-as 也须由调用者指定。`inspect_packet_capture` 要求 Linux、TShark 4.x 和 `prlimit`；不要把此路径假设为 Windows 可用。参见[Recorded packet capture 指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/packet-captures.md)及[PCAP summaries 指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/pcap-analysis.md)。 |
| 原生二进制 | 对接 Ghidra、Hopper、IDA 等 provider，提供函数、伪代码、汇编、字符串、调用关系和交叉引用等观察。Ghidra 可用于 IL2CPP 方法地址后续分析，但不是源码恢复器。 | 适合挑少量未知 native 函数辅助定位。我们已有 IDA/Ghidra 候选路径；针对近期任务语义，批量导入或全面搭建分析平台投入较大，收益暂不确定。 |
| .NET | 有独立的 PE/CLI metadata 与 CIL 静态解析路径，不执行目标代码。官方指南明确列出的已实现边界不包含解码 IL2CPP metadata 成 CIL；当前主线的 IL2CPP 能力应以独立 `il2cpp-metadata` 工具为准。 | 普通 .NET 工作流不能拿来反编译 Unity IL2CPP，也不会产出 LuaJIT 逻辑。参见[Managed-code analysis 指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/managed-code-analysis.md)。 |

## Windows 与运行时要求

- REA CLI/MCP 需要 Node.js 22.19+（22.x）、24.11+（24.x）或 26+，并使用该 Node 运行时配套的 npm。本机实测 Node v24.19.0 满足这一项；这不代表其原生分析依赖也已满足。[官方 package.json](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/package.json)列明 Node engines 范围。
- 官方 npm 包包含 Windows x64 Node-API 8 原生 addon；它用于受控的 Windows Job Object、路径和进程边界。Windows Ghidra 路径还要求 Windows 10+、固定本地 NTFS 目标/临时卷、REA 对应版本的 addon、Ghidra 12.1.x（主线文档以 12.1.4 验证）和完整 64-bit JDK 21+（包含 `javac`）。REA 不安装或升级 Node、Ghidra、Java、Python 或 Hopper。[Windows Ghidra P0 指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/windows-ghidra-p0.md)、[Windows 原生控制说明](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/native/windows/README.md)。
- Windows Ghidra 支持仍标为 experimental P0、read-only，属于有限能力面，不代表完整平台等价。该路径可以只读检查获准的 Windows PE 原生目标；Ghidra 导入大型 `GameAssembly.dll` 可能耗时较长。Hopper 不支持 Windows 安装路径。
- Windows 原生进程 PTY capture 当前不可用；官方 process-capture 指南只允许 Linux/macOS。被动检查已保存的 Evidence 在 Windows 可用，但不能因此在 Windows 上启动目标做同样的受控采集。[Process capture 指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/process-capture.md)。
- 若从源码 checkout 使用 Windows 原生 controls，生成的 `native/windows/build/` 不在 Git 中；Windows 原生工件需来自匹配版本 npm 包，或按仓库说明在 Linux + MinGW-w64 构建。只为只读评估时，使用确切版本的官方 npm 包比搭建源码构建链更直接。REA 自身 MIT 不包含 Ghidra、IDA 或 Hopper 的许可证。

## 静态/动态安全与所有权

REA 的静态 JavaScript、IL2CPP metadata 和 .NET 工具分析选定文件，不执行目标应用；分析会创建本地 Evidence，并可能使用私有临时文件。TShark PCAP inspection 会运行用户提供的 dissector 工具读取抓包副本，但不连网捕获、不改变原始文件；官方文档仍指出外部工具和配置属于受信任边界，资源限制不构成 OS sandbox。

动态能力需要单独看待：process capture 会按调用者指定命令运行目标，继承当前用户权限和宿主环境，不是 sandbox；Windows 当前没有这条 PTY 流程。Electron runtime/browser observation 会启动或驱动目标并拥有其进程生命周期，属于执行外部代码的动态工具。REA 的文档强调请求范围和资源所有权、清理结果，但这不等于隔离未知程序。初次安装/`setup` 会提出 MCP 注册、skill 及配置写入计划；本次评估未执行这些写入。参见[MCP runtime contracts](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/mcp-contracts.md)和[官方安装指南](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/installation.md)。

## 明确不覆盖的近期需求

- **LuaJIT 编译脚本**：在主线格式目录、工具目录和官方 README 所列能力中未发现 LuaJIT bytecode 解码/反编译器。把压缩包/编译 bundle 做 inventory 不会还原 LuaJIT 程序语义；321 schema/config tables 可用作我们自己的语义解释层，但不是 REA 内建能力。
- **私有 Protobuf/TCP**：REA 有针对历史浏览器捕获的 Protobuf body/wire 处理代码，TShark 也可在有相应 dissector 或显式 decode-as 时返回字段；本次未找到针对游戏私有 TCP framing、Protobuf descriptor/schema 推断或消息到任务/奖励业务规则映射的通用工具。抓包字段观察不能说明消息的因果关系和服务端状态规则。
- **客户端之外的业务规则**：REA 能把观察到的文件结构、静态调用或运行结果带证据地整理出来，但不替代 RPC 边界验证、时序状态机推断、合法副作用约束、真实存档副本测试与版本/hash 绑定。这些是当前实现的核心验收内容。

上述“不覆盖”是对 pinned 主线文档/源码清单中未发现相应工具的范围判断，不是对未来版本路线的断言。

## 许可证、分发与采用成本

REA 自有代码为 MIT。npm 运行依赖及复用的第三方材料各自保留许可证和声明；主线带有第三方 notices。Ghidra 为 Apache-2.0，需自行取得并安装；IDA/Hex-Rays、Hopper、JEB 属独立商业产品，REA 不提供其许可证、密钥或激活权。若只评估本项目，可不选 Hopper/IDA，先用已获准安装的 Ghidra 路径。参见[THIRD_PARTY_NOTICES.md](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/THIRD_PARTY_NOTICES.md)。

主线文档、当前 npm `@latest` 和持久化 MCP 注册不是同一层：REA 明确提示 `@latest` 选择 npm 已发布版本，运行中的 server/注册保持其配置的版本。评估时应固定 npm 版本并记录实际工具 catalog，而不是把仓库 `main` 的功能自动视作当前已装包功能。GitHub release 索引与 npm version 在本次核对中呈现不同版本节奏，因此以官方 npm 页面显示的 6.7.0 作为包版本核对点、以 pinned commit 作为源码能力核对点，并在实际试验前再核验两者的发布对应关系。[官方 npm 包](https://www.npmjs.com/package/rea-agents)；[主线 package.json](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/package.json)；[安装指南的发布边界说明](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/installation.md#released-package-and-main)。

**采用成本判断（工程推断）：** 标准 metadata 的解析本身不需要完整反编译器，但本项目先有输入格式恢复成本。Windows 原生路径还需匹配 Ghidra、JDK 和原生 addon，并为大 DLL 建立分析缓存。建议未来只对一个明确的原生阻塞做小范围只读试验，记录首次导入耗时、输出准确度及与既有工具相比的新增证据，再决定是否长期接入。当前不为它迁移证据工具或引入产品依赖。

## 证据清单

- 当前主线 commit：[`bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5`](https://github.com/morluto/rea/commit/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5)；只读取 GitHub commit API 元数据和 `git ls-remote`，未 clone。
- 当前主线 package 文件：[`package.json`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/package.json)（Node 范围、分发文件清单、Windows addon 清单）。
- 官方能力入口：[`README.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/README.md)；[`docs/index.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/index.md)。
- 核心适用性：[`docs/il2cpp-metadata.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/il2cpp-metadata.md)、[`docs/packet-captures.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/packet-captures.md)、[`docs/pcap-analysis.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/pcap-analysis.md)、[`docs/managed-code-analysis.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/managed-code-analysis.md)。
- Runtime/Windows边界：[`docs/windows-ghidra-p0.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/windows-ghidra-p0.md)、[`native/windows/README.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/native/windows/README.md)、[`docs/process-capture.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/process-capture.md)、[`docs/mcp-contracts.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/docs/mcp-contracts.md)。
- License：[`LICENSE`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/LICENSE)、[`THIRD_PARTY_NOTICES.md`](https://github.com/morluto/rea/blob/bcfcd8b6e2ee0c44c7ac656688db5ceb61a847d5/THIRD_PARTY_NOTICES.md)。
- 分发版本：[`rea-agents` on npm](https://www.npmjs.com/package/rea-agents)。

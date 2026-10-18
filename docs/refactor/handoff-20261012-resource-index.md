# H04–H06 handoff：旧资源链路参考与暂停点

交接日期：2026-10-12，UTC+8。用户要求“参考完之后留下 handoff，然后停止，我们晚些时候再继续处理”。本文件写完后停止；不启动下一轮服务或客户端，不继续实现、提交或推送。

## 1. 目标与工作区

- 工作仓库：`D:\ag-local`，main，HEAD `be2d9a45efe411761a0da1bdb90788c969b89fb9`。H04–H06 大量文件仍为未提交改动，必须保留。此前P0提交推送批准不自动覆盖新增工作。
- 原项目：`D:\Alpha-Persei-Cluster`，HEAD `83c03f1d75004ecb9f0ac1484676f6b5181dfa4e`。此次只读，最终 git status为空。
- 安装版参考：`E:\Program Files\AetherGazer_Server`，此次只读，没有运行其服务、下载、证书或端口清理工具。
- 固定组合：PC / 5.3.1 / app307 / resource321。原客户端 `D:\AetherGazerStarter\AetherGazer`；隔离副本 `D:\ag-local-lab\clients\5.3.1-307-321`。
- 最新真实启动已经结束SDK初始化，停在必需资源索引下载；完整SDK登录、本地10039/10043接受和大厅仍未通过。冻结UI，继续隔离Python服务路线。

## 2. 最新真实证据

StartupObserve run：`D:\ag-local-lab\logs\5.3.1-307-321\4a1f56a5-39c5-4ce6-abb0-e6a3482d6e28`。

[脱敏观察04](validation/h04-h06/client-observation-04.json)，SHA-256 `fecc687cfe968956ed2f1c79766d062c9d932b0a84f112d369c7dfea089ff2eb`。Player.log：93,117字节，2,525条物理LF行，SHA-256 `fe7fdb56e4956fd8456ad68f8e92fdc520d7b4bdfa15a3ebad20f4de9931b44a`。

1. LF1079版本正文与准入制品hash一致；LF1085原生回调info1/info2解码后等于两项数据；LF1104明确结束SDK初始化。这证明版本契约接受，不证明本地登录。
2. LF1472请求 `voice_package_list_307_321.bytes`，LF1494 curl56/CONNECT400。用户看到40026“下载语音包信息失败”，点击原生取消按钮。
3. 日志退出VoicePackagePrepareNode并进入HotfixDiffNode。LF1947请求 `assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes`，LF1981再报CONNECT400，显示40022“下载版本信息失败”。这是资源索引请求，不能归为此前SDK回调错误。
4. 用户退出客户端。无客户端退出码，不能声明客户端退出0。

服务instance `499f9d51-59e6-414a-814d-2cef3cfc10c8`，manifest SHA-256 `909713d0725c032852d6e0eb535be06b32001d9279b579746f0929c2206fa1c8`。root重复私有status核验后shutdown，服务退出0、stderr0、exclusive bind确认监听关闭。通用服务400事件不能分别指认CDN主机，定位依赖客户端日志。

## 3. 原项目参考结果

直接阅读原项目及安装版的cdn_proxy、server_net、res_version_manager、fetch_manifests、main、gen_cert六个模块。两份源码部分字节不同，六个模块逐一Python AST比较均相等，server_net字节也相同。完整来源hash、配置资源目录和限定目录查找结果留在私有 `D:\ag-local\qa\h05\legacy-resource-reference-20261012.json`。

| 旧源码（原项目一基行号） | 核实行为 | 本轮借鉴 |
| --- | --- | --- |
| `v5_server/server_net.py:1036` | 根据resources路径、下载主机及指定扩展名，把资源请求交给cdn_proxy | 必须有资源入口，不能只有SDK响应 |
| `v5_server/server_net.py:1519`、`:1586` | 按平台/版本生成两项data，noInstall包含downloadUrl、assethash及extraData | 版本、资源根和真实索引保持一致 |
| `v5_server/cdn_proxy.py:256` | 查找static_resources/平台 → 通用根目录 → 平台缓存；.ys禁止跨平台根目录命中 | PC隔离、本地优先、明确来源 |
| `v5_server/cdn_proxy.py:283` | 按原字节流式读取，200/206及Content-Length、Accept-Ranges、Content-Range | 完整下载与续传 |
| `v5_server/cdn_proxy.py:529` | 本地命中下发；开启抓包/自动缓存时未命中转官方，否则404 | 缺失不能伪造成功 |
| `v5_server/cdn_proxy.py:334` | 直连上游、SNI、Range透传、临时.part落盘 | 若以后批准下载，保留来源与完整性证据 |
| `v5_server/main.py:381` | 默认下载清单；no-capture-cdn跳过下载，仅同步已有材料 | 区分离线与联网材料 |
| `v5_server/server_net.py:1653`、`:1687`；`gen_cert.py:261` | 直接HTTPS、HTTP80，证书SAN覆盖CDN等多个域名 | 说明旧服务具有资源入口；不等于当前有限CONNECT探针覆盖CDN |

链路是：版本响应选平台/版本 → 客户端请求语音目录及assethash → 路由选平台 → 本地文件优先 → 缺失时按配置官方下载缓存 → 客户端继续差异/内容校验。没有发现该路由通过伪造“校验完成”替代文件。

当前探针仅接受两个已批准SDK域名CONNECT，资源仍指向两个CDN域名，尚无资源处理入口；这与日志中的CONNECT400吻合。用户提供的“原项目能正常通过校验”作为正常行为参考保留，本轮没有运行旧工程或重复其真实客户端验收。

### 3.1 旧材料不能直接替换321

旧版本表内置229/311，fetch_manifests主要列227/229，旧PC静态目录另有311清单。`voice_package_list_307_311.bytes`真实结构为infos数组，含ja/zh的30700311版本和大小；不能改名321或生成空数组冒充。旧自动检测不支持的版本会回落默认版本；新阶段必须继续拒绝这种回退。

原项目storage.cdn_cache_dir为 `./cdn_cache`，安装版为 `E:/AlphaPersei_CDN_Cache`。只读检查两份源码各自static_resources、static_resources/pc、cdn_cache/pc、D:\PC_DATA以及配置目录：未找到顶层 `*321*.bytes`；D:\PC_DATA和E:\AlphaPersei_CDN_Cache\pc不存在。这覆盖旧实现按basename查找的候选目录，不代表全机扫描或测试用户私有profile已读。

### 3.2 不按原样迁入的部分

- 默认外网兜底、DoH、广域名证书、0.0.0.0监听、端口清理、未知接口通用成功不属于本轮有限试验。
- 旧本地Range对suffix及非法区间处理不严格，新的单区间处理需要独立回归。
- 旧上游缓存将以 `bytes=0-` 开头的Range判断为完整缓存，`bytes=0-99`也可能命中；响应Content-Length如果只是100字节，其后长度判断无法证明整文件完整。恢复缓存时需校验Content-Range总长和实际区间。此项为静态源码推断，没有本轮运行复现。

## 4. 当前可信索引与缺口

原目录与副本已有同名321索引，AssetHash_Info同hash。新增核验MD5恰好等于文件名后缀：

- 文件 `AetherGazer_Data/StreamingAssets/Windows/assethash_307_321_a66c600ea8c72f003e03969fdd352250.bytes`。
- 7,341,633字节；SHA-256 `35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda`。
- MD5 `a66c600ea8c72f003e03969fdd352250`。

下一轮可下发该已存在文件。语音目录仍无可靠321来源；未知资源明确404，沿用实际出现的原生语音取消流程。76个缺失hash、共991,553,023字节，必要性仍unknown，不能自动下载、占位或替换旧资源。

## 5. 暂停前已写入的资源试验

这些代码保留供恢复审查，不视为完成交付。

| 文件 | 状态 | 当前SHA-256 |
| --- | --- | --- |
| `v5_server/business/h05_tls_resources_probe.py` | 新tls-resources入口；固定GET/单Range，复用两个SDK身份；待边界回归 | `33a9c21afa3be953d3f954799e9234111169e21c7f247b22c586fade47f36a75` |
| `tools/lab/run_sdk_resources_probe.py` | 实际准入、两套TLS及资源自检、受控关闭 | `a8c0cb175249392a878d7a1906699f5d5485c0ea406fe248947423921946b2ce` |
| `tools/lab/build_sdk_resource_response.py` | 仅改data[0].downloadUrl，回填后全对象语义相等 | `7b8178947c07dd7d30c7f9fa0170a6d186127b50ac5d3d73dee56415af306d36` |
| `tools/lab/start-client-resources-observation.ps1` | 新ResourcesObserve，绑定第四次证据；未跑新启动器回归 | `680741f3bc7ebdcdb8202232b83c57ae51804fbf3fb31cc78da83f9f65ea8573` |
| `tools/validation/test_client_resources_observation.ps1` | 新启动器只读检查，尚未执行 | `ce89e32181223fcf9eb5aa3771005a83b7d77356ec0c710ee8ef10335562c124` |

原官方响应1054字节，SHA-256 `4cd711f941f06c7b4a8c4796625e3e56b16e759939edc6a70493fcbf7d82164b`。新响应1004字节，SHA-256 `39854c9575744de564785f4602ebb447b47934b97a7e621fabd0c27c80b45516`，仅资源根改为 `http://127.0.0.1:18183/pc/resources/`；私有输出 `qa/h05/tls-startup-20261012-c/resource-stage/update-response.json`。客户端是否采用HTTP loopback是下一轮待验证事实。

### 5.1 实际制品进程自检已通过

私有目录 `qa/h05/tls-startup-20261012-c/resources-a`；controller-report.json SHA-256 `78e9e5e3197654768bf9025700b3d0aa86bcf8fa9f14cf68507ccb78246b98d6`。

- instance `a1cb4332-5ffc-4931-9bdc-2e526664823f`，manifest SHA-256 `0744344bbe2cdc403716dd122cad079f7b0a414542d2e4b8c1993143b9ed8a1f`。
- 准入/健康、两主机TLS及精确SDK响应、完整索引哈希和区间重组哈希、未知语音目录404均通过。
- 私有身份验证和shutdown通过，服务退出0、stderr0、exclusive bind确认关闭，无强杀。
- synthetic_self_test=true，client_started=false，sdk_passed=false，hall_passed=false；不能作为游戏客户端接受证据。

旧100项网络/实验工具报告和旧启动器30项报告各自绑定旧源码，不覆盖新增资源入口/启动器。尚未新增资源边界测试文件、执行新启动器检查或真实ResourcesObserve。实际自检已结束，不需要为了暂停再次启动。

## 6. 暂停时运行状态及既有授权

- StartupObserve与resources-a服务都已受控关闭，工具session35571已退出0。再次只读查询18183无Listen记录；没有本轮活跃服务或客户端计划。
- `D:\ag-local-lab\data\5.3.1-307-321\sdk-resources-probe.json`不存在。旧阶段计划及resources-a已关闭instance不能用于下一次真实启动。
- 子代理resource_service和startup_launcher已interrupted，voice_inventory已completed，无仍运行的子代理；不自动继续。
- 独立AGLocalLab用户、四类实验目录权限、三个副本EXE非loopback阻断规则已获批准并应用。密码仅由用户本机输入。
- 已获批准并仅在测试用户CurrentUser/Root导入两张30天叶证书：base指纹 `B3D4A7023FDF454E7261EE4420EF96CB69597D9C`；open指纹 `ECF960484B1E2AC14EA7F9E246C3CCB0BC0A87F6`。实际SID/DER/归属/helper退出0已核验，AnnaC和LocalMachine同指纹为0。open有效至2026-11-10 18:31:40 UTC。
- 暂停没有撤销已批准账户、证书或规则。撤销见 [用户隔离](h04-client-profile-isolation.md)、[base信任](h05-https-trust-experiment.md)、[SDK启动试验](h05-sdk-startup-experiment.md)。本地HTTP资源方案无需新增系统变更；若换CDN信任、系统路由或官方补证，遵守计划§9。
- 正式官方采样仍仅留 `C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\5cf90d58-a9ff-4672-a51c-1394f9dbbbf4`，不把身份/设备/令牌复制到实验。原pcap也留本地。
- 私有证书、运行时、控制器原始材料和临时分析/生成脚本在被ignore的qa目录；不能直接提交这些材料。

## 7. 恢复后的顺序

1. 先读本文件、[H04–H06进展](h04-h06-progress.md)、[资源试验](h05-resource-index-experiment.md)、观察04。核对工作区、实际输入与上述源码hash；cwd可能仍是原项目，命令明确workdir D:\ag-local。
2. root审查新入口准入、Host/header/absolute-form、Range、写入超时/取消/清理、事件，以及响应转换器和启动器。沿用真实字节、本地优先，不扩展外网/旧版本兜底。
3. 补有价值的边界回归：完整GET，origin/absolute-form，suffix/open/end-clipped Range，非法/multi-range/越界416，未知404，Host/凭据/query/正文拒绝，写入失败/取消有界关闭，输入改变监听前拒绝。新启动器在PowerShell5.1/7验证，不能拿旧报告覆盖。
4. 保存绑定新源码的测试报告；只有代码改动或未解决失败才重复实际制品自检，保留resources-a。
5. 验证后开新的短时live控制器，必须真实TTY保持stdin。普通exec关闭stdin会触发服务退出。私有 `qa/h05/tls-startup-20261012-c/resources_runner.py` 的live-a输出resources-live-a；目录已存在则换新运行名，同步辅助计划生成脚本，不覆盖历史。
6. READY/私有status/模块及制品hash核验后，生成新20字段计划。私有build_resources_plan.py目前指向尚未创建的resources-live-a，先审查再执行，禁止占位计划。实际测试token双证书Verify、profile、关键输入和网络guard继续检查。
7. 再给用户新ResourcesObserve步骤，由用户输入AGLocalLab凭据。观察语音取消后索引是否收到/解析、差异流程和下一份实际缺失文件；当前尚不提供可直接运行的命令。
8. 依据真实失败补下一个必要处理器/数据。无法从资料确定行为/范围/验收取舍时及时grilling；有外部材料或系统变更需求按既有边界明确审批。
9. 最小SDK/本地身份链打通后进入H06：先本地10039接受→客户端10042，再本地10043接受→客户端10200。离线238帧、READY、发包成功均不能代替真实接受；大厅仍为后续门槛。

固定Python：`D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe`，3.14.6 x64 GIL，SHA-256 `199ce15a9f0d4f9522edba59338e4879d28cf61f88e377b8164bcb716275ed22`。工具/测试用-I -B，业务由校验bootstrap以-I -S -B启动。Windows脚本继续ASCII及5.1兼容，勿用不可信PID或进程名停服。

子代理继续经济优先：ccs-p1a753e/gpt-6-luna，简单high，复杂/高精度max；紧迫的明确执行任务才用ccs-deepseek/deepseek-flash high/max。root先掌握事实及规格，避免重复派发未明确问题。

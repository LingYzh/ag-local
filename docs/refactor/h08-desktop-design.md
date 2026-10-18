# H08 桌面服务操作界面与接入规格

2026-10-19 实现更新：组件来源已按用户要求改为 `@lingyzh/ui@0.6.4`，保留本规格的法式配色和服务操作边界。左侧使用专用列表，左右区域独立滚动；库文档与 demo 直接复用。[最新验收](h08-lingyzh-ui-migration.md)。以下涉及 Vuetify 的旧实现描述不再是当前依赖要求。

日期：2026-10-18。范围：当前 5.3.1 / 307 / 321 的隔离 Python 本地服务、必要重登验收及现有桌面壳接入。

## 视觉与信息结构

用户在本轮明确将应用命名为 **Masurca Regulus**，并要求尝试法式风格；Vuetify降为控件与布局规范，不再强制沿用MD3外观。此指令覆盖2026-10-11视觉验收中“不得覆盖原生外观”的历史限制。

本轮采用偏法式编辑设计的现代工具界面：暖纸色、深墨色、酒红主操作，少量衬线标题、细线分隔与清晰留白；中文正文保持无衬线可读性。浅色和深色共用项目自己的语义tokens，不增加第三方UI依赖。先完成真实组件预览、宽窄屏和交互检查并由主代理记录视觉验收，再实现业务连接。

- 服务总览：当前实例的真实状态、主要启停操作、启动阶段、运行时长和客户端启动步骤。
- 运行记录：本次监督器生命周期及可定位错误，普通界面不显示账号令牌、原始协议正文或完整诊断日志。
- 环境与存档：目标版本、服务监听、存档 revision／交易条数／最近写入及展开后的运行绑定摘要。未知值显示空态，不能使用演示数字。
- 材料检查：继续提供原有只读客户端识别与制品检查，诊断进程与游戏业务进程的身份、状态明确分开。

主操作不提供 GM、商城、角色编辑、存档重置或额外主题系统。停止服务是日常操作，不新增无依据的批准流程。客户端仍通过既有隔离启动器运行；界面提供明确步骤与固定命令，不收集实验 Windows 密码。

组件预览只使用标明来源的合成元数据；真实操作页只呈现主进程允许的元数据。服务可接收客户端与大厅验收完成分别记录，不能将 READY、健康检查或 UI 可用改写为 `hall_passed`。

## 真实服务连接

复用已经验收的 `run_local_service.py`、私有启动 profile、运行制品校验、phase bootstrap、客户端绑定 CAS、存档保全与正常关闭流程。新增独立机器控制模式，默认手动终端入口的行为继续保留。

Electron 主进程直接拥有 Python controller 的私有 stdin／stdout 管道。控制协议限定版本、监督器 UUID、请求 UUID和 `status`／`shutdown` 两种命令。stdout 的机器模式只传递可校验 JSON 行，进度事件使用固定枚举，不混入人类终端文本或嵌套 phase 协议。

主进程先核对外置本机配置、启动 profile、解释器及入口摘要。Python 仍在监听前完成全部声明模块、运行时、制品和环境的校验；READY 仅在 phase 身份、HTTP 健康、绑定安装及实际客户端 Preview 均通过后发出。主进程收到 READY 后，再独立请求一次 status。

桌面和命令行共用现有独占锁及端口检查。桌面只能停止自己创建且经过重复身份核验的 controller，不能通过 PID、进程名或端口猜测归属，也不能接管其他终端启动的服务。

停服需要主动身份核对、shutdown、stopped、controller 正常退出和监听释放。关闭超时及协议失败保留 FAILED，迟到的正常退出只能释放进程所有权，不能清掉原故障。应用退出期间排队完成受控关闭；没有正常关闭证据时不强杀子进程。

### 桌面私有协议 v1

机器入口参数为 `--profile <absolute-json> --desktop-control <owner-uuid>`。owner UUID由主进程逐次生成，与controller创建的真实phase实例UUID分开。单行最大16KiB；严格拒绝重复JSON键、未知字段、错误版本、错误owner、无效或重复请求UUID。

- 请求：`{version:1, ownerId, requestId, command}`，command仅为status或shutdown。
- 进度：`{kind:'progress', version:1, ownerId, stage, at}`；stage限定checking、preparing、starting、binding、stopping。
- READY：`{kind:'ready', version:1, ownerId, snapshot}`。
- 响应：`{kind:'response', version:1, ownerId, requestId, result:{ok:true,value:snapshot}}`。
- 失败：`{kind:'failure', version:1, ownerId, code}`。code为固定公开错误标识；不包含原异常文本或私有输入值。
- 正常终止事件：`{kind:'stopped', version:1, ownerId, snapshot, reason}`；reason限command、ttl、eof。它在底层退出及报告完成后发送；显式shutdown随后再发送对应请求的STOPPED响应，到期／父通道EOF则没有响应请求。

snapshot只包含state（READY或STOPPED）、scope（local-game）、serviceReady、businessReady（恒false）、hallPassed（恒false）、instanceId、manifestSha256、profileSha256、startedAt、expiresAt、outputDirectory、listeners、save。listeners三项为capability、address、port、ready，capability限sdk／gateway／authentication且address恒127.0.0.1。save为verified、revision、transactionCount、updatedAt，不传游戏正文。

READY／status的snapshot必须保持相同实例与manifest／profile摘要；shutdown响应只有在底层phase已经正常退出并释放监听、报告写入成功后才发送STOPPED。父通道EOF要求controller受控关闭；启动中收到EOF时，在下个安全边界停止，不继续开放监听。超过运行时限同样受控关闭，主进程应将有正常关闭证据的到期解释为停止，而非崩溃。

本机外置配置只保存version、profilePath、profileSha256、entryPoint。配置由主进程选择，renderer不能传入路径或命令。它不包含账号、SDK令牌、证书私钥或存档正文，也不随ASAR打入私有制品。

## 验证顺序

1. 组件预览：浅色、深色、1280／960／390 宽度；停止、启动中、运行中、停止中、失败和外部占用状态；导航、主题、帮助弹窗、键盘、按钮锁及空态。
2. 协议与监督器：伪造身份、请求关联、非法／超长行、EOF、超时、stderr、重复操作、关闭超时后迟到退出、所有权未释放时禁止重启；默认手动模式回归。
3. 实际桌面：真实 Electron sandbox 与窄 IPC、真实受控服务启停、主进程与 controller 身份一致、客户端绑定更新、已有存档字节保持，以及日志目录操作。
4. 原生复核：通过桌面开服并进入大厅，核对账号进度／外观／奖励；正常退出，完整停服后再次开服并重登，确认持久化及至少60秒稳定观察。需要实验账户密码时由用户在本机输入。

当前关系网剧情及未恢复的角色扩展另列能力限制，不作为最小大厅重登流程的新增前置。原生结果到位前，H08／G1不提前记作完成。

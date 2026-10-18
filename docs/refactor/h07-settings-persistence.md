# H07 必要设置持久化

## 最新扩展：存档 v4，剧情与解锁进度单独保存

第三批新增12002普通剧情完成、14104普通档案阅读、73020首次信赖及73016关系网组；具体范围见[进度扩展](h07-progression-extension-batch.md)。v4在v3字段之外增加`story_completions / trust_unlocks / relation_unlocks`，配置v4再绑定`progression_catalog_sha256`。故事完成和阅读共用账本，首次合法心情仅保存一次，关系组记录按当前门槛和有效信赖层级校验；不授予奖励。初始化恢复剧情/档案/图鉴及信赖/关系组，已有插画领取状态不覆盖。

实际存档由v3/revision33变为v4/revision33，全部旧设置保持，三项新增覆盖为空。恢复验证首次选择错配置而提前触发构造迁移，失败记录及root独立逐字段审计均保留，不把该次误操作记作只读成功。[事件记录](validation/h07/progression-store-restart-incident-01.json)。修正后的两进程恢复见[恢复02](validation/h07/progression-store-restart-02.json)，最终来源与验收绑定见[准备19](validation/h07/preparation-19.json)。文件原子替换后继承受保护的私有父目录，仍仅原用户、SYSTEM和管理员可访问；不声称文件自身的继承标志没有改变。

新接口仍待集中原生试跑，必要修改在完整服务重启后恢复仍待验收。当前没有等待测试的实例；新的38字段启动契约已准备，待用户准备好后核验健康并安装新实例绑定。以下v3及v2内容均为历史阶段。

## 历史扩展：存档 v3

新增普通邮件列表/详情、收藏列表/详情、收藏/取消及角色关注/取消，共7个RPC，见[第二批接口](h07-navigation-extension-batch.md)。存档v3在v2全部字段之外增加`favorite_overrides / mail_reads / mail_collection`。关注覆盖按角色布尔值保存，读信只改变已读，收藏记录独立保存状态与收藏时间；取消为false/date0，重复收藏不刷新时间。三封原始邮件已读且附件已领，不再次授予物品。

当前运行配置为`h07-settings-store-config-v3.json`：精确保留v2的来源绑定及archive policy，并加入`navigation_catalog_sha256`。服务开放监听前先校验新增不可变catalog的schema/session/seed绑定，再加载和校验存档。新模块及制品角色各21，认证处理器24，SDK处理器21。客户端子进程仍只读取DATA的只读副本。

实际实验存档已在服务关闭时从v2原子迁移v3，revision17和所有旧字段逐项保留，新增覆盖为空；v2原件私有备份保留。[迁移01](validation/h07/navigation-store-migration-01.json)和[权限02](validation/h07/navigation-config-acl-02.json)可复核。最终回归21为505项、502通过/3权限跳过，双PowerShell各455项。受控selftest-r及另一独立进程恢复通过，见[准备18](validation/h07/preparation-18.json)和[恢复02](validation/h07/navigation-store-restart-02.json)。

[观察13](validation/h07/native-observation-13.json)已由用户确认主界面角色设置与心链红点恢复，BGM及32044本次没有原生请求，完整服务重启后的修改恢复仍待验证。按用户要求不提前启动或保持等待测试的实例，旧live-q已正常关闭；待用户准备好再更新实际启动绑定并给一次集中试跑步骤。以下v2与旧实例段落保留为历史记录，不应再据此启动。

## 范围与行为

本轮保存自有账号快照已经拥有的角色皮肤、看板角色、大厅背景和 BGM，以及有证据支持的心链文本已读状态。原始 seed、content config、LoginPlan 保持不可变；个人设置写入独立的本机存档，不提交仓库。不会引入旧项目作者的账号数据、正式 SDK 凭据或完整 GM 数据库。

用户已选择沿用当前客户端行为：14034 成功切换展示皮肤时，战斗皮肤一起保存。新导航样本还证实 14046 是独立作战换装请求：它只修改 `battle_using_skin`。因此存档分别保存 `skins` 和 `battle_skins`；14034 同时更新二者，14046 只更新后者，下一轮 14009 分别恢复。32016 保存单个已拥有的看板角色，在 32009 的 `poster_girl` 中恢复。特殊场景仍由 32108 单独保存，不能把它和战斗皮肤混成一个字段。

14102/14103 保存心链文本已读标记，仅支持旧 seed 已读槽位和本次官方成功响应证明的新增槽位。用户明确选择把其余解锁判定、信赖、赠礼、领奖留到后续。32044/32045 仅确认已拥有角色的语音检查，不改变角色、资源或信赖状态。具体批量取证见[官方导航采样](h07-official-navigation-batch.md)。

32108 保存大厅背景，在下一轮 32009 的 `poster_background_id` 中恢复。12026 保存 BGM，在下一轮 12029 的 `id` 中恢复。32132 仍作为通知处理，不把它解释为新的存档写入请求。当前 Lua 的 IllustratedAction 绑定 12029 并调用 SetBgm；HeroAction 的 OnSelectSkin 同时调用 SelectSkin 和 SetBattleSkin。

## 运行绑定与事务

不可变制品角色 `settings_store_config` 的 SHA-256 与模块 `h07_settings_store` 在启动前绑定检查。上一轮配置 v2 精确包含版本、绝对存档路径、session / seed / content 的三个摘要及 `archive_text_policy`；当前v3再绑定navigation catalog。policy 绑定新抓包、私有解码和旧 seed 的摘要，以及逐档案授权的文本槽位。新抓包摘要与旧 content 的采样摘要可以不同；离线生成器先核对目标账号数据的一致性和目标档案初态，运行入口则检查 policy 形状、精确 seed 绑定和档案归属。监听前不需要重新读取原始 908 MB 抓包。mutable JSON 本身不冒充不可变制品；业务入口在开放监听前加载并校验其版本、来源绑定、所有权和字段范围，失败拒绝启动。

存档 v2 字段为 `format_version / binding / revision / skins / battle_skins / poster / scene / bgm / archive_text_reads`。已有合法 v1 在持有独占锁时原子迁移：保留来源绑定、revision、皮肤、背景和 BGM；旧皮肤选择复制到战斗皮肤，新增看板覆盖为空、阅读覆盖为空。原目录历史名称 `h07-settings-v1` 保留，文件内容版本更新；不清空存档，也不提升目录权限。迁移前原件另存私有备份。重复阅读相同槽位不增加 revision 或写文件。

存档使用进程锁和线程锁、限长严格 JSON、版本化字段、独占临时文件、fsync 和原子替换。更新成功落盘后才发成功响应；写入失败不能推进成功回复的序号。单个服务共享该存档，新连接读取覆盖后的设置。其他进程竞争写入、来源不匹配、畸形内容、非拥有的设置或重解析路径均拒绝。检测到外部改写时不覆盖陌生版本。

实际存档位于本地实验 saves 下的专用目录，目录继承已关闭，仅当前服务用户、SYSTEM 和管理员具有访问权。该变更只作用于新增目录。客户端无需访问存档文件。合成试跑为每次运行创建不同的配置与存档目录，避免写入真实实验设置，或把上一轮合成修改误当成初始快照。

启动器在服务账户的父进程检查目录存在、规范路径及重解析点。测试用户的子进程只校验同一不可变配置的摘要、结构、路径字符串和来源绑定，并在启动前核对服务健康；它不访问设置目录。初版同时存在私有母本读取及目录探测两个跨身份访问问题；[启动失败01](validation/h07/launcher-failure-01.json)发生在客户端启动之前。修复保留原存档 ACL，将实际目录检查限定到父进程；服务入口的监听前存档验证仍执行。

诊断更正：第二次[启动失败02](validation/h07/launcher-failure-02.json)揭示共享检查在目录探测之前还无条件读取私有 QA 配置母本。该母本 ACL 同样不允许测试用户访问。第一次只修复了潜在的目录访问问题，遗漏了更早的母本读取，合成测试也误允许该读取。因此不能把第一次报错准确归因为存档目录；原回执保留，本段及失败02更正其结论。现在共享检查只读取实验 data 副本，摘要与来源必须匹配；母本摘要仍由父进程专用的 Assert-TaskMixPrivateMaster 校验。新增完整共享预检测试拒绝私有 QA 根目录的所有文件读取，覆盖这次遗漏。

[权限修复验收02](validation/h07/launcher-permission-fix-02.json)已完成：双PS各409项通过。完整 child 静态预检在读取/哈希/路径检查的私有 QA 根目录拒绝钩子下通过；AST 进一步检查共享 settings validator 的唯一读取源为实验 data 副本，母本 hash reader 只在 parent 专用检查中。双PS实际Preview通过。它仍是本地合成权限回归，原生测试用户启动是否通过须下一次运行确认。

[权限修复验收01](validation/h07/launcher-permission-fix-01.json)记录双PowerShell各408项通过，包含私有目录拒绝、父进程检查、两个子进程检查点、配置摘要及来源校验回归；实际Preview均通过。Python实现及运行模块未变，沿用回归17与selftest-o，不将合成权限检查冒充测试用户原生启动成功。

## 本轮本地验收

[回归19](validation/h07/python-regression-19.json)完整483项，480通过、3项符号链接权限跳过，运行前后来源摘要一致；回归18曾因Windows连接拒绝后的套接字abort未被测试助手兼容而失败，原失败报告保留。兼容后仍严格比较完整拒绝响应，不把没有响应当成功。双PowerShell各426项通过，保留整个私有QA根目录拒绝访问的child预检回归。

真实受控selftest-p使用独立存档，196条初始化、783条任务和四个新RPC连续调用、后续心跳、正常关闭通过。另一个隔离Python进程重新构造完整账号计划，从该自测存档恢复展示皮肤、战斗皮肤、看板、场景、BGM及档案阅读，确认重开不写存档、seed不变。[跨进程恢复](validation/h07/navigation-store-restart-01.json)。该结果验证本地服务与数据恢复，尚不替代真实客户端修改后重登及重启服务的观察。

[准备17](validation/h07/preparation-17.json)绑定35项实际监听前拒绝，全部无READY、三个端口未开放；误标为unowned-scene的畸形v2用例原报告保留，最终汇总改为额外字段畸形，并补一个真实未拥有scene的负例。新live-q已实际迁移原存档，来源绑定、revision和旧值保持；[启动绑定17](validation/h07/live-preparation-17.json)与[预检17](validation/h07/preflight-17.json)完成。原生复测以[交接](handoff-20261017-h07-initialization.md)中的有效实例和步骤为准。新DATA配置只读、私有存档权限保持，见[权限核验](validation/h07/navigation-config-acl-01.json)。

## 上轮验收记录

- [原生观察11](validation/h07/native-observation-11.json)：服务重启后未修改的账号快照能进入大厅，等级、角色和外观一致；这不等于设置写回通过。
- 本轮角色信息失败的直接原因是拒绝 14042。新增 14043 成功响应仅接受已拥有角色及合法序号；不会授予好感度、物品或进度。
- [Python 回归17](validation/h07/python-regression-17.json)：466 项，463 通过，3 项因 Windows 符号链接权限跳过；源码摘要未变化。覆盖设置写入失败、重新连接、重新构造业务计划，以及独立 writer / reader 进程恢复与退出释放锁。
- 双 PowerShell 启动契约检查各 399 项通过。实际受控 selftest-o 已通过 196 条初始化、14042/14043、设置请求及正常关闭；独立存档不影响用户实验数据。

下一轮原生验收须查看角色信息页，修改一个已拥有皮肤、背景或 BGM 后关闭重开，再由服务受控重启验证设置仍保留。未取得该证据前，H07 全部要求和 G0/G1 不标记完成。

## 保留问题

观察11中，14042 被拒绝后客户端发起网关重连，新的游戏认证仍携带旧的确认序号 204，被首帧校验拒绝。本轮修复触发错误的 14042，但不未经会话关联证据放宽 10042。该异常恢复路径仍需独立核实。统计请求的 HTTP 400 与网关关闭时的 I/O 错误也不在没有证据时归零。

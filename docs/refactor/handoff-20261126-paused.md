# 11 月 26 日暂停交接

最新暂停点见[11 月 27 日网络回归交接](handoff-20261127-paused.md)。

## 最新接线进度

当前主工作区为 423 个认证请求、409 个打包模块、SQLite 业务状态 schema 27。困难一至十一章的 66 关已在打包版走完。委培、食堂三项业务、战棋多队编成、五图封印和四个区域事件已经合入，详见[业务进度](business-progress.md)。下列「晚间暂停点」和「恢复顺序」记录此前的状态。

- **存档兼容**。正式档 r677 的隔离副本验证了委培任务与日奖资格、重发防重。旧 schema 26 的 V13 存档在新服务连续冷开两次。新档专项 17 项通过。[旧档](../../qa/resume-20261126/business-integration/legacy-rpc.log) · [新档](../../qa/resume-20261126/business-integration/fresh.log)
- **战棋**。五张封印地图收齐 25 箱。4040501 新入图使用西侧起点 (3,5)，旧进行中地图保留原位置。4040401 和 4040408 的四个区域事件验证了单次触发、中断移动、重复请求与冷重开。区域专项使用邻接起点和隔离的解锁条件，整图自然路线仍需独立验收。[五图路线](../../qa/resume-20261126/business-integration/five-chapter-rpc.log) · [区域专项](../../qa/resume-20261126/business-integration/landed-area.log)
- **食堂**。58116 设施升级、58108 经营切换、58120 手动结算已验证扣费、收入和食材、熟练度、故障回滚与重试。周常事件和角色疲劳按业务原有归属更新。[专项](../../qa/resume-20261126/business-integration/landed-canteen.log) · [设施扣款与等级](../../qa/resume-20261126/business-integration/joint-sqlite-rpc-results.json)

## 早前的晚间暂停点

当前 `D:/ag-local` 工作区有 417 个认证请求、405 个打包模块，SQLite schema 26。验收使用隔离副本和模拟战报。r677 副本在打包版 CLI 两次正常开停后均保留 194 条凭证。正式档切换仍待隔离版实机验收。[CLI 启停记录](../../qa/resume-20261126/mainline/main-cli.log)

- 战棋 4040303 已走完三个画中入口，五个宝箱逐个核对到账、重领和冷恢复。11-18 的击倒次数判星已接入，新档一路跑到 11-19，成功领取原先卡住的 49 星宝箱。[战棋全图](../../qa/resume-20261126/warchess-countdown/full-claims.log) · [第十一章](../../qa/resume-20261126/mainline/ch11-route/chapter-eleven-sqlite-fresh-skip-tutorial-to-11-19.json)
- 普通第 12–18、20–22 章已接入 304 关（223 场战斗、81 个剧情关），隔离 SQLite 路线验证了 22 个章节分段的三档宝箱、重复请求和冷重开。第 19 章沿既有关卡入口走过 98 关，地图机关仍应按各自验收范围统计。第 22 章有分支依赖，22-12 需要先过 22-27。主线专项 123 项通过。先前 3,490 项通过、3 项跳过的冻结回归早于本批改动。[第 12–18 章](../../qa/resume-20261126/mainline/route-12-18.log) · [第 19–22 章](../../qa/resume-20261126/mainline/route-19-22.log) · [主线专项](../../qa/resume-20261126/mainline/main-tests.log)

### 恢复顺序

1. 打包版三项复跑均已通过（223 场战斗的队伍数据、12–18 章路线、19–22 章路线），最终副本 `play-a322183367`。[打包版路线日志](../../qa/resume-20261126/mainline/packaged-gameplay.log) 下次重打包时带上最后的空槽输入类型检查和命中次数边界测试。困难第 1–11 章共 66 关，已提取规则和候选目录 `qa/resume-20261126/mainline/hard`。先核实多章节前置、首通发奖和三档宝箱，再做真实 RPC、SQLite 冷恢复与防重验证。普通路线的另外两个隔离检查点为 `play-e91ce02bb6` 和 `play-91f0c0439f`。
2. 食堂设施 58116 的 `isolated-source` 已通过 SQLite 五步验收和 72 项测试，包括 r677 旧绑定。最新迁移修正尚未重建进 `integration.patch`。手动经营 58108/58120 独立候选通过七项 RPC/SQLite 测试。以 `qa/resume-20261126/canteen-manual/scratch-integrated` 为联合候选起点，解决食堂业务、RPC 注册和打包脚本冲突，补齐认证入口及收据模块，在 405 模块基线上重验三条请求和旧绑定。[设施验收](../../qa/resume-20261125/canteen-facility/sqlite-rpc-results.json) · [手动经营清单](../../qa/resume-20261126/canteen-manual/candidate-manifest.json)
3. 委培 64078/64084 的候选保存在 `qa/resume-20261126/cultivate-419`。前版十项测试及长流程通过。最新调整需验证跨期同一逻辑日防重、第二期正常攒满 100 活跃后领奖及冷开，再重建补丁并核对 schema 26→27 迁移。
4. 合并候选后重新冻结当前代码做全量回归。再继续战棋剩余机关与下列原生入口缺口。业务联通后再进行全业务性能审查；正式档切换前由玩家复测最新版隔离包。

## 本日较早的交接记录

主线位于 D:/ag-local 当前工作区，417 个认证请求、404 个模块、SQLite 检查点 schema 26。继续时从工作区读取，Git HEAD 340821d 早于这些接线。正式档未切换，隔离包最后一次 CLI 状态为正常停服，本轮没有启动游戏客户端。

## 本轮验收

- 已合入游园街 58192、宿舍音游 58154、皮肤和誓约限量奖池 68152/68186。打包版核对了四档领奖、故障后重试、同请求重发、余额和掉落、在线周切换和冷恢复。413 包写入的旧档迁到 417 包后，两次冷登录的 197 条凭证标识和 340 项资产余额一致。[迁移](../../qa/resume-20261126/solo-integration/migration.log) · [奖池](../../qa/resume-20261125/limited-draw/packaged-rpc-result.json) · [游园街](../../qa/resume-20261126/solo-integration/package-tiers.log)
- 48 项业务专项和 104 项绑定、启动与部署测试通过。主线隔离包两轮 CLI 开停均保留 r677 和原有 194 条凭证。[业务](../../qa/resume-20261126/solo-integration/main-business.log) · [部署](../../qa/resume-20261126/solo-integration/deploy-final.log) · [启停](../../qa/resume-20261126/solo-integration/main-cli.log)
- 首轮冻结回归共 3,493 项，3,486 项通过、3 项跳过、4 项未通过。随后补齐 `idol_rank_claim` 凭证类别登记，并更新三个旧测试的任务目录或训练流水。四项在主线定向复跑全部通过。第二轮全量运行按暂停要求停止，已确认其测试进程全部退出。[首轮汇总](../../qa/resume-20261126/whole-network-417/summary.json) · [定向复跑](../../qa/resume-20261126/417-regressions/targeted.log)

## 继续顺序

1. 417 主线冻结回归已于 11 月 26 日 19:54 完成。实际运行 3,493 项，3,490 项通过、3 项跳过、零失败、零错误，前后源文件指纹一致。该轮使用最新 417 隔离包的 Python，未包含下列候选。[完整汇总](../../qa/resume-20261126/whole-network-417-resumed/summary.json)
   下次先从战棋地图 4040303 的隔离候选继续。42 项邻近回归通过，另有 1 项认证 RPC/SQLite 测试验证进入画中区域、九次移动计数、零步冷登录、第十步提交故障回滚和重试后传回入口。整图路线脚本已保存，三个入口、五个宝箱的全图通行、领奖防重及打包版冷重开仍待验证。验证后再把候选合入，并核对旧档规则指纹。[专项结果](../../qa/resume-20261126/warchess-countdown/sql.log) · [全图路线脚本](../../qa/resume-20261126/warchess-countdown/route.py)
2. 限期委培 64078/64084 的 [419 候选](../../qa/resume-20261126/cultivate-419/integration.patch) 尚未合入。固定一期、V13 新档的 8 项 RPC/SQLite 测试通过。先修旧档测试脚本对 namespace package 路径的处理，再落实原始 11001 有效窗口优先、缺省以 2026-11-25 UTC 为锚点的 30 日离线轮换。验收 r677、在线及离线跨期、旧期凭证重放、材料到期和本期重复领取，同时核对 417 绑定兼容和 schema 26→27。
3. 食堂设施升级 58116 的隔离验收已通过 GM 邮件及 30004 领取 200,000 个 item 2。首个 58116 请求已实际送达，返回 result=2，诊断为 `canteen-business-furniture-upgrade-uid-invalid`。候选已修正 validate_intent 中未定义的 dto。续做从设施 UID 的来源、类型与持久化表示查起，验证扣款、满级拒绝、提交故障重试与冷恢复后清理两处诊断打印，再生成可并入补丁。[隔离验收脚本](../../qa/resume-20261125/canteen-facility/sqlite_rpc_qa.py)
4. 食堂手动经营 58108/58120 已核对原生调用顺序和收入公式。继续实现切入手动、退出后待结算、扣食材、收入和熟练度的同一笔提交，覆盖空退出、断线和重复请求。[手动经营暂停点](../../qa/resume-20261126/canteen-manual/暂停点.md)
5. 后续按 PC 原生入口复核剩余玩法。固定配置的生日小剧场目录为空；虚构推演手动替换节点 88208 仍缺自然开启该窗口的事件证据。“止语”遗物已有自动替换逻辑。自走棋一键购买 89140 的原生显示条件是梵天 Boss 准备回合，需结合已采用的 303 简化路线判断。相关界面证据位于 [自走棋原生界面资源清单](../../qa/h07/autochess-remaining-actions-20261126/manifest.json)。

继续使用经济型 Luna 分工，优先 CCS Luna。开服调试用 CLI，玩家自行操作通关战斗。先完成业务接线，再处理黑区切档、刻印商店和其他业务的性能；正式档切换前仍需最新版隔离包实机复测。

# 14014 / 46016 经验与溢出返还核验

配置核验只读当前客户端的已编译 LuaJIT trace、321 配置、批准采样帧和固定上游源码，不执行 Lua。基础数值见 [derived-rules.json](../../qa/h07/current-exp-contract-20261021-d/derived-rules.json)；补采后的实现与本地验收见末尾，真实存档不变。

## 来源

- 当前客户端脚本包：`D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys`，SHA-256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。惰性提取目录 `qa/h07/current-exp-contract-20261021-{a,b,c,d}` 的 manifest 均记录 `lua_executed=false`、`client_started=false`。
- 当前样本：`C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\593e6be2-113e-4135-96e0-87a503c55e87\progression-analysis-v1\decoded.json`，PCAP SHA-256 `06fbb4e39f04bdb50b2b8c665e64737e3868d153d5f456de7c982e4af4c32229`。前置时间线和捕获范围见 [progression-capture-20261021.md](progression-capture-20261021.md)。
- 最低档返还补采：`732210b2-d490-47a7-9ea9-157d861e12c6/exp-refund-edge.pcapng`，PCAP SHA-256 `66afd51c367cfd4246f458c56b6ef935657dc6172b02f4865c1fc6383989a536`，解码文件 SHA-256 `6985ad9138311c148d185010fa20be0ecbfd4cddfab385eac221e3ff91a0880a`。当前版本及源码包未变，解码完整通过；218 个业务帧、35 个受保护帧跳过，三条等价网络流去重为一条。
- 固定上游快照 commit `b5cdab1477dca8731ef09864f3f22dd9349fa82e`；[hero_service.py](../../qa/upstream-followup-next-20261020/v5_server/hero_service.py) SHA-256 `4992398fa2afac90e96af2615d5ae0a722094b89614b14c3d52a189dcb772d9a`。这份 Python 仅静态阅读。

## 客户端经验模型与上限

`LvTools.LevelToExp`（proto 0）按 `GameLevelSetting` 的指定经验列累计前面各级数值，再缓存到 `[key][level]`；返回值是到达该级的累计门槛。`HeroUpgradeView.UpdatePreview`（proto 23）将 `heroInfo.exp + 本次材料经验` 交给 `LvTools.CheckHeroExp`（proto 2），当前经验条按 `heroInfo.exp - LevelToExp(level, "hero_level_exp1")` 除以该级需求绘制。因此 `hero_base_info.exp` 是累计经验，展示进度才减去当前级门槛。

样本 `14009` 中白泽 1012 为 level 1 / exp 0；另外 level 60 / exp 206610 和 level 80 / exp 752610 的状态分别等于配置行 60、80 的 `hero_lv_exp_sum`，与累计模型相符。HeroUpgradeView、LvTools、GameLevelSetting 和相关资产的 SHA/trace SHA 记录在 QA manifest。

经验道具来自 `ItemCfg` subtype 601，配置值是每件经验：40101=500、40102=1000、40103=5000、40104=10000。1012 的当前 `HeroCfg.race=9`；`HeroBreakCfg` 给出的等级上限和累计经验门槛为：

| break_level | 最高等级 | 累计经验上限 |
|---:|---:|---:|
| 0 | 20 | 9,610 |
| 1 | 30 | 28,110 |
| 2 | 40 | 62,110 |
| 3 | 50 | 116,110 |
| 4 | 60 | 206,610 |
| 5 | 70 | 374,610 |
| 6 | 80 | 752,610 |
| 7 | 90 | 1,520,610 |
| 8 | 100 | 2,953,610 |

门槛取 `GameLevelSetting[最高等级].hero_lv_exp_sum`，即 `LevelToExp(最高等级, "hero_level_exp1")`。不要把最高等级那一行的 `hero_level_exp1` 再加进上限。

样本三次 14014 分别投入 40102×1、40103×1、40104×1，共 1,000+5,000+10,000=16,000 经验。1012 初始 break 0，故上限 9,610，超出 6,390。递减面值分解为 40104×0、40103×1、40102×1、40101×0；样本在第三次请求后先推送 `17023` 的 40104=112，再推送 40103=255、40102=8，之后才回 `14015 result=0`。前两次消耗与此相符：40102 从 8 到 7 后退回 8，40103 从 255 到 254 后退回 255，40104 从 113 到 112。该返还正好匹配 `40103×1 + 40102×1`，不是仅按总差额推测。

## 权钥经验、返还与金币

`GameSetting.weapon_exp_limit=[20,30,40,50,60]`；`WeaponTools.CurMaxExp`（proto 2）按突破阶段选择该等级，再读 `GameLevelSetting[等级].weapon_lv_exp_sum`。对应当前配置上限是 break 0..4：4,800 / 9,800 / 19,800 / 49,800 / 99,800。权钥经验道具 subtype 602：40201=100、40202=200、40203=1000。

样本 46016 投入 40201×1、40202×1、40203×5，共 5,300 XP；1012 的权钥 break 0，上限 4,800，溢出 500。请求后两条 `17023` 先报告消耗后库存（40203=5736、40202=66、40201=0、金币=4,612,230），再报告返还后库存（40202=68、40201=1），之后 `46017 result=0`。这对应 40202×2 + 40201×1 的 500 XP 返还。请求前样本金币为 4,617,030，净扣 4,800，即成功写入的 XP；若按原始材料经验扣款应扣 5,300，与样本不符。

样本 `46016` 未提供 `servant_list`，只证明普通强化材料路径。钥从作狗粮的经验和销毁/卸下规则没有由此样本闭环，应拒绝非空 `servant_list`，等待独立样本。

## 返还细节与补采结论

当前客户端 `ItemCfg.get_id_list_by_sub_type` 的 601 列表按 40101→40104、602 列表按 40201→40203 排列。`MaterialTools.materialGiveBack`（proto 2）从列表末尾向前分解，按高面值优先；随后只遍历结果索引 1..3 生成返还项。因此 subtype 602 的三档都能输出。subtype 601 有四档，但静态 helper 只输出三个最高档（40104/40103/40102），不会输出 40101。样本 6,390 的 40101 返还数为 0，故样本不能裁定有 500..999 低档余量时实际服务端是否遵循 helper 的三项限制。

上游 `material_give_back`（`hero_service.py:196-213`）遍历四档，包含 40101；这与客户端 helper 的边界不同。此前 6,390 样本无法判定最低档返还，因此初版先拒绝该边界。

新样本的初始 `14009` 明确给出白泽 level20 / exp9610 / break1，验证了此前预测的前置状态。唯一 `14014` 请求 index1 为 40102×4、40103×1、40104×1，共 19,000；当前上限 28,110，实际接受 18,500，溢出 500。服务端 ordinal211 / server_index200 的 `17023` 先将上述材料分别扣至 4、254、111；ordinal212 / server_index201 的 `17023` 再给出 40101×1，之后 ordinal213 的 `14015 result=0`。两条库存推送的请求 index 都是1，且位于 ACK 之前。最低档返还有直接的库存通知证据。

据此本地采用四档面值从高到低分解，包含 40101；不足 500 的余数保持向下取整，与旧 6,390 样本一致。客户端静态 helper 的三项输出不能作为服务端不返 40101 的依据。新样本仍没有操作后的 `14009`：最终 level30 / exp28110 由当前曲线及成功回调推导，并通过本地 RPC 与重启投影验证，不描述成官方重登状态的实采结果。

## 上游实现差异

- 英雄经验道具常量 `hero_service.py:178-183` 与当前 `ItemCfg` 一致；累计公式 `224-239` 也与客户端累计模型一致。上游 `get_hero_break_max_level` 会优先读数据库配置，但其静态 `BREAK_CAPS`（186-194）若直接使用，与当前 `HeroBreakCfg` 阶段序列不符；当前客户端配置应作为上限来源。
- 权钥面值常量 `hero_service.py:303-306` 正确，但 `WEAPON_BREAK_LIMITS`（308-314）中 break 1/2/3 为 14,800/31,800/59,800，与当前客户端的 9,800/19,800/49,800 不同。应从当前 `weapon_exp_limit` 和 `weapon_lv_exp_sum` 计算，不照抄上游常量。
- 上游 `enhance_weapon` 在封顶前先按原始 `exp_add` 扣金币（996-998），再截断（1003-1005）；本样本明确要求扣实际接受的 4,800，而非原始 5,300。`WEAPON_MAT_EXP.get(iid, 100)`（988）还会把未知物品按 100 XP 接受；实现应对白名单外物品失败。

## RPC 证据与安全实现范围

当前 schema 的 `cs_14014` 是 `{id,item_list}`，`sc_14015` 只有 `result`；`cs_46016` 是 `{hero_id,material_list,servant_list}`，`sc_46017` 只有 `result`。样本中 14014 的 17023 消耗/返还推送先于 14015；46016 的消耗、返还推送先于 46017。样本没有 14007、也没有操作后的 14009，因此网络证据能确认钱包变化与回执次序，不能直接证明持久化后的英雄/权钥字段；静态客户端成功回调会本地重算并更新状态。

当前实现仅支持 40101..40104 和 40201..40203；验证 owned hero、当前 exp/level/break 与配置一致、材料来源/余额和整数边界；按对应 HeroBreakCfg 或 weapon_exp_limit 计算累计上限；先在副本扣完全部请求材料，再返还溢出材料；权钥金币按实际接受经验扣款；全程预编码通知和 ACK 后原子提交。`servant_list` 必须为空。最低档英雄返还已由新样本补齐，不再以缺证为由拒绝正常的 500–999 余量。

## 当前实现与验收

经验事务覆盖四档角色材料及三档权钥材料的溢出返还；未知物品、材料不足、返还溢出 uint32、已封顶、状态不一致仍拒绝且整笔不写。返还不能用于弥补本来不足的输入材料。规则摘要加入明确返还策略及补采 PCAP 摘要，启动时核对实际业务源码与配置绑定。

21 项培养定向测试及任务、角色事务集成检查通过；实际存档临时副本还以已有角色和材料合法达到 level20/exp9610/break1，投入 20,000 XP、接受 18,500，返还 40102×1 与 40101×1，重启后所有 provider 一致。没有为测试改写种子或补库存，真实存档保持 revision138；官方采样不会自动导入本地进度。完整结果见 [experience-refund-edge-14.json](validation/h08/experience-refund-edge-14.json)。

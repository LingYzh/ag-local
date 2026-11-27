# 新手 v3 用户动作静态证据（2026-11-16）

## 证据范围

三批 2026-11-16 静态提取的 `manifest.json` 都固定到客户端 bundle SHA-256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`，均记录 `lua_executed=false`、`client_started=false`。所用 `.bytes` 与 `.traces.json` 均逐项匹配 manifest 中的 SHA-256。`ArchiveData.lua` 取自已有的 `qa/h07/current-archive-contract-20261017-a`；其 manifest 也固定到相同 bundle，文件和 trace 哈希均匹配，没有重新提取 bundle。

下面的 prototype/pc 来自静态字节码 trace。请求号、请求字段和局部数据写入是客户端事实；这些证据不定义官服新手任务的条件语义。

## 主要调用链

| 客户端动作（asset / prototype / pc） | 请求与原始字段 | 局部状态 / 可证明内容 | bytes SHA-256 |
|---|---|---|---|
| 装备推荐：`CultureGravureView P16 pc0–5` 调用 `PlayerAction.CheckRecommendEquip(heroID_)`；`PlayerAction P94 pc0–9` 发送请求 | 32042 / 回调码 32043；payload 字段 `role_id` | 证明推荐装备页签会请求指定角色的推荐装备检查；不证明装备实际更换。 | `CultureGravureView` `970b579ca19e…`; `PlayerAction` `33e0ca65184c…` |
| 角色语音条目：`HeroFileVoicePage P22 pc26–28` 为 `SetData` 创建并传入条目回调；`P20 pc0–5` 调用 `PlayerAction.CheckHeroVoice(curHeroID_, callback)`；`PlayerAction P96 pc0–9` 发送请求 | 32044 / 回调码 32045；payload 字段 `role_id` | 成功回调 `P19 pc0–15` 按 `playingVoiceID_` 选择 `PlayVoice` 或 `StopVoice`。这条回调是播放/停止控制，不是音频播放完成事件。 | `HeroFileVoicePage` `07aa27a9b51d…`; `PlayerAction` `33e0ca65184c…` |
| 心链语音页：`HeroHeartLinkPage P10–12` | 本页发送 SDK 消息 `hero_sound`，字段 `hero_id`、`sound_id`；播放使用 `HeroTools.PlayVoice` 和按 talk length 计算的定时器 | 该页没有 `ReadHeartLink` 或 14102 调用。类名含 HeartLink 不能把语音播放等同于剧情阅读或“听完”。 | `HeroHeartLinkPage` `22048decc74b…` |
| 普通/视频剧情：`NewHeroArchivePlotItemView P4 pc65–72` 调用 `manager.story.StartStoryById(plotID_, callback)`；`P3 pc0–10` 在回调中调用 `HeroAction.ReadStory(archiveID_, plotID_, type_, index_)`；`HeroAction P66 pc0–25` 走普通分支 | 14104 / 回调码 14105；payload 字段 `archive_id`、单项 `video_list`（来自 `plotID_`） | `ArchiveData.SetStoryRead(archive_id, plot_id)` 在发送前被调用。ArchiveData 将 `video_list[index]` 写为 true。客户端把 ReadStory 接在剧情启动回调路径上；静态字节码本身不能证明 `StartStoryById` 回调在所有运行时都意味着播完。 | `NewHeroArchivePlotItemView` `91745add86ed…`; `HeroAction` `39b1f8e46594…`; `ArchiveData` `64e5b99ab21f…` |
| 超心链剧情分支：`HeroAction P66 pc27–48` | 调用 `ArchiveAction.SendViewSuperHeart(archive_id, index)`；`ArchiveAction P19 pc0–11` 发送 71114 / 回调码 71115，payload 字段 `archive_id`、`index` | `ArchiveData.SetSuperHeartRead(archive_id, index)` 在调用 sender 前发生。回调 `ArchiveAction P20` 检查成功状态并在失败时显示结果提示；未见它再设置该局部标志。 | `HeroAction` `39b1f8e46594…`; `ArchiveAction` `f33a6bf774bd…`; `ArchiveData` `64e5b99ab21f…` |
| 心链文本：`HeroAction P68 pc0–20` | 14102 / 回调码 14103；payload 字段 `archive_id`、单项 `text_list`；回调 `OnReadHeartLink` | `ArchiveData.SetHeartRead(archive_id, text_index)` 在发送前发生；ArchiveData 将 `text_list[index]` 写为 true。这是文本列表读标记路径，与普通视频剧情的 `video_list` / 14104 分开。仅凭函数名或 `HeartLink` 字样，不能把它当成 c116 所说的剧情已读。 | `HeroAction` `39b1f8e46594…`; `ArchiveData` `64e5b99ab21f…` |
| 角色档案故事 sender：`ArchiveAction P30 pc50–55` 绑定 `SendViewArchiveStory`；`P18 pc0–9` 发送 | 71108 / 回调码 71109；payload 字段 `hero_id` | 成功回调 `P17 pc14–20` 调用 `ArchiveData.SetArchiveStoryRead`，随后更新 `UpdateSuperStoryRedPoint` 并发出 `UPDATE_ANDOTE`。这与 `ReadStory` 的 14104 `video_list` 路径是不同接口。 | `ArchiveAction` `f33a6bf774bd…`; `ArchiveData` `64e5b99ab21f…` |
| 新角色档案故事入口：`NewHeroArchiveStoryItemView P9` 读取 `ArchiveData.IsArchiveStoryRead(archiveID_, data_.id)`；`P5 pc39–52` 跳转 | `JumpTools.GoToSystem("newHeroStory", {data, callback, archiveID})` | 这是独立 `newHeroStory` 路由；该 asset 内没有直接调用 `HeroAction.ReadStory`、`HeroAction.ReadHeartLink` 或 `ArchiveAction.SendViewArchiveStory`。当前提取不能证明目标系统里的后续请求链。 | `NewHeroArchiveStoryItemView` `bb59ab07fd40…`; `ArchiveData` `64e5b99ab21f…` |
| 更换主页看板角色：`PlayerAction P32 pc0–15` | 32016 / 回调码 32017；payload 字段 `poster_girl` | 调用 `HomeSceneSettingAction.CheckMatchPosterGirl()` 后发送给定值。此 prototype 未比较新旧角色，也没有“首次”标志；不能据此判定 same-hero 或实际发生变化。 | `PlayerAction` `33e0ca65184c…` |

`ArchiveData P1` 初始化记录中的 `text_list`、`video_list`、`hero_story_list` 和 `super_heart_link_list`；`P18/P19` 分别将文本/视频列表的对应索引写为 true。`P21/P23` 分别更新 `hero_story_list` 和 `super_heart_link_list` 表项（字段为 `hero_id` 与 `index`）。这里证明的是 ArchiveData 局部结构及 setter 调用，不证明这些内存数据跨进程/重启的持久化方式。

## c116 / 160186 的边界

任务描述“累计查看 1 次任意修正者的心链剧情”是本次研究输入中提供的描述；当前三批 manifest 没有包含 c116 / 160186 对应的原始任务配置行，因此本报告未独立验证该 `desc`。manifest 的可用 asset 名称包含 `ActivityNewbieData.lua`，但三批提取没有它的 bytes/trace；已有同 bundle 的 `ActivityNewbieData.lua` 功能模块提取也不包含字面量 `160186` 或 `c116`，不是该任务配置行。

从现有客户端代码可以确认有两个彼此不同的候选剧情阅读路径：普通视频剧情走 `ReadStory` → 14104 `video_list`；超心链剧情分支走 `SetSuperHeartRead` → `SendViewSuperHeart` 71114。`ReadHeartLink` → 14102 使用 `text_list` 并在本地写 `SetHeartRead`。这些事实有助于区分页面动作，但不足以断定官服把 c116 的描述映射到哪一个服务端事件、是否要求故事回调完成，或“任意修正者”的服务端判定范围。

## c118 / 看板角色观察

现有 `PlayerAction P32` 只有“检查主页匹配设置 → 发送 `{poster_girl: input}`”这条静态事实。该 prototype 不提供首次触发、旧值、新旧相等比较或服务端确认是否变更的证据；更细的判定还需要匹配设置调用方和配置/服务端条件证据。

## 哈希清单

完整 bytes 与 trace SHA-256、manifest source pin、验证状态及各 prototype/pc 记录见 [newbie-user-actions-evidence-20261116.json](../../qa/resume-20261116/newbie-user-actions-evidence-20261116.json)。

# 官服补证采样与专用启动器（2026-10-31）

本轮产物为官服专用启动器和采样证据。本地业务基线仍为证据78：135模块、186处理器、196种子记录/158种provider；正式档r607/506，运行绑定沿用整体性能轮。新样本留待后续对接，不自动导入正式档。

## 启动器

- `tools/lab/start-official-gap-sample.ps1`：Main与Relogin两种入口，自动选择有活动IPv4默认路由的已连接网卡，最多4个。
- `tools/lab/start-official-sdk-sample.ps1`：新增gap-completion、gap-completion-relogin，接通plan、timeline、私有工件和源副本哈希。精确验证dumpcap设备列表后启动独立Wireshark；新进程仍存活且新文件的PCAPNG头通过验证，才启动官方客户端。
- 无抓包过滤器；当前机器同时覆盖WLAN与VPN虚拟网卡。旧的未保存抓包保持原样。
- 本轮发现GUI停止操作不能可靠及时送达，因此为之后新启动的gap实例追加Wireshark原生`-a duration:1800`自停上限，允许通过CaptureDurationSeconds设60至7200秒。该选项已核对本机4.6.9帮助及双版纯验证，没有为此重启游戏再采一包；已经运行的旧实例不受这个代码修改影响。
- Preview和PrepareOnly不启动Wireshark或客户端。Npcap枚举/抓包可能等待系统UAC，需要用户手动确认；捕获文件验证最多等待120秒。脚本不代点安全提示，不强制终止进程。
- Windows PowerShell5.1与PowerShell7均通过245+46条断言；两版Preview、三次PrepareOnly检查完成，root另复核了最终脚本的两份纯验证。源文件保持ASCII。
- 可直接运行的命令和中文步骤见[操作单](official-sampling-operations-20261031.md)。

## 实际采样

Computer Use使用gpt-6.1-terra/xhigh。均从正常AnnaC官方配置启动并自动恢复现有会话，没有输入凭据、购买、抽卡或手动领奖。游戏正常退出后才停止抓包。

|用途|私有Run|状态|
|---|---|---|
|宿舍、6池详情、资格查看|`C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\ede33d67-1100-4353-8ea9-2ea616315bb8`|已正常退出、停抓、完整解码|
|用户追加授权后的Ω30双队补采|`C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\62d9df30-67c9-4785-98b7-8a52b8043370`|已正常退出、停抓、完整解码|
|只读冷重登|`C:\Users\AnnaC\AppData\Local\AGLocal\official-sdk\f645f70a-810d-4813-bae2-0d3f2de7589a`|游戏退出、文件停止写入；完整解码与后台冷态比对通过，准备页UI复看未完成|

### 宿舍与卡池

宿舍实际入口为游园街。仅查看已有宿舍总览，58002→58003一次、result=0，完整解码包含canteens、dorms、food、ingredients、furnitures。没有进行房间编辑、家具领取或远访。

六个可见池均打开了“卡池道具详情”：自选锚定、协议扩充、定向扩充、修正者标准、钥从、协议回归。六个16018请求的id互异，分别配对16019，result均为0；都有有效pool_details和整数概率字段。s_up_item五条为单项列表，一条为null，保留此差异。该证据只确认这些池的详情，不推导抽取权重模型、保底或未开放池。

主包130,905,588字节，GUI115,448包/0丢弃；287个业务帧完整解码，107个受保护帧由既有解码器跳过。3条game flow中2条为等价重复。原包SHA256：`a15fb95003dc4442fe44c94f6d3b5d508d182aab0aab36cf1c2229466c5c75bb`。

安全摘要：Run下`analysis-20261031T043149Z-131509f0/summary.json`，SHA256：`d958f9868529f6676106e70f953c439b1487ac62ab42008c60b80e0703717f81`。

### Ω怨念30双队保存与入场

用户追加授权可任选已解锁难度并使用现成预设。实际选择已解锁30/30的Ω怨念30，要求2队；准备页已有两队各3人，因此直接沿用，没有选择命名预设、换人或重置。

一次开始后成功进入实际场景；操作者未按攻击键，队友有自动行动。暂停菜单确认退出，中断页显示13秒、任务中断，未通关。随后同会话只读重开准备页，两队配置仍一致。

- 63000→63001：同flow/index/time配对，result=0；`team_type=103`、`cont_id=2`、`team_index=1,2`，各3名角色。
- 54030→54031：同flow/index/time配对，result=0。实际wire字段为`common_info.type=35`、`dest=1`、`activity_id=105`、`index=0`、`battle_vs=305`、`battle_times=1`、`is_restarted_battle=0`，保留原字段名，不外推解释。
- 63005前态已有目标容器。请求与前态的队伍配置相同；请求6个hero条目省略owner_id，前态显式为schema默认0。protobuf缺省值层面相同，wire字段presence不同，不宣称应用层缺省处理已完整证明。
- 同配置保存的成功样本不证明任意整体替换、合并、删队或其它team_type规则；不能套用旧seizure的11/0/0映射。

补采包104,993,404字节，GUI106,766包/1丢弃；225个业务帧完整解码，69个受保护帧跳过，3条game flow中2条等价重复。目标保存与入场请求/响应均完整配对，没有因为全网1丢包而重采。原包SHA256：`aac04ace1e55fddc779ee9d3577923afc7dc8259c04f5cadad2f5705332421b5`。

安全摘要：Run下`analysis-20261031T044117Z-e55cf9e7/summary.json`，SHA256：`f92273631c7698b5577437fd475c6a979b911295ef016ca874a9feb95851402d`。同目录保留`battle-detail-audit.json`与`owner-field-check.json`，原始payload和解码数据仅留私有Run。

### 冷重登的后台状态

末次原包2,035,686,132字节，SHA256：`fec450c795aeff694c73a285d899bdca7927a2bfca6e4770dc0c3742318fb207`。用户操作未响应窗口后，文件于05:05:02.8184563Z停止写入；root两次验证可排除写句柄、大小和mtime稳定，随后让原采样器正常返回并写入post_sample_inputs。七份客户端输入哈希不变，来源、plan和timeline校验通过。

TShark读取和解码均无结构错误：206个业务帧、85个受保护帧跳过，3条game flow中2条等价重复。最终GUI丢包数未知，不用旧窗口统计代替它。63005服务端provider出现一次；没有再次63000保存、54030入场或目标领奖请求。

103/2目标容器的两队index1、2各3人，与第二Run的63005前态逐字段完全相同；与63000请求按schema的owner_id缺省0规范化后同值。root独立复算也得到这两个结论。该结果证明本次既有双队配置在重登后仍由服务端下发，不补足任意修改、合并或删除语义。

最终安全摘要为Run下`analysis-20261031T050847Z-269fc0f4/summary.json`，SHA256：`fc72b5e2daa76d357654fa17c831d4ab4ce4cdc50b5821aa69e6a06b9d80062b`；同目录`cold-team-comparison.json`的SHA256：`8b963db3dd64bca74b01db8d8979ce262e351e4fa1d26eca3de027fb80b91bde`。

首次审计`analysis-20261031T050630Z-584ea395/summary.json`保留不覆盖：其plan-not-verified来自审计器未识别Relogin共用的gap_completion_plan_sha256字段。实际计划文件和记录值均为`00c163965d82c1491f93f53bc77cd2564ebcc9eaf97b5a9b8295bfd7615e67f9`；修正字段识别后重跑通过，没有修改原始capture.json、计划、时间线或pcap。审计CLI另补4个退出码门限检查，解码完整但来源校验不通过时也返回非零。

### 资格限制与操作偏差

- 百宝囊PLUS未激活，页面为900资源激活按钮；没有为采样激活或领取34110。
- 14501未下发hero_oath记录，14503未下发assignment_list条目；没有明确自然可领任务，未领取14512。
- 首次进入黑区停在难度选择弹层；原较窄计划下未提交，正常关闭后停止第一包。用户追加授权后才独立开第二包完成上述双队采样。
- 查誓约入口时误触“伐灭·伽梨”收藏，已立即由收藏恢复原来的未收藏。第二次冷登录只读确认灰心、头像无心标，不再切换。
- 第三段准备页UI复看出现时钟展示误定位及外部输入提示，停止重复导航，UI复看保留为未完成；后台冷态状态按上一节原包独立核对通过，不冒称UI复看通过。
- 第三段游戏于04:49:59Z正常退出，抓包窗口一度未响应；root暂停Computer Use后用户处理了窗口，之后文件停止写入并完整解码。停止操作实际由谁完成不作归因。
- 最终仅剩原先的旧未保存Wireshark窗口，临时文件wireshark_3_interfaces0NXTX3.pcapng、36,009包、0丢弃，开始可用/停止禁用，未在采集；保持原样。该统计属于旧窗口。

## 审计和下一步

`qa/h08-gap-sampling-20261031/audit_capture.py`只读提取游戏流并复用既有decoder；摘要不输出账号标识或原始payload。修复Codex AppX路径解析产生的误拒绝，保留绝对词法路径和逐级reparse检查。原包上限2GiB，提取流512MiB、metadata16MiB、业务帧4096条；大小上限与其他校验分别保留。

后续优先消费本轮资料：后宅58002/58003只读详情、六池16018/16019、103/2双队63000及其冷态状态。结合既有ReserveParams和客户端迁移继续判断修改合同，不因这一笔不变保存直接扩展任意编队写入。大月卡和誓约领取等自然资格出现再采，不为本单购买或制造资格。心率仍无可靠UI/解锁入口；芯片消息定义及517选择箱selector继续离线补证。

本地正式档与证据78的最终哈希复核见`qa/h08-gap-sampling-20261031/root-review.json`；本轮没有改运行绑定、业务模块或正式存档。

## 最终状态

三份原包和对应源副本均保留，三个采样器会话均正常返回。游戏已退出，没有仍在进行的抓包；旧未保存窗口不动。无需用户再为本轮重复入场或补战斗。后续从本轮已验证资料推进本地对接，资格不足和未验证语义继续单列。

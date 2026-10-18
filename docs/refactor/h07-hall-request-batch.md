# H07 大厅请求批量候选

当前为v4候选，可见大厅仍未通过。[原生观察05](validation/h07/native-observation-05.json)确认场景6000、BGM4及4次38014已被接受，游戏连接持续心跳且没有拒绝；黑屏中能触发主页点击事件，但MainHomeView仍有Lua空值异常。14034、32132、19036与27012尚未在该轮出现。

v4在原11项通知的14009之后插入32009玩家展示配置，共12项，先完成整组编码再释放10201。它为当前初始角色1084建立默认头像、框、背景及纯净模式设置，额外拥有集合为空；没有增加角色、资源、奖励或引导完成状态。[展示初始化依据](validation/h07/profile-default-dependency-01.json)记录了当前bundle、schema、配置及调用偏移。该缺口与原生异常吻合，但是否足以恢复画面仍需客户端验证。

本批handler为10042、10200、10050、32108、12026、14034、32132、19036、27012、38014。32108只接受背景6000，以32109/result0回应；12026只接受音乐4，以12027/result0回应；14034只接受hero1084搭配skin0或1084，以14035/result0回应。v4的示例连续序号为：初始化SI1—12，场景回复SI13，BGM回复SI14，皮肤回复SI15。RPC的Index递增，所有入站ack不得倒退或超过最高已发SI。

四类单向Push固定Index0，不分配新的ServerIndex，也不推进RPC Index；因此皮肤回复后，32132仍可携带先前已确认的ack14。32132仅接受background6000／hero_id1084；19036仅接受空msg_id_list／channel2；27012仅接受operation2，不建聊天室、不发27013或27005。准确导出表表明该27012调用位于MainHomeView.OnExit，是聊天UI退出通知；此前把proto14当作OnEnterFunc的解释已纠正。四类Push每条认证连接合计最多256次。

38014 只收一行、16 KiB envelope；event_name 限 128 字符/512 UTF-8 字节，attribute_json 限 8192 字节。仅解析深度不超过16、节点不超过1024的任意有效 JSON；拒绝溢出/非有限数（包括1e999）与重复键。格式错误或越界记录以固定拒绝码 fail closed；结构有效且有界的未知事件名也接受并丢弃，只记通用固定事件码，不设事件名 allowlist。正文与字段值不记日志、不存储、不转发。

[合同02](validation/h07/hall-request-batch-contract-02.json)记录当前12项顺序、证据边界及27012修正；[历史合同01](validation/h07/hall-request-batch-contract-01.json)仍保留原样，供准备06的源码与证据绑定复核。当前运行与测试结果见[初始化试验](h07-minimal-hall-initialization.md)，不能将旧版本或合成自检当作v4原生验收。

11010 签到、34024 月卡因成功路径涉及权益或奖励而延后，不伪造错误码；10700 因 timestamp_sign URL 签名语义未知而延后。本归档不复刻官方 219 条游戏下行，也不包含载荷、身份值或本机绝对路径。

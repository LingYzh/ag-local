# 资源下载收工清单（2026-10-27）

> **最新状态（2026-10-27）：客户端原缺的57项现已全部补齐，其中56项新下载、1项复用已有缓存。** 详见[缺失资源补齐结果](h08-resource-completion-20261027.md)与[验收证据70](validation/h08/resource-completion-70.json)。下方56项待下载列表和缺失统计保留为历史盘点，不能再视为当前待下载项。

按 build 321 的 Windows、日语语音、中文语音三份固定索引只读盘点。**还有 56 项在原版目录、隔离客户端及可用服务缓存中均未找到，共 755,771,113 字节（755.8 MB / 720.8 MiB）。** 本轮到此收工，没有批量补下载。

| 尚未下载类别 | 文件数 | 字节 | MB |
|---|---:|---:|---:|
| 背景 | 30 | 139,689,975 | 139.7 |
| 角色特效 | 3 | 61,247,246 | 61.2 |
| 视频 | 11 | 480,565,376 | 480.6 |
| 中文剧情语音 | 12 | 74,268,516 | 74.3 |
| 合计 | 56 | 755,771,113 | 755.8 |

另有 `SofdecAsset/function/dlc/128403_login.usm`（45,513,216 字节）已通过本地服务从官方 CDN 下载到缓存，大小与 MD5 校验通过，可由服务返回。它尚未写入原版目录或隔离客户端，所以这两个目录仍各缺 57 项、801,284,329 字节；不能把缓存已有文件再算作“尚未下载”。

原版目录与隔离客户端之间没有可直接同步的剩余候选。日语语音无缺项；12 个缺失中文语音包仍需后续补齐。当前服务下载器只接 Windows 索引资源，尚不接语音包下载；Windows 缺项会在客户端请求对应索引路径时按需下载。

## 尚未下载的完整列表

| 类别 | 逻辑路径 | 字节 | MD5 |
|---|---|---:|---|
| 背景 | `comsingle/textureconfig/background/b15f.ys` | 3,201,502 | `edad313eb9e0b146e1c1d9863c4da077` |
| 背景 | `comsingle/textureconfig/background/h02b.ys` | 3,385,110 | `9197c3c8f60a2bc5d477082238561216` |
| 背景 | `comsingle/textureconfig/background/i27f.ys` | 5,506,880 | `5bb92560bdde1783d868476cc014f2f5` |
| 背景 | `comsingle/textureconfig/background/i27h.ys` | 4,465,036 | `cde44fdfe325c002549ff258bcf929cc` |
| 背景 | `comsingle/textureconfig/background/i28f.ys` | 3,256,616 | `c57767b50c15c73c17ef6eddc0ae7afc` |
| 背景 | `comsingle/textureconfig/background/j29f.ys` | 3,803,763 | `fd527bc58e4f0afeb29aedcc3d63ae2d` |
| 背景 | `comsingle/textureconfig/background/j29g.ys` | 3,486,453 | `473cacba68b86f8fa5c417b6cf07e950` |
| 背景 | `comsingle/textureconfig/background/ms0102.ys` | 3,790,905 | `2069e385c4393f778c87a1c290aaeb0d` |
| 背景 | `comsingle/textureconfig/background/ms0102a.ys` | 4,480,728 | `95a4bd14a38d01f5c2fe64fa91b3acfe` |
| 背景 | `comsingle/textureconfig/background/ms0201.ys` | 4,719,620 | `cef20bc9882507be800ed47044ec00b9` |
| 背景 | `comsingle/textureconfig/background/ms0201a.ys` | 4,692,450 | `03bb5ad758e47a0f64cbbd56b8988188` |
| 背景 | `comsingle/textureconfig/background/ms0301.ys` | 5,164,836 | `b086c0a267f20deb59abf1b7a86c491b` |
| 背景 | `comsingle/textureconfig/background/ms0301a.ys` | 5,355,470 | `f478009f3c3404d4437dde3bbed6fee1` |
| 背景 | `comsingle/textureconfig/background/ms0501.ys` | 6,091,275 | `345cb72927b52338a6708e46a7fc31f3` |
| 背景 | `comsingle/textureconfig/background/ms0501a.ys` | 4,956,217 | `3858f01b93327a2a85c88de7c8c29830` |
| 背景 | `comsingle/textureconfig/background/ms2502.ys` | 6,188,563 | `cc682b602a272244a67aa9f76f77777f` |
| 背景 | `comsingle/textureconfig/background/ms2503.ys` | 5,291,726 | `bc91a5d91da34abc1eaf69ff477dac1b` |
| 背景 | `comsingle/textureconfig/background/ms2504.ys` | 5,216,071 | `9c9d5b19c85041ca21b71ca9790f38a0` |
| 背景 | `comsingle/textureconfig/background/r4701.ys` | 3,993,831 | `21ee0d6b277972418542dd235de51714` |
| 背景 | `comsingle/textureconfig/background/r4701a.ys` | 3,984,637 | `6098a181930a360ec6d3d1ddbbc4a137` |
| 背景 | `comsingle/textureconfig/background/r8405.ys` | 5,098,186 | `f4fb4cc8382fd69a224bbe109a999a0e` |
| 背景 | `comsingle/textureconfig/background/r8406.ys` | 5,125,107 | `9847779036e64698967b70d57fbb8edd` |
| 背景 | `comsingle/textureconfig/background/r8406a.ys` | 5,123,339 | `78b68d8abcb386782929be32ddd4f6ed` |
| 背景 | `comsingle/textureconfig/background/sp93801.ys` | 5,535,664 | `da697ca52d1ff9d183cce71021e157ed` |
| 背景 | `comsingle/textureconfig/background/st0119.ys` | 4,389,038 | `f574c681ecc65db4a02a9ab112aec6a4` |
| 背景 | `comsingle/textureconfig/background/st2010.ys` | 4,010,683 | `b2e1d8f8f6b4350e8cf144916a5bee55` |
| 背景 | `comsingle/textureconfig/background/st2011.ys` | 4,902,870 | `ef7cc0642f45a6819830ca13e74f5392` |
| 背景 | `comsingle/textureconfig/background/st69b.ys` | 4,179,441 | `99e7015e514f9cc4c2c33decedca593e` |
| 背景 | `comsingle/textureconfig/background/ws9501.ys` | 5,153,479 | `72764174c32f3068ddf4ea0a51371026` |
| 背景 | `comsingle/textureconfig/background/ws9501a.ys` | 5,140,479 | `ca0bcf16ce426b28191bcbb64e6b96a7` |
| 角色特效 | `comeffect/assets/comeffect/artresources/effectchar/hero/1083/108301dlc.ys` | 7,587,088 | `19e08dad84e9b7b7d0e4474396749307` |
| 角色特效 | `comeffect/assets/comeffect/artresources/effectchar/hero/1089/108902dlc.ys` | 40,476,740 | `86cbce0996b2d1259caef4bb5714f101` |
| 角色特效 | `comeffect/assets/comeffect/artresources/effectchar/hero/1150/115002dlc.ys` | 13,183,418 | `2ac6ddeb200bb26ca7d0e23866f67848` |
| 视频 | `SofdecAsset/function/dlc/104903_login.usm` | 65,322,528 | `22460761f4e59110914a93c073daeaf4` |
| 视频 | `SofdecAsset/function/dlc/105301_login.usm` | 67,174,176 | `5e829d20d4a3cfe5fb7cc3be2836dfb6` |
| 视频 | `SofdecAsset/function/dlc/105401_login.usm` | 31,294,656 | `e90de236afb2fcbd942b0936ecb05418` |
| 视频 | `SofdecAsset/function/dlc/107701_login.usm` | 53,344,128 | `552dc20e23de8dd70298a3f56b919b0e` |
| 视频 | `SofdecAsset/function/dlc/108501_login.usm` | 26,366,720 | `fa79e31deae274137f2c0fb14d31d9b7` |
| 视频 | `SofdecAsset/function/dlc/108902_login.usm` | 58,071,072 | `3290162314d8c556d35fa4753ed7352f` |
| 视频 | `SofdecAsset/function/dlc/109503_login.usm` | 58,466,240 | `72d46cbf3b90ba1b31a5760cadd0c438` |
| 视频 | `SofdecAsset/function/dlc/116601_login.usm` | 50,134,496 | `2a2c65d85f0094730d86a608f242617a` |
| 视频 | `SofdecAsset/function/dlc/121102_login.usm` | 54,576,864 | `5b5bcdc4ba8885a5a82a1c36a46820a1` |
| 视频 | `SofdecAsset/story/story_210490112_1.usm` | 7,904,096 | `9a308d02aaae6a3a78daace173e95f60` |
| 视频 | `SofdecAsset/story/story_210840112_1.usm` | 7,910,400 | `e9807edce48e399fc2e995a552cdd939` |
| 中文剧情语音 | `story_v_side_new_1104701.awb` | 8,522,931 | `e11537c422b0e0a02259259f0a9a57dc` |
| 中文剧情语音 | `story_v_side_new_1104702.awb` | 7,251,337 | `2335dafd50c8a6578d926c0a44ddd6ec` |
| 中文剧情语音 | `story_v_side_new_1104703.awb` | 6,393,704 | `5f4727cd68b4468230239598ba59a928` |
| 中文剧情语音 | `story_v_side_new_1104704.awb` | 6,539,631 | `33376cf817c26423c65c121cc6a4a70b` |
| 中文剧情语音 | `story_v_side_new_1108405.awb` | 3,649,772 | `9d8fb16a7ec9990c611182b1773fb9f1` |
| 中文剧情语音 | `story_v_side_new_1108406.awb` | 3,769,917 | `acd6c3ce29b38e51bf00484142fe9fd7` |
| 中文剧情语音 | `story_v_side_new_1108407.awb` | 3,385,599 | `fbb3af87b480b9e3fc2f89897327933f` |
| 中文剧情语音 | `story_v_side_new_1108408.awb` | 4,311,832 | `d8d46c5ec6757b1e03a3f19f7ca7178f` |
| 中文剧情语音 | `story_v_side_new_1108409.awb` | 7,658,545 | `8559ba4cd1489a3e8f1f20784a329acf` |
| 中文剧情语音 | `story_v_side_new_1108410.awb` | 7,566,498 | `d9809bdb3ccf5b75ad6cae5699e19cb5` |
| 中文剧情语音 | `story_v_side_new_1109511.awb` | 7,697,578 | `31099632c9325789a38abbcc6b639571` |
| 中文剧情语音 | `story_v_side_new_1109512.awb` | 7,521,172 | `757a1d7f17892eb47d665de1a33c4353` |

## 已下载到服务缓存

| 逻辑路径 | 字节 | MD5 |
|---|---:|---|
| `SofdecAsset/function/dlc/128403_login.usm` | 45,513,216 | `88e1b7bfcb96b2266fee45c5bc11d4d6` |

实际服务 HTTP Range 请求两次均为 206，首次约 1,985 ms、缓存复用约 65 ms。这是 Python 发起的 HTTP 验证，**不是游戏内播放成功的证据**；新购“雨夜之约”视频播放仍未验。原生界面查看到的“悠闲盛夏”是另一已有场景。

## 盘点口径与收工状态

- 三份索引均通过固定 SHA-256 校验；共 71,244 个命名空间/哈希资源、71,251 条逻辑引用。原版目录和隔离客户端逐项检查常规文件与大小；本次没有重算这两个目录全部资源的 MD5。服务缓存已有文件完整检查大小和 MD5。
- 服务缓存缺少的 65,492 个 Windows 索引文件不是客户端实际缺项数：绝大部分本来就在客户端。最终未下载清单只统计客户端缺项再扣除可用缓存。
- 两轮游戏均正常退出，服务按所有权/生命周期协议正常停止，exit 0、stderr 0，监听已释放。正式档保持 **r546 / 457 条事务**，未回档或人工补造进度。
- [完整原始盘点](../../qa/h08-resource-download-20261027/inventory-20261027.md)、[机器清单](../../qa/h08-resource-download-20261027/inventory-20261027.json)、[HTTP 验证](../../qa/h08-resource-download-20261027/http-verification.json)、[原生审计](../../qa/h08-remaining-catalog-20261027/native-audit.json)、[最终证据69](validation/h08/remaining-catalog-resources-69.json)。

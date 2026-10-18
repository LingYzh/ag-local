# ida-re-mcp 对当前工程的适用性

评估日期：2026-10-17。只读查看项目README、配置及Python依赖声明，GitHub main当时指向`7426625b6c83034547612c27b1c9c2f093775ffd`。没有安装、启动或验证该工具的实际分析效果。

结论：适合作为后续原生代码取证的辅助工具，当前不应阻塞H07验收。其README声明提供PE静态分析、交叉引用、伪代码、数据流切片与IL2CPP元数据产物，可用于研究GameAssembly/SDK原生调用边界等Lua资料覆盖不到的部分。这是能力适配判断，并非已经验证能识别本客户端的特定IL2CPP版本。[项目说明](https://github.com/yexi-by/ida-re-mcp)

当前32054等问题已有资源321 schema、Lua调用和运行日志证据；剩余设置写回与重启验收属于服务端实现及测试，IDA不能代替这些工作，也不会自行解密已有HTTPS抓包。

环境要求包括有效授权的IDA Pro9.3+、uv；伪代码需要对应Hex-Rays反编译器。项目依赖Python3.13（范围>=3.13,<3.14），与本项目固定3.14.6工具环境不一致，若采用应建立独立工具环境，不能改动当前业务运行时。[依赖声明](https://github.com/yexi-by/ida-re-mcp/blob/7426625b6c83034547612c27b1c9c2f093775ffd/pyproject.toml)

默认配置开启IDB修改、调试启动、附加及任意IDAPython。若后续试用，第一阶段仅分析保全副本，关闭debug_launch、debug_attach、expert及不需要的authoring；分析目录独立保存来源哈希。实际调试正式客户端不包含在本次评估范围。[配置](https://github.com/yexi-by/ida-re-mcp/blob/7426625b6c83034547612c27b1c9c2f093775ffd/config.toml)

建议采用条件：出现已无法通过当前Lua、schema、正常样本和服务日志解释的原生SDK或IL2CPP问题，且具备授权工具环境时，再做单个明确问题的只读验证。当前优先完成大厅稳定性、必要状态写回和重启重登。

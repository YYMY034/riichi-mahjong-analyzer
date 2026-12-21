# 致谢与第三方声明 / Credits & Third-Party Notices

本项目站在许多开源工作与社区贡献的肩膀上，特此致谢：

## 1. Equim-chan/Mortal（AGPL-3.0）
- 仓库: https://github.com/Equim-chan/Mortal
- 用途: Mortal v4 模型架构与推理引擎（`libriichi`）；本仓库中
  - `.workbuddy/mortal/vendored/engine.py`、`.workbuddy/mortal/vendored/model.py` 为基于 Mortal 代码的衍生文件；
  - `.workbuddy/mortal/lib/libriichi.pyd` 为上游 libriichi 编译产物；
  - `.workbuddy/mortal/mortal_pipe.py` 及 `.workbuddy/mortal/` 下的评估/训练脚本为对接 Mortal 引擎所写；
  - `LICENSE` 采用 AGPL-3.0 以保持许可证兼容。
- 说明: Mortal 权重（`*.pth`）为大数据集训练产物且体量大，不随本仓库分发；请从上游发布页获取或自行训练。

## 2. critter-mj/akochan
- 仓库: https://github.com/critter-mj/akochan
- 用途: 经典日麻牌效/何切引擎；本仓库 `.workbuddy/akochan_src/` 包含其可执行文件（`system.exe`、`ai.dll`）与参数（`params/`）及原 README/LICENSE，版权归原作者所有。

## 3. Avenshy/MajsoulMax
- 仓库: https://github.com/Avenshy/MajsoulMax
- 用途: 雀魂全角色/皮肤/装扮解锁思路的参考（本项目 `majsoul_local_unlock.js` 为面向网页版客户端的本地显示解锁 UserScript，思路受其启发；未包含其代码或资源）。版权归原作者所有。

## 4. 雀魂（Mahjong Soul）/ Catfood Studio
- 游戏本体、协议与所有美术/音频/文本素材版权归 Catfood Studio / Yostar 等权利方所有。
- 本仓库 `liqi.proto`、`liqi_pb2.py` 等协议定义仅用于与本地游戏客户端的互操作/学习研究，不得用于商业用途。

## 5. 开源依赖
- PyTorch、NumPy、Pillow、Playwright、zstandard、psutil、fontTools 等 Python 库（遵循各自许可证）。

## 6. 其他
- 感谢日麻 AI / 开源社区（牌谱、评测与工具分享）以及所有提出改进建议的朋友。

> 若您是上述项目的作者并希望调整署名/链接或移除某个未发布的衍生文件，请提 Issue 联系。

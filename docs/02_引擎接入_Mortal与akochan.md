# 02 引擎接入：Mortal v4 与 akochan

主程序支持两套引擎，由环境变量 `ZSMJ_ENGINE`（`akochan` 默认 / `mortal`）与启动器档位控制。

## akochan（默认本地引擎）
- 位置：`.workbuddy/akochan_src/`（`system.exe`、`ai.dll`、`params/` 以及 `setup_mjai.json`、`_tactics_live.json`）。
- 来源：[critter-mj/akochan](https://github.com/critter-mj/akochan)（含其原始 LICENSE/readme）。本仓库附带可直接运行的 Windows 二进制与参数（参数文件 `params/*` 为牌效概率表）。
- 用途：出牌终审、副露询问、杠判断；相关的「否决层」逻辑在主程序 `_ako_*` 函数内。相关环境变量：`ZSMJ_AKOCHAN=0/1`、`ZSMJ_AKOCHAN_DIR`、`ZSMJ_AKOCHAN_BIN`、`ZSMJ_AKOCHAN_TACTICS`。

## Mortal v4（PyTorch 神经网络引擎）
- 位置：`.workbuddy/mortal/`
  - `mortal_pipe.py`：独立子进程，读 JSON 行请求、返回动作与 Q 值；由主程序拉起并复用。
  - `vendored/engine.py`、`vendored/model.py`：Mortal v4 推理封装与网络结构（来自 Equim-chan/Mortal，AGPL-3.0）。
  - `lib/libriichi.pyd`：libriichi 的 Python 扩展（上游 Mortal 编译产物）。
  - `weights/`：**权重不随仓库分发**（>100MB 且为上游授权资产）：
    - 启动器 `[6]`：S42 权重（四人南/半庄），放到 `.workbuddy/mortal/weights/s42-inference.pth` 或设 `ZSMJ_MORTAL_WEIGHTS=<路径>`；
    - 默认名字为 `.workbuddy/mortal/mortal_298k.pth`（可用官方 Mortal 权重）；
    - 启动器 `[7]`：GRP 四人东 RL 微调权重 `.workbuddy/mortal/checkpoints/grp_rl/grp_best.pth`（需另行放置/训练）。
  - 相关环境变量：`ZSMJ_ENGINE=mortal`、`ZSMJ_MORTAL_WEIGHTS`、`ZSMJ_MORTAL_DEVICE`（默认 CUDA，失败回落 CPU）、`ZSMJ_MORTAL_AMP`、`ZSMJ_MORTAL_THREADS`、`ZSMJ_MORTAL_DIR`、`ZSMJ_MORTAL_PYTHON`。
- 启动器档位 `[6]` / `[7]` 会设置上述 env 并选择 `mortal` 引擎与对应口径（四人南 kyoku_first=0 / 四人东 kyoku_first=4）。
- 上游 Mortal：https://github.com/Equim-chan/Mortal （AGPL-3.0）；权重可用上游发布版或自行训练后改名放置。

## 档位（`启动器.bat`）
| 选项 | 引擎 | 说明 |
|---|---|---|
| `[1]` | akochan | 稳妥基准配置 |
| `[2]` | akochan | 实验版：新规则全开 + akochan 接管出牌 |
| `[3]` | — | 工作版基础分析器 |
| `[5]` | akochan | 副露家威胁权重上提 |
| `[6]` | **Mortal v4 (S42)** | 深度学习版，四人南/半庄口径（银→银南 / 金→金南 / 玉→玉南 匹配帧） |
| `[7]` | **Mortal v4 (GRP 东场)** | 四人东专精 RL 权重，仅东风战 |

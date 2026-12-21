# 日麻记牌器增强版（Catpaw 实际麻将）

面向《雀魂》（Mahjong Soul）网页端的本地日式麻将辅助分析 / 自动对局系统：
协议拦截 + 实时牌效与何切分析 + **akochan / Mortal v4 双引擎** + 自动出牌/鸣牌/立直/和了 + 自动匹配 + **本地解锁皮肤/角色/装扮** + 牌谱抓取/复盘/离线研究工装。

> ⚠️ **仅供学习、研究与个人娱乐**。使用第三方工具进行游戏违反《雀魂》用户协议，存在封号风险，后果自负。
> 本仓库**不包含**账号凭据、`browser_data/`（浏览器登录态）、`logs/` 对局日志、模型权重（`*.pth`）与任何私人数据；见下文「模型与数据」。
> 「解锁」功能只修改**本机客户端显示**，不修改服务器数据、不向服务器写回。

---

## ✨ 功能特性

### 1. 主程序：`日麻记牌器增强版.py`（v3.10.0，单文件 ~46k 行）
- **协议拦截**：`majsoul_interceptor.py` 通过 Playwright 注入浏览器，拦截雀魂网页版 WebSocket / protobuf 消息（`liqi_pb2.py` + `liqi.proto`），实时解析对局状态（手牌、摸切、鸣牌、立直、和了、牌河、宝牌等）。
- **实时分析**：
  - 向听数 / 进张数 / 役种 / 好形率 / 场况攻防与危险度（何切多维评分 + 自研 `mahjong_analyzer_complete.py`、`wind_analyzer.py`）。
  - 立直判断、副露（吃/碰/杠）评估与接管、防守弃和、安全牌优先、花色流向读牌等（r57 → r67.78 多轮实盘迭代规则）。
  - 拟人化出牌延迟（`ZSMJ_HUMAN_DELAY`，默认按明牌/常规/临界/立直摸切分档约 0.4–3.4s）。
- **auto-play**：自动出牌 / 自动鸣牌 / 自动立直 / 自动荣和·自摸 / 自动暗杠·加杠 / 九种九牌流局等（浮窗一键开关，`auto_play`）。
- **自动匹配**（`auto_match`）：
  - 录制 / 回放匹配流程 `match_flow*.json`，或直接重放已学到的 `lq.Lobby.startUnifiedMatch` 匹配帧（`match_frames.json`，按 `match_mode_id` 归档）；
  - 退避重试、被连续拒绝自动关闭、心跳与 WS 断线看门狗（缓存客户端 heatbeat 帧，静默≥20s 重发）；
  - **局间预防刷新**：页面加载 ≥42 分钟且回大厅后自动 F5 重置 WS 会话，刷新前先暂缓匹配帧、进大厅后再发。
- **浮窗 & 主窗口**：`majsoul_overlay.py` 悬浮助手面板（手牌、推荐、碰杠提醒、wait 提示、开关按钮）与完整主界面（日志、导出等）。

### 2. 引擎接入
| 引擎 | 入口 | 说明 |
|---|---|---|
| **akochan**（默认） | `.workbuddy/akochan_src/system.exe` + `ai.dll` + `params/` | 经典日麻牌效/何切引擎（C++），用于出牌终审、副露询问与多种否决层 |
| **Mortal v4** | `.workbuddy/mortal/mortal_pipe.py` → `.workbuddy/mortal/lib/libriichi.pyd` + `.workbuddy/mortal/vendored/{engine,model}.py` | PyTorch 神经网络引擎（GPU 推理，无 CUDA 自动回落 CPU）；启动器 `[6]` = S42 四人南，`[7]` = GRP 四人东专精 |

### 3. 本地解锁：`majsoul_local_unlock.js`
- 在页面加载最早期（`add_init_script` 注入）hook `WebSocket` 的**服务器→客户端**响应帧，仅在本机客户端改写
  `ResFetchInfo / ResCharacterInfo / ResBagInfo / ResTitleList / ResCommonView / ResLogin` 等展示型响应，
  用于在**本地**解锁角色 / 皮肤 / 装扮 / 称号 / 背景等外观显示。
- 可在 Tampermonkey 中作为 UserScript 独立使用（文件头已带 `@match` 元数据）；主程序默认随页面注入。
- 开关：浮窗 `☑ 解锁`（`auto_config.json → local_unlock`）、环境变量 `ZSMJ_LOCAL_UNLOCK=0` 强制关闭、页面内 `localStorage.ms_unlock_cfg`。
- 原理：**只改本地显示，不改服务器数据，不向服务器写回**。
- 致谢参考：[Avenshy/MajsoulMax](https://github.com/Avenshy/MajsoulMax)（本仓库不含其代码/资源）。

### 4. 牌谱 / Mortal 表 / 复盘与研究工装
- **抓牌谱**：`.workbuddy/mortal/lab/fetch_records.py`（刷新牌谱索引 + 抓 `.bin`）、`fetch_list_meta.py` / `fetch_n.py` / `fetch_one.py`；雀魂协议 `fetchGameRecord` 有每日配额（超限返回 `540`）。
- **解码**：`decode_paipu.py`（`.bin` → `.mjson` 全明牌事件流，`logs/paipu/mjai/*.mjson`）。
- **Mortal 表**：`mortal_table.py`（用冻结 S42 逐手算 Q / Top-1 / Top-2 / 一致率，生成 `logs/paipu/mortal_table.jsonl`）。
- **审计与评测**：`audit_my_paipu.py`（分房复盘/放铳归因）、`rank_weights.py`（权重排名）、`accept_replay.py`（实盘接受度回放）、`eval_lag_reads.py` / `eval_dt_shadow.py`（出牌间隔 dt 影子采集与全明牌物理真值/Mortal 两层校验）。
- **离线研究脚本**：`.workbuddy/mortal/oppnet*`（对手模型）、`hoad_h0/`（真实玉间/王座人类 Bellman 残差闸门）、`majsoul_south/`（半庄真实段位分对齐）、`search_mvp/`（关键手批量推演搜索）等；各项结论见 `.workbuddy/mortal/eval/*.md` 与根目录 `ARCHITECTURE.md`。
- **探针/回归**：根目录 `probe_r*.py`、`.workbuddy/tools/probe_*.py`（600+ 行为级测试脚本）。

---

## 📚 文档导航
- [docs/README.md](docs/README.md) — 各部分说明索引
  - [01 主程序与协议拦截](docs/01_主程序与协议拦截.md)
  - [02 引擎接入：Mortal 与 akochan](docs/02_引擎接入_Mortal与akochan.md)
  - [03 自动匹配与连接自愈](docs/03_自动匹配与连接自愈.md)
  - [04 本地解锁皮肤与装扮](docs/04_本地解锁皮肤与装扮.md)
  - [05 牌谱与 Mortal 表工具链](docs/05_牌谱与Mortal表工具链.md)
  - [06 离线研究与评估](docs/06_离线研究与评估.md)
  - [07 探针与测试](docs/07_探针与测试.md)
  - [08 目录文件说明](docs/08_目录文件说明.md)
  - [09 FAQ 与排障](docs/09_FAQ与排障.md)
- `docs/ARCHITECTURE.md`（开发/研究全记录）、`docs/使用说明.txt`（用户手册）、`docs/何切.txt` 等笔记

---

## 📁 目录结构（节选）

```
.
├─ 日麻记牌器增强版.py          # 主程序（tkinter GUI + 拦截器 + 分析/自动操作）
├─ 启动器.bat                  # 菜单启动器（[1]-[7] 档位，见下）
├─ majsoul_interceptor.py      # 雀魂网页版协议拦截（WebSocket/protobuf）
├─ majsoul_local_unlock.js     # 本地解锁皮肤/角色/装扮（仅客户端显示）
├─ majsoul_overlay.py          # 浮窗（雀魂助手）
├─ majsoul_replay_logger.py    # 对局回放/日志落盘
├─ mahjong_analyzer_complete.py / wind_analyzer.py / bot_audit.py / paipu_probe.py
├─ liqi.proto / liqi_pb2.py    # 雀魂协议定义
├─ match_flow*.json / match_frames.json / auto_config.json
├─ docs/                       # 各部分说明文档（README + 01-09）+ ARCHITECTURE.md + 使用说明.txt 等
├─ tests/                      # 行为级探针 probe_r*.py 与 test_*.py（归档）
├─ scripts/                    # 辅助工具（paipu_probe / bot_audit）+ scripts/dev/ + pack_release.py（打包）
├─ releases/                   # 发布压缩包（安装包 zip）
├─ legacy/v3/                  # 历史 v3.x 安装包、旧版程序与旧打包脚本
└─ .workbuddy/
   ├─ akochan_src/             # akochan 引擎可执行 + 参数（system.exe / ai.dll / params/）
   ├─ tools/                   # 探针/审计/标定工具（probe_*.py 等 600+ 脚本）
   │  └─ nn/                   # 神经网络策略辅助实验脚本
   └─ mortal/
      ├─ mortal_pipe.py        # Mortal 引擎独立进程（JSON 行协议）
      ├─ vendored/             # Mortal engine.py / model.py（来自 Equim-chan/Mortal，AGPL-3.0）
      ├─ lib/libriichi.pyd     # libriichi Python 扩展（上游 Mortal 编译产物）
      ├─ lab/                  # 抓牌谱/解码/mortal_table/权重排名等工具
      ├─ eval/                 # 离线评估报告（markdown）
      ├─ oppnet/ oppnet_search/ search_mvp/ hoad_h0/ majsoul_south/   # 研究脚本
      └─ eval_dt_shadow.py / eval_lag_reads.py / audit_my_paipu.py ...
```

---

## 🚀 快速开始（Windows）

### 1. 环境
- Windows 10/11 x64，Python 3.10+（开发环境为 Python 3.14）
- 可选 GPU（NVIDIA + CUDA 的 PyTorch；运行 Mortal 引擎用）
- 安装依赖并安装 Playwright 浏览器：
  ```bash
  pip install -r requirements.txt
  python -m playwright install chromium
  ```

### 2. 模型与数据（**未随仓库分发**）
- **Mortal 权重**（体积 >100MB 且为上游授权资产，不随仓库分发）：
  - 启动器 `[6]` 默认用 S42 权重：把权重文件放到 `.workbuddy/mortal/weights/s42-inference.pth` 并指定 `ZSMJ_MORTAL_WEIGHTS`；或把 `mortal_298k.pth` 放到 `.workbuddy/mortal/`。
  - 上游 Mortal 模型可从 [Equim-chan/Mortal](https://github.com/Equim-chan/Mortal) 发布页获取；`[7]` 用的 GRP 四人东权重在 `.workbuddy/mortal/checkpoints/grp_rl/grp_best.pth`（同样未随仓库分发，需自行训练/放置）。
- **登录态**：首次运行后弹出的雀魂网页需要扫码登录；浏览器 profile 在 `browser_data/`（已加入 `.gitignore`，**请勿提交**）。
- **牌谱/日志**：运行后生成在 `logs/`（同样已 gitignore）。

### 3. 启动
双击 `启动器.bat`，选择档位：
| 选项 | 说明 |
|---|---|
| `[1]` | 稳妥配置（akochan，规则全关的基准档） |
| `[2]` | 实验版：新规则全开 + akochan 引擎接管出牌 |
| `[3]` | 工作版日麻分析器（基础版） |
| `[5]` | 实验版：副露家威胁权重上提 |
| **`[6]`** | **Mortal 深度学习版**（PyTorch + S42 权重，四人南/半庄口径） |
| **`[7]`** | **Mortal 四人东 GRP 专精版**（四人东 RL 微调权重，仅东风战） |

启动后浮窗（「雀魂助手」）上可以切：`☑自动出牌`、`☑自动匹配`、房间档位（银/金/玉）、`☑解锁`、`🎬录制`（录制匹配流程）等。

### 4. 常用配置与环境变量
- `auto_config.json`：`auto_play` / `auto_match` / `room_mode`（`silver` / `gold` / `jade`）/ `local_unlock`。
- 常用环境变量（均在代码内有默认值）：
  - `ZSMJ_ENGINE=mortal|akochan`、`ZSMJ_MORTAL_WEIGHTS`、`ZSMJ_MORTAL_DEVICE`、`ZSMJ_MORTAL_DIR`
  - `ZSMJ_AKOCHAN=0/1`、`ZSMJ_AKOCHAN_DIR`、`ZSMJ_AKOCHAN_BIN`
  - `ZSMJ_LOCAL_UNLOCK=0`（关解锁）、`ZSMJ_DT_SHADOW=0`（关 dt 影子采集）、`ZSMJ_HUMAN_DELAY=0`（关拟人延迟）
  - `ZSMJ_LAG_ASSIST=0`（读卡顿辅助，默认关闭）

---

## 🔐 解锁皮肤 / 角色 / 装扮（`majsoul_local_unlock.js`）说明

- **做什么**：在 WebSocket 收包回调里拦截 `lq.Wrapper`，对服务器下发的展示用响应（如 `ResFetchInfo`、`ResCharacterInfo`、`ResBagInfo`、`ResTitleList`、`ResCommonView`、`ResLogin` 等）做**本地改写**，把角色/皮肤/装扮/称号等解锁标记改为本地可见。
- **不做什么**：不发送任何伪造/越权请求到服务器，不修改服务器数据；仅影响当前客户端显示，刷新/换设备后仍以本地注入为准。
- **怎么用**：
  1. 默认跟随主程序：页面初始化脚本注入（`majsoul_interceptor.py` → `add_init_script`），浮窗 `☑ 解锁` 实时开/关（`ZSMJ_LOCAL_UNLOCK=0` / `auto_config.json` 的 `local_unlock: false` 可关）；
  2. 也可单独作为 Tampermonkey UserScript 安装在浏览器里；
  3. 页面内 `localStorage.ms_unlock_cfg` 可微调范围（详见脚本顶部注释）。
- **调试**：`window.__MS_UNLOCK_API` / `window.__MS_UNLOCK_STATS`。

---

## 🙏 致谢 / Credits

本项目的完成离不开以下开源项目与社区工作，在此致谢：

- **[Equim-chan/Mortal](https://github.com/Equim-chan/Mortal)** — 世界级日麻 AI 与训练框架（`libriichi` / Mortal v4）。本项目的 Mortal 引擎接入、`vendored/engine.py`、`vendored/model.py`、`lib/libriichi.pyd` 及部分评估思路均来自/基于它（**AGPL-3.0**）。S42 等权重为在此基础上的微调/再训练产物，不随仓库分发。
- **[critter-mj/akochan](https://github.com/critter-mj/akochan)** — 经典日麻牌效/何切引擎，本项目默认的本地引擎（`.workbuddy/akochan_src/` 的 source/二进制/参数）。
- **[Avenshy/MajsoulMax](https://github.com/Avenshy/MajsoulMax)** — 雀魂解锁全角色/皮肤/装扮的思路与参考实现（本地解锁脚本思路来源；本仓库未包含其任何代码或资源）。
- **《雀魂》(Mahjong Soul) / Catfood Studio** — 游戏本体与协议、素材版权归其所有；`liqi.proto` 等协议定义仅用于本地互操作研究。
- **Python 生态**：PyTorch、NumPy、Pillow、Playwright、zstandard、psutil、fontTools 等。
- 以及所有在日麻 AI / 开源社区分享牌谱、工具、评测数据的朋友们。

完整第三方许可证与声明见 [CREDITS.md](CREDITS.md)。

## 📜 许可证
- 本项目整体以 **GNU AGPL-3.0** 发布（原因：仓库包含来自 Equim-chan/Mortal 的衍生代码 `vendored/engine.py`、`vendored/model.py` 与 `libriichi` 编译产物，需与其许可证保持兼容）。见 [LICENSE](LICENSE)。
- 第三方组件（Mortal / libriichi / akochan 等）归各自作者所有，遵循各自许可证。

## 📦 发布包（releases/）
旧版仓库只有 v3.x 的安装包（已归档到 `legacy/v3/`）。当前版本可通过 `scripts/pack_release.py` 重新生成：
- `releases/日麻记牌器增强版_v3.10.0_轻量源码包_20261221.zip`：主程序 + 拦截器 + 解锁 + 文档 + `.workbuddy` 脚本（不含二进制引擎与权重）
- `releases/日麻记牌器增强版_v3.10.0_完整包_20261221.zip`：在轻量包基础上附带 `.workbuddy/akochan_src` 引擎与 `.workbuddy/mortal/lib/libriichi.pyd`（**仍不含 Mortal 权重 `*.pth` 与登录态**，需按上文自行放置）
> 解压后直接双击 `启动器.bat`；首次启动需扫码登录雀魂。

## ⚠️ 免责声明
1. 本项目仅供**学习、研究与个人娱乐**，不得用于任何商业用途或破坏游戏公平性的行为。
2. 使用自动化/第三方工具违反《雀魂》用户协议，可能导致**账号封禁**，由使用者自行承担。
3. 「本地解锁」仅修改本机客户端显示，不修改服务器数据；请勿将修改后的截图/内容用于欺骗他人。
4. 仓库中**不包含**任何账号密码、cookie、`browser_data/` 登录态、`logs/` 对局日志、模型权重或私人数据；如自行收集牌谱/日志，请自行注意隐私与合规。

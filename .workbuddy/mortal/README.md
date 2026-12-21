# Mortal 引擎管道（.workbuddy/mortal）

把 Mortal（PyTorch + libriichi）封装成与 akochan `system.exe pipe` 完全一致的
stdin/stdout JSON-Lines 子进程，主程序通过 `ZSMJ_ENGINE=mortal` 切换，其余
决策链、否决层、宝牌修正、断线重放全部复用现有逻辑。

## 目录

| 路径 | 内容 |
|---|---|
| `mortal_pipe.py` | 管道适配器（协议见下） |
| `accept_replay.py` | 离线验收：用 `logs/ako_record_*.jsonl` 真实对局回放 |
| `lib/libriichi.pyd` | libriichi（Rust/PyO3，abi3）扩展 |
| `lib/riichi.dll` | 同上运行期 DLL（与 pyd 同名逻辑，py 加载 pyd 时不需要手动拷） |
| `vendored/model.py` / `engine.py` | Mortal V3 网络与推理引擎（MIT，来自 Equim-chan/Mortal） |
| `mortal_298k.pth` | 社区复训权重（v4 架构 192ch×40blk，约 130MB） |

## 权重与源码来源

- 源码：`https://github.com/Equim-chan/Mortal`（main 分支已是 Python+PyTorch V3）。
  旧 Rust `mortal` 二进制的 `MORTAL_REVIEW_MODE` 协议仍保留，但官方权重从不公开。
- 权重：HuggingFace `VoidShine/mortal-298k`（Tenhou 高段 2025-2026 牌谱复训，
  与 mjai.ekyu.moe 相似度 83-92%）。下载后放成 `mortal_298k.pth` 即可，
  也可用 `ZSMJ_MORTAL_WEIGHTS=<path>` 指向别处。
- libriichi 构建（本轮产物已就位，重建时才需要）：
  ```
  PYO3_PYTHON=<uv 管理的 py3.12> cargo build --release -p libriichi \
    --target x86_64-pc-windows-gnu --features abi3
  ```
  abi3 产物在 Python 3.14 运行时可正常 import（`import libriichi`）。
  构建需要 mingw64 gcc 在 PATH（autocfg 探测 C 编译器）。

## 协议（与 `_ako_ask` / `_ako_peek_reaction` 对齐）

输入（stdin，每行一个 JSON）：

- `{"type":"start_game","kyoku_first":4,"aka_flag":true}`
  - `kyoku_first=4`（四人东）：把 `start_kyoku.bakaze=="E"` 改写成 `"S"`
    再喂给 libriichi —— Mortal 权重按半庄训练，东1-东4 会被当成中盘；
    映射成南1-南4 才是"最后四局"（All Last 逻辑正确）。
  - `kyoku_first=0`（半庄）：原样喂入。
- 标准 mjai 事件：`start_kyoku` / `tsumo` / `dahai` / `pon` / `chi` /
  `daiminkan` / `ankan` / `kakan` / `reach` / `reach_accepted` / `dora` /
  `end_kyoku` / `end_game`。牌名 `5mr/5pr/5sr`、字牌 `ESWNPFC`，
  `start_kyoku.tehais` 座位 0 实牌、其余 `?`。
- `{"type":"__ask"}`：输出最优动作单行数组
  - 打牌 `[{...dahai...}]`、立直 `[reach, dahai]`、副露/杠/和/过单事件。
- `{"type":"__ask2"}`：输出按 q 从高到低的候选 `[{"moves":[...],"score":q}, ...]`
  （`_ako_ranked_first` 用它区分"评估后拒杠"与"候选表里没杠"）。

**stdout 只写字面协议行**，所有日志走 stderr，绝不污染问答通道。

## 设计要点

- 主 Bot 逐事件增量 feed，每个能行动的事件当场推理并缓存（决策延迟不被
  `__ask` 放大）；`__ask` 只取缓存，除非 feed 后又有新事件才重放校准。
- 立直是两步：`get_reaction` 只回 `{"type":"reach"}`，配对的切牌用
  **影子 Bot** 重放当前事件流后 feed `reach` 得到，因此
  `[reach, dahai]` 一步给出且主 Bot 状态不被污染（本地若否决立直也不会错位）。
- `mirror_update()` 维护一份 `PlayerState` 镜像：喂入非法事件时自愈
  （真实日志里出现过漏发我方 tsumo 的记录：`dahai` 触发
  `discard X from void`，镜像自动补一张 `tsumo` 后重试），其它异常事件
  跳过并记录，单个脏事件不会毒掉整局。
- 输出前用镜像 `validate_reaction` 复核，绝不把非法动作发给主程序。
- 单处理器上批次 1 推理实测：GPU fp32 p50≈18ms、p90≈17ms（进程内）；
  端到端 `__ask` 延迟 p90≈17ms、均值≈6ms。首次加载模型+CUDA 约 3-5 秒，
  主程序在自动出牌开启后就会预先启动管道，并在对局结束时复用同一进程
  （`start_game` 重置），不重复加载模型。

## 用法

- 启动器 `[6] Mortal 深度学习版`（GBK/CRLF，勿另存为 UTF-8），或手动：
  ```
  set ZSMJ_ENGINE=mortal
  set ZSMJ_AKOCHAN=1
  set ZSMJ_AKO_ONLY=1
  python 日麻记牌器增强版.py
  ```
- 回滚到 akochan：[2] 启动即可（`ZSMJ_ENGINE` 在启动器顶部 reset 块被清空）。
- 可调 env：`ZSMJ_MORTAL_WEIGHTS`、`ZSMJ_MORTAL_DEVICE`（`cuda`/`cpu`）、
  `ZSMJ_MORTAL_AMP=1`（半精度，本机实测更慢，不建议）、
  `ZSMJ_MORTAL_THREADS`（CPU 线程，默认 4）、`ZSMJ_MORTAL_DEBUG=1`（每事件耗时到 stderr）。

## 离线验收

```
python -I .workbuddy/mortal/accept_replay.py --games 20
```

指标：0 报错 / 0 超时 / 0 非法动作（牌必在手、立直必为可立、暗杠副露格式
可被 `_ako_ask` 解析）；单步耗时 p90 < 50ms；记录本身损坏（如漏发摸牌）
的局会标 `broken_records` 并跳过合法性断言，不当作引擎错误。


## 免费语料（2026-12-14 实测）

来源：HF `nikketryhard/tenhou-houou-mjai`（本机直连 huggingface.co 不通，
用 `hf-mirror.com` 可达）。每个分片是未压缩 tar，内含 `&lt;id&gt;.mjai.json.zst`
（zstd 压缩的 mjai JSONL，每局 1000-1600 行）。

| 已下载（`data/`） | 大小 | 局数 |
|---|---|---|
| `majsoul-jade-2026.tar`（雀魂玉之间） | 612MB | 86,222 |
| `majsoul-throne-2026.tar`（雀魂王座之间） | 170MB | 23,182 |
| `tenhou-houou-2026.tar`（天鳳鳳凰） | 87MB | 12,188 |
| 2025 三片（后台） | 约 9.4GB | 数十万 |

★**全部是半庄**：throne-2026 全量扫描 22,576 局 `kyoku_first` 全为 0（east4=0）；
tenhou-houou-2026 抽 3,928 局同样 0。公开的高段语料没有四人东对局。★

其他可选（未下载）：`hhim8826/tenhou-houou-mjai`（6.75GB parquet 分片）、
`mitsutani/tenhou-houou-sequences`（40GB 序列格式）、
`1nfrared218/tenhou-mjai-riichi-training`（webdataset）、
`tenhou-original-xml.tar.zst`（18.6GB，2009-2025 SQLite 源库）。
archive.org / api.github.com / raw.githubusercontent.com 本机不可达。

权重：公开可用的 Mortal 权重只有 `VoidShine/mortal-298k`（HF 镜像上没有第二份
v4 权重）；官方权重不公开。

## 四人东样本（make_east4.py）

公开语料全是半庄 ⇒ 把半庄对局截到东4 结束、`start_game.kyoku_first` 改成 4，
得到东场语义样本（东1-东4 牌河/分数真实，东4 在样本里当末局）。

- 生成：`python -I make_east4.py --tar data/majsoul-throne-2026.tar --count 2000 --out data/east4`
- 校验：`python -I make_east4.py --validate data/east4`（用 mortal_pipe 复算，非法动作计数）
- 实测：throne-2026 抽 40 局 → 2,650 个决策点，bad=0。
- 配套：`data_scan.py` 扫分片统计房间/东场/半庄比例。

真正的东风场自博弈：libriichi arena 支持 `length=4`
（`libriichi/src/arena/game.rs:13` "8 for hanchan and 4 for tonpuu"），
可用于 RL 微调生成东场对局。历史对局记录只适合当考卷（`exam_today.py`），
不适合做监督训练——记录里没有对手 Wait/意图。


## 可选权重（2026-12-14 实测 hf-mirror 可下）

| 权重 | 路径 | 说明 |
|---|---|---|
| Mortal v4 298k（默认） | `mortal_298k.pth` | 社区复训，v4 192ch×40blk |
| Mortal v4 582.5k | `weights/mortal_582500.pth` | 同架构、训练步数约 2 倍，含 config/steps |
| Mortal v4 S42 | `weights/s42-inference.pth` | 高段雀魂+天凤微调 8k 步；去训练态（仅 mortal+dqn，无 config，加载器按 v4/40/192 兜底） |

切换：`set ZSMJ_MORTAL_WEIGHTS=<绝对路径>`（启动器 [6] 已按选定权重设置；换权重不用改代码）。
加载器 `mortal_pipe.load_weights()` 对缺 config 的权重按 v4/40blk/192ch 兜底。

## 浮窗显示（Mortal 逻辑）

- 标题栏：`🧠 Mortal v4 · <权重>`（akochan 档显示 `🧠 akochan`）。
- 推荐区标题：`🧠 推荐出牌 · Mortal v4`。
- **大字位只显示两样**：推荐打出的牌（`👉打出: X`）和副露/无役提醒
  （可碰/可吃/可杠/流局，闪烁让位于提醒）；详细分析框（向听/进张/路线/
  理由那 12 行）已不再显示。
- 大字下保留一行引擎逻辑：首选牌 + 引擎前三候选 q 值
  （如 `5万（改 1筒） ｜ 5万 +0.42 · 1筒 -0.93 · 9条 -1.20`）；
  q 为模型原生顺位点价值，只能在同一模型内比较，不是胜率/点数 EV。
- 「🎬录制 / ⏹停录」不再显示（匹配已改为直发帧，录制入口只在旧代码里保留）。
- 工作日志里 `[AKO]` 前缀在 Mortal 档显示为 `[Mortal]`（日志文件原样保留 AKO 便于 grep）。
- 数据来源：`__ask` 回复里附带 `ranked`（管道直接复用已算好的 meta，零额外推理）。


## 权重排名（2026-12-14，王座 40 局 × 4 座 = 20,130 张人类出牌）

| 权重 | 与王座人类一致率 | 点炮点上换牌 | 今日考卷（1525 决策） |
|---|---|---|---|
| 298k | 76.6% | 68/221 | 70.7% |
| 582500 | 77.0% | 61/221 | 70.6% |
| **S42（默认）** | **77.4%** | 61/221 | **71.3%** |

- 排名工装：`rank_weights.py --tar data/majsoul-throne-2026.tar --games 40 --weights ...`
  （4 座共享一个引擎，逐事件喂入，人类出牌处比较 top1；立直用影子回放取宣言牌）
- 结论：S42 在高段人类一致率上最好（+0.8pp vs 298k，≈2.7σ；+0.4pp vs 582500，≈1.3σ），
  且专门用雀魂高段+天凤微调，最贴近本部署；**启动器 [6] 已默认**
  `ZSMJ_MORTAL_WEIGHTS=%~dp0.workbuddy\mortal\weights\s42-inference.pth`。
- 「点炮点上换牌」只表示引擎不会打那张，不等于换的牌一定安全，别当强度指标读。

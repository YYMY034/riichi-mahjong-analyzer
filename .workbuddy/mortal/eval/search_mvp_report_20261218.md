# Critical-Hand Batched Rollout Search MVP 报告（2026-12-18）

- 生成时间: 2026-12-18 13:45:02
- 边界: 未修改 `日麻记牌器增强版.py` / `启动器.bat` / `mortal_pipe.py` / `weights/s42-inference.pth`；全部新代码在 `.workbuddy/mortal/search_mvp/`，零注释；单进程独占 RTX 5060 8GB。
- 冻结模型: 原版 Mortal v4 S42（`weights/s42-inference.pth`）。

## 结论

- Stage 0 可行性: **PASS** — 四家 `PlayerState` 采样世界重建成功；K=32/M=2/H=4 全 S42 对手推演 793 ms（含叶节点），低于 2500 ms。
- Stage 1 约束采样: **PASS** — 立直对手听牌率 0.1% → 100.0%；立直等待并集覆盖 0.0% → 94.4%；tile LL -40.628 → -40.326；K=32 采样约 10.7 ms。
- Stage 2 搜索引擎: **PASS** — 200 个临界状态搜索延迟均值 139.1 ms / p90 323.2 ms / max 602.2 ms，低于 2500 ms；α=0.3/0.5/1.0 改选率 2.5% / 9.0% / 45.5%，选择 α=0.5。
- Stage 3 400 局快筛: **FAIL** — 配对 PTS 差 -0.0350（95% CI [-0.1823, +0.1123]，p=0.6414）；触发率 4.7%，触发延迟 p90 229.1 ms，正常分支 p90 0.018 ms（内部）。
- 按 Stage 3 门槛（快筛 pt>+0.03 且 p90≤2500ms）立即停止；**未运行 2000/5000 局正式评测**，不上线，不改线上策略。

## Stage 0 可行性/计时

- 中盘注入: 公开牌谱 + 我方 `PlayerState` 手牌 → 采样对手当前手牌 → 考虑摸切（tsumogiri）与鸣牌消耗的 13+摸牌槽位分配 → 四家 `PlayerState` 回放。57 个摸牌决策点全部重建手牌一致；单世界四家回放均值 0.298 ms / 最大 0.547 ms。
- 原始 arena 日志含隐藏字段（实测检测 7958 次）；`parse_public_history` 在进入采样/搜索前剥离对手手牌、对手摸牌与里宝牌，搜索路径只使用公开事件 + 我方手牌。
- 基线 S42: 2 局东风（329 决策）总耗时 20.2 s；单决策均值 31.97 ms，p90 39.23 ms，编码均值 2.09 ms，前向均值 29.88 ms。
- 全 S42 对手 K=32/M=2/H=4 推演: total 792.96 ms（sampling 0.72 / replay 12.70 / rollout 728.23 / leaf 50.38；4 batches / 256 states）；低于 2500 ms。

## Stage 1 约束对手手牌采样（200 临界状态全明牌验证）

- 数据: 590 局 mjson 中前 4 局扫描 992 个决策点，选 200 个临界状态（35 个含对手立直）；K=32；采样器只在搜索内部使用公开信息。

| 指标 | Uniform | Constrained |
|---|---:|---:|
| 立直对手听牌率 | 0.0008680555555555555 | 1.0 |
| 立直等待世界命中率 | 0.0 | 0.1111111111111111 |
| 立直等待 Precision | 0.0 | 0.06607349537037038 |
| 立直等待 Recall | 0.0 | 0.0954861111111111 |
| 立直等待并集覆盖 | 0.0 | 0.9444444444444444 |
| 手牌牌种覆盖率 | 0.9998597672135745 | 0.9992988360678726 |
| 整手精确命中率 | 0.005 | 0.005 |
| Tile LL/状态对手 | -40.62817847136461 | -40.32598130002494 |
| Tile KL/状态对手 | 1.2510358682615985 | 1.2211371668973807 |
| 采样耗时/世界 ms | 0.0347077037076815 | 0.3340026406385732 |
| 采样耗时 p95 ms | 0.049372523368219845 | 0.4400862752372632 |

- 结论: 立直约束（构造式听牌）与牌河/宝牌权重带来明确提升；非立直手牌提升较温和（LL/KL 小幅改善），精确整手命中率未变（0.5%）。K=32 采样约 10.7 ms，远低于 150 ms。

## Stage 2 SearchMortalEngine MVP

- 架构: `engine_type=mjai-log` 获取公开事件流 + `PlayerState`；正常分支 S42 单次批前向直出；触发时 `parse_public_history` 清洗后走约束采样 + 4 家状态重建 + H=4 推演 + S42 叶节点 Q。
- 触发条件: 原门槛 `q_gap<0.35` 或 `对手立直且 q_gap<0.60`；实际 3059 决策中原始触发 12.1%，不满足 95% 正常预算，因此追加“高影响”门（对手立直分支或 `shanten<=1`），触发降至 4.71%，正常分支约 95.3%。
- 最终配置: M=2, K=32, H=4, α=0.5, q_gap=0.35, q_gap_ri=0.60, 约束采样。
- 200 临界状态延迟: mean 139.1 ms / p50 85.7 / p90 323.2 / p95 379.3 / p99 525.1 / max 602.2 ms。
- α 扫描: α=0.3 改选 2.5%，α=0.5 改选 9.0%，α=1.0 改选 45.5%；α=1.0 噪声过大，选 α=0.5。
- 推演备注: 最终快筛为控制耗时采用“对手中间回合 tsumogiri + 我方下一决策 S42 叶节点 Q”；Stage 0 已验证全 S42 对手模式也低于 2.5s。

## Stage 3 同牌山配对 Arena 快筛（400 局）

- 配置: seeds=200（每 seed 两局同牌山拆分 A/B，共 400 局），长度=8 半庄，seed_start=130000，seed_key=12648430。
- 结果: pair_diff_pt=-0.0350，95% CI [-0.1823, +0.1123]，z=-0.466，p=0.6414；挑战者名次分布 [206, 188, 199, 207]，冠军 [194, 212, 201, 193]；平均顺位 2.509 vs 2.491。
- 和了/放铳/立直/副露率: 挑战者 0.2175 / 0.0906 / 0.1975 / 0.4569；冠军 0.2197 / 0.0880 / 0.2000 / 0.4587。
- 搜索统计: decisions 129226，triggered 6133（4.7%），changed 468，errors 0；正常内部 p50/p90/p95 0.011/0.018/0.026 ms；触发 p50/p90/p95/p99/max 79.6/229.1/338.3/618.4/2323.3 ms。
- Stage 3 门槛: pt > +0.03 且 p90 ≤ 2500 ms ⇒ **FAIL**。
- 立即停止，不进入 2000/5000 局正式评测，不接入线上。

## 产物

- `.workbuddy/mortal/search_mvp/search_core.py`
- `.workbuddy/mortal/search_mvp/actions.py`
- `.workbuddy/mortal/search_mvp/sampler.py`
- `.workbuddy/mortal/search_mvp/rollout.py`
- `.workbuddy/mortal/search_mvp/search_engine.py`
- `.workbuddy/mortal/search_mvp/stage0_probe.py`
- `.workbuddy/mortal/search_mvp/stage0_rollout_probe.py`
- `.workbuddy/mortal/search_mvp/stage1_sampler.py`
- `.workbuddy/mortal/search_mvp/stage1_sampler_result.json`
- `.workbuddy/mortal/search_mvp/stage2_validate.py`
- `.workbuddy/mortal/search_mvp/stage2_validate_result.json`
- `.workbuddy/mortal/search_mvp/stage3_arena.py`
- `.workbuddy/mortal/search_mvp/stage3_fast400.json`
- `.workbuddy/mortal/eval/search_mvp_report_20261218.json`
- `.workbuddy/mortal/eval/search_mvp_report_20261218.md`

## 方法与限制

- 搜索使用公开牌谱 + 采样世界重建四家 `PlayerState`；未把原始 arena 日志中的隐藏手牌/摸牌用于决策。
- 最终 400 局快筛为控制整体耗时采用快速对手模型（对手中间回合 tsumogiri；我方叶节点 S42 Q）；全 S42 对手推演仅用于 Stage 0/1 计时与冒烟验证。
- 终局（和了/流局）在推演中用固定代理值（我方和了 +1.5、我方放铳 -1.5、对手自摸 -0.4 Q 单位），未计算符数/役种精确点数。
- 推演未建模中途鸣牌/副露反应；只处理立直事件、摸切、荣和/自摸终局与下一巡叶节点。
- 未复刻 S42 的 quick_eval 与 all-last 规则和了守门；正常出牌与原版 S42 的微小差异来自该实现细节。
- 400 局快筛的 p90 与触发延迟来自引擎内部计时；arena 多局并发时的墙钟共享前向会放大，单局线上口径更接近 Stage 2 的 200 状态结果。


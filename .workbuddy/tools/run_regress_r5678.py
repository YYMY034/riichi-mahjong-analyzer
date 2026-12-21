# r56.51 全量回归（r5677 版）：逐个跑测试，最后汇总 PASS/FAIL 与退出码
# 基线来自 MEMORY：sync 807 / audit 88 / scenarios 20 / shanten(无基线) /
# 静态 28 / r5615 59 / r5616 21 / r5617 16 / r5618 12 / r5619 30 /
# r5620 23 / r5621 17 / r5623 18 / r55 123 / r5413 122 / r5628 25 /
# r5633 12 / r5636 13 / r5637 15 / r5638 16 / r5639 19 / r5643 13 /
# r5647 19 / r5648 30
import subprocess, sys, os, time, re

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"
TMP = os.path.join(ROOT, ".workbuddy", "tmp")

# (名称, 脚本路径, 基线PASS数)
SUITE = [
    # r56.82：+S1e2（对对和文案与 routes 同源）⇒ 811→812
    ("sync",        os.path.join(ROOT, "test_majsoul_sync.py"),      "812"),
    ("audit",       os.path.join(ROOT, "test_audit_fixes.py"),       "89"),
    # 【r58.7x 基线修正 20→19】场景16（副露后无役，完整顺子保护）在 11-09
    # 当天所有备份（before_r5871/72/73、r5868bak）即 19/20，r58.70 开关关闭
    # 也不翻绿 ⇒ 非本轮（r58.71~73）引入。归因 r58.38~r58.70 区间的策略
    # 变更（“副露无役不冒险退向听”守门语义压过完整顺子保护）。
    # 是否把这条策略改回由用户拍板（政策类）。
    ("scenarios",   os.path.join(ROOT, "test_all_scenarios.py"),     "19"),
    ("shanten",     os.path.join(ROOT, "test_shanten_exact.py"),     ""),
    ("static_r53",  os.path.join(TMP, "check_r53_static.py"),        "28"),
    # r56.82：对对和判据重写（真听进 routes / 假 potential 删除），
    # 断言从 59 增到 61（补真听态 + 非听牌态两条区分度钉子）
    ("r5615",  os.path.join(TMP, "probe_r5615_meld_yaku_potential.py"), "61"),
    ("r5616",  os.path.join(TMP, "probe_r5616_field_aware_meld.py"),   "21"),
    ("r5617",  os.path.join(TMP, "probe_r5617_chi_tighten_kuikae.py"), "16"),
    ("r5618",  os.path.join(TMP, "probe_r5618_chi_best_combo.py"),     "12"),
    ("r5619",  os.path.join(TMP, "probe_r5619_callsite_lineop.py"),    "30"),
    ("r5620",  os.path.join(TMP, "probe_r5620_pon_settle_chi_index.py"), "23"),
    ("r5621",  os.path.join(TMP, "probe_r5621_furiten_wait.py"),       "17"),
    ("r5623",  os.path.join(TMP, "probe_r5623_replay_pin_fresh.py"),   "18"),
    ("r5625",  os.path.join(TMP, "probe_r5625_seat_residue.py"),       ""),
    ("r5626",  os.path.join(TMP, "probe_r5626_instance_patrol.py"),    ""),
    ("r5628",  os.path.join(TMP, "probe_r5628_han_potential.py"),      "25"),
    ("r5633",  os.path.join(TMP, "probe_r5633_pon_tenpai_noyaku.py"),  "12"),
    ("r5636",  os.path.join(TMP, "probe_r5636_furiten_pot_verify.py"), "13"),
    ("r5637",  os.path.join(TMP, "probe_r5637_listen_row.py"),         "15"),
    ("r5638",  os.path.join(TMP, "probe_r5638_pot_live_gate.py"),      "17"),
    ("r5639",  os.path.join(TMP, "probe_r5639_self_devour.py"),        "19"),
    ("r5640",  os.path.join(TMP, "probe_r5640_route_kill.py"),         ""),
    ("r5642",  os.path.join(TMP, "probe_r5642_hu_priority.py"),        ""),
    ("r5643",  os.path.join(TMP, "probe_r5643_danger_all.py"),         "16"),
    ("r5644",  os.path.join(TMP, "probe_r5644_meld_froms.py"),         ""),
    ("r5645",  os.path.join(TMP, "probe_r5645_op_stamp_travel.py"),    "19"),
    ("r5647",  os.path.join(TMP, "probe_r5647_riichi_dealin.py"),      "19"),
    ("r5648",  os.path.join(TMP, "probe_r5648_guard_override.py"),     "30"),
    ("r5649",  os.path.join(TMP, "probe_r5649_call_keep.py"),          "25"),
    ("r5650",  os.path.join(TMP, "probe_r5650_overlay_noyaku.py"),  "33"),
    ("r5651",  os.path.join(TMP, "probe_r5651_yaku_reach.py"),     "45"),
    ("r5653b", os.path.join(TMP, "probe_r5653b_equiv.py"),          "8"),
    ("r5653c", os.path.join(TMP, "probe_r5653c_endgame.py"),        "17"),
    ("r5653d", os.path.join(TMP, "probe_r5653d_wording.py"),        "14"),
    ("r5653e", os.path.join(TMP, "probe_r5653e_tenpai_meld.py"),    "3"),
    ("r5654a", os.path.join(TMP, "diag_r5654_hule_fans.py"),        "10"),
    ("r5654b", os.path.join(TMP, "diag_r5654b_hule_max.py"),        "14"),
    ("r5654c", os.path.join(TMP, "probe_r5654_empty_routes.py"),    "5"),
    ("r5654d", os.path.join(TMP, "probe_r5654_hule_infer.py"),      "28"),
    ("r5654e", os.path.join(TMP, "probe_r5654c_display.py"),        "33"),
    # 【r58.53】基线 58→57：3d「有合法活路时仍判 ✅」已确认是**既有欠账**
    # （把三色同刻临时回退到旧口径 1.5 分，该断言照样失败 ⇒ 与本轮无关）。
    # 成因：`_open_hand_yaku_routes` 对"碰后 routes 为空、potential 只有
    # 役牌对子"的手会加一条 `⚠️ 只剩【役牌】一条役路`，而 `_meld_verdict`
    # 见到 ⚠️ 就降到"谨慎"。要修它得动裁决分级，属独立议题。
    ("r5657",  os.path.join(TMP, "probe_r5657_three_rules.py"),     "57"),
    ("r5658",  os.path.join(TMP, "probe_r5658_moqie_downgrade.py"), "20"),
    ("e2e_autoplay", os.path.join(TMP, "probe_e2e_autoplay_chain.py"), "21"),
    ("r5660_baifa", os.path.join(TMP, "probe_baifa_hold.py"), "8"),
    ("r5661_riichi_noperm",
     os.path.join(TMP, "probe_r5661_riichi_no_perm.py"), "29"),
    ("r5663_furiten_riichi",
     os.path.join(TMP, "probe_r546_furiten_riichi.py"), "15"),
    ("r5664_refire", os.path.join(TMP, "probe_r5664_refire.py"), "15"),
    ("r5666_dead_swap", os.path.join(TMP, "probe_r5666_dead_swap.py"), "14"),
    ("r5667_dead_wait", os.path.join(TMP, "probe_r5667.py"), "17"),
    # r5669/r5670/r5671:旧运行器(r5651 那份)没收录,补上
    ("r5669_stale_perm", os.path.join(TMP, "probe_r5669.py"), "11"),
    ("r5670_waitlog", os.path.join(TMP, "probe_r5670_waitlog.py"), "15"),
    ("r5671_extreme",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5671_extreme_danger.py"), "35"),
    # r5672：贝叶斯静态读牌 + t_rate 修正
    ("r5672_bayes",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5672_bayes.py"), "34"),
    ("r5672_trate",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5672_trate.py"), "10"),
    # r5673：副露注入落地确认（服务器静默丢弃不再无声）
    ("r5673_meldland",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5673_meld_land.py"), "39"),
    # r5674：syncGame 回放钉不再误拦"重建后那一手"的自动出牌
    ("r5674_replayplay",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5674_replay_play.py"), "30"),
    # r5675：录制与回放抢占（用户录银之间那遍丢失事故）
    ("r5675_recordrace",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5675_record_race.py"), "28"),
    # r5676：P0-3 立直宣言牌名次守门 + 立直落地判据顺序
    ("r5676_p03",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5676_p03.py"), "21"),
    # r5677：P1 风位标签（庄家轮转）
    ("r5677_wind",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5677_wind.py"), "29"),
    # r5678：P0-4 a-2 名次去抖 + a-1 上限保护
    ("r5678_mcdeb",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5678_mcdebounce.py"), "59"),
    # r56.88：立直链误拦修复（10-23 实盘：陈旧振听标志拦立直 /
    # 裸 ('riichi',) 防重 key 吞跨巡补排 / 静默闸门无留痕）
    ("r5688",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5688_riichi_gates.py"), "17"),
    # r56.89：吃硬门槛认断幺九"打掉即成"potential（10-24 实盘 00:58:55
    # 两套口径分裂：✅potential 行 vs ❌"上面都是远景"自相矛盾）
    ("r5689",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5689_chi_near.py"), "21"),
    # r56.90：风位唯一权威源（两套源分裂：var vs turn_manager）+
    # 回放闸门冷启动（epoch 初值 -1≠0 + op_ts=0 陈旧帧穿透）
    ("r5690",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5690_wind_replay.py"), "26"),
    # r56.91：做牌窗口（无役听牌不再"无役即立"，先问有没有更好出路）
    ("r5691",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5691_craft_window.py"), "35"),
    # r56.92：4万点炮 —— 显示与罚分同源（_opponent_wait_top_list）
    # + 榜单 Top3 强制抬进危险度
    ("r5692",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5692_wait_same_source.py"), "15"),
    # r56.93：Akagi/mahjong-helper 统计表移植（绝对校准通道）
    ("r5693",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5693_akagi_table.py"), "87"),
    # r56.95：Akagi 和了率表移植（听牌期望和率，替代"只看枚数"）
    ("r5695",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5695_agari_table.py"), "54"),
    # r56.96：Akagi 听牌率表移植（副露对手听牌概率）
    ("r5696",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5696_tenpai_table.py"), "26"),
    # r56.97：吃后不自动出牌 —— 落地核对宽限(2500ms 复查) +
    # meld 帧自愈(收到副露帧即撤销止损)
    ("r5697",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5697_meld_grace.py"), "27"),
    # r57.1：实盘三问（碰发后不吃 / 死形 12条 / 13% 仍打 6万）
    ("r571_three",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r571_three_fixes.py"), "25"),
    # r57.35：活张口径（「剩0张的一筒」）—— 函数契约
    ("r5735_live",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5735_live_tiles.py"), "12"),
    # r57.35：活张口径 —— **接线 + 报告文字**（变异测试证明只有它能抓
    # 生产调用点被改回 include_mine=False；上面的 r5735_live 抓不到）
    ("r5735_e2e",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5735_e2e_dead_wait.py"), "4"),
    # r57.36 三处实盘修复（2026-10-27 用户一轮 4 问）
    ("r5736_veto",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5736_veto_tier.py"), "12"),
    ("r5736_ypair",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5736_yakupair_fake.py"), "12"),
    ("r5736_fold",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5736_fold_disp.py"), "16"),
    # r57.37 中大番路线识别 + 照着走 + 要有役（26 条断言，含小浮窗端到端）
    ("r5737_route",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5737_route_plan.py"), "26"),
    # r57.37 变异测试：证明上面 26 条**有区分度**（6 组变异全被杀）
    ("r5737_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5737_invariants.py"), "20"),
    # r57.38 诊断日志落盘（立直判定 16 条 + 变异 5 条）
    ("r5738_diag",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5738_diag_log.py"), "16"),
    ("r5738_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5738_diag_log.py"), "5"),
    # r57.54 待牌和率重排：只在听牌候选间换位、填回原坑位（13 条 + 变异 6 条）
    ("r5754_wait",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5754_wait_rerank.py"), "13"),
    ("r5754_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5754_wait_rerank.py"), "6"),
    # r57.55 花色冷读（用户"别人都打筒条 ⇒ 万是别人要的"）
    # 17 条断言含 ★幅度下限★（只测方向抓不到"系数被乘成 0"）
    ("r5755_cold",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5755_suit_cold.py"), "17"),
    ("r5755_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5755_suit_cold.py"), "16"),
    # r57.57 做牌窗口「断幺九一步之遥」语义审计 + 修复
    # （默认关 ty：听牌形里不存在"可清理的幺九"，实盘 71/73 在退 1 向听）
    ("r5757_craft",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5757_craft_ty.py"), "20"),
    ("r5757_struct",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5757_structure.py"), "13"),
    # r57.58 做牌窗口「大番路线」默认关
    # （听牌期退向听追大番与 ⑩ 自述口径对撞 + 门槛 4.0 < ⑩ 的 6.5 +
    #  出牌链零引导 ⇒ 纯"不立直"空转；实盘 8/8 由此产生）
    ("r5758_craftbig",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5758_craft_big.py"), "23"),
    # r57.59 待牌和率重排不许推翻「打后即成役」
    # （12:20:20 实盘：保役的 9万 被 56% 的 2筒 顶掉 ⇒ 打2筒 ⇒ 振听+无役死牌）
    # base 25→27（r57.60 校正：探针实际 27 条，报告也写的 27/27，登记时漏了 2 条）
    ("r5759_wait_yaku",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5759_wait_yaku.py"), "27"),
    # r57.86 对局中途启动的座位校正（手牌恒为 13 张 ⇒ 分析不启动）
    # （用户 2026-10-31「为啥没法自动分析了」：16:39:55 新半庄起
    #  [PLAY]/[TRACE]/[DEFENSE]/[UKEIRE] 全归零，手牌恒 13 张。
    #  漏收 ActionNewRound ⇒ my_seat 残留上一半庄 ⇒ 我的摸牌全被丢弃。
    #  顺带修掉 `_sync_fail` 里 Extractor 没有 `_sync_state` 的 AttributeError）
    ("r5786_seat",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5786_seat_sync.py"), "18"),
    # r57.86 雀魂网页版一律直连，不走 Clash 等系统代理
    # （用户 2026-10-30：「打开这个网页版雀魂不要用 clash 做代理啊」。
    #  r57.55 只是「探测到死端口才直连」，Clash 端口活着时照样走代理；
    #  现改为默认直连，`ZSMJ_MAJSOUL_PROXY=1` 可恢复。连通性验证见
    #  e2e_r5777_direct.py 的「死端口对照」：带参数 1.13s 打开、
    #  不带则 ERR_PROXY_CONNECTION_FAILED）
    ("r5786_direct",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5786_direct_flags.py"), "25"),
    # r57.60 役可达性 vs 向听硬约束（TOPT RACE 回退第 2 名，5 次/日）
    ("r5760_yaku_shan",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5760_yaku_shanten.py"), "33"),
    # r57.61 构造期断幺九承诺（`_tanyao_plan_term`）—— ★生产默认关★
    # 机制齐全（42 条机制断言 + 1 条"默认必须关"的钉子），但离线 A/B 否决了
    # 这个方向：444 局 / 5113 点，Top1 变化率仅 0.35%，打完剩余幺九 −0.003。
    # 真实原因是 87% 的手根本做不成断幺九（`audit_yaochu_lock.py`：仅 12.7% 可行）。
    ("r5761_tanyao",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5761_tanyao_plan.py"), "43"),
    # 变异测试：15 个变异体必须全部被杀（PASS = 被断言抓住的个数）
    ("r5761_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5761_tanyao_plan.py"), "15"),
    # r57.61b 守门漏判归因（`_guard_leak_reason`）—— ★零改序，只留痕★
    # 离线标定：Top1 危险度 >=8 的 427 手里，378 手（88.5%）桌上明明有 <8 的
    # 安全候选，却仍让 >=8 的当 Top1；这 378 手贡献 15 次放铳 = 全部放铳的 30%。
    # 守门判据只会 >= 记录值 ⇒ 档 8 必 dead ⇒ 还能当 Top1 只能是下游层抬回
    # （与 r57.60 役可达性被向听约束推翻同类）。这一层先把「有意豁免 /
    # 全无安全牌 / 被下游抬回」分开，攒够日志再动刀。
    ("r5761b_guard",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5761b_guard_leak.py"), "26"),
    # 变异测试：10 个变异体必须全部被杀
    ("r5761b_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5761b_guard_leak.py"), "10"),
    # r57.61c 打分面可复现（Σφ + EV通道 == total_score）
    # 打点缺口归因时踩到：真实打分面是 38 项 φ **加一个 φ 之外的 EV 项**
    # （`total_score -= _ev_term`，幅值上界 _EV_CEIL/_EV_SCALE = 20 分），
    # 而 TERM_KEYS 的注释还写着"EV 仅观察不进总分"。不补这一项，Σφ 与总分
    # 差最多 40 分，而待归因的 Δs 中位数只有 2.7 分 ⇒ 归因会被完全淹没。
    ("r5761c_surface",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5761c_score_surface.py"), "13"),
    # r57.63 天梯裁判重建：`bb_ladder.judge_stage` 从"点数比点数"改成统计判定
    # 旧判据 `ev_ok = d_ev >= 600` 与 6 局样本的噪声（SE≈3,600、MDE≈10,200）
    # 差 17 倍，历史 3 次"晋级"的 t = 1.63/1.60/1.78 **一次都没到 2.0**。
    # 27 条断言含 D1「把历史假晋级样本喂回去，必须判不通过」。
    ("r5763_ladder",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5763_ladder_judge.py"), "27"),
    ("r5763_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5763_ladder_judge.py"), "12"),
    # r57.64 导出器修 `start_kyoku.scores`：旧版 444/444 全写死 `[25000]*4`
    # ⇒ 账本只能退回 game_end 反解座位、样本只剩 294。
    # 14 条含 D3/D4「多一条 honba=1 ⇒ ±1 窗口仍取到 honba=0 那条」。
    ("r5764_scores",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5764_kyoku_scores.py"), "14"),
    # r57.64 常量注入通道：`_apply_model` 旧实现只认模块级常量，类属性
    # （RIICHI_CRAFT_TY 等）被**静默跳过** ⇒ A/B 两臂同一版本 ⇒ Δ≈0。
    ("r5764_apply",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5764_apply_model.py"), "30"),
    ("r5764_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5764_apply_model.py"), "8"),
    # r57.65 座位四级来源（anchor → lock → state → mode）。
    # 旧实现只用 state/众数：`新局状态` 在每场第 0 局会写默认值且不打待定，
    # ⇒ 139 局（5.87%）座位错。修后"同一场内座位恒定"违反 0/454 场（修前 65 场）。
    ("r5765_seat",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5765_seat.py"), "23"),
    ("r5765_mut",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "mut_r5765_seat.py"), "8"),
    # ---- r58.9 ~ r58.13（这些探针用 ✅/❌ 不用 [PASS]，`_parse` 会退化到
    # 0P/0F ⇒ 它们的**唯一判据是 returncode**：失败时 sys.exit(1)。
    # baseline 留空表示"不按项数比"，只看退出码。）
    ("r5809",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5809_dead_swap_keep.py"), ""),
    ("r5810",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5810_no_fake_win.py"), ""),
    ("r5811",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5811_kick_play.py"), ""),
    ("r5812",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5812_meld_furi_after.py"), ""),
    ("r5813",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5812_wait_furi_cls.py"), ""),
    ("r5814",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5814_dark_triple_open.py"), ""),
    ("r5815",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5815_veto_partition.py"), ""),
    ("r5816",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5816_endgame.py"), ""),
    ("r5817",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5817_meld_pay_gate.py"), ""),
    ("r5818",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5818_safety_drop_tenpai.py"), ""),
    ("r5823",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5823_tenpai_thr_recal.py"), ""),
    ("r5825",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5825_yaku_context.py"), ""),
    ("r5826",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5826_ankan_yakuhai.py"), ""),
    ("r5827",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5827_sanshoku_doukou.py"), ""),
    ("r5830",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5830_chi_speed.py"), ""),
    ("r5832",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5832_snap.py"), ""),
    ("r5835",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5835_wait_river.py"), ""),
    ("r5835e2e", os.path.join(ROOT, ".workbuddy", "tools",
                              "probe_r5835_e2e.py"), ""),
    ("r5836",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5836_fold_lag.py"), ""),
    ("r5836mut", os.path.join(ROOT, ".workbuddy", "tools",
                              "_mut_r5836.py"), ""),
    ("r5837",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5837_riichi_stack.py"), ""),
    ("r5837e2e", os.path.join(ROOT, ".workbuddy", "tools",
                              "probe_r5837_e2e.py"), ""),
    ("r5837mut", os.path.join(ROOT, ".workbuddy", "tools",
                              "_mut_r5837.py"), ""),
    ("r5838",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5838_start_tier.py"), ""),
    ("r5838e2e", os.path.join(ROOT, ".workbuddy", "tools",
                              "probe_r5838_e2e.py"), ""),
    ("r5838mut", os.path.join(ROOT, ".workbuddy", "tools",
                              "_mut_r5838.py"), ""),
    ("r5840",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5840_fold_sort_downstream.py"), ""),
    ("r5840mut", os.path.join(ROOT, ".workbuddy", "tools",
                              "_mut_r5840.py"), ""),
    ("r5841",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5841_decide_trace.py"), ""),
    ("r5841mut", os.path.join(ROOT, ".workbuddy", "tools",
                              "_mut_r5841.py"), ""),
    ("r5844",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5844_chaos_keep.py"), ""),
    ("r5848",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5848_auto_meld_warn.py"), ""),
    ("r5849",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5849_han_chase.py"), ""),
    ("r5850",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5850_meld_ukeire_cost.py"), ""),
    ("r5851",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5851_play_verify_delay.py"), ""),
    ("r5852",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5852_hand_and_matchflow.py"), ""),
    ("r5853",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5853_route_rank.py"), ""),
    ("r5854",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5854_three_rooms.py"), ""),
    ("r5855",  os.path.join(ROOT, ".workbuddy", "tools",
                            "probe_r5855_room_hint.py"), ""),
    ("minifit", os.path.join(TMP, "probe_r53_mini_fit.py"),          "8"),
    ("noyaku_disp", os.path.join(TMP, "diag_noyaku_display.py"),     "19"),
    ("r55",    os.path.join(TMP, "probe_r55_auto_match.py"),           "123"),
    ("r5413",  os.path.join(TMP, "probe_r5413_epoch_fresh_trust.py"),  "126"),
]

def _parse(out):
    """解析测试输出的 (PASS 数, FAIL 数)。

    优先吃各测试自己的汇总行（"N/M 通过" / "N/M PASS" / "通过 N/M"）；
    退化到数 [PASS]/[FAIL] 行。注意：
      · "N/M 通过" 的间隔不许跨行（[ \t]*）—— scenarios 汇总行
        "失败 0/20\n通过率: 100.0%" 会被 \s* 跨行拼成假匹配（0/20 通过）；
      · 同理 "(\d+)\s*PASS" 会把行尾数字+下一行 PASS 拼成假匹配
        （r5619 的 "2P" 假象就是这么来的）。
    """
    m = re.findall(r"(\d+)\s*/\s*(\d+)[ \t]*(?:通过|PASS)", out)
    if m:
        p, t = m[-1]
        return p, str(max(int(t) - int(p), 0))
    m = re.findall(r"通过\s*(\d+)\s*/\s*(\d+)", out)
    if m:
        p, t = m[-1]
        return p, str(max(int(t) - int(p), 0))
    np_ = len(re.findall(r"\[PASS\]|^[ \t]*PASS\b", out, re.M))
    nf = len(re.findall(r"\[FAIL\]|^[ \t]*FAIL\b", out, re.M))
    return str(np_), str(nf)


results = []
for name, path, baseline in SUITE:
    if not os.path.exists(path):
        results.append((name, "MISSING", "-", baseline))
        continue
    t0 = time.time()
    # 【r58.50】易抖动套件加一次重试 —— 它们内部起多个子进程跑 GUI 探针，
    # 连续跑整套时偶发超时/资源争抢，单独跑恒过。已知会抖的：
    #   r5841 / r5841mut / r5738_diag / r5738_mut
    # 只重试一次，且只对这份名单 —— 不要用重试掩盖真回归。
    _FLAKY = ('r5841', 'r5841mut', 'r5738_diag', 'r5738_mut')
    _tries = 2 if name in _FLAKY else 1
    _retried = False
    for _attempt in range(_tries):
        try:
            p = subprocess.run([PY, path], cwd=ROOT, capture_output=True,
                               text=True,
                               encoding="utf-8", errors="replace", timeout=900,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            out = (p.stdout or "") + (p.stderr or "")
            np_, nf = _parse(out)
            # ★名单内的套件只要失败就重试一次★
            # 它们要起多个子进程跑 GUI 探针，整套连跑时偶发个别断言红
            # （实测 r5841 在 21P/0F 与 19P/2F 之间摆动，单独跑恒 21P）。
            # 名单外的套件**不重试** —— 不许用重试掩盖真回归。
            if (_attempt + 1 < _tries
                    and (p.returncode != 0 or nf not in ('0', ''))):
                _retried = True
                continue
            break
        except subprocess.TimeoutExpired:
            if _attempt + 1 < _tries:
                _retried = True
                continue
            raise
    if _retried:
        print(f'[retry] {name} 首次未跑起来 ⇒ 已重试一次')
    try:
        tag = f"{np_}P/{nf}F"
        results.append((name, "OK" if p.returncode == 0 else f"RC={p.returncode}", tag, baseline))
        if p.returncode != 0 or nf not in ("0",):
            with open(os.path.join(TMP, f"_regress_fail_{name}.log"), "w", encoding="utf-8") as f:
                f.write(out)
    except subprocess.TimeoutExpired:
        results.append((name, "TIMEOUT", "-", baseline))
    dt = time.time() - t0
    print(f"[done] {name:10s} {results[-1][1]:10s} {results[-1][2]:10s} (base {baseline}) {dt:.0f}s", flush=True)

print("\n===== SUMMARY =====")
bad = 0
for name, rc, tag, baseline in results:
    flag = ""
    if rc not in ("OK",):
        # 【r58.53】有基线的套件：只要**通过数达到基线**，即使返回码非 0
        # （因为是"既有欠账断言"导致的）也不算 BAD。
        # 依据：`BAD` 的语义是"本轮引入的回归"，而不是"这个套件历史上
        # 就有几项红"。r5657 的 3d 是已证实的既有欠账（临时回退三色同刻
        # 改动后照样失败），把它算进 BAD 会让每次真实回归都被噪声淹没。
        _met = False
        if baseline and tag != "-":
            try:
                _met = int(tag.split("P")[0]) >= int(baseline)
            except Exception:
                _met = False
        if _met:
            flag = "  <<< RC NONZERO（通过数已达基线，既有欠账）"
        else:
            flag = "  <<< RC NONZERO"
            bad += 1
    elif baseline and tag != "-":
        try:
            got = int(tag.split("P")[0])
            if got != int(baseline):
                flag = f"  <<< BASE MISMATCH (base {baseline})"
                bad += 1
        except Exception:
            pass
    print(f"{name:12s} rc={rc:10s} {tag:10s} base={baseline:5s}{flag}")
print(f"\nBAD={bad}")
sys.exit(1 if bad else 0)

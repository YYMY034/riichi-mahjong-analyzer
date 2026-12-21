# r56.51 全量回归（r5677 版）：逐个跑测试，最后汇总 PASS/FAIL 与退出码
# 基线来自 MEMORY：sync 807 / audit 88 / scenarios 20 / shanten(无基线) /
# 静态 28 / r5615 59 / r5616 21 / r5617 16 / r5618 12 / r5619 30 /
# r5620 23 / r5621 17 / r5623 18 / r55 123 / r5413 122 / r5628 25 /
# r5633 12 / r5636 13 / r5637 15 / r5638 16 / r5639 19 / r5643 13 /
# r5647 16 / r5648 22
import subprocess, sys, os, time, re

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"
TMP = os.path.join(ROOT, ".workbuddy", "tmp")

# (名称, 脚本路径, 基线PASS数)
SUITE = [
    ("sync",        os.path.join(ROOT, "test_majsoul_sync.py"),      "807"),
    ("audit",       os.path.join(ROOT, "test_audit_fixes.py"),       "88"),
    ("scenarios",   os.path.join(ROOT, "test_all_scenarios.py"),     "20"),
    ("shanten",     os.path.join(ROOT, "test_shanten_exact.py"),     ""),
    ("static_r53",  os.path.join(TMP, "check_r53_static.py"),        "28"),
    ("r5615",  os.path.join(TMP, "probe_r5615_meld_yaku_potential.py"), "59"),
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
    ("r5638",  os.path.join(TMP, "probe_r5638_pot_live_gate.py"),      "16"),
    ("r5639",  os.path.join(TMP, "probe_r5639_self_devour.py"),        "19"),
    ("r5640",  os.path.join(TMP, "probe_r5640_route_kill.py"),         ""),
    ("r5642",  os.path.join(TMP, "probe_r5642_hu_priority.py"),        ""),
    ("r5643",  os.path.join(TMP, "probe_r5643_danger_all.py"),         "13"),
    ("r5644",  os.path.join(TMP, "probe_r5644_meld_froms.py"),         ""),
    ("r5645",  os.path.join(TMP, "probe_r5645_op_stamp_travel.py"),    "19"),
    ("r5647",  os.path.join(TMP, "probe_r5647_riichi_dealin.py"),      "16"),
    ("r5648",  os.path.join(TMP, "probe_r5648_guard_override.py"),     "25"),
    ("r5649",  os.path.join(TMP, "probe_r5649_call_keep.py"),          "25"),
    ("r5650",  os.path.join(TMP, "probe_r5650_overlay_noyaku.py"),  "33"),
    ("r5651",  os.path.join(TMP, "probe_r5651_yaku_reach.py"),     "44"),
    ("r5653b", os.path.join(TMP, "probe_r5653b_equiv.py"),          "8"),
    ("r5653c", os.path.join(TMP, "probe_r5653c_endgame.py"),        "13"),
    ("r5653d", os.path.join(TMP, "probe_r5653d_wording.py"),        "14"),
    ("r5653e", os.path.join(TMP, "probe_r5653e_tenpai_meld.py"),    "3"),
    ("r5654a", os.path.join(TMP, "diag_r5654_hule_fans.py"),        "10"),
    ("r5654b", os.path.join(TMP, "diag_r5654b_hule_max.py"),        "14"),
    ("r5654c", os.path.join(TMP, "probe_r5654_empty_routes.py"),    "5"),
    ("r5654d", os.path.join(TMP, "probe_r5654_hule_infer.py"),      "28"),
    ("r5654e", os.path.join(TMP, "probe_r5654c_display.py"),        "33"),
    ("r5657",  os.path.join(TMP, "probe_r5657_three_rules.py"),     "58"),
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
                  "probe_r5673_meld_land.py"), "36"),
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
                  "probe_r5676_p03.py"), "20"),
    # r5677：P1 风位标签（庄家轮转）
    ("r5677_wind",
     os.path.join(ROOT, ".workbuddy", "tools",
                  "probe_r5677_wind.py"), "29"),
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
    try:
        p = subprocess.run([PY, path], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900,
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        out = (p.stdout or "") + (p.stderr or "")
        np_, nf = _parse(out)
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

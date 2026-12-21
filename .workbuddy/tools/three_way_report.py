# -*- coding: utf-8 -*-
"""三方对比报告生成器（任务 E）
r57.5 · 2026-10-25

输入：
    logs/mjai/*.mjson                事件流（实战切牌真相源）
    logs/engine_review.json(+status) akochan 候选（engine_review.py 产物）
    logs/mortal_review.json(+status) mortal 候选（mortal_review.py 产物）

口径（任务规格 §4，先定死）：
    · 决策点 = 我的 tsumo（切牌决策）
    · ★配对：tsumo 决策 ↔ 事件流中其后我方的下一条 dahai★
      绝不用 trigger_pai（那是摸到的牌）——存量数据用错算出 25.6% 假一致率
    · Top1 一致率：引擎 dahai 类候选 q 最高者 == 实战切牌
    · Top3 命中率：实战切牌 ∈ 引擎 dahai 类候选 q 前三
    · q-regret：best_q − q(实战切牌)，均值+中位数（各自引擎原生 q 单位，
      两引擎 q 语义不同，regret 不跨引擎比较）
    · 我方引擎口径 (a)：实战切牌代理（零成本）；(b) 离线重跑推荐未纳入本版

输出：
    logs/three_way_report_20261025.md
    logs/three_way_divergence_20261025.csv   （三方都不一致的手）
"""
import csv
import glob
import json
import statistics
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
MJAI_DIR = PROJECT_ROOT / "logs" / "mjai"
AKO_JSON = PROJECT_ROOT / "logs" / "engine_review.json"
AKO_STATUS = PROJECT_ROOT / "logs" / "engine_review_status.json"
MOR_JSON = PROJECT_ROOT / "logs" / "mortal_review.json"
MOR_STATUS = PROJECT_ROOT / "logs" / "mortal_review_status.json"
OUT_MD = PROJECT_ROOT / "logs" / "three_way_report_20261025.md"
OUT_CSV = PROJECT_ROOT / "logs" / "three_way_divergence_20261025.csv"


def load_json(path):
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def my_tsumo_points(events, seat):
    """事件流 → [(tsumo事件, 实战切牌pai或None), ...]，按下标与引擎 tsumo
    决策点 1:1 对齐（两边都是「我方每个 tsumo 事件」一个条目，含暗杠巡/
    自摸和巡——这两类 outcome=None，指标时排除）。
    实战切牌 = 该 tsumo 之后、下一个我方 tsumo 之前的我方 dahai
    （★配对口径：绝不用 trigger_pai，那是摸到的牌★）。"""
    pts = []
    pending_idx = None
    for i, e in enumerate(events):
        t = e.get("type")
        if t == "tsumo" and e.get("actor") == seat:
            if pending_idx is not None:
                pts.append((events[pending_idx], None))   # 无切牌（暗杠/和了等）
            pending_idx = i
        elif t == "dahai" and e.get("actor") == seat and pending_idx is not None:
            pts.append((events[pending_idx], e.get("pai")))
            pending_idx = None
    if pending_idx is not None:
        pts.append((events[pending_idx], None))
    return pts


def eng_dahai_cands(decision):
    """引擎决策点的 dahai 类候选 [(pai, q)]（q 降序）。"""
    out = []
    for c in decision.get("candidates", []):
        if c.get("type") == "dahai" and c.get("pai"):
            out.append((c["pai"], c.get("q", 0.0)))
    out.sort(key=lambda x: -x[1])
    return out


def eng_first_action(decision):
    """引擎首选动作（含鸣牌/立直），用于一致性参考。"""
    for c in decision.get("candidates", []):
        if c.get("type") and c["type"] != "none":
            return c["type"], c.get("pai", "")
    return None, ""


# ============ 鸣牌决策口径（规格 §4 后半段）============
# 决策点 = 对手的 dahai/kakan（他要不要鸣上家打出的这张）
# 引擎侧：候选里 q 最高的那个 → 归一到 none/chi/pon/kan 四类
# 实战侧：该事件之后**紧邻**是否出现「我方 chi/pon/daiminkan」
# 一致 = 引擎首选归类 == 实战归类
AKO_CALL_MAP = {"chi": "chi", "pon": "pon", "daiminkan": "kan",
                "kan": "kan", "none": "none"}
MOR_CALL_MAP = {"chi": "chi", "pon": "pon", "kan": "kan", "none": "none"}


def eng_first_call(decision, mapping):
    """引擎在该鸣牌决策点的首选（按 q 最高）→ 'none'/'chi'/'pon'/'kan'。"""
    cands = decision.get("candidates") or []
    if not cands:
        return None
    best = max(cands, key=lambda c: (c.get("q") if c.get("q") is not None
                                     else -1e18))
    return mapping.get(best.get("type"), "other")


def my_meld_reaction(events, ev_idx):
    """该对手 dahai/kakan 之后，我方是否立刻 chi/pon/daiminkan。

    只看**紧邻**（中间允许 reach/dora 这类无手牌变化的事件）：
    一旦出现 tsumo/dahai 就说明窗口已过。
    """
    for e in events[ev_idx + 1: ev_idx + 6]:
        t = e.get("type")
        if t in ("chi", "pon", "daiminkan"):
            return "kan" if t == "daiminkan" else t
        if t in ("tsumo", "dahai", "ankan", "kakan", "reach_accepted"):
            return "none"
        if t in ("hora", "ryukyoku", "end_kyoku"):
            return "none"
    return "none"


def _meld_metrics(events, seat, ako_dec, mor_dec, out, skip):
    """鸣牌决策一致率（规格 §4）。

    ★两引擎的 dahai 决策点数量根本不同★（实测 300 局）：
      akochan 逐条记录**所有**对手 dahai（10415 条），其中只有 898 条
      带鸣牌候选（其余只有 none）；
      mortal 只记录**需要决策**的那些（1503 条），其中 1443 条带鸣牌候选。
    ⇒ 绝不能按 k 索引对齐，必须**按事件流位置单调匹配 trigger_pai**。
    这也是为什么只在本函数里重新对齐，而不复用 tsumo 那套索引逻辑。

    ★一致率会被「双方都 none」刷高★：对手每打一张都是一次"可以不鸣"，
    绝大多数本来就该 none。所以除总一致率外，必须再拆两类：
      · 实战真鸣牌的点：引擎是否也想鸣（召回）
      · 实战没鸣的点：引擎是否也想不鸣（特异的反面，即误鸣率）
    否则 93% 这个数字会被误读成"引擎很准"。
    """
    trig_pos = [(i, e) for i, e in enumerate(events)
                if e.get("type") in ("dahai", "kakan")
                and e.get("actor") != seat]
    if not trig_pos:
        return

    for eng, decs, cmap in (("akochan", ako_dec, AKO_CALL_MAP),
                            ("mortal", mor_dec, MOR_CALL_MAP)):
        if not isinstance(decs, list):
            continue
        dahai_decs = [d for d in decs if d.get("trigger_type") == "dahai"]
        j = 0
        n_pair = n_ok = 0
        n_act_call = n_act_call_hit = 0     # 实战真鸣：引擎也建议鸣
        n_act_none = n_act_none_hit = 0     # 实战不鸣：引擎也建议不鸣
        for d in dahai_decs:
            # 单调前进，找到 pai 相同的那个事件位置
            while j < len(trig_pos):
                if trig_pos[j][1].get("pai") == d.get("trigger_pai"):
                    ev_idx = trig_pos[j][0]
                    j += 1
                    break
                j += 1
            else:
                break
            esp = eng_first_call(d, cmap)
            if esp is None or esp == "other":
                continue
            act = my_meld_reaction(events, ev_idx)
            n_pair += 1
            if esp == act:
                n_ok += 1
            if act == "none":
                n_act_none += 1
                if esp == "none":
                    n_act_none_hit += 1
            else:
                n_act_call += 1
                if esp != "none":
                    n_act_call_hit += 1
        if n_pair:
            out[eng].append({"n": n_pair, "ok": n_ok,
                             "call_n": n_act_call, "call_hit": n_act_call_hit,
                             "none_n": n_act_none, "none_hit": n_act_none_hit})


def metrics_row(rows):
    """rows: [(top1_ok, top3_ok, regret, matched)]"""
    n = len(rows)
    matched = sum(1 for r in rows if r[3])
    top1 = sum(1 for r in rows if r[0])
    top3 = sum(1 for r in rows if r[1])
    regs = [r[2] for r in rows if r[3] and r[2] is not None]
    return {
        "n_decisions": n,
        "n_matched": matched,
        "n_unmatched": n - matched,
        "top1_rate": top1 / matched if matched else 0,
        "top3_rate": top3 / matched if matched else 0,
        "reg_mean": statistics.mean(regs) if regs else None,
        "reg_median": statistics.median(regs) if regs else None,
        "reg_n": len(regs),
    }


def main():
    ako = load_json(AKO_JSON) or {}
    ako_st = load_json(AKO_STATUS) or {}
    mor = load_json(MOR_JSON) or {}
    mor_st = load_json(MOR_STATUS) or {}

    files = sorted(glob.glob(str(MJAI_DIR / "*.mjson")))
    print(f"语料 {len(files)} 局; akochan 条目 {len(ako)}, mortal 条目 {len(mor)}")

    per_engine = {
        "akochan": {"rows": [], "first_action_rows": []},
        "mortal": {"rows": [], "first_action_rows": []},
    }
    # 鸣牌决策（规格 §4 后半段）：按事件位置对齐，不按索引
    meld_rows = {"akochan": [], "mortal": []}
    meld_n_calls = 0         # 实战真发生的鸣牌
    both_agree = []          # akochan 与 mortal Top1 相同的决策点
    games_stat = []
    divergence = []
    skip_reasons = Counter()

    for fp in files:
        name = Path(fp).stem
        gid = name.rsplit("_g", 1)[-1]
        events = [json.loads(l) for l in open(fp, encoding="utf-8") if l.strip()]
        # 座位：与两个引擎相同的自动检测（可见牌最多的座位）
        seat = 3
        best_vis = -1
        for e in events:
            if e.get("type") == "start_kyoku":
                for pid, t in enumerate(e.get("tehais", [])):
                    v = sum(1 for x in t if x != "?")
                    if v > best_vis:
                        best_vis, seat = v, pid
                break
        pts = my_tsumo_points(events, seat)

        ako_dec = ako.get(name) if isinstance(ako.get(name), list) else None
        mor_dec = mor.get(name) if isinstance(mor.get(name), list) else None
        ako_ts = [d for d in (ako_dec or []) if d.get("trigger_type") == "tsumo"]
        mor_ts = [d for d in (mor_dec or []) if d.get("trigger_type") == "tsumo"]

        if ako_dec is None:
            skip_reasons["akochan缺条目"] += 1
        if mor_dec is None:
            skip_reasons["mortal缺条目"] += 1
        if not pts:
            skip_reasons["无我方tsumo决策点"] += 1
            continue

        gstat = {"name": name, "n_tsumo": len(pts),
                 "ako_n": len(ako_ts), "mor_n": len(mor_ts)}
        if ako_ts and len(ako_ts) != len(pts):
            skip_reasons["akochan决策点数不符"] += 1
        if mor_ts and len(mor_ts) != len(pts):
            skip_reasons["mortal决策点数不符"] += 1

        for k, (tsumo_ev, actual) in enumerate(pts):
            rec = {"gid": gid, "name": name, "junme": k, "actual": actual}
            if actual is None:
                # 暗杠巡（选杠）/自摸和巡/流局前无切牌 —— 无切牌可对比
                skip_reasons["无切牌决策点(暗杠/和了)"] += 1
                continue
            for eng, dec_list in (("akochan", ako_ts), ("mortal", mor_ts)):
                if dec_list is None or k >= len(dec_list):
                    per_engine[eng]["rows"].append((False, False, None, False))
                    continue
                dec = dec_list[k]
                # 配对校验：trigger_pai 应等于该 tsumo 的摸牌
                if dec.get("trigger_pai") != tsumo_ev.get("pai"):
                    skip_reasons[f"{eng}配对错位"] += 1
                    per_engine[eng]["rows"].append((False, False, None, False))
                    continue
                cands = eng_dahai_cands(dec)
                if not cands:
                    per_engine[eng]["rows"].append((False, False, None, False))
                    continue
                best_pai, best_q = cands[0]
                qs = {p: q for p, q in cands}
                actual_q = qs.get(actual)
                top3 = {p for p, _ in cands[:3]}
                row = (actual == best_pai,
                       actual in top3,
                       (best_q - actual_q) if actual_q is not None else None,
                       actual_q is not None)
                per_engine[eng]["rows"].append(row)
                rec[f"{eng}_top1"] = best_pai
                rec[f"{eng}_q"] = round(best_q, 3)
                if actual_q is not None:
                    rec[f"{eng}_regret"] = round(best_q - actual_q, 3)
                # 实战与该引擎都不一致时记录分歧
            ako_top = rec.get("akochan_top1")
            mor_top = rec.get("mortal_top1")
            if ako_top and mor_top:
                both_agree.append(ako_top == mor_top)
            if (ako_top and ako_top != actual) and (mor_top and mor_top != actual) \
                    and ako_top != mor_top:
                divergence.append(rec)
        # ---- 鸣牌决策（§4）：按事件流位置单调匹配，两边同口径 ----
        _meld_metrics(events, seat, ako_dec, mor_dec, meld_rows, skip_reasons)
        games_stat.append(gstat)

    m_ako = metrics_row(per_engine["akochan"]["rows"])
    m_mor = metrics_row(per_engine["mortal"]["rows"])
    n_both = len(both_agree)
    agree_rate = (sum(both_agree) / n_both) if n_both else 0

    # 每局异常清单
    ako_bad = [{"name": k, **{kk: vv for kk, vv in v.items() if kk != "stderr_head"}}
               for k, v in ako_st.items()
               if isinstance(v, dict) and (v.get("assert_failed") or v.get("timeout")
                                           or (v.get("expected_triggers")
                                               and v.get("coverage", 0) < 0.95)
                                           or v.get("error"))]
    mor_bad = [{"name": k, **v} for k, v in mor_st.items()
               if isinstance(v, dict) and (v.get("error") or v.get("errors"))]

    def pct(x):
        return "%.1f%%" % (x * 100) if x is not None else "-"

    def fmt(m):
        reg = "-"
        if m["reg_mean"] is not None:
            reg = "%.3f / %.3f（n=%d）" % (m["reg_mean"], m["reg_median"], m["reg_n"])
        return (str(m["n_decisions"]), "%d" % m["n_matched"],
                pct(m["top1_rate"]), pct(m["top3_rate"]), reg)

    lines = []
    lines.append("# Mortal × akochan × 实战 三方对比报告")
    lines.append("")
    lines.append("生成：2026-10-25 夜（r57.5）· 数据：replay 拦截日志 → mjai 440 局")
    lines.append("")
    lines.append("## 口径")
    lines.append("- 决策点 = 我的 tsumo；★配对 = 其后我方下一条 dahai（非 trigger_pai）★")
    lines.append("- Top1 = 引擎 dahai 类候选 q 首位 == 实战切牌；Top3 = 实战 ∈ q 前三")
    lines.append("- q-regret = best_q − q(实战)，均值+中位。★两引擎 q 语义不同"
                 "（akochan=pt_exp_total，mortal=相对順位点），regret 只做引擎内纵向，不跨引擎比较★")
    lines.append("- 我方引擎口径：**(a) 实战切牌代理**（零成本）。(b) 离线重跑"
                 " `_smart_discard_analysis_core` 推荐未纳入本版（后续可补，≈5000 次调用）")
    lines.append("- 引擎间一致率：akochan Top1 == mortal Top1（同决策点）")
    lines.append("- Mortal 实为**社区复训版 mortal-298k**（HuggingFace VoidShine，"
                 "v4 架构 192ch×40blk，Tenhou 高段 2025-26 牌谱），官方权重从不公开")
    lines.append("")
    lines.append("## 总表")
    lines.append("")
    lines.append("| 引擎 | 决策点 | 实配 | Top1 一致率 | Top3 命中率 | q-regret 均值/中位（原生单位） |")
    lines.append("|---|---|---|---|---|---|")
    rows = {"akochan": fmt(m_ako), "mortal-298k": fmt(m_mor)}
    for eng, r in rows.items():
        lines.append("| %s | %s | %s | %s | %s | %s |" % (eng, r[0], r[1], r[2], r[3], r[4]))
    lines.append(f"| 引擎间 Top1 一致 | {n_both} 点中 {pct(agree_rate)}（同决策点两引擎首选相同） | | | |")
    lines.append("")
    # ---- 鸣牌决策一致率（规格 §4 后半段）----
    lines.append("## 鸣牌决策一致率")
    lines.append("")
    lines.append("决策点 = 对手 dahai/kakan（我是否该鸣）。引擎首选按 q 最高归一到"
                 " `none/chi/pon/kan`，实战按该事件后紧邻是否发生我方 chi/pon/daiminkan。")
    lines.append("")
    lines.append("★两引擎的 dahai 决策点数量本来就不同★：akochan 逐条记录所有对手出牌"
                 "（多数只有 `none`），mortal 只记录需要决策的那些 ⇒ 本表按**事件流位置"
                 "单调匹配**对齐，不按索引。")
    lines.append("")
    lines.append("| 引擎 | 可比决策点 | 总一致率 | 实战真鸣时引擎建议鸣（召回） | 实战不鸣时引擎建议不鸣 |")
    lines.append("|---|---|---|---|---|")
    for eng, label in (("akochan", "akochan"), ("mortal", "mortal-298k")):
        tot_n = sum(x["n"] for x in meld_rows[eng])
        tot_ok = sum(x["ok"] for x in meld_rows[eng])
        cn = sum(x["call_n"] for x in meld_rows[eng])
        ch = sum(x["call_hit"] for x in meld_rows[eng])
        nn = sum(x["none_n"] for x in meld_rows[eng])
        nh = sum(x["none_hit"] for x in meld_rows[eng])
        lines.append("| %s | %d | %s | %s（%d/%d） | %s（%d/%d） |"
                     % (label, tot_n,
                        pct(tot_ok / tot_n) if tot_n else "-",
                        pct(ch / cn) if cn else "-", ch, cn,
                        pct(nh / nn) if nn else "-", nh, nn))
    lines.append("")
    lines.append("★别只看总一致率★：对手每打一张都是一次「可以不鸣」的机会，"
                 "绝大多数本来就该 `none`，所以总一致率天然很高（被 `none` 刷高）。"
                 "真正有信息量的是后两列：**实战真鸣时引擎是否也建议鸣**（召回）"
                 "与**实战不鸣时引擎是否也不建议鸣**。")
    lines.append("")
    lines.append("## 每局覆盖/异常")
    lines.append("")
    # ---- 覆盖率先给总账，再落异常清单 ----
    ako_cov = [v.get("coverage", 0.0) for v in ako_st.values()
               if isinstance(v, dict) and v.get("expected_triggers")]
    mor_cov = [v.get("coverage", 0.0) for v in mor_st.values()
               if isinstance(v, dict) and v.get("expected_triggers")]
    lines.append("| 项 | akochan | mortal-298k |")
    lines.append("|---|---|---|")
    lines.append("| 有产出局数 | %d / %d | %d / %d |"
                 % (len(ako_st), len(files), len(mor_st), len(files)))
    if ako_cov:
        lines.append("| 覆盖率 均值 / 中位 | %s / %s | %s / %s |"
                     % (pct(statistics.mean(ako_cov)), pct(statistics.median(ako_cov)),
                        pct(statistics.mean(mor_cov)) if mor_cov else "-",
                        pct(statistics.median(mor_cov)) if mor_cov else "-"))
        lines.append("| 覆盖率 =100%% | %d | %d |"
                     % (sum(1 for c in ako_cov if c >= 0.999),
                        sum(1 for c in mor_cov if c >= 0.999)))
        lines.append("| 覆盖率 <95%% | %d | %d |"
                     % (sum(1 for c in ako_cov if c < 0.95),
                        sum(1 for c in mor_cov if c < 0.95)))
    lines.append("")
    lines.append(f"- akochan 异常局：{len(ako_bad)}"
                 f"（assert / 超时 / 覆盖率<95%）")
    if ako_bad:
        lines.append("")
        lines.append("| 局 | 覆盖率 | assert | timeout | error |")
        lines.append("|---|---|---|---|---|")
        for b in ako_bad[:80]:
            lines.append(f"| {b['name']} | {pct(b.get('coverage'))} | "
                         f"{b.get('assert_failed', False)} | "
                         f"{b.get('timeout', False)} | {str(b.get('error'))[:40]} |")
    lines.append(f"- mortal 异常局：{len(mor_bad)}")
    if mor_bad:
        lines.append("")
        lines.append("| 局 | error |")
        lines.append("|---|---|")
        for b in mor_bad[:40]:
            lines.append(f"| {b['name']} | {str(b.get('error'))[:120]} |")
    lines.append("")
    lines.append("## 已知偏差")
    lines.append("")
    lines.append(f"- 座位反解「待定」局：{sum(1 for f in files if (PROJECT_ROOT / 'logs' / 'mjai' / (Path(f).stem + '.meta.json')).exists() and json.load(open(PROJECT_ROOT / 'logs' / 'mjai' / (Path(f).stem + '.meta.json'), encoding='utf-8')).get('seat_hint_from_log') is None)} 局（座位由暗手回放反解，指标不受影响）")
    if skip_reasons:
        lines.append(f"- 配对跳过统计：{dict(skip_reasons)}")
    lines.append("- 赤5副露判型 bug（'055m' 判 None 丢弃 ⇒ 幻影摸牌）已修复并全量重转 440 局；"
                 "修复前旧 405 局库作废（备份 .workbuddy/backup/mjai_pre_kyoku_patch）")
    lines.append("- **赤5 副露形态错配（r57.6 新发现，影响 20/440 局）**：`on_meld` 用字符串比较"
                 "判「河里那张在不在副露行里」，河里普通 `5s` 与副露行赤 `5sr` 失配 ⇒ 错把 `pai`"
                 "洗成另一张牌，河里少一张、牌池多出第 5 张同种牌。这是 libriichi "
                 "`attempt to witness the fifth X` 与 akochan `tehai_ana.cpp num<=15` assert "
                 "的**共同根因**。已改为按牌身份（mjai_idx）匹配，全量重转；修后 mortal 报错局 9→3。"
                 "旧库备份 `.workbuddy/backup/mjai_pre_meld_akai_fix/`")
    lines.append("- **我方摸牌日志缺失时的 tsumo 是估计值**（123 处/122 局，占 25%）："
                 "日志偶缺「摸牌」行，用**其即将打出的牌**补一条 tsumo —— 摸切时 100% 准确，"
                 "手切时只影响 tsumogiri 标注；仅当该牌手里另有同种时牌池会多算 1 张。"
                 "试过改成 `pai='?'`：libriichi 只允许**别家** tsumo 写 `?`，自家写 `?` 直接报 "
                 "`unknown tile`（4 局崩）；不发 tsumo 则张数不变式断（115 局 ERR）⇒ 只能保留估计值。")
    lines.append("- **剩余 3 局 mortal 不可救**（`13562_g05` / `09080_g01` / `12555_g14`）："
                 "事件数仅 12/16/7（全库最少），是断线重连残片，别家 `tehais` 全 `?` 与已知牌冲突，"
                 "libriichi 严格校验报 fifth。属**数据完整性限制**，非转换错误。")
    lines.append("- 语料从 405 局增至 440 局：新增 10-25 夜会话 + 部分会话累积快照变长")
    lines.append("- 断线重连局：重放窗口事件已按对局初始化截断；仍含重连的局在 meta warnings 标注")
    lines.append("- 换三张/岭上抢杠/海底 等特殊规则不建模（replay_to_mjai 已知限制）")
    lines.append("- **akochan `tehai_ana.cpp:194 assert(num <= 15)` 已定性为 akochan 自身 bug，"
                 "非数据问题**。判据（可用 `.workbuddy/tools/diag_assert_cause.py` 复算）：对该 28 局逐局按"
                 "「我方手牌账本」累加（tsumo +1 / dahai −1 / 吃碰 −2 / 大明杠 −2 / "
                 "暗杠 −4+1 / 加杠 −1+1），**摸牌后峰值全部恰好 14、无一超过 15**，"
                 "即事件流本身完全合法；akochan 仍在该断言处 abort ⇒ 是它内部的记账口径 "
                 "与 `num<=15` 这条断言不自洽（上游 NDEBUG 重编会退化成死循环挂起，已放弃）。"
                 "这类局用覆盖率指标兜底，不做二次修补。")
    lines.append("- akochan 已知残留：部分局最后决策点撞 share/types.cpp:617 assert"
                 "（覆盖率兜底，见异常表）")
    lines.append("- 早期大量近 tie（如 -6.4/-6.4/-6.4），Top1 在 tie 间不稳定，"
                 "regret 是更稳定度量；两引擎 Top3/Top1 差异需结合 regret 解读")
    lines.append("")
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")

    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(divergence[0].keys()) if divergence
                           else ["gid", "name", "junme", "actual"])
        w.writeheader()
        w.writerows(divergence)

    print(f"report -> {OUT_MD}")
    print(f"divergence({len(divergence)}) -> {OUT_CSV}")
    for eng, r in rows.items():
        print(eng, r)
    print(f"引擎间 Top1 一致: {n_both} 点中 {pct(agree_rate)}")


if __name__ == "__main__":
    main()

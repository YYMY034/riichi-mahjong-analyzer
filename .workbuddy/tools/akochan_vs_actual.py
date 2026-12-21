# -*- coding: utf-8 -*-
"""
akochan vs 实际出牌 对比（基于 mjai 数据，完整版）
r57.4 · 2026-10-25

对每个我方摸牌决策点：
    - akochan 首选打牌
    - 实际打牌（mjai 流中该 tsumo 之后同 actor 的 dahai）
    - 一致/分歧

输入：
    logs/engine_review.json   — akochan 推荐
    logs/mjai/*.mjson         — mjai 原始文件（提取实际出牌）

输出：
    logs/akochan_vs_actual.md — 对比报告
    logs/akochan_vs_actual.csv — 分歧明细
"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ENGINE_JSON = PROJECT_ROOT / "logs" / "engine_review.json"
MJAI_DIR = PROJECT_ROOT / "logs" / "mjai"
OUT_MD = PROJECT_ROOT / "logs" / "akochan_vs_actual.md"
OUT_CSV = PROJECT_ROOT / "logs" / "akochan_vs_actual.csv"


def load_actual_discards(mjson_path):
    """从 mjai 文件提取每个 tsumo 后的实际出牌。返回 {tsumo_idx: pai}"""
    events = []
    with open(mjson_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))

    # 找所有 actor 的 tsumo → 之后同 actor 的第一个 dahai
    actual = {}
    for i, e in enumerate(events):
        if e.get("type") == "tsumo" and e.get("actor") is not None:
            actor = e["actor"]
            for j in range(i + 1, len(events)):
                ej = events[j]
                if ej.get("type") == "dahai" and ej.get("actor") == actor:
                    actual[i] = ej.get("pai")
                    break
                if ej.get("type") == "tsumo":
                    break
    return actual, events


def akochan_top_dahai(decision):
    """取 akochan 首选 dahai 的牌"""
    for c in decision.get("candidates", []):
        if c.get("type") == "dahai" and c.get("pai"):
            return c["pai"], c.get("q", 0)
    return None, 0


def main():
    if not ENGINE_JSON.exists():
        print(f"not found: {ENGINE_JSON}")
        return 1

    with open(ENGINE_JSON, encoding="utf-8") as f:
        data = json.load(f)

    stats = Counter()
    disagreements = []
    game_results = {}

    for name, decisions in sorted(data.items()):
        if not isinstance(decisions, list) or not decisions:
            continue

        mjson = MJAI_DIR / f"{name}.mjson"
        if not mjson.exists():
            stats["no_mjai"] += 1
            continue

        actual_map, events = load_actual_discards(mjson)

        game_agree = game_total = 0
        for d in decisions:
            if d.get("trigger_type") != "tsumo":
                continue
            # trigger 在 events 中的索引：decisions 按顺序对应 triggers
            # 我们需要找到这个 tsumo 事件在 events 中的位置
            # 由于 engine_review 只存了 idx（在 triggers 中的序号），
            # 我们重新找所有 tsumo trigger
            pass

            # 简化：直接用 trigger_actor 和顺序匹配
            # 重新找该局所有 actor==seat 的 tsumo
            seat = d.get("seat")
            if seat is None:
                continue

            # 找该决策对应的 tsumo 事件索引
            # decisions 是按 triggers 顺序的，triggers 包含所有 actor 的 tsumo + 对手 dahai/kakan
            # 我们只处理 trigger_type==tsumo 的，按顺序对应 events 中 actor==seat 的 tsumo
            # 重新构建
            tsumo_indices = [
                i for i, e in enumerate(events)
                if e.get("type") == "tsumo" and e.get("actor") == seat
            ]
            # 当前是第几个 tsumo 决策
            tsumo_order = stats.get(f"_tsumo_order_{name}", 0)
            if tsumo_order >= len(tsumo_indices):
                continue
            ev_idx = tsumo_indices[tsumo_order]
            stats[f"_tsumo_order_{name}"] = tsumo_order + 1

            actual_pai = actual_map.get(ev_idx)
            ako_pai, ako_q = akochan_top_dahai(d)

            game_total += 1
            stats["total"] += 1

            if actual_pai is None:
                stats["no_actual"] += 1
                continue
            if ako_pai is None:
                stats["no_ako"] += 1
                continue

            if ako_pai == actual_pai:
                stats["agree"] += 1
                game_agree += 1
            else:
                stats["disagree"] += 1
                disagreements.append({
                    "game": name,
                    "ako": ako_pai,
                    "actual": actual_pai,
                    "q": round(ako_q, 1),
                })

        if game_total > 0:
            game_results[name] = (game_agree, game_total)

    # 输出
    total = stats["total"]
    agree = stats["agree"]
    lines = []
    lines.append("# akochan vs 实际出牌 对比报告")
    lines.append("")
    lines.append(f"- 覆盖局数: {len(game_results)}")
    lines.append(f"- 我方摸牌决策: {total}")
    lines.append(f"- 有实际出牌: {total - stats['no_actual']}")
    if total > 0:
        lines.append(f"- **一致率: {agree}/{total} = {agree*100.0/total:.1f}%**")
        lines.append(f"- 分歧: {stats['disagree']}")
    lines.append("")

    # 分歧牌型分布
    if disagreements:
        lines.append("## 分歧明细（前 30）")
        lines.append("")
        lines.append("| 局 | akochan | 实际 | q值 |")
        lines.append("|---|---|---|---|")
        for d in disagreements[:30]:
            lines.append(f"| {d['game']} | {d['ako']} | {d['actual']} | {d['q']} |")
        lines.append("")

        # 分歧中实际打了什么
        act_counter = Counter(d["actual"] for d in disagreements)
        ako_counter = Counter(d["ako"] for d in disagreements)
        lines.append("## 分歧牌分布")
        lines.append("")
        lines.append("akochan 想打: " + ", ".join(f"{k}×{v}" for k, v in ako_counter.most_common(10)))
        lines.append("实际打了: " + ", ".join(f"{k}×{v}" for k, v in act_counter.most_common(10)))
        lines.append("")

    # 每局一致率
    lines.append("## 每局一致率")
    lines.append("")
    lines.append("| 局 | 一致/总数 | 一致率 |")
    lines.append("|---|---|---|")
    for name, (a, t) in sorted(game_results.items(), key=lambda x: x[1][0]/max(x[1][1],1)):
        lines.append(f"| {name} | {a}/{t} | {a*100.0/t:.0f}% |")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")

    if disagreements:
        with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["game", "ako", "actual", "q"])
            w.writeheader()
            w.writerows(disagreements)

    print(f"report -> {OUT_MD}")
    if disagreements:
        print(f"csv -> {OUT_CSV}")
    print(f"agree: {agree}/{total} = {agree*100.0/max(total,1):.1f}%")
    print(f"disagreements: {len(disagreements)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

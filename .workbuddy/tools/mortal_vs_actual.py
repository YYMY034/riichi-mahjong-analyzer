# -*- coding: utf-8 -*-
"""
Mortal vs 实际出牌 对比（基于重建后 mjson 的 Mortal 评审，与 akochan_vs_actual 同构）
r57.10c · 2026-10-26

背景：`mjson` 坐标已重构（绝对座位，2026-10-26 16:21 全量重建），
`akochan_vs_actual`（16:02）用的是重建前的评审 —— 本脚本在
`logs/mortal_review_r5710c.json`（重建后 mjson 上全量重跑的 Mortal V3 评审）
上对 Mortal 复刻同一套「首选 vs 实际出牌」对齐，确认坐标重构无数字漂移。

对每个我方摸牌决策点（trigger_type=='tsumo'，与四方对比口径一致）：
    - Mortal 首选打牌（candidates 里首个 type=='dahai'）
    - 实际打牌（mjai 流中该 tsumo 之后同 actor 的 dahai）
    - 一致/分歧

输入：
    logs/mortal_review_r5710c.json  — Mortal 推荐（重建后 mjson）
    logs/mjai/*.mjson               — mjai 原始文件（提取实际出牌）

输出：
    logs/mortal_vs_actual.md        — 对比报告
    logs/mortal_vs_actual.csv       — 分歧明细
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ENGINE_JSON = PROJECT_ROOT / "logs" / "mortal_review_r5710c.json"
MJAI_DIR = PROJECT_ROOT / "logs" / "mjai"
OUT_MD = PROJECT_ROOT / "logs" / "mortal_vs_actual.md"
OUT_CSV = PROJECT_ROOT / "logs" / "mortal_vs_actual.csv"


def load_actual_discards(mjson_path):
    """从 mjai 文件提取每个 tsumo 后的实际出牌。返回 {tsumo_idx: pai}"""
    events = []
    with open(mjson_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))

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


def mortal_top_dahai(decision):
    """取 Mortal 首选 dahai 的牌（候选已按 q 降序）"""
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
            seat = d.get("seat")
            if seat is None:
                continue

            tsumo_indices = [
                i for i, e in enumerate(events)
                if e.get("type") == "tsumo" and e.get("actor") == seat
            ]
            tsumo_order = stats.get(f"_tsumo_order_{name}", 0)
            if tsumo_order >= len(tsumo_indices):
                continue
            ev_idx = tsumo_indices[tsumo_order]
            stats[f"_tsumo_order_{name}"] = tsumo_order + 1

            actual_pai = actual_map.get(ev_idx)
            mortal_pai, mortal_q = mortal_top_dahai(d)

            game_total += 1
            stats["total"] += 1

            if actual_pai is None:
                stats["no_actual"] += 1
                continue
            if mortal_pai is None:
                stats["no_mortal"] += 1
                continue

            if mortal_pai == actual_pai:
                stats["agree"] += 1
                game_agree += 1
            else:
                stats["disagree"] += 1
                disagreements.append({
                    "game": name,
                    "mortal": mortal_pai,
                    "actual": actual_pai,
                    "q": round(mortal_q, 3),
                })

        if game_total > 0:
            game_results[name] = (game_agree, game_total)

    total = stats["total"]
    agree = stats["agree"]
    lines = []
    lines.append("# Mortal vs 实际出牌 对比报告（重建后 mjson）")
    lines.append("")
    lines.append(f"- 覆盖局数: {len(game_results)}")
    lines.append(f"- 我方摸牌决策: {total}")
    lines.append(f"- 有实际出牌: {total - stats['no_actual']}")
    if total > 0:
        lines.append(f"- **一致率: {agree}/{total} = {agree*100.0/total:.1f}%**")
        lines.append(f"- 分歧: {stats['disagree']}")
    lines.append("")

    if disagreements:
        lines.append("## 分歧明细（前 30）")
        lines.append("")
        lines.append("| 局 | Mortal | 实际 | q值 |")
        lines.append("|---|---|---|---|")
        for d in disagreements[:30]:
            lines.append(f"| {d['game']} | {d['mortal']} | {d['actual']} | {d['q']} |")
        lines.append("")

        act_counter = Counter(d["actual"] for d in disagreements)
        mortal_counter = Counter(d["mortal"] for d in disagreements)
        lines.append("## 分歧牌分布")
        lines.append("")
        lines.append("Mortal 想打: " + ", ".join(f"{k}×{v}" for k, v in mortal_counter.most_common(10)))
        lines.append("实际打了: " + ", ".join(f"{k}×{v}" for k, v in act_counter.most_common(10)))
        lines.append("")

    lines.append("## 每局一致率")
    lines.append("")
    lines.append("| 局 | 一致/总数 | 一致率 |")
    lines.append("|---|---|---|")
    for name, (a, t) in sorted(game_results.items(), key=lambda x: x[1][0]/max(x[1][1], 1)):
        lines.append(f"| {name} | {a}/{t} | {a*100.0/t:.0f}% |")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")

    if disagreements:
        with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["game", "mortal", "actual", "q"])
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
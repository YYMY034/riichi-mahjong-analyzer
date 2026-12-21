# -*- coding: utf-8 -*-
"""CPU vs GPU 复盘结果一致性检查
用法: python _rev_parity.py <cpu.json> <gpu.json>
对每个决策点比较：候选数（合法动作掩码）、top-1 动作、q 值最大偏差。
"""

import json
import sys


def top1(d):
    cands = d.get("candidates") or []
    if not cands:
        return None, None
    best = max(cands, key=lambda c: c["q"])
    return (best["type"], best["pai"]), best["q"]


def main():
    cpu = json.load(open(sys.argv[1], encoding="utf-8"))
    gpu = json.load(open(sys.argv[2], encoding="utf-8"))

    n_dec = 0
    n_mask_diff = 0
    n_top1_diff = 0
    q_diffs = []
    examples = []

    for game, d_list in cpu.items():
        g_list = gpu.get(game)
        if not isinstance(d_list, list) or not isinstance(g_list, list):
            print(f"[skip] {game}: cpu={type(d_list).__name__} gpu={type(g_list).__name__}")
            continue
        if len(d_list) != len(g_list):
            print(f"[!] {game}: 决策点数不同 cpu={len(d_list)} gpu={len(g_list)}")
        for dc, dg in zip(d_list, g_list):
            n_dec += 1
            cc, cg = dc.get("candidates") or [], dg.get("candidates") or []
            if len(cc) != len(cg):
                n_mask_diff += 1
                continue
            t1c, q1c = top1(dc)
            t1g, q1g = top1(dg)
            if t1c != t1g:
                n_top1_diff += 1
                if len(examples) < 5:
                    examples.append((game, dc.get("idx"), t1c, q1c, t1g, q1g))
            if q1c is not None and q1g is not None:
                q_diffs.append(abs(q1c - q1g))

    print(f"决策点总数   : {n_dec}")
    print(f"掩码数不一致 : {n_mask_diff}")
    print(f"top-1 不一致 : {n_top1_diff}")
    if q_diffs:
        q_diffs.sort()
        print(f"top-1 q 偏差 : max={q_diffs[-1]:.6f}  median={q_diffs[len(q_diffs)//2]:.6f}")
    for ex in examples:
        print("  不一致示例:", ex)
    return 0 if (n_mask_diff == 0 and n_top1_diff == 0) else 1


if __name__ == "__main__":
    sys.exit(main())

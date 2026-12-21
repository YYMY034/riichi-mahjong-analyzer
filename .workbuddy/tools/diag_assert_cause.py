# -*- coding: utf-8 -*-
"""硬诊断 akochan `tehai_ana.cpp:194 assert(num <= 15)` 到底是谁的错。

akochan 的手牌账（我方视角）：
    tsumo        → +1
    dahai        → -1
    chi/pon      → 被鸣那张来自河里不算，其余 consumed 从手扣（2~3 张）
    daiminkan    → consumed 3 张从手扣（河 1 + 手 2）→ 手 -2
    ankan        → consumed 4 张从手扣 → 手 -4（之后补摸 1 张）
    kakan        → pai 1 张从手扣（consumed 是已有刻子，不再扣）
    上限：摸牌后最多 14 张（+1 摸牌 = 15 是 akochan 断言的边界）

如果按这个账本方手牌数曾 >15，就是**我们的数据**有问题；
若始终 <=14 却仍 assert，则要怀疑 akochan 内部另有口径（如岭上/flower）。
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将")
MJAI = ROOT / "logs" / "mjai"
STATUS = ROOT / "logs" / "engine_review_status.json"

st = json.load(open(STATUS, encoding="utf-8"))
need = set(x.strip() for x in open(ROOT / ".workbuddy" / "tmp" / "_rerun_games.txt",
                                  encoding="utf-8") if x.strip())
assert_games = [k for k, v in st.items()
                if isinstance(v, dict) and v.get("assert_failed") and k not in need]

def detect_seat(events):
    seat, best = 3, -1
    for e in events:
        if e.get("type") == "start_kyoku":
            for pid, t in enumerate(e.get("tehais", [])):
                v = sum(1 for x in t if x != "?")
                if v > best:
                    best, seat = v, pid
            break
    return seat

print("诊断局数:", len(assert_games))
print()
over_games = []
clean_games = []
for name in assert_games:
    fp = MJAI / (name + ".mjson")
    if not fp.exists():
        continue
    evs = [json.loads(l) for l in open(fp, encoding="utf-8") if l.strip()]
    seat = detect_seat(evs)
    hand = 13
    peak = hand
    peak_at = None
    for i, e in enumerate(evs):
        t = e.get("type")
        if e.get("type") == "start_kyoku":
            hand = 13
            peak = 13
            peak_at = None
            continue
        if e.get("actor") != seat:
            continue
        if t == "tsumo":
            hand += 1
            if hand > peak:
                peak = hand
                peak_at = (i, t, e.get("pai"), hand)
        elif t == "dahai":
            hand -= 1
        elif t in ("chi", "pon"):
            hand -= max(0, len(e.get("consumed") or []) - 1)   # 河 1 + 手 2
        elif t == "daiminkan":
            hand -= 2
        elif t == "ankan":
            hand -= 4
            hand += 1                                          # 岭上补摸
            if hand > peak:
                peak = hand
                peak_at = (i, t, None, hand)
        elif t == "kakan":
            hand -= 1
            hand += 1                                          # 岭上补摸
    if peak > 14:
        over_games.append((name, peak, peak_at))
    else:
        clean_games.append((name, peak))

print("按我方手牌账本，摸牌后峰值 >14 的局（= 我们数据可能有问题）:", len(over_games))
for g in over_games[:15]:
    print("   %-28s peak=%d at=%s" % g)
print()
print("峰值 <=14 却仍 assert 的局（= akochan 内部另有口径）:", len(clean_games))
for g in clean_games[:15]:
    print("   %-28s peak=%d" % g)

# -*- coding: utf-8 -*-
"""口径 (b)：离线重跑本程序的 `_smart_discard_analysis_core`，取推荐 Top1。

任务规格 §4「我方引擎口径（二选一）」的 (b) 方案：
    「对每个 tsumo 决策点用探针重放 _smart_discard_analysis_core（夹具参考
     .workbuddy/tools/dbg_q2_honor_keep.py），拿程序推荐 Top1 参与对比。
     ≈5000 次调用」

★为什么必须有这个★
报告里 akochan / mortal 的 Top1 都是「引擎首选 vs 实战切牌」。如果"我方"
也用实战切牌当推荐，那是同义反复（Top1 恒 100%），三方对比毫无意义。
只有离线重放拿到"程序当时会给什么"，才能回答"我的算法 vs akochan 差多少"。

★口径细节★
  · 决策点 = mjson 里我方的每个 tsumo（与两个引擎同源）
  · 状态重建：沿事件流回放，维护我方暗手 / 副露 / 四家牌河 / 立直者 /
    宝牌指示牌 / 剩余牌数 / 场风自风庄家
  · 推荐 = `_apply_danger_guard` 后 `total_score` 最高者（= 程序真正会打的牌）
  · **不发动自动出牌**、不碰 wire，纯离线计算

用法：
    python own_discard_review.py --input <mjson> --out <json>     # 单局
    python own_discard_review.py --batch "logs/mjai/*.mjson" \\
        --out logs/own_review.json --procs 4                      # 批量
"""
import argparse
import glob
import importlib.util
import json
import os
import sys
import tkinter as tk
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SRC = ROOT / "日麻记牌器增强版.py"
MJAI_DIR = ROOT / "logs" / "mjai"

_SUIT = {"m": "man", "p": "pin", "s": "sou"}
_HONOR = {"E": 1, "S": 2, "W": 3, "N": 4, "P": 5, "F": 6, "C": 7}


def parse_tile(p, MT):
    """mjai 牌面 -> MahjongTile；赤5 与普通5 同身份（程序内部不区分）。"""
    if not p or p == "?":
        return None
    if len(p) == 3 and p.endswith("r"):
        p = p[:2]
    if p in _HONOR:
        return MT("honor", _HONOR[p])
    return MT(_SUIT[p[-1]], int(p[:-1]))


_SEAT_KEY = {0: "east", 1: "south", 2: "west", 3: "north"}


def load_module():
    """导入主程序（每进程一次）。★注意：必须在 tk.Tk() 之前 import 也可以，
    但 tk.StringVar 必须 Tk 之后建 → 由 setup 里保证。★"""
    if str(SRC.parent) not in sys.path:
        sys.path.insert(0, str(SRC.parent))
    spec = importlib.util.spec_from_file_location("mj_own_review", str(SRC))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mj_own_review"] = mod
    spec.loader.exec_module(mod)
    # 隔离自动诊断（模块级裸名）
    mod.auto_diag = lambda msg, tag="AUTO": None
    return mod


class MockTurnManager:
    def __init__(self, my_wind_cn):
        self.wind_names = {"east": "东", "south": "南", "west": "西", "north": "北"}
        self.player_wind = my_wind_cn

    def get_my_position(self):
        return self._pos or "east"

    def get_relative_positions(self):
        p = self._pos or "east"
        idx = ["east", "south", "west", "north"].index(p)
        return {"self": p,
                "next": ["east", "south", "west", "north"][(idx + 1) % 4],
                "opposite": ["east", "south", "west", "north"][(idx + 2) % 4],
                "prev": ["east", "south", "west", "north"][(idx + 3) % 4]}


def build_state(events, seat, MT, mod):
    """沿事件流回放到「我方第 k 次 tsumo 之前」，返回每个 tsumo 点的状态快照。"""
    e0 = None
    for e in events:
        if e.get("type") == "start_kyoku":
            e0 = e
            break
    if e0 is None:
        return []

    bakaze_cn = {"E": "东", "S": "南", "W": "西", "N": "北"}.get(e0.get("bakaze"), "东")
    oya = e0.get("oya", 0)
    # 自风：以庄家为东，逆时针
    wind_order = ["east", "south", "west", "north"]
    my_wind = wind_order[(seat - oya) % 4]
    my_wind_cn = {"east": "东", "south": "南", "west": "西", "north": "北"}[my_wind]

    hands = {s: [] for s in range(4)}
    melds = {s: [] for s in range(4)}
    discards = {s: [] for s in range(4)}
    riichi = set()
    dora = []
    if e0.get("dora_marker"):
        t = parse_tile(e0["dora_marker"], MT)
        if t:
            dora.append(t)
    tiles_left = 70

    snaps = []
    for i, e in enumerate(events):
        t = e.get("type")
        a = e.get("actor")
        if t == "start_kyoku":
            for pid, h in enumerate(e.get("tehais", [])):
                hands[pid] = [parse_tile(x, MT) for x in h
                              if parse_tile(x, MT) is not None]
            continue
        if t == "tsumo":
            p = parse_tile(e.get("pai"), MT)
            if p is not None and a is not None:
                hands[a].append(p)
            if a == seat:
                # ✅ 决策点：**先把摸到的牌加进手牌**（14 张），再记录快照
                # —— 踩过：先记快照后加牌，导致每次都是 13 张、分析端判"手牌不足"
                snaps.append({
                    "idx": len(snaps),
                    "event_index": i,
                    "tsumo_pai": e.get("pai"),
                    "hand": list(hands[seat]),
                    "melds": [dict(m) for m in melds[seat]],
                    "discards": {s: list(discards[s]) for s in range(4)},
                    "riichi": set(riichi),
                    "dora": list(dora),
                    "tiles_left": tiles_left,
                    "bakaze_cn": bakaze_cn,
                    "my_wind_cn": my_wind_cn,
                    "is_dealer": (seat == oya),
                })
            tiles_left = max(0, tiles_left - 1)
        elif t == "dahai":
            p = parse_tile(e.get("pai"), MT)
            if p is not None and a is not None:
                if p in hands[a]:
                    hands[a].remove(p)
                discards[a].append(p)
        elif t in ("chi", "pon", "daiminkan", "ankan"):
            cons = [parse_tile(x, MT) for x in (e.get("consumed") or [])]
            cons = [c for c in cons if c is not None]
            pai = parse_tile(e.get("pai"), MT)
            for c in cons:
                if c in hands[a]:
                    hands[a].remove(c)
            tiles = (cons + ([pai] if pai is not None else []))
            if t == "chi":
                tiles = sorted(tiles, key=lambda x: (getattr(x, "suit", ""),
                                                     getattr(x, "value", 0)))
            melds[a].append({"tiles": tiles, "type": t,
                             "is_ankan": (t == "ankan")})
        elif t == "kakan":
            p = parse_tile(e.get("pai"), MT)
            if p is not None and a is not None:
                if p in hands[a]:
                    hands[a].remove(p)
                for m in melds[a]:
                    if (m.get("type") in ("pon", "daiminkan")
                            and m["tiles"] and m["tiles"][0] == p):
                        m["tiles"].append(p)
                        m["type"] = "kan"
                        break
        elif t == "reach":
            if a is not None:
                riichi.add(a)
        elif t == "dora":
            p = parse_tile(e.get("dora_marker"), MT)
            if p is not None:
                dora.append(p)
    return snaps


def eval_one(task):
    """对一局的所有 tsumo 决策点跑离线推荐。"""
    name, fp, mod_src = task
    try:
        mod = load_module()
        MT = mod.MahjongTile
        G = mod.CompleteMahjongRecordEnhancedGUI
    except Exception as e:
        return name, None, {"error": "import: %s" % e}

    with open(fp, encoding="utf-8") as f:
        events = [json.loads(l) for l in f if l.strip()]

    seat = 3
    best = -1
    for e in events:
        if e.get("type") == "start_kyoku":
            for pid, t in enumerate(e.get("tehais", [])):
                v = sum(1 for x in t if x != "?")
                if v > best:
                    best, seat = v, pid
            break

    snaps = build_state(events, seat, MT, mod)
    root = None
    out = []
    errs = []
    for sn in snaps:
        try:
            if sn["tsumo_pai"] in (None, "?"):
                # 摸牌未知 ⇒ 手牌里没有那张，仍可用现有 13 张算（少 1 张无法评估）
                if len(sn["hand"]) != 14:
                    out.append({"idx": sn["idx"], "skip": "摸牌未知且手牌非14"})
                    continue
            g = G.__new__(G)
            tm = MockTurnManager(sn["my_wind_cn"])
            tm._pos = {"东": "east", "南": "south",
                       "西": "west", "北": "north"}[sn["my_wind_cn"]]
            g.turn_manager = tm
            if root is None:
                root = tk.Tk()
                root.withdraw()
            g.root = root
            pos = tm._pos
            g.player_hands = {k: [] for k in ("east", "south", "west", "north")}
            g.player_melds = {k: [] for k in ("east", "south", "west", "north")}
            g.public_discards = {k: list(sn["discards"].get(s, []))
                                 for s, k in _SEAT_KEY.items()}
            g.player_hands[pos] = list(sn["hand"])
            g.player_melds[pos] = [dict(m) for m in sn["melds"]]
            # ★这三个必须是真 tk 变量★：_smart_discard_analysis_core 里
            # 直接 `.get()`，塞 None 会 AttributeError（踩过）
            g.round_wind_var = tk.StringVar(value=sn["bakaze_cn"])
            g.player_wind_var = tk.StringVar(value=sn["my_wind_cn"])
            g.is_dealer_var = tk.BooleanVar(value=bool(sn["is_dealer"]))
            g.current_dora_indicators = list(sn["dora"])
            g.is_sanma = False
            g.mini_overlay = None
            g.riichi_players = {_SEAT_KEY[s] for s in sn["riichi"]}
            g._is_my_turn = True
            g._analysis_thread = None
            g._last_hand_snapshot = None
            g._analysis_loading_active = False
            g.tiles_left = sn["tiles_left"]
            g.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
            g._kyuushu_available = False
            g._kyuushu_seen = False
            g._kyuushu_stamp = 0.0

            g.root.after = lambda ms, func=None, *a: (func(*a) if func else None)
            g._stop_analysis_loading = lambda: None
            g._update_work_log = lambda msg: None
            g._stop_meld_flash = lambda: None
            g._start_mini_meld_flash = lambda *a, **kw: None
            g.analysis_text = tk.Text(root)
            g.rec_text = tk.Text(root)
            g.rec_highlight_lbl = tk.Label(root)
            g.work_log_text = tk.StringVar()

            snap_box = {}
            orig = g._apply_danger_guard

            def _wrap(results, *a, **kw):
                snap_box["rows"] = [dict(r) for r in results]
                return orig(results, *a, **kw)

            g._apply_danger_guard = _wrap
            g._smart_discard_analysis_core()
            rows = snap_box.get("rows") or []
            if not rows:
                out.append({"idx": sn["idx"], "skip": "无候选"})
                continue
            rows.sort(key=lambda r: r.get("total_score", 0), reverse=True)
            out.append({
                "idx": sn["idx"],
                "tsumo_pai": sn["tsumo_pai"],
                "top1": str(rows[0].get("tile")),
                "top3": [str(r.get("tile")) for r in rows[:3]],
                "n_cands": len(rows),
                "score": rows[0].get("total_score"),
            })
        except Exception as ex:
            import traceback
            errs.append("idx=%s %s" % (sn.get("idx"), traceback.format_exc()[-300:]))
            out.append({"idx": sn.get("idx"), "error": str(ex)[:200]})
    if root is not None:
        try:
            root.destroy()
        except Exception:
            pass
    return name, out, {"errors": errs[:3], "n": len(out)}


def _worker(task):
    return eval_one(task)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input")
    ap.add_argument("--batch")
    ap.add_argument("--out", required=True)
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    if args.input:
        files = [args.input]
    elif args.batch:
        files = sorted(glob.glob(args.batch))
    else:
        files = sorted(str(f) for f in MJAI_DIR.glob("*.mjson"))
    if args.limit:
        files = files[:args.limit]
    if not files:
        print("no input", file=sys.stderr)
        return 1

    tasks = [(Path(fp).stem, fp, str(SRC)) for fp in files]
    results, status = {}, {}
    procs = max(1, args.procs)
    print("[run] %d games, %d procs -> %s" % (len(tasks), procs, args.out),
          flush=True)
    if procs == 1:
        it = map(_worker, tasks)
    else:
        pool = Pool(processes=procs)
        it = pool.imap_unordered(_worker, tasks, chunksize=1)

    done = 0
    for name, out, st in it:
        done += 1
        results[name] = out if out is not None else []
        status[name] = st
        if done % 10 == 0 or done == len(tasks):
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(results, f, ensure_ascii=False)
            sp = str(Path(args.out).with_name(Path(args.out).stem + "_status.json"))
            with open(sp, "w", encoding="utf-8") as f:
                json.dump(status, f, ensure_ascii=False, indent=1)
            print("[%d/%d] %s: %s 点" % (done, len(tasks), name,
                                         len(out) if out else "ERR"), flush=True)
    if procs > 1:
        pool.close()
        pool.join()

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False)
    sp = str(Path(args.out).with_name(Path(args.out).stem + "_status.json"))
    with open(sp, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=1)
    tot = sum(len(v) for v in results.values())
    print("done: %d games, %d decisions -> %s" % (len(results), tot, args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())

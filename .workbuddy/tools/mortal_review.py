# -*- coding: utf-8 -*-
"""Mortal V3 批量复盘 → 与 engine_review.py 同构的 decisions JSON
r57.5 · 2026-10-25

任务 D 交付物：对 405 局 mjson 逐决策点输出 Mortal 候选列表，结构与
logs/engine_review.json（akochan）完全同构，供三方对比报告直接消费。

与旧方案（mjai-reviewer -e mortal + Rust mortal 二进制）的差异：
  · Mortal main 已重写为 Python+PyTorch（V3），旧 Rust mortal 二进制协议废弃
  · 权重：官方从不公开（gist cf3f0173），采用社区训练版
    HuggingFace VoidShine/mortal-298k（v4 架构 192ch×40blocks，Tenhou 高段
    2025-2026 牌谱训练，mjai.ekyu.moe 相似度 83-92%）
  · libriichi（Rust pyo3 扩展）在本机构建：
      cargo build --release -p libriichi --target x86_64-pc-windows-gnu
        --features abi3（PYO3_PYTHON=3.12 构建解释器，abi3 兼容 3.14 运行时）
  · 不走 mjai-reviewer（它还要 GRP 权重才肯出报告），自己驱动 libriichi.mjai.Bot

候选解码（libriichi consts.rs ACTION_SPACE=46）：
  0-36 打牌（0-33 常规、34/35/36 = 5mr/5pr/5sr）
  37 立直  38/39/40 吃(低/中/高)  41 碰  42 杠  43 和了  44 流局  45 跳过
q = meta.q_values[action]（模型原生输出，相对順位点）；
prob = softmax(q/T=0.1)（mjai-reviewer 展示口径，非原生 policy head）。

决策点口径与 akochan 侧一致：我的 tsumo（含立直/杠选择）+ 对手 dahai/kakan。
差异点（报告须知）：我方立直宣告后 mortal 会多一个「立直切牌」决策点
（trigger_type=reach），akochan 把它折叠进 tsumo 决策 —— 指标只取
trigger_type=tsumo 的决策点，两边口径对齐。

用法：
    python mortal_review.py --input <mjson> --out <json>
    python mortal_review.py --batch "logs/mjai/*.mjson" \
        --out logs/mortal_review.json --procs 4
产物：
    logs/mortal_review.json         {局名: [决策点...]}
    logs/mortal_review_status.json  {局名: 状态}
"""

import argparse
import glob
import json
import math
import os
import sys
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
TMP = HERE.parent / "tmp"
MORTAL_SRC = TMP / "mortal-src"
MORTAL_PY = MORTAL_SRC / "mortal"
PYD_DIR = MORTAL_SRC / "target" / "x86_64-pc-windows-gnu" / "release"
WEIGHTS = TMP / "mortal-weights" / "mortal_298k.pth"
MJAI_DIR = HERE.parent.parent / "logs" / "mjai"

sys.path.insert(0, str(PYD_DIR))
sys.path.insert(0, str(MORTAL_PY))

TEMPERATURE = 0.1     # mjai-reviewer 展示口径
AKA_DECODE = {34: "5mr", 35: "5pr", 36: "5sr"}


def tile_str(i: int) -> str:
    if i in AKA_DECODE:
        return AKA_DECODE[i]
    if i >= 27:                          # 字牌 27=E 28=S 29=W 30=N 31=P 32=F 33=C
        return "ESWNPFC"[i - 27]
    suit, n = divmod(i, 9)
    return f"{n + 1}{'mps'[suit]}"


def decode_action(i: int):
    """动作位 → (type, pai)；type 与 akochan 候选对齐。"""
    if i <= 36:
        return "dahai", tile_str(i)
    if i == 37:
        return "reach", ""
    if i in (38, 39, 40):
        return "chi", ""       # pai 在 trigger 里，候选不重复给
    if i == 41:
        return "pon", ""
    if i == 42:
        return "kan", ""
    if i == 43:
        return "agari", ""
    if i == 44:
        return "ryukyoku", ""
    return "none", ""


def compact_candidates(q_values, mask_bits):
    """★q_values 是压缩过的★：gen_meta（agent/mortal.rs）把 46 维 q 按
    mask 位升序过滤，q_values[k] 对应 mask_bits 第 k 个置位（升序）。"""
    bits = [i for i in range(46) if (mask_bits >> i) & 1]
    if not q_values or len(q_values) != len(bits):
        return None
    mx = max(q_values)
    exps = [math.exp((q - mx) / TEMPERATURE) for q in q_values]
    z = sum(exps) or 1.0
    cands = []
    for aid, q, e in zip(bits, q_values, exps):
        atype, pai = decode_action(aid)
        cands.append({
            "pai": pai,
            "type": atype,
            "actions": [atype],
            "q": q,
            "prob": round(e / z, 6),
        })
    cands.sort(key=lambda x: -x["q"])
    return cands


class MortalRunner:
    """惰性单例：每个 worker 进程加载一份模型。"""

    def __init__(self):
        import torch
        from model import Brain, DQN          # mortal-src/mortal/model.py
        from engine import MortalEngine
        from libriichi.mjai import Bot

        # 设备：MORTAL_DEVICE 环境变量优先（如 "cpu"/"cuda"），否则自动检测
        env_dev = os.environ.get("MORTAL_DEVICE", "").strip()
        if env_dev:
            device = torch.device(env_dev)
        else:
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.device = device

        state = torch.load(str(WEIGHTS), weights_only=True, map_location="cpu")
        cfg = state["config"]
        version = cfg["control"].get("version", 4)
        num_blocks = cfg["resnet"]["num_blocks"]
        conv_channels = cfg["resnet"]["conv_channels"]

        mortal = Brain(version=version, num_blocks=num_blocks,
                       conv_channels=conv_channels).eval()
        dqn = DQN(version=version).eval()
        mortal.load_state_dict(state["mortal"])
        dqn.load_state_dict(state["current_dqn"])

        self.engine = MortalEngine(
            mortal, dqn,
            version=version,
            is_oracle=False,
            device=device,
            enable_amp=os.environ.get("MORTAL_AMP", "") == "1",
            enable_quick_eval=False,           # 复盘要每个决策点都出候选
            enable_rule_based_agari_guard=True,
            name="mortal",
        )
        print(f"[mortal] device={device} amp={self.engine.enable_amp}", flush=True)
        self.Bot = Bot
        self.version = version

    def review_file(self, mjson_path: str, seat):
        """返回 (decisions, status)。seat=None 时自动检测（同 akochan 口径）。"""
        with open(mjson_path, encoding="utf-8") as f:
            events = [json.loads(l) for l in f if l.strip()]
        if seat is None:
            seat = 0
            best_vis = -1
            for e in events:
                if e.get("type") == "start_kyoku":
                    for pid, t in enumerate(e.get("tehais", [])):
                        vis = sum(1 for x in t if x != "?")
                        if vis > best_vis:
                            best_vis, seat = vis, pid
                    break

        bot = self.Bot(self.engine, seat)
        decisions = []
        idx = 0
        errors = []

        def feed(ev):
            nonlocal idx
            line = json.dumps(ev, ensure_ascii=False)
            try:
                reaction = bot.react(line)
            except Exception as ex:
                errors.append("feed %s: %s" % (ev.get("type"), ex))
                return
            if reaction is None:
                return
            r = json.loads(reaction)
            meta = r.get("meta") or {}
            q_values = meta.get("q_values")
            mask_bits = meta.get("mask_bits")
            cand = compact_candidates(q_values, mask_bits) or []
            decisions.append({
                "idx": idx,
                "seat": seat,
                "trigger_type": ev.get("type"),
                "trigger_pai": ev.get("pai"),
                "trigger_actor": ev.get("actor"),
                "candidates": cand,
            })
            idx += 1

        feed({"type": "start_game"})
        for ev in events:
            feed(ev)
        feed({"type": "end_game"})

        n_tsumo_trig = sum(1 for e in events
                           if e.get("type") == "tsumo"
                           and e.get("actor") == seat)
        n_opp_trig = sum(1 for e in events
                         if e.get("type") in ("dahai", "kakan")
                         and e.get("actor") != seat)
        status = {
            "expected_triggers": n_tsumo_trig + n_opp_trig,
            "reactions": len(decisions),
            "tsumo_decisions": sum(1 for d in decisions
                                   if d["trigger_type"] == "tsumo"),
            "coverage": round(len(decisions) / max(1, n_tsumo_trig + n_opp_trig), 4),
            "errors": errors[:3],
            "error": None,
        }
        return decisions, status


_RUNNER = None


def _get_runner():
    global _RUNNER
    if _RUNNER is None:
        _RUNNER = MortalRunner()
    return _RUNNER


def _worker(task):
    name, fp, seat = task
    try:
        decisions, status = _get_runner().review_file(fp, seat)
        return name, decisions, status
    except Exception as e:
        import traceback
        return name, None, {
            "error": "%s | %s" % (e, traceback.format_exc()[-400:]),
            "expected_triggers": 0, "reactions": 0, "tsumo_decisions": 0,
            "coverage": 0.0, "errors": [],
        }


def _save(out_path, status_path, results, status):
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False)
    with open(status_path, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="single mjson file")
    ap.add_argument("--batch", help="glob pattern")
    ap.add_argument("--seat", type=int, default=None)
    ap.add_argument("--out", required=True,
                    help="output json（必填，防止误覆盖）")
    ap.add_argument("--procs", type=int, default=4)
    args = ap.parse_args()

    if not WEIGHTS.exists():
        print(f"[fatal] 权重不存在: {WEIGHTS}", file=sys.stderr)
        return 2
    if not (PYD_DIR / "libriichi.pyd").exists() and \
            not any((PYD_DIR / n).name.startswith("libriichi")
                    for n in os.listdir(PYD_DIR) if n.endswith(".dll")):
        print(f"[fatal] libriichi 未构建: {PYD_DIR}", file=sys.stderr)
        return 2

    if args.input:
        files = [args.input]
    elif args.batch:
        files = sorted(glob.glob(args.batch))
    else:
        files = sorted(str(f) for f in MJAI_DIR.glob("*.mjson"))
    if not files:
        print("no input files", file=sys.stderr)
        return 1

    out_path = args.out
    status_path = str(Path(out_path).with_name(Path(out_path).stem + "_status.json"))
    tasks = [(Path(fp).stem, fp, args.seat) for fp in files]
    results, status = {}, {}
    n_err = 0
    done = 0
    procs = max(1, args.procs)
    print(f"[run] {len(tasks)} games, {procs} procs -> {out_path}", flush=True)

    if procs == 1:
        it = map(_worker, tasks)
    else:
        pool = Pool(processes=procs)
        it = pool.imap_unordered(_worker, tasks, chunksize=1)

    for name, decisions, st in it:
        done += 1
        if decisions is None:
            results[name] = {"error": st.get("error")}
            n_err += 1
        else:
            results[name] = decisions
        status[name] = st
        if done % 20 == 0 or done == len(tasks):
            _save(out_path, status_path, results, status)
            print(f"[{done}/{len(tasks)}] {name}: "
                  f"{len(decisions) if decisions else 'ERR'} decisions, err={n_err}",
                  flush=True)
    if procs > 1:
        pool.close()
        pool.join()

    _save(out_path, status_path, results, status)
    total = sum(len(v) for v in results.values() if isinstance(v, list))
    tsumo_total = sum(st.get("tsumo_decisions", 0) for st in status.values()
                      if isinstance(st, dict))
    print(f"done: {len(results)} games, {total} decisions "
          f"(tsumo {tsumo_total}) -> {out_path}, err={n_err}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

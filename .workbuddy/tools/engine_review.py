# -*- coding: utf-8 -*-
"""
AI 引擎推荐接口（akochan / mortal 双引擎）
r57.5 · 2026-10-25  —— Bug-2 四修正 + 多进程版

r57.5 修正（任务规格 §2）：
    1. START_GAME kyoku_first 4→0：akochan 的 kyoku_mod = kyoku_first +
       bakaze*4 + kyoku - 1，kyoku_first=4 白吃掉 4 的安全余量；改 0 后
       kyoku∈[1,4] 时断言恒过（Bug-1 已把 kyoku 修回巡内局号）。
    2. timeout 45→900：实测单局完整跑完需 ~2min（g01 77 决策点），45s 只能
       收到 10 个 ⇒ 存量覆盖率仅 25%。
    3. 单局模式（--input）且无 --out 直接报错退出：防止 1 局覆盖批量产物
       （2026-10-25 夜已实际覆盖过一次 7.18MB/405 局，见任务规格 §5）。
    4. 输出与 trigger 数量不符时显式 WARN + 记入状态文件，不再静默 zip 截断。
    另：--procs 多进程（默认 4，akochan 每进程 OMP_NUM_THREADS=4）。

架构：
    logs/mjai/*.mjson      → mjai 事件流（replay_to_mjai.py 产物）
    engine_review.py       → 本文件：把 mjai 事件喂给引擎，采集推荐
    engine exe             → akochan/system.exe（pipe_detailed）或 mortal

用法：
    python engine_review.py --engine akochan --input <mjson> --seat 3 --out <json>
    python engine_review.py --engine akochan --batch "logs/mjai/*.mjson" \
        --out logs/engine_review.json --procs 4

产物：
    logs/engine_review.json         {局名: [决策点...]}（失败局: {"error": ...}）
    logs/engine_review_status.json  {局名: 覆盖率/断言/超时/错误 状态}
"""

import argparse
import glob
import json
import os
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
AKOCHAN_DIR = PROJECT_ROOT / ".workbuddy" / "tmp" / "akochan"
AKOCHAN_EXE = AKOCHAN_DIR / "system.exe"
AKOCHAN_TACTICS = AKOCHAN_DIR / "tactics.json"
MJAI_DIR = PROJECT_ROOT / "logs" / "mjai"

# 修正 1：kyoku_first 4→0
START_GAME = {"type": "start_game", "kyoku_first": 0, "aka_flag": True}

AKOCHAN_TIMEOUT = 900        # 修正 2：45s → 900s


class EngineError(Exception):
    pass


def _detect_seat(events: List[dict]) -> int:
    """自动检测座位：找 start_kyoku 中可见牌最多的座位"""
    for e in events:
        if e.get("type") == "start_kyoku":
            tehais = e.get("tehais", [])
            best_seat, best_vis = 0, -1
            for pid, t in enumerate(tehais):
                vis = sum(1 for x in t if x != "?")
                if vis > best_vis:
                    best_vis, best_seat = vis, pid
            return best_seat
    return 3


def run_akochan(mjson_path: str, seat: Optional[int] = None,
                verbose: bool = False) -> Tuple[List[dict], dict]:
    """
    跑 akochan pipe_detailed，返回 (决策点列表, 状态)。

    每个决策点：
        {
            "idx": int,             # 在触发事件序列中的序号
            "seat": int,
            "trigger_type": str,    # 触发推荐的事件类型 tsumo/dahai/kakan
            "trigger_pai": str,     # 触发事件的牌（tsumo=摸到的牌；★不是打出的牌★）
            "trigger_actor": int,
            "candidates": [         # 引擎候选（按 q_value 降序）
                {"pai": "5m", "type": "dahai", "q": 12.3, "prob": 0.45, ...},
                ...
            ],
        }
    状态 status：
        expected_triggers / received_outputs / coverage /
        assert_failed / timeout / error / stderr_head
    """
    status = {
        "expected_triggers": 0, "received_outputs": 0, "coverage": 0.0,
        "assert_failed": False, "timeout": False, "error": None,
        "stderr_head": "",
    }
    if not AKOCHAN_EXE.exists():
        raise EngineError(f"akochan not found: {AKOCHAN_EXE}")

    events = []
    with open(mjson_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))

    if seat is None:
        seat = _detect_seat(events)

    # 构造 stdin：start_game + 全部事件
    lines = [json.dumps(START_GAME, ensure_ascii=False)]
    for e in events:
        lines.append(json.dumps(e, ensure_ascii=False))
    stdin_data = "\n".join(lines) + "\n"

    env = dict(os.environ)
    msys_bin = Path(r"C:\Users\YYMY\msys64\mingw64\bin")
    env["PATH"] = str(msys_bin) + os.pathsep + env.get("PATH", "")
    env["OMP_NUM_THREADS"] = "4"

    # ★cwd 必须是 AKOCHAN_DIR，不许换成私有目录（r57.6 踩过）★
    # 试过给每局 mkdtemp 私有 cwd 来规避并发 assert，结果 akochan 把
    # 调试输出全打到 stdout（outputs 48955 行 / coverage 104159%），
    # 解析彻底崩掉。它依赖 cwd 下的资源文件定位，不能挪。
    proc = subprocess.Popen(
        [str(AKOCHAN_EXE), "pipe_detailed", str(AKOCHAN_TACTICS), str(seat)],
        cwd=str(AKOCHAN_DIR),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        encoding="utf-8",
        errors="replace",
    )
    try:
        stdout, stderr = proc.communicate(stdin_data, timeout=AKOCHAN_TIMEOUT)
    except subprocess.TimeoutExpired:
        status["timeout"] = True
        proc.kill()
        stdout, stderr = proc.communicate()
        if verbose:
            print(f"[akochan timeout] {Path(mjson_path).name}: "
                  f"killed after {AKOCHAN_TIMEOUT}s, "
                  f"got {len(stdout.splitlines())} lines", file=sys.stderr)

    if stderr and "Assertion failed" in stderr:
        status["assert_failed"] = True
    if stderr:
        status["stderr_head"] = stderr[:300]

    # 触发事件：我的 tsumo + 对手的 dahai/kakan，与输出行按事件序一一对应
    triggers = []
    for e in events:
        t = e.get("type")
        actor = e.get("actor")
        if actor is None:
            continue
        if (actor == seat and t == "tsumo") or (actor != seat and t in ("dahai", "kakan")):
            triggers.append(e)
    status["expected_triggers"] = len(triggers)

    # ★只数"真候选行"★（r57.6 修）
    # 旧口径拿 stdout 所有非空行当 received —— 但 akochan 每条结果前会插一行
    # `get_aka_flag: aka_flag is null`（实测 12005_g05：37 条结果对应 108 非空行
    # ⇒ coverage 191.9%，把正常局误判成"输出过多"）。
    # 真候选行的形态是 **JSON 数组**：[{"moves":[...], "review":{...}}]
    # 其中 moves 可能有多条（吃有多种切法时）—— 一条数组算**一个决策点**。
    _good_lines = []
    for l in stdout.splitlines():
        l = l.strip()
        if not l.startswith("["):
            continue
        try:
            o = json.loads(l)
        except Exception:
            continue
        if isinstance(o, list) and o:
            _good_lines.append(l)
    out_lines = _good_lines
    status["received_outputs"] = len(out_lines)
    if triggers:
        status["coverage"] = round(len(out_lines) / len(triggers), 4)

    # 修正 4：数量不符显式 WARN，不静默截断。akochan 按事件序输出，
    # 少于预期 = 进程中途死掉（尾部决策点缺失），对齐仍按事件序。
    if len(out_lines) != len(triggers):
        print(f"[align-warn] {Path(mjson_path).name}: "
              f"outputs={len(out_lines)} triggers={len(triggers)} "
              f"coverage={status['coverage']:.1%}"
              + ("  ASSERT-FAIL" if status["assert_failed"] else "")
              + ("  TIMEOUT" if status["timeout"] else ""),
              file=sys.stderr)

    decisions = []
    for i, (trig, out_line) in enumerate(zip(triggers, out_lines)):
        try:
            cands = json.loads(out_line)
        except json.JSONDecodeError as ex:
            # 不再静默丢弃：记一条 parse_error 决策点，保持计数诚实
            decisions.append({
                "idx": i, "seat": seat,
                "trigger_type": trig.get("type"),
                "trigger_pai": trig.get("pai"),
                "trigger_actor": trig.get("actor"),
                "parse_error": str(ex),
                "candidates": [],
            })
            continue
        if not isinstance(cands, list):
            decisions.append({
                "idx": i, "seat": seat,
                "trigger_type": trig.get("type"),
                "trigger_pai": trig.get("pai"),
                "trigger_actor": trig.get("actor"),
                "parse_error": "not a list",
                "candidates": [],
            })
            continue
        parsed = []
        for c in cands:
            moves = c.get("moves", [])
            review = c.get("review", {})
            if not moves:
                continue
            first = moves[0]
            mtype = first.get("type", "")
            pai = first.get("pai", "")
            action_types = [m.get("type", "") for m in moves]
            q = review.get("pt_exp_total", 0.0)
            prob = review.get("total_houjuu_hai_prob_now", 0.0)
            parsed.append({
                "pai": pai,
                "type": mtype,
                "actions": action_types,
                "q": q,
                "prob": prob,
                "review": review,
            })
        parsed.sort(key=lambda x: -x["q"])
        decisions.append({
            "idx": i,
            "seat": seat,
            "trigger_type": trig.get("type"),
            "trigger_pai": trig.get("pai"),
            "trigger_actor": trig.get("actor"),
            "candidates": parsed,
        })
    return decisions, status


def _worker(task):
    """多进程 worker：跑单局。必须模块级（Windows spawn）。"""
    name, fp, seat = task
    try:
        decisions, status = run_akochan(fp, seat)
        return name, decisions, status
    except Exception as e:
        return name, None, {"error": str(e), "expected_triggers": 0,
                            "received_outputs": 0, "coverage": 0.0,
                            "assert_failed": False, "timeout": False,
                            "stderr_head": ""}


def _save(out_path: str, results: dict, status_path: str, status: dict):
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False)
    with open(status_path, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=1)


def parse_args():
    p = argparse.ArgumentParser(description="akochan/mortal engine review")
    p.add_argument("--engine", choices=["akochan", "mortal"], default="akochan")
    p.add_argument("--input", help="single mjson file")
    p.add_argument("--batch", help="glob pattern for batch mode")
    p.add_argument("--seat", type=int, default=None, help="our seat (default: auto-detect)")
    p.add_argument("--out", help="output json file")
    p.add_argument("--procs", type=int, default=4,
                   help="worker processes (default 4; akochan uses 4 OMP threads each)")
    p.add_argument("--verbose", action="store_true")
    return p.parse_args()


def main():
    args = parse_args()

    if args.engine != "akochan":
        print("mortal engine not yet wired (needs mortal binary + weights)", file=sys.stderr)
        return 1

    # 修正 3：单局模式忘带 --out 直接报错退出（防覆盖批量产物）
    if args.input and not args.out:
        print("[fatal] 单局模式（--input）必须显式指定 --out，"
              "防止默认路径覆盖批量产物 engine_review.json（2026-10-25 夜事故）",
              file=sys.stderr)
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

    out_path = args.out or str(PROJECT_ROOT / "logs" / "engine_review.json")
    status_path = str(Path(out_path).with_name(
        Path(out_path).stem + "_status.json"))

    tasks = [(Path(fp).stem, fp, args.seat) for fp in files]
    results: Dict[str, object] = {}
    status: Dict[str, object] = {}
    n_err = n_assert = n_timeout = 0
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
        if st.get("assert_failed"):
            n_assert += 1
        if st.get("timeout"):
            n_timeout += 1
        if done % 20 == 0 or done == len(tasks):
            # 增量保存，防中途崩溃丢数据（2026-10-25 夜事故的教训）
            _save(out_path, results, status_path, status)
            print(f"[{done}/{len(tasks)}] {name}: "
                  f"{len(decisions) if decisions else 'ERR'} decisions, "
                  f"err={n_err} assert={n_assert} timeout={n_timeout}",
                  flush=True)
    if procs > 1:
        pool.close()
        pool.join()

    _save(out_path, results, status_path, status)
    total_dec = sum(len(v) for v in results.values() if isinstance(v, list))
    covers = [st["coverage"] for st in status.values()
              if isinstance(st, dict) and st.get("expected_triggers")]
    cov_min = min(covers) if covers else 0
    cov_avg = sum(covers) / len(covers) if covers else 0
    n_low = sum(1 for c in covers if c < 0.95)
    print(f"done: {len(results)} games, {total_dec} decisions -> {out_path}")
    print(f"coverage: avg={cov_avg:.1%} min={cov_min:.1%} "
          f"games<95%={n_low}  err={n_err} assert={n_assert} timeout={n_timeout}")
    print(f"status -> {status_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

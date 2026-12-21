# -*- coding: utf-8 -*-
"""通用批量重跑器：给一份局名清单，并行跑 akochan，产出可直接 merge 的 JSON。

用法：
    python rerun_batch.py <清单文件> [并发数]

特性（都是踩出来的）：
  · 断点续跑：已有 _o_<name>.json 且内容非空 ⇒ 跳过
  · 每局独立输出 _o_<name>.json + _o_<name>_status.json
  · 并发 N（每局起 1 个 python + 1 个 akochan，akochan 内部 OMP=4）
  · 单局超时 1800s（长局如 g10 有 78 决策点，实测 6 分钟左右）
  · 结束汇总到 regen/ako_batch.json（供 merge_review.py 消费）
"""
import glob
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将")
PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"
TOOL = ROOT / ".workbuddy" / "tools" / "engine_review.py"
OUTDIR = ROOT / ".workbuddy" / "tmp" / "regen"
OUTDIR.mkdir(parents=True, exist_ok=True)

if len(sys.argv) < 2:
    print("usage: rerun_batch.py <list.txt> [procs=4]")
    sys.exit(2)
LIST = Path(sys.argv[1])
PROCS = int(sys.argv[2]) if len(sys.argv) > 2 else 4

names = [x.strip() for x in open(LIST, encoding="utf-8") if x.strip()]


def out_path(n):
    return OUTDIR / ("_o_%s.json" % n)


def good(n):
    p = out_path(n)
    if not p.exists():
        return False
    try:
        d = json.load(open(p, encoding="utf-8"))
        return bool(d) and all(isinstance(v, list) and v for v in d.values())
    except Exception:
        return False


def run_one(n):
    if good(n):
        return n, "skip", 0.0
    f = ROOT / "logs" / "mjai" / (n + ".mjson")
    if not f.exists():
        return n, "missing", 0.0
    cmd = [PY, str(TOOL), "--engine", "akochan", "--input", str(f),
           "--out", str(out_path(n)), "--procs", "1"]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                           timeout=1800)
        dt = time.time() - t0
        if p.returncode != 0:
            return n, "rc=%s" % p.returncode, dt
        if not good(n):
            return n, "empty", dt
        d = json.load(open(out_path(n), encoding="utf-8"))
        stf = out_path(n).with_name(out_path(n).stem + "_status.json")
        cov, af = None, None
        if stf.exists():
            v = (json.load(open(stf, encoding="utf-8")) or {}).get(n) or {}
            cov, af = v.get("coverage"), v.get("assert_failed")
        return n, "ok %d点 cov=%s assert=%s" % (
            sum(len(v) for v in d.values()), cov, af), dt
    except subprocess.TimeoutExpired:
        return n, "timeout", time.time() - t0


todo = [n for n in names if not good(n)]
print("[plan] 清单 %d 局，待跑 %d 局，并发 %d"
      % (len(names), len(todo), PROCS), flush=True)

with ThreadPoolExecutor(max_workers=PROCS) as ex:
    futs = {ex.submit(run_one, n): n for n in todo}
    for fu in as_completed(futs):
        n, res, dt = fu.result()
        print("  %-30s %-40s %s" % (n, res, "%.0fs" % dt if dt else ""),
              flush=True)

agg, agg_st = {}, {}
for n in names:
    p = out_path(n)
    if not p.exists():
        continue
    try:
        agg.update(json.load(open(p, encoding="utf-8")))
    except Exception:
        pass
    stf = p.with_name(p.stem + "_status.json")
    if stf.exists():
        agg_st.update(json.load(open(stf, encoding="utf-8")))

with open(OUTDIR / "ako_batch.json", "w", encoding="utf-8") as f:
    json.dump(agg, f, ensure_ascii=False)
with open(OUTDIR / "ako_batch_status.json", "w", encoding="utf-8") as f:
    json.dump(agg_st, f, ensure_ascii=False, indent=1)

print()
print("汇总:", len(agg), "/", len(names), "局 ->", OUTDIR / "ako_batch.json")
miss = [n for n in names if n not in agg]
if miss:
    print("仍缺 %d:" % len(miss), miss[:20])

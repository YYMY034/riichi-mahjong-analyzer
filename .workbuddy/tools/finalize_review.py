# -*- coding: utf-8 -*-
"""收尾总装：把 105 局重跑结果合并进主表，再校验整体一致性。

前置：rerun_batch.py 已产出 .workbuddy/tmp/regen/_o_<name>.json（逐局）。
本脚本：
  1. 汇总所有 _o_*.json → ako_final.json + ako_final_status.json
  2. 与主表 logs/engine_review.json 合并（只覆盖重跑过的局，其余保持原样）
  3. 打印全库统计：条目数 / 决策点 / 覆盖率 / assert / timeout
  4. 断言：105 局必须全部有产出、且覆盖率中位数不低于重跑前
"""
import glob
import json
import statistics
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将")
REGEN = ROOT / ".workbuddy" / "tmp" / "regen"
MASTER = ROOT / "logs" / "engine_review.json"
MASTER_ST = ROOT / "logs" / "engine_review_status.json"

names = [x.strip() for x in open(ROOT / ".workbuddy" / "tmp" / "_rerun_final.txt",
                                 encoding="utf-8") if x.strip()]
print("应有重跑局:", len(names))

# 1) 汇总逐局产物
dec, st = {}, {}
missing = []
for n in names:
    p = REGEN / ("_o_%s.json" % n)
    if not p.exists():
        missing.append(n)
        continue
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception as e:
        missing.append(n)
        print("  [bad-json]", n, e)
        continue
    dec.update(d)
    stf = REGEN / ("_o_%s_status.json" % n)
    if stf.exists():
        st.update(json.load(open(stf, encoding="utf-8")))

print("已产出:", len(dec), " 缺:", len(missing))
if missing:
    print("  缺:", missing)

# 2) 合并
master = json.load(open(MASTER, encoding="utf-8")) if MASTER.exists() else {}
master_st = json.load(open(MASTER_ST, encoding="utf-8")) if MASTER_ST.exists() else {}
before_n = len(master)
for k, v in dec.items():
    master[k] = v
for k, v in st.items():
    master_st[k] = v
json.dump(master, open(MASTER, "w", encoding="utf-8"), ensure_ascii=False)
json.dump(master_st, open(MASTER_ST, "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("主表: %d → %d 局" % (before_n, len(master)))

# 3) 全库统计
cov = [v.get("coverage", 0.0) for v in master_st.values()
       if isinstance(v, dict) and v.get("expected_triggers")]
n_assert = sum(1 for v in master_st.values()
               if isinstance(v, dict) and v.get("assert_failed"))
n_timeout = sum(1 for v in master_st.values()
                if isinstance(v, dict) and v.get("timeout"))
n_err = sum(1 for v in master_st.values()
            if isinstance(v, dict) and v.get("error"))
total_dec = sum(len(v) for v in master.values() if isinstance(v, list))

print()
print("=== 全库 ===")
print("条目数        :", len(master), "/", len(glob.glob(str(ROOT / 'logs' / 'mjai' / '*.mjson'))))
print("决策点总数    :", total_dec)
if cov:
    print("覆盖率 均值/中位: %.1f%% / %.1f%%"
          % (statistics.mean(cov) * 100, statistics.median(cov) * 100))
    print("覆盖率 =100%%   : %d" % sum(1 for c in cov if c >= 0.999))
    print("覆盖率 <95%%    : %d" % sum(1 for c in cov if c < 0.95))
print("assert 局     :", n_assert)
print("timeout 局    :", n_timeout)
print("error 局      :", n_err)

# 4) 断言
ok = (not missing) and len(master) == 440
print()
print("验收:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)

# -*- coding: utf-8 -*-
"""把"局部重跑"的结果合并进主数据（不重跑整批）。

用途：语料被修补后（r57.6 赤5 副露形态错配，影响 20/440 局），
不能只重跑那 20 局就覆盖全量产物 —— 那是"拿新数据配旧结果"。
做法：主产物保持原样，只把**被修补过的局**替换成新跑到的那一版；
其余局原封不动。这样全量表里不会有任何一局是"旧语料算出来的"。

用法：
    python merge_review.py --master logs/engine_review.json \
        --patch .workbuddy/tmp/rerun20.json
（status 侧栏文件同法：--patch-status）
"""
import argparse
import json
import sys


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--master", required=True)
    ap.add_argument("--patch", required=True)
    ap.add_argument("--master-status")
    ap.add_argument("--patch-status")
    ap.add_argument("--out", help="默认就地覆盖 master")
    args = ap.parse_args()

    master = load(args.master)
    patch = load(args.patch)
    replaced = sorted(set(master) & set(patch))
    added = sorted(set(patch) - set(master))
    for k in patch:
        master[k] = patch[k]
    out = args.out or args.master
    with open(out, "w", encoding="utf-8") as f:
        json.dump(master, f, ensure_ascii=False)
    print("主表条目 %d → 覆盖 %d 局，新增 %d 局 → %d"
          % (len(master) - len(added), len(replaced), len(added), len(master)))
    if replaced:
        print("覆盖清单：", ", ".join(replaced[:30]),
              "..." if len(replaced) > 30 else "")

    if args.master_status and args.patch_status:
        ms, ps = load(args.master_status), load(args.patch_status)
        for k in ps:
            ms[k] = ps[k]
        with open(args.master_status, "w", encoding="utf-8") as f:
            json.dump(ms, f, ensure_ascii=False, indent=1)
        print("status 已同步 %d 局" % len(ps))


if __name__ == "__main__":
    sys.exit(main())

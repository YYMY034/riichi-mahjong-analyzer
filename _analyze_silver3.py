import json, os, glob, re
from collections import Counter, defaultdict

log_dir = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs"
mjai_dir = os.path.join(log_dir, "mjai")

fold_full = 0
fold_warn = 0
defense_guard = 0
danger_extreme = 0
danger_veto = 0
riichi_kingdom = 0
riichi_kingdom_block = 0
meld_verdict_skip = 0
total_log_lines = 0

for lf in sorted(glob.glob(os.path.join(log_dir, "auto_debug_*.log"))):
    try:
        with open(lf, "r", encoding="utf-8") as f:
            for line in f:
                total_log_lines += 1
                if "[DEFENSE]" in line:
                    if "全弃" in line or "folding" in line.lower() or "整手交枪" in line:
                        fold_full += 1
                    if "预警档" in line:
                        fold_warn += 1
                    if "危险牌垫后" in line or "高危牌垫后" in line:
                        defense_guard += 1
                    if "极端危险" in line:
                        danger_extreme += 1
                    if "否决级" in line:
                        danger_veto += 1
                if "[KINGDOM]" in line or "kingdom" in line.lower():
                    riichi_kingdom += 1
                    if "block" in line.lower() or "不立" in line or "defer" in line.lower():
                        riichi_kingdom_block += 1
                if "[MELD]" in line and ("skip" in line.lower() or "跳过" in line):
                    meld_verdict_skip += 1
    except:
        continue

print("=== defense events from auto_debug logs ===")
print(f"total_log_lines: {total_log_lines}")
print(f"fold_full: {fold_full}")
print(f"fold_warn: {fold_warn}")
print(f"defense_guard: {defense_guard}")
print(f"danger_extreme: {danger_extreme}")
print(f"danger_veto: {danger_veto}")
print(f"kingdom_events: {riichi_kingdom}")
print(f"kingdom_blocks: {riichi_kingdom_block}")
print(f"meld_skips: {meld_verdict_skip}")

csv_path = os.path.join(mjai_dir, "discard_audit_final.csv")
if os.path.exists(csv_path):
    categories = Counter()
    agree_count = 0
    disagree_count = 0
    inject_count = 0
    total_rows = 0
    with open(csv_path, "r", encoding="utf-8") as f:
        header = f.readline()
        for line in f:
            total_rows += 1
            parts = line.strip().split(",")
            if len(parts) >= 3:
                cat = parts[1]
                categories[cat] += 1
                rec = parts[2]
                actual = parts[3]
                inject = parts[4] if len(parts) > 4 else ""
                if rec == actual:
                    agree_count += 1
                else:
                    disagree_count += 1
                if inject and inject != rec:
                    inject_count += 1
    print(f"\n=== discard audit ===")
    print(f"total_rows: {total_rows}")
    print(f"agree: {agree_count}  ({agree_count/total_rows*100:.1f}%)")
    print(f"disagree: {disagree_count}  ({disagree_count/total_rows*100:.1f}%)")
    print(f"injected: {inject_count}")
    print(f"categories: {dict(categories)}")

results_by_kyoku = defaultdict(lambda: {"win": 0, "dealin": 0, "other": 0})
mjson_files = sorted(glob.glob(os.path.join(mjai_dir, "*.mjson")))
for mf in mjson_files:
    try:
        with open(mf, "r", encoding="utf-8") as f:
            events = [json.loads(line) for line in f if line.strip()]
    except:
        continue
    meta_f = mf.replace(".mjson", ".meta.json")
    my_pos = 3
    bakaze = "E"
    kyoku = 1
    if os.path.exists(meta_f):
        try:
            with open(meta_f, "r", encoding="utf-8") as f:
                meta = json.load(f)
            my_pos = meta.get("my_mjai_pos", 3)
            bakaze = meta.get("bakaze", "E")
            kyoku = meta.get("kyoku", 1)
        except:
            pass
    key = f"{bakaze}{kyoku}"
    for ev in events:
        t = ev.get("type", "")
        if t == "hora":
            actor = ev.get("actor")
            target = ev.get("target", actor)
            if actor == my_pos:
                results_by_kyoku[key]["win"] += 1
            elif target == my_pos:
                results_by_kyoku[key]["dealin"] += 1
            else:
                results_by_kyoku[key]["other"] += 1
print(f"\n=== results by kyoku ===")
for k in sorted(results_by_kyoku.keys()):
    v = results_by_kyoku[k]
    total = v["win"] + v["dealin"] + v["other"]
    if total > 0:
        print(f"{k}: win={v['win']} dealin={v['dealin']} other={v['other']} total={total}")

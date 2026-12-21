import json, glob, os, re
from collections import Counter

base = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs"
files = sorted(glob.glob(os.path.join(base, "replay_20261101*.json")))
tot = Counter()

for f in files:
    with open(f, encoding="utf-8") as fp:
        data = json.load(fp)
    try:
        my = int(data.get("my_seat_no", -1))
    except:
        my = -1
    fs = data.get("final_scores") or []
    myscore = fs[my] if isinstance(fs, list) and 0 <= my < len(fs) else "?"
    evs = data.get("events", [])
    hora, dealins = [], []
    ryuu = 0
    kmarks = Counter()
    for ev in evs:
        d = ev.get("details")
        msg = d.get("message", "") if isinstance(d, dict) else ""
        if not isinstance(msg, str):
            continue
        m = re.search(r"玩家(\d+)\s*(荣和|自摸)", msg)
        if m:
            pts = 0
            pm = re.search(r"（(\d+)点）", msg)
            if pm:
                pts = int(pm.group(1))
            ym = re.search(r"符：(.*?)（", msg)
            yaku = ym.group(1) if ym else "?"
            hora.append((int(m.group(1)), m.group(2), pts, yaku))
            continue
        m2 = re.search(r"玩家(\d+)\s*(放铳|点炮)", msg)
        if m2:
            dealins.append(int(m2.group(1)))
            continue
        if "流局" in msg and "[DEFENSE]" not in msg:
            ryuu += 1
        km = re.search(r"[东南][一二三四]局", msg)
        if km:
            kmarks[km.group(0)] += 1
    myw = [h for h in hora if h[0] == my]
    oppw = [h for h in hora if h[0] != my]
    mydeal = [x for x in dealins if x == my]
    print(os.path.basename(f))
    print(f"  my_seat={my} my_score={myscore} hora={len(hora)} mywin={len(myw)} oppwin={len(oppw)} mydealin={len(mydeal)} ryuu={ryuu}")
    print(f"  kyoku_marks={dict(kmarks)}")
    for h in myw:
        print(f"    MYWIN {h[1]} {h[2]}pt yaku={h[3]}")
    for h in oppw:
        if h[2] >= 7700:
            print(f"    OPPBIG p{h[0]} {h[1]} {h[2]}pt yaku={h[3]}")
    tot["kyoku"] += len(hora) + ryuu
    tot["mywin"] += len(myw)
    tot["oppwin"] += len(oppw)
    tot["mydeal"] += len(mydeal)
    tot["mypt"] += sum(h[2] for h in myw)
    tot["opppt"] += sum(h[2] for h in oppw)

print("=== AGG ===")
k = tot["kyoku"]
wr = (tot["mywin"] / k * 100) if k else 0
print(f"kyoku~{k} mywin={tot['mywin']} ({wr:.1f}%) oppwin={tot['oppwin']} mydealin={tot['mydeal']}")
print(f"my_winpt={tot['mypt']} opp_winpt={tot['opppt']}")
print("baseline: win=21.4% dealin=13.8% riichi_win=52.1% dealin_vs_riichi=50.5%")

cnt = Counter()
logf = os.path.join(base, "auto_debug_20261101.log")
with open(logf, encoding="utf-8", errors="replace") as fp:
    for line in fp:
        if "[DEFENSE]" in line:
            cnt["def"] += 1
        if "全弃" in line:
            cnt["fold_full"] += 1
        if "预警档" in line:
            cnt["fold_warn"] += 1
        if "极端危险" in line:
            cnt["danger_ext"] += 1
        if "否决级" in line:
            cnt["danger_veto"] += 1
        if "立直判断" in line:
            cnt["riichi_judge"] += 1
        if "推荐立直" in line:
            cnt["riichi_yes"] += 1
        if "谨慎立直" in line:
            cnt["riichi_careful"] += 1
        if "没关掉" in line:
            cnt["popup_fail"] += 1
        if re.search(r"听牌率 (8\d|9\d|100)%", line):
            cnt["opp_tenpai_ge80"] += 1
            if re.search(r"向听[234]", line):
                cnt["behind_ge80"] += 1
print("=== LOGCNT ===")
print(dict(cnt))
